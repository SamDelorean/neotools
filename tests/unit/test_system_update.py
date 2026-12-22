import struct
import zlib

import pytest

from neotools import system_update
from neotools.system_update import UPDATE_MAGIC, parse_update_file, update_system
from neotools.util import NeotoolsError


def make_file(segments):
    data = b''.join(d for _, d in segments)
    head = UPDATE_MAGIC + struct.pack('>HHII', 1, len(segments), len(data), zlib.crc32(data))
    for address, d in segments:
        head += struct.pack('>II', address, len(d))
    return head.ljust(0x40, b'\0') + data


def packet(code, a=0, b=0):
    p = struct.pack('>BIH', code, a, b)
    return list(p + bytes([sum(p) & 0xFF]))


class FakeDana:
    """Answers like hal/update_hal.c of OS3K Dana."""
    def __init__(self, refuse=0):
        self.refuse = refuse
        self.segments, self.image, self.block, self.want = [], b'', None, 0
        self.out = []
        self.commands = []

    def dialogue_start(self):
        pass

    def write(self, data, timeout=None):
        data = bytes(data)
        if self.want:
            self.block, self.want = data, 0
            self.out.append(packet(0x43))
            return
        assert len(data) == 8 and sum(data[:7]) & 0xFF == data[7]
        cmd, a, b = struct.unpack('>BIH', data[:7])
        self.commands.append(cmd)
        if cmd == 0x18:
            self.out.append(packet(0x56))
        elif cmd == 0x16:
            self.segments = []
            self.out.append(packet(0x54))
        elif cmd == 0x17:
            self.segments.append((a, b << 10))
            self.out.append(packet(0x55))
        elif cmd == 0x02:
            self.want = a
            self.out.append(packet(0x42))
        elif cmd == 0x0B:
            self.image += self.block
            self.out.append(packet(0x47, len(self.image)))
        elif cmd == 0x07:
            self.out.append(packet(0x93, self.refuse) if self.refuse else packet(0x48))
        elif cmd == 0x08:
            self.out.append(packet(0x52))
        else:
            self.out.append(packet(0x92))

    def read(self, length, timeout=None):
        return self.out.pop(0)


@pytest.fixture
def dana(monkeypatch):
    monkeypatch.setattr(system_update, 'get_version', lambda device: {'name': 'System 3 Dana     '})


def test_update_sends_segments_and_restarts(dana):
    sys_seg = bytes(range(256)) * 4 * 3          # 3 KiB
    apl_seg = b'\x5a' * 0x400
    device = FakeDana()
    update_system(device, make_file([(0x410000, sys_seg), (0x470000, apl_seg)]))
    assert device.segments == [(0x410000, 0xC00), (0x470000, 0x400)]
    assert device.image == sys_seg + apl_seg
    assert device.commands[:4] == [0x18, 0x16, 0x17, 0x17]
    assert device.commands[-2:] == [0x07, 0x08]


def test_refused_image_leaves_without_writing(dana):
    device = FakeDana(refuse=3)
    with pytest.raises(NeotoolsError, match='not System 3 Dana'):
        update_system(device, make_file([(0x410000, b'\0' * 0x400)]))
    assert device.commands[-2:] == [0x07, 0x08]


@pytest.mark.parametrize('name', ['System 3 Neo      ', 'System 3          ', 'Something else'])
def test_only_a_converted_dana(monkeypatch, name):
    monkeypatch.setattr(system_update, 'get_version', lambda device: {'name': name})
    device = FakeDana()
    with pytest.raises(NeotoolsError, match='only for an AlphaSmart Dana'):
        update_system(device, make_file([(0x410000, b'\0' * 0x400)]))
    assert device.commands == []


@pytest.mark.parametrize('mutate, message', [
    (lambda f: b'X' + f[1:], 'not an OS3K Dana update file'),
    (lambda f: f[:-1], 'truncated'),
    (lambda f: f[:-1] + bytes([f[-1] ^ 1]), 'CRC32'),
])
def test_bad_files(mutate, message):
    with pytest.raises(NeotoolsError, match=message):
        parse_update_file(mutate(make_file([(0x410000, b'\1' * 0x400)])))


@pytest.mark.parametrize('segments', [
    [(0x300000, b'\0' * 0x400)],
    [(0x7FFC00, b'\0' * 0x800)],
    [(0x410000, b'\0' * 0x300)],
    [(0x410000, b'\0' * 0x800), (0x410400, b'\0' * 0x400)],
])
def test_bad_segments(segments):
    with pytest.raises(NeotoolsError, match='egment'):
        parse_update_file(make_file(segments))
