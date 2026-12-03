"""Bekçi (olayani.bekci) arayüz bağı: açılışta bir kez acilis(), 30 sn'lik zamanlayıcı tik(); 'baslatildi' olunca tek geçici kart. Bekçi SAHTE: gerçek süreç başlamaz."""
import threading
from types import SimpleNamespace

import pytest


@pytest.fixture
def sahte(monkeypatch):
    b = SimpleNamespace(c=[], donus={"eylem": None, "mesaj": ""}, thread=[])

    def kayit(ad):
        def f():
            b.c.append(ad); b.thread.append(threading.current_thread() is threading.main_thread()); return dict(b.donus)
        return f
    b.acilis, b.tik = kayit("acilis"), kayit("tik")
    from arayuz.pencere import AnaPencere
    monkeypatch.setattr(AnaPencere, "_bekci_modulu", lambda self: b)
    return b


def test_acilista_bir_kez_ve_arka_planda(pencere_yap, sahte, qtbot):
    p = pencere_yap()
    qtbot.waitUntil(lambda: "acilis" in sahte.c, timeout=5000)
    qtbot.wait(500)
    assert sahte.c.count("acilis") == 1 and not any(sahte.thread)            # ana iş parçacığında çağrılmadı
    assert p._bekci_t.interval() == 30000 and p._bekci_t.isActive()


def test_tik_baslatildi_tek_gecici_kart(pencere_yap, sahte, qtbot, monkeypatch):
    p = pencere_yap(); qtbot.waitUntil(lambda: "acilis" in sahte.c, timeout=5000); qtbot.wait(300)
    kartlar = []
    monkeypatch.setattr(p, "_bekci_karti", lambda: kartlar.append(1))
    sahte.donus = {"eylem": None, "mesaj": ""}; p._bekci_calistir("tik"); qtbot.waitUntil(lambda: "tik" in sahte.c, timeout=5000); qtbot.wait(200)
    assert kartlar == []                                                      # bir şey yapılmadıysa kart yok
    sahte.donus = {"eylem": "bekliyor", "mesaj": "x"}; p._bekci_calistir("tik"); qtbot.wait(400); assert kartlar == []
    sahte.donus = {"eylem": "baslatildi", "mesaj": "x"}; p._bekci_calistir("tik"); qtbot.waitUntil(lambda: kartlar == [1], timeout=5000)


def test_taklitte_ve_env_ile_bekci_yok(pencere_yap, monkeypatch, qtbot):
    p = pencere_yap()
    assert p._bekci_modulu() is None                                           # conftest OLAYANI_BEKCI=0
