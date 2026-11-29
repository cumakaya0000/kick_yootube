import json
import time

import pytest


def surec(K, monkeypatch, pid=1234):
    monkeypatch.setattr(K.sv, "surec_bul", lambda: K.sv.DinleyiciSurec(pid, 100.0, "pid_dosyasi"))


def yaz(K, d):
    K.dr.DURUM_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
    K.dr.DURUM_DOSYASI.write_text(d if isinstance(d, str) else json.dumps(d))


def temel(**kw):
    return {"pid": 1234, "yazildi": time.time(), "durum": "calisiyor", "adim": "dinleme", **kw}


def test_surec_yok_kapali(kok, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: None)
    d = kok.sv.durum_oku()
    assert (d.calisiyor, d.durum, d.yayincilar) == (False, "kapali", [])


def test_durum_dosyasi_yok_eski_surum(kok, monkeypatch):
    surec(kok, monkeypatch)
    d = kok.sv.durum_oku()
    assert d.calisiyor and d.durum == "yanit_vermiyor" and d.yeni_surum is False and d.pid == 1234 and d.mesaj


def test_bozuk_json(kok, monkeypatch):
    surec(kok, monkeypatch)
    yaz(kok, '{"pid": 1234, "yazildi": ')
    d = kok.sv.durum_oku()
    assert d.durum == "yanit_vermiyor" and d.yeni_surum is False


def test_json_ama_sozluk_degil(kok, monkeypatch):
    surec(kok, monkeypatch)
    yaz(kok, "[1,2]")
    assert kok.sv.durum_oku().durum == "yanit_vermiyor"


def test_baska_pid(kok, monkeypatch):
    surec(kok, monkeypatch)
    yaz(kok, temel(pid=999))
    assert kok.sv.durum_oku().yeni_surum is False


def test_eski_zaman_damgasi(kok, monkeypatch):
    surec(kok, monkeypatch)
    yaz(kok, temel(yazildi=time.time() - 120))
    d = kok.sv.durum_oku()
    assert d.durum == "yanit_vermiyor" and d.yanit_veriyor is False and d.yeni_surum is True and d.dosya_yasi_sn >= 120
    assert kok.sv.durum_oku(eski_sn=300).durum == "calisiyor"


def test_taze_durum_alanlari(kok, monkeypatch):
    surec(kok, monkeypatch)
    simdi = time.time()
    yaz(kok, temel(webhook_url="https://x.trycloudflare.com/kick/webhook", tunel={"durum": "calisiyor", "acik": True,
        "son_saglik": {"zaman": simdi, "basarili": True}}, tunel_acik=True, ag_durumu="proxy",
        sayac={"gecerli": 5, "tekrar": 1, "gelecekte_eklenen_alan": 9},
        uyarilar=[{"zaman": simdi, "tur": "uyari", "baslik": "b", "metin": "m"}],
        yayincilar=[{"ad": "tstyay", "canli": True, "yayin_baslangic": simdi - 100, "gelecek_alan": 1},
                    {"ad": "tstb", "canli": False, "yayin_baslangic": simdi - 100}]))
    d = kok.sv.durum_oku()
    assert d.durum == "calisiyor" and d.yanit_veriyor and d.mesaj == "Dinleyici çalışıyor."
    assert d.tunel_durumu == "calisiyor" and d.son_saglik.basarili and d.sayac.gecerli == 5 and d.uyarilar[0].baslik == "b"
    assert 99 <= d.yayincilar[0].yayin_sn <= 102 and d.yayincilar[1].yayin_sn is None
    assert d.ag_durumu == "proxy"


def test_hata_durumu_mesaji(kok, monkeypatch):
    surec(kok, monkeypatch)
    yaz(kok, temel(durum="hata", hata_mesaji="Tünel açılamadı", yeniden_deneme_sn=20))
    d = kok.sv.durum_oku()
    assert d.durum == "hata" and "Tünel açılamadı" in d.mesaj and d.yeniden_deneme_sn == 20


def test_olay_akisi_artimli(kok):
    sv = kok.sv
    assert sv.olay_akisi_oku() == ([], 0)
    p = kok.dr.OLAY_AKISI
    kok.dr.olay_akisina_ekle({"zaman": 1, "tur": "olay", "metin": "a", "olay_no": 1, "yayinci": "x"})
    k, konum = sv.olay_akisi_oku()
    assert len(k) == 1
    with open(p, "a") as f:
        f.write('{"zaman": 2, "tur": "uyari", "metin": "yarım')      # yarım satır
    assert sv.olay_akisi_oku(konum) == ([], konum)
    with open(p, "a") as f:
        f.write('"}\nBOZUK\n')
    k2, konum2 = sv.olay_akisi_oku(konum)
    assert len(k2) == 1 and k2[0]["zaman"] == 2 and konum2 > konum
    b = sv.bildirim_akisi()
    assert [x.zaman for x in b] == [2, 1] and b[1].ham == {"yayinci": "x"}


def test_hizsayac_ve_uyarilar(kok):
    h = kok.dr.HizSayac()
    for t in (1000, 1000, 1005, 1065):
        h.ekle("a", t)
    assert h.son_dakika("a", 1066) == 1 and h.son_dakika("a", 1030) == 3
    s = h.seri("a", simdi=1070)
    assert len(s) == 60 and sum(s) == 4 and s[-1] == 1
    u = kok.dr.UyariListesi(tekrar_sn=600)
    assert u.ekle("t", "b", "m") and not u.ekle("t", "b", "m") and u.ekle("t", "b", "baska")
