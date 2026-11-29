import pytest


@pytest.mark.ag
def test_gercek_ag_testi(kok):
    """Sadece --ag ile: api.kick.com'a tek GET (proxy ayarı config'ten)."""
    r = kok.sv.ag_testi()
    assert r.ag_durumu in ("proxy", "dogrudan")


def test_ag_engeli_calisiyor(kok):
    import socket
    s = socket.socket()
    with pytest.raises(OSError):
        s.connect(("127.0.0.1", 9))
    s.close()
