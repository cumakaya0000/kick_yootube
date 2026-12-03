"""Geçmiş taraması var olan bir olayın numarasını/klasörünü/kesitini asla değiştirmez."""
from yardim import T0, aday

from test_olaylar import GUN, olustur


def _kur(kok, monkeypatch):
    from olayani.gecmis import tarama as t
    monkeypatch.setattr(t, "olaylar", kok.ol)
    inen = []

    def indir(url, m, bas, bit, hedef, *a, **k):
        inen.append(str(hedef))
        hedef.write_bytes(b"VOD")
        return {"kalite": "1080p60", "sure": 47.0, "vod_ofset_bas": bas}
    monkeypatch.setattr(t.indir, "aralik_indir", indir)
    monkeypatch.setattr(t.birlesik, "klasore_yaz", lambda ad: None)
    from olayani import uretim_kancasi
    monkeypatch.setattr(uretim_kancasi, "kesit_baslat", lambda k: None)
    kayit = {"uuid": "0" * 8 + "-x", "url": "u", "baslangic": T0, "sure": 9000}
    return t, inen, lambda sn, puan=60.0: t._asil_olay("tsta", kayit, {"vod_sn": sn, "ucuz": 1, "chat_var": False}, {"puan": puan}, {}, lambda: False)


def test_canli_olayin_ustune_yazilmaz(kok, monkeypatch):
    t, inen, calis = _kur(kok, monkeypatch)
    _, no, kl = olustur(kok, aday("tsta", T0 + 100))
    (kl / "kesit.mp4").write_bytes(b"CANLI")
    sira = (kok.ol.CIKTI / GUN / "sira.json").read_text()
    assert calis(121) is None and not inen
    assert kl.is_dir() and (kl / "kesit.mp4").read_bytes() == b"CANLI" and (kok.ol.CIKTI / GUN / "sira.json").read_text() == sira


def test_zincir_kaymaz_ve_yarim_indirme_surer(kok, monkeypatch):
    t, inen, calis = _kur(kok, monkeypatch)
    a = calis(1000)
    assert calis(1036) is None                        # 36 sn sonrası aynı an
    b = calis(1089)                                   # 89 sn sonrası ayrı olay, numarası farklı
    assert a != b and a.is_dir() and a.name[:3] != b.name[:3] and len(inen) == 2
    (a / "kesit.mp4").unlink()
    assert calis(1000) == a and len(inen) == 3         # yarıda kalan indirme sürer
