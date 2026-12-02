"""Sentetik ses seviyesiyle doğal kesit sınırları; ağ/model/ffmpeg gerekmez."""
import importlib

import numpy as np


def test_duraklar_ve_cumleye_gore_sinir():
    sn = importlib.import_module("olayani.kesit.sinir")
    db = np.full(500, -75.0)  # sessizlik tabanı
    db[50:100] = -22.0       # konuşma/kurulum
    db[100:110] = -75.0      # cümle arası durak
    db[110:300] = -22.0
    db[300:330] = -18.0      # olay/tepki
    db[330:400] = -22.0
    db[400:430] = -75.0      # tepki sonrası durak
    db[430:] = -22.0
    r = sn.sinirlari_sec(db, olay_sn=30, bitis_sn=15, on_pay_sn=25, tepki_sn=33)
    assert r["baslangic_nedeni"] == "duraktan_baslangic"
    assert 10.0 <= r["bas_sn"] <= 11.0
    assert r["bitis_nedeni"] == "duraklama_sonu"
    assert 40.0 <= r["bit_sn"] <= 40.5
    assert r["bit_sn"] - r["bas_sn"] < 60


def test_whisper_segmentleri_durak_yokken_sinir_verir():
    sn = importlib.import_module("olayani.kesit.sinir")
    db = np.full(400, -24.0)
    seg = [{"bas": 10.0, "bit": 13.0, "metin": "Şimdi bak"}, {"bas": 14.0, "bit": 30.0, "metin": "Olay oluyor"}]
    r = sn.sinirlari_sec(db, olay_sn=30, bitis_sn=10, on_pay_sn=20, tepki_sn=32, segmentler=seg)
    assert r["baslangic_nedeni"] == "cumle_baslangici"
    assert r["bas_sn"] == 10.0


def test_sessiz_ve_duz_klip_eski_pencereye_duser():
    sn = importlib.import_module("olayani.kesit.sinir")
    db = np.full(400, -80.0)
    r = sn.sinirlari_sec(db, olay_sn=30, bitis_sn=10, on_pay_sn=20)
    assert r["duraklar"] == []
    assert r["bas_sn"] == 10 and r["bit_sn"] == 40
    assert r["baslangic_nedeni"] == r["bitis_nedeni"] == "yedek"
