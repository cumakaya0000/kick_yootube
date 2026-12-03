"""Bekçi: açılışta başlatır, istenirken öleni onarır, kullanıcı durdurduysa kendiliğinden açmaz (3 Aralık 2026)."""
from types import SimpleNamespace as N

import pytest


@pytest.fixture
def b(kok, monkeypatch):
    from olayani import bekci, servis
    o = N(b=bekci, sv=servis, bas=[], canli=False)
    monkeypatch.setattr(servis, "surec_bul", lambda: N(pid=1) if o.canli else None)
    monkeypatch.setattr(servis, "baslat", lambda: o.bas.append(1))
    return o


def test_acilis_varsayilan_baslatir_ayar_kapaliysa_dokunmaz(b, monkeypatch):
    assert b.b.acilis()["eylem"] == "baslatildi" and b.bas == [1]
    monkeypatch.setattr(b.sv, "ayarlari_oku", lambda: N(baslangic={"dinlemeyi_baslat": False}))
    assert b.b.acilis()["eylem"] is None and b.bas == [1]


def test_calisiyorsa_dokunmaz(b):
    b.canli = True
    b.b.istek_yaz(True)
    assert b.b.acilis()["eylem"] is None and b.b.tik()["eylem"] is None and not b.bas


def test_oleni_onarir_artan_aralikla(b, monkeypatch):
    b.b.istek_yaz(True)
    assert b.b.tik()["eylem"] == "baslatildi"
    assert b.b.tik()["eylem"] == "bekliyor" and b.bas == [1]          # hemen art arda denemez
    t = b.b.time.time()
    monkeypatch.setattr(b.b.time, "time", lambda: t + 61)
    assert b.b.tik()["eylem"] == "baslatildi" and b.bas == [1, 1]


def test_kullanici_durdurduysa_acmaz(b):
    b.b.istek_yaz(True)
    b.sv.durdur()
    assert b.b.istek_oku() is False and b.b.tik()["eylem"] is None and not b.bas
