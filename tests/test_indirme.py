"""olayani.indirme.IndirmeIzleyici: sahte indirme klasörü; gerçek ~/Downloads'a ASLA bakılmaz (klasör hep açıkça verilir)."""
import importlib
import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

TR = timezone(timedelta(hours=3))
AN = datetime(2026, 1, 10, 15, 0, 0, tzinfo=TR).timestamp()


@pytest.fixture
def ortam(kok, monkeypatch, tmp_path):
    from types import SimpleNamespace
    ind = importlib.import_module("olayani.indirme")
    indir = tmp_path / "indirilenler"
    indir.mkdir()
    cikti = kok.root / "output"
    durum = kok.root / "durum_izleyici.json"
    zaman = {"t": 1000.0}
    monkeypatch.setattr(ind.time, "monotonic", lambda: zaman["t"])

    def olay(ad, an=AN, yayinci="tstyay", no=1, kesit=False):
        k = cikti / "2026-01-10" / ad
        k.mkdir(parents=True, exist_ok=True)
        (k / "meta.json").write_text(json.dumps({
            "sira_no": no, "yayinci": yayinci,
            "kick_saati": datetime.fromtimestamp(an, TR).isoformat(timespec="seconds")}), encoding="utf-8")
        if kesit:
            (k / "kesit.mp4").write_bytes(b"x")
        return k

    def dosya(ad, sonra_sn, boyut=100, eski=True):
        """Olaydan sonra_sn sonra değişmiş görünen dosya (eski=True: duvar saatine göre 'eski' ama olay zamanına göre sonra)."""
        p = indir / ad
        p.write_bytes(b"v" * boyut)
        os.utime(p, (AN + sonra_sn, AN + sonra_sn))
        return p

    def yeni():
        return ind.IndirmeIzleyici([indir], durum, cikti, max_yas_sn=10 ** 10, dogrula=None)

    return SimpleNamespace(ind=ind, indir=indir, olay=olay, dosya=dosya, yeni=yeni, durum=durum, zaman=zaman, cikti=cikti)


def test_gercek_indirmeye_bakmaz(ortam, monkeypatch):
    # varsayılan klasör çözümlemesi çağrılmadan, verilen klasör kullanılmalı
    monkeypatch.setattr(ortam.ind, "varsayilan_klasorler", lambda: pytest.fail("varsayılan klasörler çağrıldı"))
    iz = ortam.yeni()
    assert iz.klasorler == [ortam.indir]
    iz.tara()


def test_bos_klasor_listesi_hicbir_yere_bakmaz(ortam):
    iz = ortam.ind.IndirmeIzleyici([], ortam.durum, ortam.cikti, dogrula=None)
    assert iz.klasorler == [] and iz.tara() == []


def test_eslesme_ve_alanlar(ortam):
    ortam.olay("tstyay_2026-01-10_15-00-00", no=3)
    ortam.dosya("klip.mp4", 90, boyut=1234)
    r = ortam.yeni().tara()
    assert len(r) == 1 and r[0].dosya.endswith("klip.mp4") and r[0].boyut == 1234
    a = r[0].adaylar[0]
    assert (a.no, a.yayinci, a.kesit_var) == (3, "tstyay", False) and a.fark_dk == 1.5
    assert r[0].sozluk()["adaylar"][0]["yayinci"] == "tstyay"


@pytest.mark.parametrize("ad", ["a.mp4.part", "a.mp4.crdownload", "a.txt", "a.jpg"])
def test_yarim_ve_video_olmayan_atlanir(ortam, ad):
    ortam.olay("o1")
    ortam.dosya(ad, 60)
    assert ortam.yeni().tara() == []


def test_yaninda_part_varsa_atlanir(ortam):
    ortam.olay("o1")
    ortam.dosya("a.mp4", 60)
    ortam.dosya("a.mp4.part", 60)
    assert ortam.yeni().tara() == []
    (ortam.indir / "a.mp4.part").unlink()
    assert len(ortam.yeni().tara()) == 1


def test_boyutu_degisen_dosya_beklenir(ortam):
    ortam.olay("o1")
    p = ortam.dosya("a.mp4", 60)
    taze = time.time()
    os.utime(p, (taze, taze))   # gerçekten yeni yazılmış (duvar saati)
    ortam.olay("o2", an=taze - 60)
    iz = ortam.yeni()
    assert iz.tara() == []                      # ilk görülme: kararsız
    ortam.zaman["t"] += 1
    assert iz.tara() == []                      # 1 sn: hâlâ erken
    p.write_bytes(b"v" * 500)                   # boyut değişti: sayaç sıfırlanır
    os.utime(p, (taze, taze))
    ortam.zaman["t"] += 2.9
    assert iz.tara() == []
    ortam.zaman["t"] += 3.5
    r = iz.tara()
    assert len(r) == 1 and r[0].boyut == 500


def test_bos_dosya_hazir_sayilmaz(ortam):
    ortam.olay("o1")
    ortam.dosya("a.mp4", 60, boyut=0)
    assert ortam.yeni().tara() == []


def test_olaydan_once_ve_30dk_sonrasi_eslesmez(ortam):
    ortam.olay("o1")
    ortam.dosya("once.mp4", -5)
    ortam.dosya("gec.mp4", 31 * 60)
    ortam.dosya("tam.mp4", 29 * 60)
    r = ortam.yeni().tara()
    assert [Path(k.dosya).name for k in r] == ["tam.mp4"]


def test_en_yakin_onceki_olay_ve_kesitli_sona(ortam):
    ortam.olay("yakin", an=AN - 60, no=1)
    ortam.olay("uzak", an=AN - 20 * 60, no=2)
    ortam.olay("kesitli", an=AN - 30, no=3, kesit=True)
    ortam.dosya("k.mp4", 90)
    a = ortam.yeni().tara()[0].adaylar
    assert [x.no for x in a] == [1, 2, 3]            # kesit_var sona; kalanlar en yakından uzağa
    assert [x.kesit_var for x in a] == [False, False, True]
    assert a[0].fark_dk < a[1].fark_dk


def test_gelecekteki_olay_eslesmez(ortam):
    ortam.olay("gelecek", an=AN + 10 * 60)
    ortam.dosya("k.mp4", 60)
    assert ortam.yeni().tara() == []


def test_red_sonrasi_tekrar_sorulmaz_ve_kalici(ortam):
    ortam.olay("o1")
    p = ortam.dosya("k.mp4", 60)
    iz = ortam.yeni()
    assert len(iz.tara()) == 1 and not iz.sorulmus_mu(p)
    iz.isaretle(p, "red")
    assert iz.sorulmus_mu(p) and iz.tara() == []
    iz2 = ortam.yeni()                                   # yeniden başlatma: durum dosyasından
    assert iz2.sorulmus_mu(p) and iz2.tara() == []
    d = json.loads(ortam.durum.read_text(encoding="utf-8"))
    assert d["dosyalar"][str(p)]["karar"] == "red" and "zaman" in d["dosyalar"][str(p)]


def test_kabul_de_bir_daha_sorulmaz(ortam):
    ortam.olay("o1")
    p = ortam.dosya("k.mp4", 60)
    iz = ortam.yeni()
    iz.isaretle(p, "kabul")
    assert iz.tara() == []


def test_gecersiz_karar(ortam):
    with pytest.raises(ValueError):
        ortam.yeni().isaretle(ortam.indir / "x.mp4", "belki")


def test_bozuk_durum_dosyasi_ve_bozuk_meta_dayanikli(ortam):
    ortam.durum.write_text("{bozuk", encoding="utf-8")
    ortam.olay("o1")
    bm = ortam.cikti / "2026-01-10" / "bozuk"
    bm.mkdir()
    (bm / "meta.json").write_text("{x", encoding="utf-8")
    ortam.dosya("k.mp4", 60)
    assert len(ortam.yeni().tara()) == 1


def test_durum_dosyasi_sozluk_degilse(ortam):
    ortam.durum.write_text("[1,2]", encoding="utf-8")
    assert ortam.yeni().sorulmus_mu("x") is False


def test_max_yas(ortam):
    ortam.olay("o1")
    ortam.dosya("k.mp4", 60)       # mtime = 2026-01 (çok eski)
    iz = ortam.ind.IndirmeIzleyici([ortam.indir], ortam.durum, ortam.cikti, max_yas_sn=3600, dogrula=None)
    assert iz.tara() == []


def test_olmayan_klasor_istisna_yok(ortam):
    iz = ortam.ind.IndirmeIzleyici([ortam.indir / "yok"], ortam.durum, ortam.cikti, dogrula=None)
    assert iz.tara() == []


def test_dogrulama_bozuk_dosyayi_eler(ortam):
    pytest.importorskip("olayani.medya")
    ortam.olay("o1")
    ortam.dosya("bozuk.mp4", 60)   # video değil
    iz = ortam.ind.IndirmeIzleyici([ortam.indir], ortam.durum, ortam.cikti, max_yas_sn=10 ** 10, dogrula="hizli")
    assert iz.tara() == []


def test_dongu_bir_kez_bildirir(ortam):
    import threading
    ortam.olay("o1")
    ortam.dosya("k.mp4", 60)
    iz = ortam.yeni()
    gelen, dur = [], threading.Event()

    def cb(k):
        gelen.append(k)
        dur.set()
    t = threading.Thread(target=iz.dongu, args=(cb, dur, 0.01))
    t.start()
    t.join(5)
    assert not t.is_alive() and len(gelen) == 1


def test_symlink_atlanir(ortam):
    ortam.olay("o1")
    gercek = ortam.dosya("gercek.mp4", 60)
    dis = ortam.indir.parent / "dis_klasor"
    dis.mkdir()
    hedef = dis / "gizli.mp4"
    hedef.write_bytes(b"v" * 100)
    os.utime(hedef, (AN + 60, AN + 60))
    (ortam.indir / "baglanti.mp4").symlink_to(hedef)
    r = ortam.yeni().tara()
    assert [Path(k.dosya).name for k in r] == ["gercek.mp4"] and gercek.exists()
