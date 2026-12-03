"""Bellek koruması + tepsiden tam kapatma + testler masaüstüne bildirim yollamaz (3 Aralık 2026)."""
import subprocess
import sys
from types import SimpleNamespace as N

from olayani import sistem


def test_bellek_bekle(monkeypatch):
    d = iter([500, 900, 5000])
    monkeypatch.setattr(sistem, "bos_bellek_mb", lambda: next(d))
    assert sistem.bellek_bekle(4000, 5, aralik=0.01)
    monkeypatch.setattr(sistem, "bos_bellek_mb", lambda: 100)
    assert not sistem.bellek_bekle(4000, 0.05, aralik=0.01)
    assert not sistem.bellek_bekle(4000, 60, iptal=lambda: True)
    monkeypatch.setattr(sistem, "bos_bellek_mb", lambda: None)
    assert sistem.bellek_bekle(4000, 0)


def test_bekci_azalinca_bir_kez(monkeypatch):
    d, n = iter([5000, 600]), []
    monkeypatch.setattr(sistem, "bos_bellek_mb", lambda: next(d))
    sistem.bellek_bekcisi(700, lambda: n.append(1), aralik=0.01).join(2)
    assert n == [1]


def test_alt_surecler():
    import os
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(20)"])
    try:
        assert p.pid in sistem.alt_surecler(os.getpid())
    finally:
        p.kill(); p.wait()


def test_testte_masaustu_bildirimi_yok(monkeypatch):
    monkeypatch.setattr(sistem.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("notify-send çağrıldı")))
    assert sistem.bildir("x", "y") is False and sistem.bildir_eylemli("x") is False


def test_arka_isler_yalniz_bu_kurulum(monkeypatch):
    from olayani import servis
    py = str(servis.sistem.python_yolu(servis.KOD))
    komut = {11: [py, "-m", "olayani.analiz.birlesik", "gun", "x"], 12: [py, "-m", "olayani.analiz.birlesik"],
             13: [py, "baska.py"], 14: ["/usr/bin/python3", "-m", "olayani.analiz.birlesik"]}
    monkeypatch.setattr(servis.sistem, "surec_pidleri", lambda: list(komut))
    monkeypatch.setattr(servis, "_komut", lambda p: komut[p])
    monkeypatch.setattr(servis.sistem, "surec_ortam", lambda p: {"OLAYANI_KOK": str(servis.KOK) if p != 12 else "/baska/kok"})
    assert servis._arka_is_pidleri() == [11]


def test_tumunu_kapat_sirasi(monkeypatch):
    from olayani import servis, tunel_servisi
    from olayani.kesit import api
    sira = []
    monkeypatch.setattr(servis, "durdur", lambda *_: sira.append("dinleyici") or N(durdu=True))
    monkeypatch.setattr(servis, "_arka_is_pidleri", lambda: [4242])
    monkeypatch.setattr(servis.sistem, "surec_sonlandir_sonuc", lambda p, *a: sira.append(p) or "tamam")
    monkeypatch.setattr(api, "motor_durdur", lambda *_: sira.append("kesit") or True)
    monkeypatch.setattr(tunel_servisi, "tutucu_durdur", lambda *_: (_ for _ in ()).throw(OSError("x")))
    from olayani.tailscale import yonetici
    monkeypatch.setattr(yonetici, "daemon_durdur", lambda: sira.append("tailscale") or True)
    r = servis.tumunu_kapat()
    assert sira == ["dinleyici", 4242, "kesit", "tailscale"]
    assert r == {"dinleyici": True, "analiz": True, "kesit": True, "tunel": False, "tailscale": True}


def test_bos_bellek_bitince_ffmpeg_durdurulur(monkeypatch):
    """Bilgisayarın belleği tükenirken medya işi kendini kapatır (3 Aralık 2026: 14:37'de bellek taştı)."""
    from olayani.medya import arac
    monkeypatch.setattr(arac, "_bellek_tukendi", lambda: True)
    r = arac.calistir(["sleep", "20"], timeout=10)
    assert r.bellek and r.returncode != 0
