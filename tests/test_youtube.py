"""olayani.youtube (taklit mod, ağsız): kuyruk, zamanlayıcı, taklit yükleme, güvenlik, kota, panel, öneri, küçük resim, kimlik."""
import importlib
import json
import re
import shutil
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest


@pytest.fixture
def yt(kok, monkeypatch):
    monkeypatch.setenv("OLAYANI_YOUTUBE_TAKLIT", "1")
    monkeypatch.setenv("OLAYANI_YOUTUBE_LLM", "0")
    monkeypatch.setenv("OLAYANI_BILDIRIM_YOK", "1")
    monkeypatch.delenv("OLAYANI_YOUTUBE_TAKLIT_BEKLE", raising=False)
    from olayani import sistem
    depo = {}
    monkeypatch.setattr(sistem, "gizli_yaz", lambda a, d: depo.__setitem__(a, d) or "test")
    monkeypatch.setattr(sistem, "gizli_oku", lambda a: depo.get(a))
    monkeypatch.setattr(sistem, "gizli_sil", lambda a: depo.pop(a, None))
    monkeypatch.setattr(sistem, "bildir", lambda *a, **k: True)
    yield type("Y", (), {a: importlib.import_module("olayani.youtube." + a) for a in
                         ("kuyruk", "yukleme", "kota", "panel", "oneri", "kucuk_resim", "kimlik", "guvenlik", "_ortak")} | {"root": kok.root, "depo": depo})()


@pytest.fixture
def video(tmp_path):
    p = tmp_path / "v.mp4"
    p.write_bytes(b"\x00" * 200_000)
    return p


def _ekle(yt, video, **kw):
    kw.setdefault("baslik", "Deneme başlığı")
    return yt.kuyruk.is_ekle(video, **kw)


def _bitir(yt, is_id, sn=15):
    t0 = time.time()
    while yt.yukleme.calisiyor_mu(is_id) and time.time() - t0 < sn:
        time.sleep(0.05)
    assert not yt.yukleme.calisiyor_mu(is_id)


# ------------------------------------------------------------------ kuyruk
def test_kuyruk_ekle_guncelle_zamanla_iptal_kalicilik(yt, video):
    i = _ekle(yt, video, aciklama="a", etiketler=["x"])
    assert i["durum"] == "taslak" and i["gizlilik"] == "private" and not i["kullanici_zamanladi"]
    assert yt.kuyruk.guncelle(i["id"], baslik="Yeni", bilinmeyen="x")["baslik"] == "Yeni"
    assert "bilinmeyen" not in yt.kuyruk.getir(i["id"])
    z = yt.kuyruk.zamanla(i["id"], "2030-01-01T10:00:00")
    assert z["durum"] == "zamanli" and z["kullanici_zamanladi"] and z["zamanlanmis_saat"].startswith("2030-01-01T10:00")
    assert yt.kuyruk.zamani_kaldir(i["id"])["durum"] == "taslak" and yt.kuyruk.getir(i["id"])["zamanlanmis_saat"] is None
    # kalıcılık: dosyadan okunur
    ham = json.loads((yt.root / "data" / "youtube" / "kuyruk.json").read_text())
    assert [x["id"] for x in ham["isler"]] == [i["id"]]
    ikinci = _ekle(yt, video, zamanlanmis_saat="2030-02-02T09:30:00")
    assert ikinci["durum"] == "zamanli"
    assert yt.kuyruk.iptal(i["id"]) is True and yt.kuyruk.iptal("yok") is False
    assert [x["id"] for x in yt.kuyruk.liste()] == [ikinci["id"]]
    assert (yt.root / "data" / "youtube" / "gecmis.jsonl").read_text().count("iptal") == 1
    assert yt.kuyruk.zamani_kaldir(i["id"]) is None and yt.kuyruk.guncelle("yok", baslik="x") is None


def test_gizlilik_varsayilan_private(yt, video):
    n = yt.kuyruk.gizlilik_normalle
    assert n(None) == "private" and n("public") == "private" and n("unlisted", False) == "private"
    assert n("public", True) == "public" and n("bozuk", True) == "private"
    assert _ekle(yt, video, gizlilik="public")["gizlilik"] == "private"                      # onaysız
    i = _ekle(yt, video, gizlilik="unlisted", gizlilik_onay=True)
    assert i["gizlilik"] == "unlisted" and i["gizlilik_onay"] is True
    assert yt.kuyruk.gizlilik_ayarla(i["id"], "public")["gizlilik"] == "private"            # kullanıcı seçmedi
    assert yt.kuyruk.gizlilik_ayarla(i["id"], "public", True)["gizlilik"] == "public"


def test_zamanlayici_tik(yt, video):
    simdi = datetime(2030, 5, 1, 12, 0, tzinfo=timezone.utc)
    hazir = _ekle(yt, video, baslik="saati gelen", zamanlanmis_saat=(simdi - timedelta(minutes=2)).isoformat())
    eski = _ekle(yt, video, baslik="eski", zamanlanmis_saat=(simdi - timedelta(minutes=45)).isoformat())
    gelecek = _ekle(yt, video, baslik="gelecek", zamanlanmis_saat=(simdi + timedelta(hours=1)).isoformat())
    zamansiz = _ekle(yt, video, baslik="zamansiz")
    baslayan = yt.kuyruk.zamanlayici_tik(simdi)
    assert baslayan == [hazir["id"]]
    _bitir(yt, hazir["id"])
    assert yt.kuyruk.getir(hazir["id"])["durum"] == "tamam"
    e = yt.kuyruk.getir(eski["id"])
    assert e["durum"] == "zamanli" and e["gecikti"] is True                                  # başlamaz, gecikti işaretlenir
    assert yt.kuyruk.getir(gelecek["id"])["durum"] == "zamanli" and not yt.kuyruk.getir(gelecek["id"])["gecikti"]
    assert yt.kuyruk.getir(zamansiz["id"])["durum"] == "taslak"
    assert yt.kuyruk.zamanlayici_tik(simdi) == []                                            # tekrar çalışınca yeni başlatma yok


# ------------------------------------------------------------------ yükleme (taklit)
def test_yukleme_tamam_ve_gecmis(yt, video):
    i = _ekle(yt, video)
    assert yt.yukleme.yukle_baslat(i["id"]) == {"ok": True, "neden": ""}
    _bitir(yt, i["id"])
    g = yt.kuyruk.getir(i["id"])
    assert g["durum"] == "tamam" and g["video_id"] == "taklit_" + i["id"] and g["taklit"] is True and g["ilerleme"]["yuzde"] == 100.0
    assert yt.yukleme.yukle_baslat(i["id"])["ok"] is False                                   # zaten tamam
    son = json.loads((yt.root / "data" / "youtube" / "gecmis.jsonl").read_text().splitlines()[-1])
    assert son["olay"] == "yuklendi" and son["gizlilik"] == "private"


def test_yukleme_durdur_devam_bayt_korunur(yt, video, monkeypatch):
    monkeypatch.setenv("OLAYANI_YOUTUBE_TAKLIT_BEKLE", "0.15")
    i = _ekle(yt, video)
    assert yt.yukleme.yukle_baslat(i["id"])["ok"]
    t0 = time.time()
    while yt.kuyruk.getir(i["id"])["ilerleme"]["bayt"] == 0 and time.time() - t0 < 10:
        time.sleep(0.05)
    assert yt.yukleme.yukle_durdur(i["id"]) is True
    _bitir(yt, i["id"])
    g = yt.kuyruk.getir(i["id"])
    assert g["durum"] == "durdu" and 0 < g["ilerleme"]["bayt"] < g["ilerleme"]["toplam"] and g["oturum_uri"]
    kalan = g["ilerleme"]["bayt"]
    monkeypatch.setenv("OLAYANI_YOUTUBE_TAKLIT_BEKLE", "0")
    assert yt.yukleme.yukle_baslat(i["id"])["ok"]
    _bitir(yt, i["id"])
    g = yt.kuyruk.getir(i["id"])
    assert g["durum"] == "tamam" and g["ilerleme"]["bayt"] >= kalan and g["deneme"] == 2 and g["oturum_uri"] is None


def test_tek_seferde_tek_yukleme(yt, video, monkeypatch):
    monkeypatch.setenv("OLAYANI_YOUTUBE_TAKLIT_BEKLE", "0.3")
    a, b = _ekle(yt, video, baslik="a"), _ekle(yt, video, baslik="b")
    assert yt.yukleme.yukle_baslat(a["id"])["ok"]
    r = yt.yukleme.yukle_baslat(b["id"])
    assert r["ok"] is False and "sürüyor" in r["neden"]
    assert yt.yukleme.yukle_baslat(a["id"])["ok"] is False                                   # aynı iş zaten yükleniyor
    assert yt.kuyruk.iptal(a["id"]) is True                                                  # iptal: işçi durur, kuyruktan çıkar
    _bitir(yt, a["id"])
    assert yt.kuyruk.getir(a["id"]) is None


def test_dogrula_hatalari(yt, video, tmp_path):
    d = yt.yukleme.dogrula
    iyi = {"video": str(video), "baslik": "b", "aciklama": "", "etiketler": []}
    assert d(iyi) == []
    assert any("bulunamadı" in h for h in d({**iyi, "video": str(tmp_path / "yok.mp4")}))
    bos = tmp_path / "bos.mp4"
    bos.write_bytes(b"")
    assert any("boş" in h for h in d({**iyi, "video": str(bos)}))
    assert any("Başlık boş" in h for h in d({**iyi, "baslik": "  "}))
    assert any("100" in h for h in d({**iyi, "baslik": "x" * 101}))
    assert any("5000" in h for h in d({**iyi, "aciklama": "x" * 5001}))
    assert any("500" in h for h in d({**iyi, "etiketler": ["abcdefghij"] * 60}))
    assert any("Küçük resim" in h for h in d({**iyi, "kucuk_resim": str(tmp_path / "yok.jpg")}))
    buyuk = tmp_path / "k.jpg"
    buyuk.write_bytes(b"0" * (2 * 1024 * 1024 + 1))
    assert any("2 MB" in h for h in d({**iyi, "kucuk_resim": str(buyuk)}))


def test_yukle_baslat_gecersiz_is_hata(yt, tmp_path):
    i = yt.kuyruk.is_ekle(tmp_path / "yok.mp4", baslik="x")
    r = yt.yukleme.yukle_baslat(i["id"])
    assert r["ok"] is False and yt.kuyruk.getir(i["id"])["durum"] == "hata"
    assert yt.yukleme.yukle_baslat("yok")["ok"] is False


def test_hesapsiz_yukleme_reddedilir(yt, video, monkeypatch):
    monkeypatch.delenv("OLAYANI_YOUTUBE_TAKLIT")
    i = _ekle(yt, video)
    r = yt.yukleme.yukle_baslat(i["id"])
    assert r["ok"] is False and "bağlı değil" in r["neden"]
    assert yt.kuyruk.getir(i["id"])["durum"] == "taslak"


# ------------------------------------------------------------------ güvenlik
def test_guvenlik_kontrol_ve_kaynak(yt):
    k = yt.guvenlik.kontrol()
    assert k["silme_yok"] is True and k["otomatik_acik_yayin_yok"] is True and k["silme_bulunan"] == []
    kok_dizin = Path(yt.guvenlik.__file__).parent
    for p in kok_dizin.glob("*.py"):
        if p.name == "guvenlik.py":
            continue
        for n, s in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            kod = s.split("#")[0]
            assert not re.search(r"\.delete\(|publishAt", kod), f"{p.name}:{n}"


# ------------------------------------------------------------------ kota
def test_kota_maliyet_ve_pasifik_sifirlama(yt):
    kt = yt.kota
    gun1 = datetime(2030, 1, 15, 7, 59, tzinfo=timezone.utc)          # Pasifik 23:59 (14 Ocak)
    assert kt.pasifik_simdi(gun1).strftime("%Y-%m-%d") == "2030-01-14"
    assert kt.harca("videos.insert", simdi=gun1) == 100
    assert kt.harca("thumbnails.set", simdi=gun1) == 150
    assert kt.harca("videos.list", 3, simdi=gun1) == 153
    assert kt.harca("bilinmeyen", simdi=gun1) == 154
    d = kt.durum(gun1)
    assert d["gun"] == "2030-01-14" and d["kullanilan"] == 154 and d["kalan"] == 10_000 - 154 and d["yukleme_sayisi"] == 1 and d["thumbnail_sayisi"] == 1
    gun2 = datetime(2030, 1, 15, 8, 0, tzinfo=timezone.utc)           # Pasifik gece yarısı geçti
    d2 = kt.durum(gun2)
    assert d2["gun"] == "2030-01-15" and d2["kullanilan"] == 0 and d2["cagrilar"] == {}
    assert kt.harca("videos.insert", simdi=gun2) == 100
    assert kt.MALIYET["videos.insert"] == 100 and kt.MALIYET["thumbnails.set"] == 50 and kt.MALIYET["videos.list"] == 1


# ------------------------------------------------------------------ panel
def test_panel_anlik_tik_saatlik(yt):
    t0 = datetime(2030, 1, 1, 10, 0, tzinfo=timezone.utc)
    assert yt.panel.anlik_tik(t0) is True
    assert yt.panel.anlik_tik(t0 + timedelta(minutes=30)) is False
    assert yt.panel.anlik_tik(t0 + timedelta(minutes=61)) is True
    satirlar = (yt.root / "data" / "youtube" / "anlik.jsonl").read_text().splitlines()
    assert len(satirlar) == 10                                             # 2 görüntü x 5 taklit video
    p = yt.panel.performans_48s(t0 + timedelta(minutes=62))
    assert p["kayit_sayisi"] == 10 and len(p["videolar"]) == 5 and all(len(v["seri"]) == 2 and len(v["saatlik"]) == 1 for v in p["videolar"])
    assert p["analytics"] is None and p["analytics_not"]


def test_panel_performans_48s_eleme(yt):
    t0 = datetime(2030, 1, 10, 10, 0, tzinfo=timezone.utc)
    ekle = yt._ortak.jsonl_ekle
    a = yt.root / "data" / "youtube" / "anlik.jsonl"
    ekle(a, {"t": (t0 - timedelta(hours=72)).isoformat(), "id": "eski", "izlenme": 1, "begeni": 0, "baslik": "eski"})
    ekle(a, {"t": (t0 - timedelta(hours=10)).isoformat(), "id": "v1", "izlenme": 100, "begeni": 0, "baslik": "v1"})
    ekle(a, {"t": (t0 - timedelta(hours=1)).isoformat(), "id": "v1", "izlenme": 160, "begeni": 0, "baslik": "v1"})
    ekle(a, {"t": "bozuk-tarih", "id": "v2", "izlenme": 1, "begeni": 0})
    p = yt.panel.performans_48s(t0)
    assert [v["id"] for v in p["videolar"]] == ["v1"] and p["videolar"][0]["artis_48s"] == 60 and p["kayit_sayisi"] == 2
    assert p["videolar"][0]["saatlik"][0]["artis"] == 60


def test_panel_ozet_taklit(yt):
    o = yt.panel.ozet()
    assert o["kanal"]["taklit"] is True and len(o["videolar"]) == 5
    assert {"gizli_kilit", "kota"} <= set(o["sinirlar"])


# ------------------------------------------------------------------ öneri
def _cfg(yt, metin):
    with open(yt.root / "config.yaml", "a", encoding="utf-8") as f:
        f.write("\n" + metin + "\n")


def test_oneri_denetle(yt):
    dn = yt.oneri.denetle
    assert dn("baslik", "Elraenn yayınında beklenmedik bir an") == []
    assert any("yasak" in s for s in dn("baslik", "Resmi Elraenn kanalı"))
    assert any("yasak" in s for s in dn("ovgu", "Yayıncı ile iş birliği içinde"))
    assert any("clickbait" in s for s in dn("baslik", "Sonu şok oldu"))
    assert any("60" in s for s in dn("baslik", "a" * 61))
    assert any("noktalı" in s for s in dn("ovgu", "bir; iki"))
    assert dn("kanca", "tek") != [] and dn("kanca", "Bu da ne şimdi?") == []
    assert dn("baslik", "") == ["boş"]


def test_oneri_sablon_sayilari(yt):
    o = yt.oneri
    for ad in ("BASLIK_KALIPLARI", "OVGU_KALIPLARI", "GIRIS_KALIPLARI", "SORU_KALIPLARI"):
        assert len(getattr(o, ad)) >= 8, ad


@pytest.mark.xfail(strict=True, reason="HATA: olayani/youtube/oneri.py GIRIS_KALIPLARI içinde ';' var ('...hareketlendi; o anın kesiti.'); "
                                       "kendi denetle() kuralı noktalı virgülü reddediyor, şablon hiç seçilemiyor")
def test_butun_sablonlar_kendi_denetimini_gecer(yt):
    o = yt.oneri
    kotu = [k for k in o.GIRIS_KALIPLARI + o.OVGU_KALIPLARI if o.denetle("giris", k.format(ad="Ad", ipucu=""))]
    assert kotu == []


def test_taslak_sablon_gecerli(yt):
    t = yt.oneri.taslak_uret(bilgi={"slug": "tstyay", "ad": "TstYay", "kanca": "", "neden": "", "transkript": "", "chat": ""}, llm=False, tohum=3)
    assert t["kaynak"] == "sablon" and len(t["baslik"]) <= 60 and len(t["basliklar"]) >= 1
    assert yt.oneri.denetle("baslik", t["baslik"]) == [] and "TstYay" in t["baslik"] + t["giris"] + t["ovgu"]
    assert yt.oneri.DISCLAIMER in t["aciklama"] and "https://kick.com/tstyay" in t["aciklama"]
    assert t["duzenlenebilir"] is True and t["kalip"]["baslik"]["metin"] == t["baslik"]
    assert t["linkler"][0] == {"ad": "Kick", "url": "https://kick.com/tstyay"}


def test_taslak_tekrar_engeli(yt):
    o = yt.oneri
    bilgi = {"slug": "tstyay", "ad": "TstYay", "kanca": "", "neden": "", "transkript": "", "chat": ""}
    gorulen = []
    for i in range(4):
        t = o.taslak_uret(bilgi=bilgi, llm=False, tohum=i)
        for oncekiler in gorulen:
            assert not o.benzer_mi(t["baslik"], oncekiler), (t["baslik"], oncekiler)
        gorulen.append(t["baslik"])
        o.kullanildi_kaydet(t["kalip"], t["baslik"])
    assert o.tekrar_mi("baslik", gorulen[0]) is True and o.tekrar_mi("baslik", "tamamen başka bir cümle burada") is False
    assert len(o.son_metinler("baslik")) == 4


def test_son_metinler_siniri(yt):
    o = yt.oneri
    for i in range(60):
        o.kullanildi_kaydet({"baslik": {"metin": f"farkli{i} kelime{i}x", "kalip": None}})
    assert len(o.son_metinler("baslik", 500)) == o.SON_SAYI


def test_ovgu_sablonlari_config(yt):
    o = yt.oneri
    assert o.ovgu_sablonlari() == list(o.OVGU_KALIPLARI)
    _cfg(yt, 'youtube:\n  ovgu_sablonlari:\n    - "{ad} harika bir yayıncı."\n    - "{ad} resmi ortak yayıncı"\n    - "{yanlis} bozuk"\n    - ""')
    assert o.ovgu_sablonlari() == ["{ad} harika bir yayıncı."]                # yasak, biçimi bozuk ve boş olanlar elenir
    t = o.taslak_uret(bilgi={"slug": "tstyay", "ad": "TstYay"}, llm=False, tohum=1)
    assert t["ovgu"] == "TstYay harika bir yayıncı."


def test_aciklama_sonu_config(yt):
    o = yt.oneri
    assert o.aciklama_sonu() == ("", [])
    _cfg(yt, 'youtube:\n  aciklama_sonu: "Abone olun lütfen"')
    m, s = o.aciklama_sonu()
    assert m == "" and s and "atlandı" in s[0]
    t = o.taslak_uret(bilgi={"slug": "tstyay", "ad": "TstYay"}, llm=False, tohum=1)
    assert any("aciklama_sonu" in x for x in t["sorunlar"]) and "Abone olun" not in t["aciklama"]
    with open(yt.root / "config.yaml", encoding="utf-8") as f:
        ic = f.read().replace('"Abone olun lütfen"', '"Takip için: https://kick.com/tstyay"')
    (yt.root / "config.yaml").write_text(ic, encoding="utf-8")
    m, s = o.aciklama_sonu()
    assert m.startswith("Takip için") and s == []
    t = o.taslak_uret(bilgi={"slug": "tstyay", "ad": "TstYay"}, llm=False, tohum=1)
    assert "Takip için: https://kick.com/tstyay" in t["aciklama"]


def test_kanal_linkleri(yt):
    _cfg(yt, 'youtube:\n  linkler:\n    tstyay:\n      - {ad: "X", url: "https://x.com/abc"}\n      - "twitch.tv/abc"\n      - "kötü url"')
    l = yt.oneri.kanal_linkleri("tstyay")
    assert l[0]["url"] == "https://kick.com/tstyay" and {"ad": "X", "url": "https://x.com/abc"} in l
    assert any(x["url"] == "https://twitch.tv/abc" for x in l) and len(l) == 3
    assert yt.oneri.kanal_linkleri("yok") == [{"ad": "Kick", "url": "https://kick.com/yok"}]


def test_denetle_taslak(yt):
    assert yt.oneri.denetle_taslak("Güzel bir başlık", "Düz açıklama", ["kick"]) == []
    s = yt.oneri.denetle_taslak("Resmi kanal", "Abone olun hemen", ["sponsorlu"])
    assert any(x.startswith("Başlık") for x in s) and any(x.startswith("Açıklama") for x in s) and any(x.startswith("Etiket") for x in s)


# ------------------------------------------------------------------ küçük resim
@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg yok")
def test_kucuk_resim_adaylar(yt, tmp_path):
    kesit = tmp_path / "olay" / "kesit.mp4"
    kesit.parent.mkdir()
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10:duration=3",
                    "-pix_fmt", "yuv420p", str(kesit)], check=True)
    (kesit.parent / "neden_olay.json").write_text(json.dumps({"saniye": 1.5}))
    assert yt.kucuk_resim.an_bul(kesit) == 1.5
    r = yt.kucuk_resim.adaylar(kesit, cikis=tmp_path / "k", sayi=2)
    assert len(r) == 4 and {x["bicim"] for x in r} == {"yatay", "dikey"}
    from PIL import Image
    for x in r:
        assert Image.open(x["yol"]).size == ({"yatay": (1280, 720), "dikey": (1080, 1920)}[x["bicim"]])
        assert Path(x["yol"]).stat().st_size <= 2 * 1024 * 1024
    assert [x["bicim"] for x in yt.kucuk_resim.adaylar(kesit, cikis=tmp_path / "k2", sayi=1, dikey=False)] == ["yatay"]
    assert yt.kucuk_resim.adaylar(tmp_path / "yok.mp4") == []


def test_kullanici_resmi_2mb(yt, tmp_path):
    import os
    from PIL import Image
    gurultu = Image.frombytes("RGB", (1600, 1000), os.urandom(1600 * 1000 * 3))
    p = tmp_path / "buyuk.png"
    gurultu.save(p)
    assert p.stat().st_size > 2 * 1024 * 1024
    r = yt.kucuk_resim.kullanici_dosyasi(p, cikis=tmp_path / "c")
    assert r["ok"] and Path(r["yol"]).stat().st_size <= 2 * 1024 * 1024 and Image.open(r["yol"]).size == (1280, 720)
    iyi = tmp_path / "iyi.jpg"
    Image.new("RGB", (1280, 720), (10, 20, 30)).save(iyi)
    assert yt.kucuk_resim.kullanici_dosyasi(iyi) == {"ok": True, "yol": str(iyi), "neden": ""}          # olduğu gibi
    metin = tmp_path / "resim.jpg"
    metin.write_text("resim değil")
    assert yt.kucuk_resim.kullanici_dosyasi(metin)["ok"] is False


# ------------------------------------------------------------------ kimlik
def test_istemci_gizli_kaydet(yt, tmp_path):
    k = yt.kimlik
    kotu = tmp_path / "kotu.json"
    kotu.write_text("{bozuk json")
    assert k.istemci_gizli_kaydet(kotu)["ok"] is False
    assert k.istemci_gizli_kaydet(tmp_path / "yok.json")["ok"] is False
    bos = tmp_path / "bos.json"
    bos.write_text(json.dumps({"installed": {"client_id": "x"}}))
    r = k.istemci_gizli_kaydet(bos)
    assert r["ok"] is False and "OAuth" in r["neden"] and not yt.depo
    iyi = tmp_path / "iyi.json"
    iyi.write_text(json.dumps({"web": {"client_id": "id1", "client_secret": "gizli1", "project_id": "p"}}))
    assert k.istemci_gizli_kaydet(iyi) == {"ok": True, "neden": ""}
    saklanan = json.loads(yt.depo[yt._ortak.GIZLI_ISTEMCI])
    assert saklanan["installed"]["client_id"] == "id1" and saklanan["installed"]["client_secret"] == "gizli1"
    assert k.istemci_gizli_var_mi() is True
    assert not any("gizli1" in p.read_text(errors="ignore") for p in (yt.root / "data").rglob("*") if p.is_file())         # diske düz yazılmadı
