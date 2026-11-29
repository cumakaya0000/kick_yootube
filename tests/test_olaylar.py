import json

import pytest

from yardim import T0, YAYINCI, aday, akis, chat_yaz, sicrama

GUN = "2026-01-10"


def olustur(K, c, tol=60):
    gun, no, kl = K.ol.numara_ver(c, tol)
    K.ol.meta_yaz(kl, gun, no, c, K.ol.etiket_bul(c, tol))
    return gun, no, kl


def test_klasor_adi(kok):
    assert kok.ol.klasor_adi(1, aday(an=T0)) == "001_tstyay_15-00-00_puan8"


def test_gunluk_ortak_sira_no(kok):
    a = olustur(kok, aday("tsta", T0))
    b = olustur(kok, aday("tstb", T0 + 5000))
    c = olustur(kok, aday("tsta", T0 + 9000))
    assert [x[1] for x in (a, b, c)] == [1, 2, 3]
    assert all(x[0] == GUN for x in (a, b, c))
    gun2 = olustur(kok, aday("tsta", T0 + 86400))
    assert gun2[0] == "2026-01-11" and gun2[1] == 1     # yeni günde 1'den başlar


def test_tekrar_calistirmada_numara_degismez(kok):
    c = aday(an=T0 + 100)
    a = olustur(kok, c)
    b = olustur(kok, dict(c))
    d = olustur(kok, aday(an=T0 + 130))                 # tolerans içinde kayma: aynı olay
    assert a[1] == b[1] == d[1] == 1
    assert len(list((kok.root / "output" / GUN).glob("001_*"))) == 1


def test_puan_degisince_klasor_adlanir_dosya_korunur(kok):
    gun, no, kl = olustur(kok, aday(guc=8))
    (kl / "kesit.mp4").write_bytes(b"x")
    (kl / "yorumlar").mkdir()
    gun, no2, kl2 = olustur(kok, aday(guc=12))
    assert no2 == no and kl2 != kl and kl2.name.endswith("_puan12")
    assert not kl.exists()
    assert (kl2 / "kesit.mp4").read_bytes() == b"x" and (kl2 / "yorumlar").is_dir()
    assert json.loads((kl2 / "meta.json").read_text())["guc_puani"] == 12


def test_etiket_yaz_oku_ve_gecersiz_kilma(kok):
    c = aday()
    kok.ol.etiket_yaz(c, "gercek")
    kok.ol.etiket_yaz(c, "sahte", "raid")
    kok.ol.etiket_yaz(aday("tstb"), "gercek")
    assert len(kok.ol.etiketleri_oku()) == 3
    assert kok.ol.etiket_bul(c, 60)["etiket"] == "sahte"
    assert kok.ol.etiket_bul(aday(an=T0 + 630), 60)["sebep"] == "raid"   # tolerans içi
    assert kok.ol.etiket_bul(aday(an=T0 + 5000), 60) is None
    assert kok.ol.etiket_bul(aday("tstc"), 60) is None


def test_etiketler_yoksa_bos(kok):
    assert kok.ol.etiketleri_oku() == [] and kok.ol.etiket_bul(aday(), 60) is None


def test_servis_etiketle_akisi(kok):
    sv = kok.sv
    gun, no, _ = olustur(kok, aday())
    with pytest.raises(sv.AyarHatasi):
        sv.etiketle(gun, no, "sahte")                       # sebep şart
    with pytest.raises(sv.AyarHatasi):
        sv.etiketle(gun, no, "belki")
    o = sv.etiketle(gun, no, "sahte", " raid ")
    assert (o.etiket, o.sebep) == ("sahte", "raid")
    o = sv.etiketle(gun, no, "gercek", "önemsiz")
    assert (o.etiket, o.sebep) == ("gercek", "")            # yeni etiket eskisini geçersiz kılar
    assert json.loads(next((kok.root / "output" / gun).glob("001_*/meta.json")).read_text())["etiket"]["etiket"] == "gercek"
    o = sv.etiketi_kaldir(gun, no)
    assert o.etiket is None and o.sebep == ""
    with pytest.raises(sv.ServisHatasi):
        sv.etiketle(gun, 99, "gercek")
    with pytest.raises(sv.ServisHatasi):
        sv.etiketle("2020-01-01", 1, "gercek")


def test_etiket_klasor_adlaninca_korunur(kok):
    gun, no, _ = olustur(kok, aday(guc=8))
    kok.sv.etiketle(gun, no, "sahte", "bot")
    olustur(kok, aday(guc=12))                              # tespit yeniden çalıştı, puan değişti
    (o,) = kok.sv.olaylari_getir(gun)
    assert o.puan == 12 and o.etiket == "sahte" and o.sebep == "bot"


def test_onceki_sebepler(kok):
    sv = kok.sv
    g, n1, _ = olustur(kok, aday(an=T0))
    _, n2, _ = olustur(kok, aday(an=T0 + 1000))
    _, n3, _ = olustur(kok, aday(an=T0 + 2000))
    sv.etiketle(g, n1, "sahte", "özel sebep")
    sv.etiketle(g, n2, "sahte", "özel sebep")
    sv.etiketle(g, n3, "sahte", "raid")
    s = sv.onceki_sebepler()
    assert s[:2] == ["özel sebep", "raid"]
    assert s.count("raid") == 1 and len(s) == len(set(s))
    assert set(sv.VARSAYILAN_SEBEPLER) <= set(s)


def test_olaylari_getir_ve_gunler(kok):
    sv = kok.sv
    assert sv.gunleri_listele() == [] and sv.olaylari_getir(GUN) == []
    olustur(kok, aday("tsta", T0, vod_sn=2400.0, yayin_baslangic="x"))
    olustur(kok, aday("tstb", T0 + 3000))
    olustur(kok, aday("tsta", T0 + 86400))
    assert sv.gunleri_listele() == ["2026-01-11", GUN]
    os_ = sv.olaylari_getir(GUN)
    assert [o.no for o in os_] == [1, 2] and os_[0].saat == "15:00:00" and os_[0].vod_zamani == "0:40:00"
    assert os_[1].vod_zamani is None and os_[0].en_cok_yazilanlar[0].metin == "oha"
    assert [o.yayinci for o in sv.olaylari_getir(GUN, "TSTB")] == ["tstb"]
    with pytest.raises(sv.AyarHatasi):
        sv.olaylari_getir("dün")


def test_tespiti_calistir_uctan_uca(kok):
    sv = kok.sv
    chat_yaz(kok.root, YAYINCI, sicrama())
    r = sv.tespiti_calistir([YAYINCI])
    assert (r.bulunan, r.yeni, r.gunler) == (1, 1, [GUN])
    klasorler = [p.name for p in (kok.root / "output" / GUN).iterdir() if p.is_dir()]
    r2 = sv.tespiti_calistir([YAYINCI])
    assert (r2.bulunan, r2.yeni) == (1, 0)
    assert [p.name for p in (kok.root / "output" / GUN).iterdir() if p.is_dir()] == klasorler
    assert sv.tespiti_calistir([YAYINCI], klasor_yaz=False).bulunan == 1
