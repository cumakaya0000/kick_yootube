"""2 Aralık 2026 bellek çökmesi: servisler ayrı grupta, yayın başlangıcı başka yayına bağlanmaz."""
from datetime import datetime, timedelta, timezone

from olayani import sistem, yayin


def test_eski_yayin_baslangici_kullanilmaz(monkeypatch):
    b = datetime(2026, 11, 24, 15, 30, 58, tzinfo=timezone.utc)
    monkeypatch.setattr(yayin, "_oku", lambda: [{"yayinci": "a", "baslangic": "2026-11-24T15:30:58Z"}])
    assert yayin.baslangic_bul("a", b + timedelta(days=8)) is None
    assert yayin.baslangic_bul("a", b + timedelta(hours=5)) == b


def test_agir_is_once_kapatilir(monkeypatch):
    monkeypatch.setattr(sistem, "WINDOWS", False)
    monkeypatch.setattr(sistem.shutil, "which", lambda ad: "/usr/bin/" + ad)
    assert sistem.agir_is_oneki(19)[:4] == ["choom", "-n", "800", "--"]
    assert "choom" not in sistem.dusuk_oncelik_oneki(19)


def test_systemd_yoksa_onek_bos(monkeypatch):
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.setattr(sistem, "_AYRI_GRUP", None)
    monkeypatch.setattr(sistem, "LINUX", True)
    monkeypatch.setattr(sistem.shutil, "which", lambda ad: None)
    assert sistem.ayri_grup_oneki() == []
