import hashlib
from types import SimpleNamespace

import pytest
import requests


def yol(K):
    return K.root / "config.yaml"


def calisiyor(K, monkeypatch, var=True):
    monkeypatch.setattr(K.sv, "surec_bul", lambda: K.sv.DinleyiciSurec(1234, 0.0, "tarama") if var else None)


def test_oku(kok):
    a = kok.sv.ayarlari_oku()
    assert a.yayincilar == ["tstyay", "tstdiger"] and a.proxy_kullan is False and a.proxy == "http://10.0.0.1:1080"
    assert a.tespit["esik_kat"] == 3.0 and a.tespit["sogume_sn"] == 60      # eksik olan varsayılanla dolu
    assert a.dinleyici["durum_sn"] == 5


def test_yaz_yorumlar_korunur(kok):
    r = kok.sv.ayarlari_kaydet(tespit={"esik_kat": 4})
    assert r.kaydedildi and r.degisenler == ["tespit.esik_kat"]
    t = yol(kok).read_text(encoding="utf-8")
    for yorum in ("# proxy yorumu korunmalı", "# Kick kullanıcı adları", "# eşik yorumu korunmalı", "# Chat dinleyici"):
        assert yorum in t
    assert kok.sv.ayarlari_oku().tespit["esik_kat"] == 4
    assert kok.tp.ayarlar()["esik_kat"] == 4          # tespit modülü de yeni değeri okur (sıcak)
    assert not list(kok.root.glob("config.yaml.tmp"))


def test_degisiklik_yoksa_yazmaz(kok):
    once = yol(kok).read_bytes()
    r = kok.sv.ayarlari_kaydet(tespit={"esik_kat": 3.0})
    assert r.degisenler == [] and r.yeniden_baslatma_gerekli is False and yol(kok).read_bytes() == once


@pytest.mark.parametrize("bolum,deger,alan", [
    ("tespit", {"esik_kat": 0.5}, "esik_kat"), ("tespit", {"esik_kat": "abc"}, "esik_kat"),
    ("tespit", {"esik_kat": True}, "esik_kat"), ("tespit", {"min_mesaj": 2.5}, "min_mesaj"),
    ("tespit", {"min_mesaj": 5000}, "min_mesaj"), ("tespit", {"yok_boyle": 1}, "yok_boyle"),
    ("dinleyici", {"canli_tespit": "evet"}, "canli_tespit"), ("dinleyici", {"tespit_sn": 1}, "tespit_sn"),
])
def test_gecersiz_esik(kok, bolum, deger, alan):
    once = yol(kok).read_bytes()
    with pytest.raises(kok.sv.AyarHatasi) as e:
        kok.sv.ayarlari_kaydet(**{bolum: deger})
    assert alan in e.value.hatalar and e.value.mesaj
    assert yol(kok).read_bytes() == once            # hiçbir şey yazılmadı


def test_diger_dogrulamalar(kok):
    sv = kok.sv
    for kw, alan in [({"yayincilar": []}, "yayincilar"), ({"yayincilar": ["a1", "A1"]}, "yayincilar"),
                     ({"proxy": "10.0.0.1:1080"}, "proxy"), ({"proxy": "http://host"}, "proxy"),
                     ({"tespit": {"taban_min_dk": 30}}, "taban_min_dk"),
                     ({"tespit": {"taban_max_geri_dk": 5}}, "taban_max_geri_dk")]:
        with pytest.raises(sv.AyarHatasi) as e:
            sv.ayarlari_kaydet(**kw)
        assert alan in e.value.hatalar, kw


def test_esikleri_dogrula_hata_firlatmaz(kok):
    temiz, h = kok.sv.esikleri_dogrula("tespit", {"esik_kat": "5", "min_mesaj": "x", "taban_dk": 10.0})
    assert temiz == {"esik_kat": 5.0, "taban_dk": 10} and "min_mesaj" in h
    assert all(b.varsayilan is not None for b in kok.sv.esik_bilgileri())


def test_yeniden_baslatma_bayragi(kok, monkeypatch):
    sv = kok.sv
    calisiyor(kok, monkeypatch)
    assert sv.ayarlari_kaydet(tespit={"esik_kat": 5}).yeniden_baslatma_gerekli is False
    assert sv.ayarlari_kaydet(proxy="http://1.2.3.4:8080").yeniden_baslatma_gerekli is True
    assert sv.ayarlari_kaydet(proxy_kullan=True).yeniden_baslatma_gerekli is True
    assert sv.ayarlari_kaydet(yayincilar=["tstyay"]).yeniden_baslatma_gerekli is False   # çalışan dinleyici listeyi kendisi görür
    assert sv.ayarlari_kaydet(dinleyici={"tespit_sn": 90}).yeniden_baslatma_gerekli is True
    assert sv.tespit_ayarla({"esik_kat": 6}).yeniden_baslatma_gerekli is False


def test_yeniden_baslatma_dinleyici_kapaliyken_false(kok, monkeypatch):
    calisiyor(kok, monkeypatch, var=False)
    r = kok.sv.ayarlari_kaydet(proxy="http://1.2.3.4:8080", yayincilar=["tstyay"])
    assert r.kaydedildi and r.yeniden_baslatma_gerekli is False


class SahteAPI:
    def __init__(self, kanallar=None, hata=None):
        self.kanallar_, self.hata = kanallar or [], hata

    def kanallar(self, s):
        if self.hata:
            raise self.hata
        return [k for k in self.kanallar_ if k["slug"] in s]


def test_yayinci_ekle_cikar(kok, monkeypatch):
    sv = kok.sv
    calisiyor(kok, monkeypatch, var=False)
    monkeypatch.setattr(sv, "_kick_api", lambda: SahteAPI([{"slug": "yenikanal", "broadcaster_user_id": 7,
                                                            "stream": {"is_live": True}}]))
    d, r = sv.yayinci_ekle("https://kick.com/YeniKanal/")
    assert d.bulundu and d.canli and d.broadcaster_user_id == 7 and r.degisenler == ["yayincilar"]
    assert sv.ayarlari_oku().yayincilar == ["tstyay", "tstdiger", "yenikanal"]
    assert "# Kick kullanıcı adları" in yol(kok).read_text(encoding="utf-8")
    with pytest.raises(sv.AyarHatasi):
        sv.yayinci_ekle("yenikanal")                       # zaten listede
    with pytest.raises(sv.AyarHatasi):
        sv.yayinci_ekle("yokboyle")                        # Kick'te yok
    assert not sv.yayinci_dogrula("a b!").bulundu           # geçersiz karakter, API'ye gitmez
    sv.yayinci_cikar("YENIKANAL")
    assert sv.ayarlari_oku().yayincilar == ["tstyay", "tstdiger"]
    with pytest.raises(sv.AyarHatasi):
        sv.yayinci_cikar("yenikanal")


def test_yayinci_ekle_ag_hatasi(kok, monkeypatch):
    sv = kok.sv
    once = yol(kok).read_bytes()
    monkeypatch.setattr(sv, "_kick_api", lambda: SahteAPI(hata=requests.ConnectionError("x")))
    with pytest.raises(sv.AgHatasi):
        sv.yayinci_ekle("abcd")
    monkeypatch.setattr(sv, "_kick_api", lambda: SahteAPI(hata=requests.Timeout("x")))
    with pytest.raises(sv.AgHatasi):
        sv.yayinci_dogrula("abcd")
    monkeypatch.setattr(sv, "_kick_api", lambda: SahteAPI(hata=RuntimeError("401")))
    with pytest.raises(sv.AgHatasi):
        sv.yayinci_dogrula("abcd")
    assert yol(kok).read_bytes() == once
