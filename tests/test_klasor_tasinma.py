"""Puan yükselince klasör yeniden adlandırılır; kesit motoru ve üretim yeni ada taşınır, boş kopya klasör oluşmaz."""
import json
import time

from yardim import T0, aday

from test_olaylar import olustur


def _c(guc):
    return aday("tsta", T0, guc=guc)


def test_numara_ver_yeniden_adlandirir_mesgulken_bekler(kok):
    _, no, a = olustur(kok, _c(5))
    (a / ".kesit_gecici").mkdir()
    assert olustur(kok, _c(20))[2] == a and a.is_dir()                       # inerken ad değişmez
    (a / ".kesit_gecici").rmdir()
    (a / "uretim_kanca.json").write_text(json.dumps({"doldur": {"durum": "calisiyor", "baslangic": time.time()}}))
    assert olustur(kok, _c(30))[2] == a
    (a / "uretim_kanca.json").write_text(json.dumps({"doldur": {"durum": "bitti"}}))
    b = olustur(kok, _c(69))[2]
    assert b.name.endswith("puan69") and not a.exists()
    assert kok.ol.guncel_klasor(a) == b and kok.ol.guncel_klasor(b) == b
    a.mkdir()                                                                 # bayat boş kopya seçilmez / asıl klasörün yerine geçmez
    assert kok.ol.guncel_klasor(a) == b
    assert olustur(kok, _c(5))[2] == b and (b / "meta.json").exists()


def test_motor_isi_yeni_klasore_tasinir(kok, monkeypatch):
    from olayani.kesit import motor as m
    monkeypatch.setattr(m, "olaylar", kok.ol)
    _, no, a = olustur(kok, _c(5))
    mt = m.Motor.__new__(m.Motor)
    import threading
    mt.k, mt.durumlar, mt.aktif, mt.son_yazilan = threading.RLock(), {str(a): {"durum": "kuyrukta"}}, {}, {}
    monkeypatch.setattr(m.o, "bildirim_yaz", lambda *x, **y: None)
    j = {"id": "x/1/kesit", "tur": "kesit", "klasor": str(a), "tarih": a.parent.name, "no": no, "yayinci": "tsta"}
    b = olustur(kok, _c(69))[2]
    mt.durum_yaz(j, durum="iniyor", yuzde=5)
    assert j["klasor"] == str(b) and (b / "kesit_durumu.json").exists() and not a.exists()
