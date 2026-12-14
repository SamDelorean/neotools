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
