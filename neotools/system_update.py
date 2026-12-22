"""System update for an AlphaSmart Dana that already runs OS3K Dana.

OS3K Dana answers the Small ROM updater protocol of the NEO from System
itself (command 0x18), collects the new system in RAM, checks it, and only
then writes it. This module sends an OS3K Dana update file to it. The
connected device must report itself as an AlphaSmart Dana: never a NEO or an
AlphaSmart 3000.

Update file (built by the Dana-OS3K project, tools/os3kdana/mkupdate.py):

    0x00  16 bytes  b'OS3KDanaUpdate\\0\\0'
    0x10  u16       format version (1)
    0x12  u16       number of segments (1 to 4)
    0x14  u32       data length (sum of the segment sizes)
    0x18  u32       CRC32 of the data
    0x1C  n x 8     segments: u32 address (NEO address, 0x400000-0x7FFFFF),
                    u32 size (multiple of 1 KiB)
    0x40            data of the segments, one after the other

All values big-endian.
"""
import logging
import struct
import zlib

from neotools.device import get_version, model_from_version
from neotools.message import Message, MessageConst, send_message
from neotools.util import NeotoolsError, calculate_data_checksum

logger = logging.getLogger(__name__)

UPDATE_MAGIC = b'OS3KDanaUpdate\0\0'
UPDATE_HEADER_SIZE = 0x40
MAX_SEGMENTS = 4
WINDOW_START, WINDOW_END = 0x00400000, 0x00800000
MAX_DATA = 0x000C0000  # what OS3K Dana keeps in RAM (768 KiB)
BLOCK_SIZE = 0x400

ERROR_IMAGE_REFUSED = 0x93
ERROR_SEGMENT = 0x82
REFUSAL_REASONS = {
    1: 'the image did not arrive complete',
    2: 'its Small ROM is not the OS3K Dana one',
    3: 'its System is not System 3 Dana',
    4: 'its version record is not System 3 Dana',
    5: 'part of System without the System 3 Dana signature',
    6: 'it has no OS3K Dana hardware layer',
    7: 'it is built for another kind of installation (RAM mode or installed)',
}


def parse_update_file(content: bytes):
    """Returns the list of (address, data) segments of an update file."""
    if len(content) < UPDATE_HEADER_SIZE or content[:16] != UPDATE_MAGIC:
        raise NeotoolsError('This is not an OS3K Dana update file.')
    version, count, total, crc = struct.unpack('>HHII', content[16:28])
    if version != 1:
        raise NeotoolsError(f'Unknown OS3K Dana update file version {version}.')
    if not 1 <= count <= MAX_SEGMENTS:
        raise NeotoolsError(f'Bad number of segments: {count}.')
    data = content[UPDATE_HEADER_SIZE:]
    if len(data) != total or total > MAX_DATA:
        raise NeotoolsError('The update file is truncated or too big.')
    if zlib.crc32(data) & 0xFFFFFFFF != crc:
        raise NeotoolsError('The update file is damaged (CRC32).')
    segments, offset, used = [], 0, []
    for i in range(count):
        address, size = struct.unpack('>II', content[28 + 8 * i:36 + 8 * i])
        if size == 0 or size % 0x400 or address % 0x400 or \
                address < WINDOW_START or address + size > WINDOW_END:
            raise NeotoolsError(f'Bad segment {address:#x} + {size:#x}.')
        if any(address < a + s and a < address + size for a, s in used):
            raise NeotoolsError(f'Segment {address:#x} overlaps another one.')
        used.append((address, size))
        segments.append((address, data[offset:offset + size]))
        offset += size
    if offset != total:
        raise NeotoolsError('The segment sizes do not match the data length.')
    return segments


def check_dana(device):
    """Only an AlphaSmart Dana that already runs OS3K Dana."""
    model = model_from_version(get_version(device))
    if model != 'AlphaSmart Dana':
        raise NeotoolsError(
            f'System updates are only for an AlphaSmart Dana with OS3K Dana; '
            f'the connected device is {model or "of an unknown model"}.')


def update_system(device, content: bytes):
    segments = parse_update_file(content)
    check_dana(device)
    device.dialogue_start()

    send_message(device, Message(MessageConst.REQUEST_SMALL_ROM_UPDATER),
                 MessageConst.RESPONSE_SMALL_ROM_UPDATER, timeout=5000)
    send_message(device, Message(MessageConst.REQUEST_CLEAR_SEGMENT_MAP),
                 MessageConst.RESPONSE_CLEAR_SEGMENT_MAP, timeout=5000)
    for address, data in segments:
        send_message(device, Message(MessageConst.REQUEST_ERASE_SEGMENTS,
                                     [(address, 1, 4), (len(data) >> 10, 5, 2)]),
                     MessageConst.RESPONSE_ERASE_SEGMENTS, timeout=5000)

    total = sum(len(d) for _, d in segments)
    sent = 0
    for _, data in segments:
        for offset in range(0, len(data), BLOCK_SIZE):
            block = data[offset:offset + BLOCK_SIZE]
            send_message(device, Message(MessageConst.REQUEST_BLOCK_WRITE,
                                         [(len(block), 1, 4), (calculate_data_checksum(block), 5, 2)]),
                         MessageConst.RESPONSE_BLOCK_WRITE, timeout=2000)
            device.write(block, timeout=2000)
            reply = Message.from_raw(device.read(8, 2000))
            if reply.command() != MessageConst.RESPONSE_BLOCK_WRITE_DONE:
                raise NeotoolsError('The Dana did not receive a block correctly. Nothing was changed.')
            send_message(device, Message(MessageConst.REQUEST_PROGRAMMING_APPLET_BLOCK),
                         MessageConst.RESPONSE_PROGRAMMING_APPLET_BLOCK, timeout=5000)
            sent += len(block)
        print(f'Sent {sent * 100 // total}%')

    response = send_message(device, Message(MessageConst.REQUEST_FINALIZE_WRITING_APPLET), timeout=60000)
    if response.command() == ERROR_IMAGE_REFUSED:
        reason = REFUSAL_REASONS.get(response.argument(1, 4), 'unknown reason')
        _leave(device)
        raise NeotoolsError(f'The Dana refused the new system: {reason}. Nothing was changed.')
    if response.command() != MessageConst.RESPONSE_FINALIZE_WRITING_APPLET:
        _leave(device)
        raise NeotoolsError(f'Unexpected answer {response.command():#x}. Nothing was changed.')
    send_message(device, Message(MessageConst.REQUEST_RESTART), MessageConst.RESPONSE_RESTART, timeout=5000)
    print('The Dana is writing the new system and will restart. Do not turn it off.')


def _leave(device):
    """Leave the updater without writing anything."""
    try:
        send_message(device, Message(MessageConst.REQUEST_RESTART), MessageConst.RESPONSE_RESTART, timeout=5000)
    except Exception as e:  # the Dana may already have dropped the dialogue
        logger.info(f'Leaving the updater: {e}')
