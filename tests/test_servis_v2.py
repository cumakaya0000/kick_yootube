"""servis v2: olay_dosya_durumu, kesit_ekle, olay_filtre/ara, klip_*, klasor_adi/meta_yaz; dinle.py üretim kancası."""
import importlib
import json
import os
import sys
import time
import types
from pathlib import Path

import pytest

from yardim import T0, YAYINCI, aday, akis, chat_yaz, iso
from test_canli_tespit import olay_akisi, sicrama_simdiye_gore


def olustur(K, c=None, etiket=None):
    c = c or aday()
    gun, no, kl = K.ol.numara_ver(c, 60)
    K.ol.meta_yaz(kl, gun, no, c, etiket)
    return (gun, no), kl


@pytest.fixture
def kesit_sahte(kok, monkeypatch):
    cagrilar = []
    monkeypatch.setattr(kok.sv.uretim_k, "kesit_baslat", lambda k: cagrilar.append(Path(k)) or 4242)
    return cagrilar


# ---------------------------------------------------------------- klasor_adi / meta_yaz
@pytest.mark.parametrize("guc,beklenen", [(8.5, "puan9"), (8.49, "puan8"), (8.0, "puan8"), (0.4, "puan0"), (12.5, "puan13")])
def test_klasor_adi_yuvarlama(kok, guc, beklenen):
    assert kok.ol.klasor_adi(7, aday(guc=guc)).endswith("_" + beklenen)


def test_meta_yaz_baska_anahtarlar_korunur(kok):
    olay, kl = olustur(kok, aday(guc=5))
    m = json.loads((kl / "meta.json").read_text())
    m["baska_modul_alani"] = {"a": 1}
    m["guc_puani"] = 99
    (kl / "meta.json").write_text(json.dumps(m))
    gun, no, kl2 = kok.ol.numara_ver(aday(guc=5), 60)
    kok.ol.meta_yaz(kl2, gun, no, aday(guc=5), None)
    m2 = json.loads((kl2 / "meta.json").read_text())
    assert m2["baska_modul_alani"] == {"a": 1} and m2["guc_puani"] == 5           # kendi alanı güncellenir
    assert not list(kl2.glob("*.tmp"))


def test_meta_yaz_bozuk_eski_meta(kok):
    olay, kl = olustur(kok)
    (kl / "meta.json").write_text("[1]")
    kok.ol.meta_yaz(kl, olay[0], olay[1], aday(), None)
    assert json.loads((kl / "meta.json").read_text())["yayinci"] == YAYINCI


# ---------------------------------------------------------------- olay_dosya_durumu
KALEMLER = ["chat_tam.pdf", "en_cok_yazilanlar.pdf", "yorumlar", "meta.json", "kesit_bekliyor.txt", "kesit.mp4",
            "tepki.mp4", "ses_ham.m4a", "ses_kurgu.wav", "taslak.mp4",
            "kesit_genis.mp4", "kapak.jpg", "klipler"]


def test_dosya_durumu_bos_klasor(kok):
    olay, kl = olustur(kok)
    d = kok.sv.olay_dosya_durumu(olay)
    assert [x.ad for x in d.kalemler] == KALEMLER
    dur = {x.ad: x.durum for x in d.kalemler}
    assert dur["meta.json"] == "var" and all(v == "yok" for k, v in dur.items() if k != "meta.json")
    assert d.klasor_yolu == str(kl) and d.uretiliyor is False and d.hata_var is False and d.kesit_var is False
    assert d.uretim_durumu == {} and d.uretim_medya == {} and d.kanca == {}


def test_dosya_durumu_var_adet_boyut(kok):
    olay, kl = olustur(kok)
    (kl / "chat_tam.pdf").write_bytes(b"x" * 10)
    (kl / "yorumlar").mkdir()
    for i in (1, 2, 3):
        (kl / "yorumlar" / f"{i:02d}.png").write_bytes(b"p")
    (kl / "kesit.mp4").write_bytes(b"k")
    d = {x.ad: x for x in kok.sv.olay_dosya_durumu(olay).kalemler}
    assert d["chat_tam.pdf"].durum == "var" and d["chat_tam.pdf"].boyut == 10 and d["chat_tam.pdf"].yol.endswith("chat_tam.pdf")
    assert d["yorumlar"].durum == "var" and d["yorumlar"].adet == 3
    assert kok.sv.olay_dosya_durumu(olay).kesit_var is True


def test_dosya_durumu_uc_json_birlesimi(kok):
    olay, kl = olustur(kok)
    (kl / "uretim_durumu.json").write_text(json.dumps({"surum": 1, "durum": "calisiyor"}))      # backend-2 çalışıyor
    (kl / "uretim_medya.json").write_text(json.dumps({"durum": "hata", "mesaj": "ffmpeg patladı", "hatalar": ["tepki: x"]}))
    (kl / "uretim_kanca.json").write_text(json.dumps({"kesit": {"durum": "hata", "mesaj": "kanca hatası"}}))
    (kl / "kesit.mp4").write_bytes(b"k")
    d = kok.sv.olay_dosya_durumu(olay)
    k = {x.ad: x for x in d.kalemler}
    assert k["chat_tam.pdf"].durum == "uretiliyor"                  # uretim_durumu.json taze + calisiyor
    assert k["tepki.mp4"].durum == "hata" and "kanca hatası" in k["tepki.mp4"].mesaj
    assert d.uretiliyor is True and d.hata_var is True
    assert d.uretim_durumu["durum"] == "calisiyor" and d.uretim_medya["mesaj"] == "ffmpeg patladı"
    assert d.kanca["kesit"]["durum"] == "hata"


def test_dosya_durumu_medya_ozel_hata_ve_bozuk_json(kok):
    olay, kl = olustur(kok)
    (kl / "uretim_medya.json").write_text(json.dumps({"hatalar": {"taslak.mp4": "yer yok"}}))
    (kl / "uretim_durumu.json").write_text("[1,2]")                 # sözlük değil: yok sayılır
    (kl / "uretim_kanca.json").write_text("{bozuk")
    d = kok.sv.olay_dosya_durumu(olay)
    k = {x.ad: x for x in d.kalemler}
    assert k["taslak.mp4"].durum == "hata" and "yer yok" in k["taslak.mp4"].mesaj
    assert d.uretim_durumu == {} and d.kanca == {}


def test_dosya_durumu_sirada_uretiliyor(kok):
    olay, kl = olustur(kok)
    (kl / "uretim_kanca.json").write_text(json.dumps({"doldur": {"durum": "bekliyor"}}))
    assert {x.ad: x.durum for x in kok.sv.olay_dosya_durumu(olay).kalemler}["chat_tam.pdf"] == "uretiliyor"
    assert kok.sv.olay_ilerleme(olay)["asama"] == "doldur"


def test_olay_ilerleme_kesit_yokken_medya_sayilmaz(kok):
    olay, kl = olustur(kok)
    (kl / "chat_tam.pdf").write_bytes(b"x")
    p = kok.sv.olay_ilerleme(olay)
    assert p["toplam"] == 6 and p["hazir"] == 2 and p["uretiliyor"] is False and p["hata"] == [] and p["asama"] == ""
    (kl / "kesit.mp4").write_bytes(b"k")
    p = kok.sv.olay_ilerleme(olay)
    assert p["toplam"] == 11 and p["hazir"] == 3


def test_olay_parametre_bicimleri(kok):
    olay, kl = olustur(kok)
    o = kok.sv.olaylari_getir(olay[0])[0]
    for x in (o, olay, {"tarih": olay[0], "no": olay[1]}):
        assert kok.sv.olay_klasoru(x) == kl
    with pytest.raises(kok.sv.ServisHatasi):
        kok.sv.olay_klasoru((olay[0], 77))


# ---------------------------------------------------------------- kesit_ekle
def test_kesit_ekle_ayni_fs_tasir(kok, tmp_path, kesit_sahte):
    olay, kl = olustur(kok)
    src = tmp_path / "dl" / "klip.mp4"
    src.parent.mkdir()
    src.write_bytes(b"VIDEO")
    r = kok.sv.kesit_ekle(olay, src)
    assert r.tasindi is True and r.pid == 4242 and kesit_sahte == [kl]
    assert not src.exists() and (kl / "kesit.mp4").read_bytes() == b"VIDEO"
    assert r.kesit_yolu == str(kl / "kesit.mp4") and r.klasor_yolu == str(kl)


def test_kesit_ekle_farkli_fs_kopyalar(kok, kesit_sahte):
    olay, kl = olustur(kok)
    if not os.path.isdir("/dev/shm") or os.stat("/dev/shm").st_dev == os.stat(kl).st_dev:
        pytest.skip("farklı dosya sistemi yok")
    src = Path("/dev/shm") / f"olayani_test_{os.getpid()}.mp4"
    src.write_bytes(b"VIDEO2")
    try:
        r = kok.sv.kesit_ekle(olay, src)
        assert r.tasindi is False and src.exists() and (kl / "kesit.mp4").read_bytes() == b"VIDEO2"
        assert not (kl / "kesit.mp4.kopya").exists()
    finally:
        src.unlink(missing_ok=True)


def test_kesit_ekle_hatalar_ve_degistir(kok, tmp_path, kesit_sahte):
    olay, kl = olustur(kok)
    with pytest.raises(kok.sv.ServisHatasi):
        kok.sv.kesit_ekle(olay, tmp_path / "yok.mp4")
    txt = tmp_path / "a.mov"
    txt.write_bytes(b"x")
    with pytest.raises(kok.sv.AyarHatasi):
        kok.sv.kesit_ekle(olay, txt)
    assert txt.exists() and not (kl / "kesit.mp4").exists() and kesit_sahte == []
    a = tmp_path / "A.MP4"
    a.write_bytes(b"bir")
    kok.sv.kesit_ekle(olay, a)                                       # büyük harf uzantı kabul
    b = tmp_path / "b.mp4"
    b.write_bytes(b"iki")
    with pytest.raises(kok.sv.ServisHatasi, match="zaten var"):
        kok.sv.kesit_ekle(olay, b)
    assert b.exists() and (kl / "kesit.mp4").read_bytes() == b"bir"
    kok.sv.kesit_ekle(olay, b, degistir=True)
    assert (kl / "kesit.mp4").read_bytes() == b"iki" and len(kesit_sahte) == 2


def test_kesit_ekle_kendi_kesitini_ekleyince_dokunmaz(kok, kesit_sahte):
    olay, kl = olustur(kok)
    (kl / "kesit.mp4").write_bytes(b"ayni")
    r = kok.sv.kesit_ekle(olay, kl / "kesit.mp4", degistir=True)
    assert r.tasindi is False and (kl / "kesit.mp4").read_bytes() == b"ayni"


def test_kesit_isle_yeniden(kok, kesit_sahte):
    olay, kl = olustur(kok)
    with pytest.raises(kok.sv.ServisHatasi):
        kok.sv.kesit_isle_yeniden(olay)
    (kl / "kesit.mp4").write_bytes(b"k")
    assert kok.sv.kesit_isle_yeniden(olay) == 4242 and kesit_sahte == [kl]


def test_kesit_baslat_alt_surec_sahte(kok, tmp_path, monkeypatch):
    """Gerçek kesit_baslat: ayrı süreç komutu doğru kurulur (Popen sahte; gerçek süreç açılmaz)."""
    uk = importlib.import_module("olayani.uretim_kancasi")
    gorulen = {}

    class P:
        pid = 31337

    def popen(komut, **kw):
        gorulen.update(komut=komut, kw=kw)
        return P()
    monkeypatch.setattr(uk.subprocess, "Popen", popen)
    assert uk.kesit_baslat(tmp_path) == 31337
    assert gorulen["komut"][-3:] == ["olayani.uretim_kancasi", "kesit", str(tmp_path)]
    assert (os.name == "nt" or gorulen["kw"]["start_new_session"] is True) and gorulen["kw"]["env"]["OLAYANI_KOK"] == str(kok.root)
    assert uk.kanca_durumu(tmp_path)["kesit"]["durum"] == "bekliyor"


# ---------------------------------------------------------------- olay_kick_url
def test_olay_kick_url_canli_cevrimdisi(kok):
    olay, kl = olustur(kok, aday(an=time.time() - 600))
    yb = importlib.import_module("olayani.yayin_bilgisi")
    kok.dr.atomik_yaz(yb.DOSYA, {"sema": 1, "yazildi": time.time(), "yayincilar": {YAYINCI: {
        "canli": True, "yayin_baslangic": time.time() - 3600}}})
    k = kok.sv.olay_kick_url(olay)
    assert k.tur == "kanal" and k.url == f"https://kick.com/{YAYINCI}"
    kok.dr.atomik_yaz(yb.DOSYA, {"sema": 1, "yazildi": time.time(), "yayincilar": {YAYINCI: {"canli": False}}})
    k = kok.sv.olay_kick_url(olay)
    assert k.tur == "videolar" and k.url.endswith(f"{YAYINCI}/videos") and "VOD" in k.mesaj


def test_olay_kick_url_eski_yayin_ve_bilgi_yok(kok):
    olay, kl = olustur(kok, aday(an=time.time() - 7200))
    yb = importlib.import_module("olayani.yayin_bilgisi")
    assert kok.sv.olay_kick_url(olay).tur == "videolar"                    # bilgi yok
    kok.dr.atomik_yaz(yb.DOSYA, {"sema": 1, "yazildi": time.time(), "yayincilar": {YAYINCI: {
        "canli": True, "yayin_baslangic": time.time() - 600}}})            # şimdiki yayın olaydan SONRA başladı
    assert kok.sv.olay_kick_url(olay).tur == "videolar"
    kok.dr.atomik_yaz(yb.DOSYA, {"sema": 1, "yazildi": time.time() - 2000, "yayincilar": {YAYINCI: {
        "canli": True, "yayin_baslangic": time.time() - 9000}}})           # bilgi 10 dk'dan eski
    assert kok.sv.olay_kick_url(olay).tur == "videolar"


def test_olay_kick_url_vod_zamani(kok):
    olay, _ = olustur(kok, aday(vod_sn=30871.0))
    k = kok.sv.olay_kick_url(olay)
    assert k.vod_sn == 30871.0 and k.vod_zamani == "8:34:31"


# ---------------------------------------------------------------- olay_filtre / olay_ara
def _uc_olay(kok):
    a = olustur(kok, aday("tsta", T0, guc=3.0, en_cok=[("selam herkese", 9)]))
    b = olustur(kok, aday("tstb", T0 + 5000, guc=9.0, en_cok=[("oha", 30)]))
    c = olustur(kok, aday("tsta", T0 + 9000, guc=6.0, en_cok=[("kalp", 5)]))
    kok.sv.etiketle(b[0][0], b[0][1], "sahte", "raid")
    kok.sv.etiketle(c[0][0], c[0][1], "gercek")
    return a[0], b[0], c[0]


ARALIK = ("2026-01-10", "2026-01-10")


def _nolar(l):
    return [o.no for o in l]


def test_olay_filtre(kok):
    a, b, c = _uc_olay(kok)
    f = lambda **k: _nolar(kok.sv.olay_filtre(ARALIK, **k))
    assert f() == [1, 2, 3]
    assert f(yayincilar=["TSTA"]) == [1, 3]
    assert f(etiket="sahte") == [2] and f(etiket="gercek") == [3] and f(etiket="yok") == [1]
    assert f(puan_min=5) == [2, 3] and f(puan_max=6) == [1, 3] and f(puan_min=4, puan_max=7) == [3]
    assert f(siralama="puan") == [2, 3, 1] and f(siralama="yeni") == [3, 2, 1] and f(siralama="eski") == [1, 2, 3]
    assert kok.sv.olay_filtre(("2026-01-11", "2026-01-12")) == []
    assert kok.sv.olay_filtre() == []                                          # varsayılan: bugün (olaylar eski tarihli)


def test_olay_ara(kok):
    _uc_olay(kok)
    _yaz = chat_yaz(kok.root, "tsta", [(T0 - 5, "kisi", "özel kelime zırt"), (T0 + 9000, "kisi", "baska")])
    ara = lambda q, **k: {(r["olay"].no): r["eslesen"] for r in kok.sv.olay_ara(q, {"tarih_aralik": ARALIK, **k})}
    assert kok.sv.olay_ara("") == [] and kok.sv.olay_ara("   ") == []
    assert set(ara("tstb")) == {2}                                              # yayıncı adı
    assert ara("OHA")[2] and 2 in ara("oha")                                    # en çok yazılanlar, büyük/küçük harf
    assert set(ara("kalp")) == {3}
    assert 1 in ara("zırt") and "zırt" in ara("zırt")[1][0]                      # chat içeriği
    assert ara("hiçbirinde-yok") == {}
    assert set(ara("tsta")) == {1, 3} and set(ara("tsta", yayincilar=["tsta"], puan_min=5)) == {3}
    assert set(ara("#2")) == {2}


# ---------------------------------------------------------------- klip_*
@pytest.fixture
def klip(kok, tmp_path, monkeypatch, kesit_sahte):
    ind = importlib.import_module("olayani.indirme")
    indir = tmp_path / "indirilenler"
    indir.mkdir()
    iz = ind.IndirmeIzleyici([indir], kok.root / "iz.json", kok.root / "output", max_yas_sn=10 ** 10, dogrula=None)
    monkeypatch.setattr(kok.sv, "_izleyici", iz)
    olay, kl = olustur(kok, aday(an=T0))
    f = indir / "klip.mp4"
    f.write_bytes(b"klip")
    os.utime(f, (T0 + 120, T0 + 120))
    return types.SimpleNamespace(iz=iz, olay=olay, kl=kl, dosya=f, indir=indir)


def test_klip_tara_ve_alanlar(kok, klip):
    (r,) = kok.sv.klip_tara()
    assert r.dosya == str(klip.dosya) and r.adaylar[0].no == klip.olay[1] and r.adaylar[0].olay_klasoru == str(klip.kl)
    assert Path(r.adaylar[0].olay_klasoru).parent.name == klip.olay[0]


def test_klip_yoksay_bir_daha_sorulmaz(kok, klip):
    kok.sv.klip_yoksay(klip.dosya)
    assert kok.sv.klip_tara() == [] and klip.iz.sorulmus_mu(klip.dosya)
    assert klip.dosya.exists()                                                  # dosyaya dokunulmadı


def test_klip_sonra_hicbir_sey_kaydetmez(kok, klip):
    assert kok.sv.klip_sonra(klip.dosya) is None
    assert len(kok.sv.klip_tara()) == 1 and not klip.iz.sorulmus_mu(klip.dosya)


def test_klip_eslestir(kok, klip, kesit_sahte):
    r = kok.sv.klip_eslestir(klip.dosya, *klip.olay)
    assert r.pid == 4242 and (klip.kl / "kesit.mp4").read_bytes() == b"klip" and not klip.dosya.exists()
    assert klip.iz.sorulmus_mu(klip.dosya)
    assert kok.sv.klip_tara() == []


def test_klip_eslestir_hata_olursa_kabul_yazilmaz(kok, klip):
    (klip.kl / "kesit.mp4").write_bytes(b"eski")
    with pytest.raises(kok.sv.ServisHatasi):
        kok.sv.klip_eslestir(klip.dosya, *klip.olay)                            # zaten var, degistir yok
    assert not klip.iz.sorulmus_mu(klip.dosya) and klip.dosya.exists()
    kok.sv.klip_eslestir(klip.dosya, *klip.olay, degistir=True)
    assert (klip.kl / "kesit.mp4").read_bytes() == b"klip"


# ---------------------------------------------------------------- dinle.py üretim kancası
@pytest.fixture
def doldur(dinle_mod, monkeypatch):
    mod, bild = dinle_mod
    cagrilar = []
    monkeypatch.setattr(mod.uretim_k, "doldur_siraya_ekle", lambda k: cagrilar.append(Path(k)) or True)
    return mod, bild, cagrilar


def test_yeni_olayda_doldur_bir_kez(doldur, kok):
    mod, bildirimler, cagrilar = doldur
    sicrama_simdiye_gore(kok, 60)
    d = mod.Dinleyici([YAYINCI], 0)
    d.canli_tespit()
    assert len(cagrilar) == 1 and cagrilar[0].name.startswith("001_tstyay_") and cagrilar[0].is_dir()
    d.canli_tespit()
    d.canli_tespit()
    assert len(cagrilar) == 1                                                   # tekrar turlarında yeniden çağrılmaz


def test_eski_olayda_da_doldur_cagrilir_bildirim_yok(doldur, kok):
    mod, bildirimler, cagrilar = doldur
    sicrama_simdiye_gore(kok, 1200)
    d = mod.Dinleyici([YAYINCI], 0)
    d.canli_tespit()
    assert len(cagrilar) == 1 and bildirimler == []


def test_puan_guncellenince_doldur_tekrar(doldur, kok):
    mod, _, cagrilar = doldur
    sicrama_simdiye_gore(kok, 60)
    d = mod.Dinleyici([YAYINCI], 0)
    d.canli_tespit()
    (anahtar,) = d.bildirilen
    d.bildirilen[anahtar] /= 2
    d.canli_tespit()
    assert len(cagrilar) == 2 and cagrilar[1].name.startswith("001_")


def test_veri_yoksa_doldur_cagrilmaz(doldur, kok):
    mod, _, cagrilar = doldur
    mod.Dinleyici([YAYINCI], 0).canli_tespit()
    assert cagrilar == []


def test_doldur_hatasi_olayi_bozmaz(dinle_mod, kok, monkeypatch):
    mod, bildirimler = dinle_mod
    cagrilar = []

    def doldur(k):
        cagrilar.append(str(k))
        if "_tstyay_" in str(k):
            raise RuntimeError("patladı")
    monkeypatch.setattr(mod.uretim_k, "doldur_siraya_ekle", doldur)
    from yardim import akis as _akis, chat_yaz as _chat_yaz
    t0 = time.time() - 60 - 600
    for slug in (YAYINCI, "tstdiger"):
        _chat_yaz(kok.root, slug, _akis(t0, 600, 1) + _akis(t0 + 600, 10, 10) + _akis(t0 + 610, 50, 1))
    d = mod.Dinleyici([YAYINCI, "tstdiger"], 0)
    d.canli_tespit()                                 # A'nın hatası yakalanır, B'nin olayı yine bulunur
    assert list((kok.root / "output").glob("*/*_tstyay_*/meta.json"))             # A'nın olayı da kaydedildi
    assert list((kok.root / "output").glob("*/*_tstdiger_*/meta.json"))
    assert any("_tstdiger_" in c for c in cagrilar)


def _kanca(kok, klasor, modul, monkeypatch):
    uk = importlib.import_module("olayani.uretim_kancasi")
    monkeypatch.setitem(sys.modules, "olayani.uretim", modul)
    r = uk._cagir("olayani.uretim", "olay_klasorunu_doldur", klasor, "doldur")
    return uk, r, json.loads((Path(klasor) / "uretim_kanca.json").read_text())["doldur"]


def test_kanca_modul_yok(kok, tmp_path, monkeypatch):
    uk, r, d = _kanca(kok, tmp_path, None, monkeypatch)                          # sys.modules[..] = None → ImportError
    assert r is None and d["durum"] == "modul_yok" and d["bitis"]


def test_kanca_fonksiyon_yok(kok, tmp_path, monkeypatch):
    uk, r, d = _kanca(kok, tmp_path, types.ModuleType("bos"), monkeypatch)
    assert r is None and d["durum"] == "modul_yok"


def test_kanca_bitti_ve_hata(kok, tmp_path, monkeypatch):
    m = types.ModuleType("m")
    m.olay_klasorunu_doldur = lambda k: {"hata": None, "ciktilar": {}}
    uk, r, d = _kanca(kok, tmp_path, m, monkeypatch)
    assert r == {"hata": None, "ciktilar": {}} and d["durum"] == "bitti" and d["sonuc"] == r and d["pid"] == os.getpid()
    m.olay_klasorunu_doldur = lambda k: 1 / 0
    uk, r, d = _kanca(kok, tmp_path, m, monkeypatch)
    assert r is None and d["durum"] == "hata" and "ZeroDivisionError" in d["mesaj"] and d["ayrinti"]
    assert uk.doldur_gerekli_mi(tmp_path) is True


def test_kanca_isci_cagirir_bir_kez(kok, tmp_path, monkeypatch):
    uk = importlib.import_module("olayani.uretim_kancasi")
    cagri = []
    m = types.ModuleType("m")
    m.olay_klasorunu_doldur = lambda k: cagri.append(Path(k)) or {"tamam": True}
    monkeypatch.setitem(sys.modules, "olayani.uretim", m)
    assert uk.doldur_siraya_ekle(tmp_path) is True
    for _ in range(100):
        if uk.kanca_durumu(tmp_path).get("doldur", {}).get("durum") == "bitti":
            break
        time.sleep(0.05)
    assert uk.kanca_durumu(tmp_path)["doldur"]["durum"] == "bitti" and cagri == [tmp_path]
    assert uk.doldur_gerekli_mi(tmp_path) is False
    for _ in range(40):
        if str(tmp_path) not in uk._bekleyen:
            break
        time.sleep(0.05)
    assert uk.doldur_siraya_ekle(tmp_path) is True                               # iş bitince yeniden sıraya alınabilir
