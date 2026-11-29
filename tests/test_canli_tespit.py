"""dinle.Dinleyici.canli_tespit: sahte KickAPI/Tunel/bildir; gerçek dinleyici/ağ/8787 yok."""
import json
import time

from yardim import YAYINCI, akis, chat_yaz


def olay_akisi(K):
    p = K.dr.OLAY_AKISI
    return [json.loads(s) for s in p.read_text().splitlines()] if p.exists() else []


def sicrama_simdiye_gore(K, once_sn, taban_sn=600):
    """Olay anı `once_sn` saniye önce olacak şekilde, şimdiye bitişik chat üret."""
    t0 = time.time() - once_sn - taban_sn
    m = akis(t0, taban_sn, 1) + akis(t0 + taban_sn, 10, 10) + akis(t0 + taban_sn + 10, max(0, once_sn - 10), 1)
    chat_yaz(K.root, YAYINCI, m)


def test_yeni_olay_bir_kez_bildirilir(dinle_mod, kok):
    mod, bildirimler = dinle_mod
    sicrama_simdiye_gore(kok, 60)
    d = mod.Dinleyici([YAYINCI], 0)
    d.canli_tespit()
    assert len(bildirimler) == 1 and bildirimler[0][0][0].startswith("OLAY: tstyay")
    ak = olay_akisi(kok)
    assert len(ak) == 1 and ak[0]["tur"] == "olay" and ak[0]["olay_no"] == 1 and ak[0]["yayinci"] == YAYINCI
    assert list((kok.root / "output").glob("*/001_tstyay_*/meta.json"))
    d.canli_tespit()                                       # ikinci tur
    assert len(bildirimler) == 1 and len(olay_akisi(kok)) == 1
    assert len(d.bildirilen) == 1


def test_eski_olay_bildirilmez_ama_kaydedilir(dinle_mod, kok):
    mod, bildirimler = dinle_mod
    sicrama_simdiye_gore(kok, 1200)
    d = mod.Dinleyici([YAYINCI], 0)
    d.canli_tespit()
    assert bildirimler == [] and olay_akisi(kok) == []
    (meta,) = list((kok.root / "output").glob("*/001_tstyay_*/meta.json"))
    assert json.loads(meta.read_text())["yayinci"] == YAYINCI
    d.canli_tespit()
    assert bildirimler == []


def test_bildirim_yasi_siniri(dinle_mod, kok):
    mod, bildirimler = dinle_mod
    sicrama_simdiye_gore(kok, 400)                          # 300 sn'den eski, 900 sn'den yeni
    d = mod.Dinleyici([YAYINCI], 0)
    d.canli_tespit()
    assert bildirimler == [] and olay_akisi(kok) == []


def test_puan_artinca_guncelleme_bildirimi_yok_akis_var(dinle_mod, kok):
    mod, bildirimler = dinle_mod
    sicrama_simdiye_gore(kok, 60)
    d = mod.Dinleyici([YAYINCI], 0)
    d.canli_tespit()
    (anahtar,) = d.bildirilen
    d.bildirilen[anahtar] /= 2                              # önceki bildirimde puan yarı kadarmış gibi
    d.canli_tespit()
    assert [k["tur"] for k in olay_akisi(kok)] == ["olay", "olay_guncelle"]
    assert len(bildirimler) == 1                            # güncelleme için masaüstü bildirimi yok


def test_veri_yoksa_hata_yok(dinle_mod, kok):
    mod, bildirimler = dinle_mod
    d = mod.Dinleyici([YAYINCI], 0)
    d.canli_tespit()
    assert bildirimler == [] and olay_akisi(kok) == []


def test_etiket_meta_ya_yansir(dinle_mod, kok):
    mod, _ = dinle_mod
    sicrama_simdiye_gore(kok, 60)
    d = mod.Dinleyici([YAYINCI], 0)
    d.canli_tespit()
    gun = next((kok.root / "output").iterdir()).name
    kok.sv.etiketle(gun, 1, "sahte", "raid")
    d.canli_tespit()
    (meta,) = list((kok.root / "output").glob("*/001_*/meta.json"))
    assert json.loads(meta.read_text())["etiket"]["etiket"] == "sahte"
