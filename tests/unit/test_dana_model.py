from neotools.applet.constants import AppletType
from neotools.applet.manager import classify_applet, applet_type_to_str
from neotools.device import model_from_version


def _rom(signature: bytes) -> bytes:
    content = bytearray(b'\xff' * 0x800)
    content[0x400:0x412] = signature
    return bytes(content)


def test_classify_dana_images():
    assert classify_applet(_rom(b'System 3 Dana     ')) == AppletType.SYSTEM_3_DANA
    assert classify_applet(_rom(b'OS 3KDana SmallROM')) == AppletType.OS3KDANA_SMALL_ROM
    assert classify_applet(_rom(b'System 3 Neo      ')) == AppletType.SYSTEM_3_NEO
    assert applet_type_to_str(AppletType.SYSTEM_3_DANA) == 'System 3 Dana'


def test_model_from_version():
    assert model_from_version({'name': 'System 3 Dana     '}) == 'AlphaSmart Dana'
    assert model_from_version({'name': 'System 3 Neo      '}) == 'AlphaSmart NEO'
    assert model_from_version({'name': 'Something else'}) is None


import pytest
from neotools.applet.manager import check_rom_model
from neotools.util import NeotoolsError


@pytest.mark.parametrize('rom_type, device_model', [
    (AppletType.SYSTEM_3_NEO, 'AlphaSmart Dana'),
    (AppletType.OS3KNEO_SMALL_ROM, 'AlphaSmart Dana'),
    (AppletType.SYSTEM_3_DANA, 'AlphaSmart NEO'),
    (AppletType.OS3KDANA_SMALL_ROM, 'AlphaSmart NEO'),
    (AppletType.SYSTEM_3, 'AlphaSmart Dana'),
    (AppletType.SYSTEM_3_DANA, None),
])
def test_rom_for_another_model_is_refused(rom_type, device_model):
    with pytest.raises(NeotoolsError, match='ROM file for'):
        check_rom_model(rom_type, device_model)


@pytest.mark.parametrize('rom_type, device_model', [
    (AppletType.SYSTEM_3_DANA, 'AlphaSmart Dana'),
    (AppletType.OS3KDANA_SMALL_ROM, 'AlphaSmart Dana'),
    (AppletType.SYSTEM_3_NEO, 'AlphaSmart NEO'),
    (AppletType.REGULAR, 'AlphaSmart Dana'),
])
def test_rom_for_the_same_model_passes_the_check(rom_type, device_model):
    check_rom_model(rom_type, device_model)


from neotools.applet.manager import check_applet_generation


@pytest.mark.parametrize('flags, model, ok', [
    (0xFF000000, 'AlphaSmart 3000', True),
    (0xFF000010, 'AlphaSmart 3000', False),
    (0xFF000010, 'AlphaSmart NEO', True),
    (0xFF000010, 'AlphaSmart Dana', True),
    (0xFF000210, 'AlphaSmart NEO', False),
    (0xFF000210, 'AlphaSmart 3000', False),
    (0xFF000210, None, False),
    (0xFF000210, 'AlphaSmart Dana', True),
])
def test_applet_generation(flags, model, ok):
    if ok:
        check_applet_generation(flags, model)
    else:
        with pytest.raises(NeotoolsError):
            check_applet_generation(flags, model)
