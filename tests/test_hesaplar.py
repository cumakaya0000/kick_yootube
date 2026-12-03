"""Yayıncı hesapları: varsayılanlar, URL doğrulama, kaydetme, teşekkür metni, Kick taraması (ağsız)."""
import importlib

import pytest


@pytest.fixture
def h(kok):
    return importlib.import_module("olayani.hesaplar")


def test_varsayilan_ve_sira(h):
    l = h.al("elraenn")
    assert [e["tur"] for e in l] == ["youtube", "kick", "instagram"] and all(e["acik"] and e["kaynak"] == "baslangic" for e in l)
    r = {e["tur"]: e for e in h.al("rraenee")}
    assert r["x"]["acik"] is False and r["discord"]["acik"] is False and r["youtube"]["acik"] is True
    assert h.al("bilinmeyen_biri") == [{"tur": "kick", "ad": "Kick", "url": "https://kick.com/bilinmeyen_biri", "kaynak": "kick", "acik": True}]


def test_url_dogrulama(h):
    for kotu in ("javascript:alert(1)", "https://instagram.com.evil.com/x", "https://user:p@instagram.com/x", "https://instagram.com:8080/x",
                 "https://instagram.com/", "https://instagram.com/a b", "file:///etc/passwd", "", "https://instagram.com/\"onclick", "http://evil.com/x"):
        with pytest.raises(h.HesapHatasi):
            h.url_duzelt("instagram", kotu)
    assert h.url_duzelt("instagram", "http://www.instagram.com/abc") == "https://www.instagram.com/abc"
    assert h.url_duzelt("x", "twitter.com/abc") == "https://twitter.com/abc"
    with pytest.raises(h.HesapHatasi):
        h.url_duzelt("youtube", "https://instagram.com/abc")        # tür uyuşmuyor


def test_kaydet_ve_kapat(h):
    s = h.kaydet("elraenn", [{"tur": "youtube", "url": "youtube.com/@yeni", "acik": True}, {"tur": "instagram", "url": "https://evil.example/x", "acik": True},
                              {"tur": "x", "url": "https://x.com/e", "acik": True}, {"tur": "kick", "url": "https://kick.com/elraenn", "acik": False}])
    assert len(s["hatalar"]) == 1
    d = {e["tur"]: e for e in s["hesaplar"]}
    assert d["youtube"]["url"] == "https://youtube.com/@yeni" and d["youtube"]["kaynak"] == "elle"
    assert d["x"]["acik"] and d["kick"]["acik"] is False
    assert d["instagram"]["kaynak"] == "baslangic"          # geçersiz elle kayıt başlangıcı bozmaz
    with pytest.raises(h.HesapHatasi):
        h.al("../etc")


def test_tesekkur(h):
    t = h.tesekkur_metni("elraenn").splitlines()
    assert t[0] == "Teşekkürler Elraenn!" and t[1].startswith("YouTube: https://") and any(x.startswith("Kick: ") for x in t) and any(x.startswith("Instagram: ") for x in t)
    h.kaydet("elraenn", [{"tur": "instagram", "url": "https://instagram.com/a", "acik": False}])
    assert "Instagram" not in h.tesekkur_metni("elraenn")


def test_tara(h, monkeypatch):
    cagri = []
    monkeypatch.setattr(h, "_kick_getir", lambda s: cagri.append(s) or ("tamam", {"user": {"instagram": "abc", "twitter": "@tw", "youtube": "c/kanal", "discord": "kod",
                                                                                          "tiktok": "javascript:x", "bio": "gizli@posta.com"}}))
    h.kaydet("yenicanli", [{"tur": "instagram", "url": "https://instagram.com/elle_girilen", "acik": True}])
    r = h.tara("yenicanli")
    assert r["durum"] == "tamam" and set(r["bulunan"]) == {"instagram", "x", "youtube", "discord"}
    d = {e["tur"]: e for e in h.al("yenicanli")}
    assert d["instagram"]["url"] == "https://instagram.com/elle_girilen" and d["instagram"]["kaynak"] == "elle"      # elle kazanır
    assert d["x"]["url"] == "https://x.com/tw" and d["youtube"]["url"] == "https://youtube.com/c/kanal" and d["x"]["kaynak"] == "kick"
    assert "tiktok" not in d and "bio" not in str(d)
    assert h.tara("yenicanli")["durum"] == "bugun_yapildi" and len(cagri) == 1


def test_tara_engel_sessiz(h, monkeypatch):
    monkeypatch.setattr(h, "_kick_getir", lambda s: ("engel", None))
    assert h.tara("yenicanli")["durum"] == "engel"
    assert h.tara("yenicanli")["durum"] == "bugun_yapildi"        # engelde de günde bir denenir
