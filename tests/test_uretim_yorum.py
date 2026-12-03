"""uretim/grup: mesaj içi @nick maskeleme; @etiketli / küfürlü nickli mesajlar yorum görseline seçilmez."""
import importlib
import random

import pytest


@pytest.fixture
def g(kok):
    return importlib.import_module("olayani.uretim.grup")


def _msg(i, nick, icerik, **kw):
    return {"id": f"m{i}", "t": float(i), "nick": nick, "icerik": icerik, **kw}


def test_mesaj_maskele(g):
    assert g.mesaj_maskele("@kullanici23 sen misin", True) == "@k***23 sen misin"
    assert g.mesaj_maskele("@ab selam @uzunnick99", True) == "@a*** selam @u***99"
    assert g.mesaj_maskele("@kullanici23 sen misin", False) == "@kullanici23 sen misin"
    assert g.mesaj_maskele("etiket yok", True) == "etiket yok" and g.mesaj_maskele("a@b", True).startswith("a@")


def test_uygun_mu(g):
    assert g.uygun_mu(_msg(1, "normal1", "oha ne bu"))
    assert not g.uygun_mu(_msg(2, "normal1", "@baskasi bak"))             # @etiketli
    assert not g.uygun_mu(_msg(3, "amk123", "güzel"))                      # küfürlü nick
    assert not g.uygun_mu(_msg(4, "normal1", "x" * 121))
    assert not g.uygun_mu(_msg(5, "normal1", "   "))
    assert not g.uygun_mu(_msg(6, "?", "merhaba"))
    assert not g.uygun_mu(_msg(7, "normal1", "gizli", isaret=["tel"]))


def test_yorum_sec_etiketli_ve_kufurlu_nick_secilmez(g):
    ms = []
    for i in range(30):
        ms.append(_msg(i, f"kisi{i}", "oha"))
    for i in range(30, 60):
        ms.append(_msg(i, f"kisi{i}", f"oha @kurban{i}"))
    for i in range(60, 90):
        ms.append(_msg(i, "amk" + str(i), "oha"))
    gr = g.gruplari_kur(ms)
    for tohum in range(25):
        secim = g.yorum_sec(gr, rng=random.Random(tohum))
        assert secim
        for _grup, m in secim:
            assert "@" not in m["icerik"] and not m["nick"].startswith("amk")
