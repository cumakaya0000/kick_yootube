"""Otomatik kesit motoru (olayani/kesit/*): ağ taklit; gerçek ağ, 8787, data/durum, gerçek output/ yok."""
import os
import importlib
import json
import time
from types import SimpleNamespace

import pytest

BAS = "2026-11-23T20:00:00.000+00:00"


@pytest.fixture
def ks(kok):
    m = SimpleNamespace(
        ortak=importlib.import_module("olayani.kesit.ortak"),
        ayar=importlib.import_module("olayani.kesit.ayar"),
        kaynak=importlib.import_module("olayani.kesit.kaynak"), kok=kok)
    return m


class Yanit:
    def __init__(self, kod=200, metin="", tur="application/vnd.apple.mpegurl", veri=b""):
        self.status_code, self.text, self.headers, self.veri = kod, metin, {"content-type": tur}, veri

    def close(self):
        pass

    def iter_content(self, n):
        for i in range(0, len(self.veri), n):
            yield self.veri[i:i + n]


class Oturum:
    def __init__(self, yanitlar):
        self.yanitlar, self.cagrilar, self.kwargs = list(yanitlar), [], []

    def get(self, url, **kw):
        self.cagrilar.append(url)
        self.kwargs.append(kw)
        y = self.yanitlar.pop(0) if len(self.yanitlar) > 1 else self.yanitlar[0]
        if isinstance(y, Exception):
            raise y
        return y


@pytest.fixture(autouse=True)
def hizli(monkeypatch):
    import time as _t
    monkeypatch.setattr("olayani.kesit.kaynak.ISTEK_ARASI_SN", 0, raising=False)


def m3u8(n=10, sure=2.0, pdt=BAS, bitti=True, adlar=None):
    s = ["#EXTM3U", "#EXT-X-VERSION:3"]
    for i in range(n):
        if i == 0:
            s.append(f"#EXT-X-PROGRAM-DATE-TIME:{pdt}")
        s += [f"#EXTINF:{sure},", (adlar[i] if adlar else f"{i}.ts")]
    if bitti:
        s.append("#EXT-X-ENDLIST")
    return "\n".join(s)


URL = "https://stream.kick.com/abc/720p60/playlist.m3u8"


# ----------------------------------------------------------------------------- güvenlik: alan adı, slug, yol
@pytest.mark.parametrize("url,ok", [
    ("https://stream.kick.com/a.m3u8", True), ("https://kick.com/x", True),
    ("https://abc.cloudfront.net/x.ts", False), ("https://x.live-video.net/a", False), ("https://live-video.net/a", False),
    ("https://a.playlist.live-video.net/x", True), ("https://a.hls.live-video.net/x", True), ("https://playlist.live-video.net.evil.com/x", False),
    ("http://stream.kick.com/a", False), ("https://evil.com/kick.com", False),
    ("https://kick.com.evil.com/a", False), ("https://notkick.com/a", False),
    ("file:///etc/passwd", False), ("https://127.0.0.1/a", False), ("", False), ("https://user@evil.com/", False),
])
def test_url_beyaz_liste(ks, url, ok):
    assert ks.ortak.url_gecerli(url) is ok


@pytest.mark.parametrize("s,ok", [("elraenn", True), ("burak_oyunda", True), ("a-b", True), ("../x", False),
                                   ("A", False), ("a b", False), ("", False), ("a" * 41, False), ("a;rm", False)])
def test_slug_dogrulama(ks, s, ok):
    assert bool(ks.ortak.SLUG_RE.match(s)) is ok


@pytest.mark.parametrize("k,ok", [("clip_01ABCDEFGH", True), ("clip_x", False), ("../clip_01ABCDEFGH", False),
                                   ("clip_01ABCDEFGH;ls", False)])
def test_klip_id_dogrulama(ks, k, ok):
    assert bool(ks.ortak.KLIP_RE.match(k)) is ok


def test_yol_olay_klasoru_disina_cikamaz(ks, tmp_path):
    ks.ortak.CIKTI.mkdir(parents=True, exist_ok=True)
    assert ks.ortak.yol_icinde(ks.ortak.CIKTI / "2026-11-23" / "001_a_00-00-00_puan1", ks.ortak.CIKTI)
    assert not ks.ortak.yol_icinde(ks.ortak.CIKTI / ".." / "config.yaml", ks.ortak.CIKTI)
    (ks.ortak.CIKTI / "bag").symlink_to(tmp_path)
    assert not ks.ortak.yol_icinde(ks.ortak.CIKTI / "bag" / "x", ks.ortak.CIKTI)


def test_olay_klasoru_ve_klasor_bilgisi(ks):
    g = ks.ortak.CIKTI / "2026-11-23" / "007_rraenee_00-48-12_puan8"
    g.mkdir(parents=True)
    assert ks.ortak.olay_klasoru("2026-11-23", 7) == g
    assert ks.ortak.olay_klasoru("../..", 7) is None
    assert ks.ortak.olay_klasoru("2026-11-23", 8) is None
    b = ks.ortak.klasor_bilgisi(g)
    assert b["no"] == 7 and b["yayinci"] == "rraenee" and b["puan"] == 8.0
    # saat Türkiye (UTC+3) 00:48:12 → unix
    from datetime import datetime
    assert b["an"] == datetime(2026, 11, 23, 0, 48, 12, tzinfo=ks.ortak.TR).timestamp()
    bad = ks.ortak.CIKTI / "2026-11-23" / "evil"
    bad.mkdir()
    assert ks.ortak.klasor_bilgisi(bad) is None


def test_alan_disi_url_istek_atmaz(ks):
    o = Oturum([Yanit(200, m3u8())])
    with pytest.raises(ks.kaynak.Gecici):
        ks.kaynak.al(o, "https://evil.com/a.m3u8")
    assert o.cagrilar == []


def test_yonlendirme_izlenmez(ks):
    o = Oturum([Yanit(302)])
    with pytest.raises(ks.kaynak.Gecici):
        ks.kaynak.al(o, URL)
    assert o.kwargs[0]["allow_redirects"] is False


def test_segment_adi_yol_kacirma_reddedilir(ks):
    o = Oturum([Yanit(200, m3u8(2, adlar=["../../x.ts", "1.ts"]))])
    with pytest.raises(ks.kaynak.Gecici):
        ks.kaynak.playlist_oku(o, URL)


def test_segment_mutlak_yabanci_alan_reddedilir(ks):
    o = Oturum([Yanit(200, m3u8(2, adlar=["https://evil.com/0.ts", "1.ts"]))])
    with pytest.raises(ks.kaynak.Gecici):
        ks.kaynak.playlist_oku(o, URL)


# ----------------------------------------------------------------------------- engel tespiti
@pytest.mark.parametrize("kod", [403, 429])
def test_engel_kodlari(ks, kod):
    with pytest.raises(ks.kaynak.Engel):
        ks.kaynak.al(Oturum([Yanit(kod)]), URL)


def test_cloudflare_html_engel(ks):
    with pytest.raises(ks.kaynak.Engel):
        ks.kaynak.al(Oturum([Yanit(200, "<html>Just a moment", tur="text/html")]), URL)
    with pytest.raises(ks.kaynak.Engel):
        ks.kaynak.al(Oturum([Yanit(503, "<html>", tur="text/html; charset=utf-8")]), URL)


def test_404_vodyok_500_gecici_ag_gecici(ks):
    with pytest.raises(ks.kaynak.VodYok):
        ks.kaynak.al(Oturum([Yanit(404)]), URL)
    with pytest.raises(ks.kaynak.Gecici):
        ks.kaynak.al(Oturum([Yanit(500)]), URL)
    with pytest.raises(ks.kaynak.Gecici):
        ks.kaynak.al(Oturum([OSError("kopti")]), URL)


def test_ytdlp_hata_siniflandirma(ks):
    k = ks.kaynak
    assert isinstance(k._ydl_hata(Exception("HTTP Error 403: Forbidden")), k.Engel)
    assert isinstance(k._ydl_hata(Exception("HTTP Error 429")), k.Engel)
    assert isinstance(k._ydl_hata(Exception("Cloudflare challenge")), k.Engel)
    assert isinstance(k._ydl_hata(Exception("HTTP Error 404")), k.VodYok)
    assert isinstance(k._ydl_hata(Exception("timeout")), k.Gecici)


# ----------------------------------------------------------------------------- pencere / segment hesabı
def _pdt(s):
    return s  # okunabilirlik


def test_playlist_pdt_ve_secim(ks):
    o = Oturum([Yanit(200, m3u8(40))])      # 40 x 2 sn = 80 sn
    segs, bitti = ks.kaynak.playlist_oku(o, URL)
    assert bitti and len(segs) == 40
    t0 = ks.ortak.iso_unix(BAS)
    assert segs[0].bas == t0 and segs[1].bas == t0 + 2 and segs[-1].bit == t0 + 80
    olay = t0 + 50
    sec = ks.kaynak.secim(segs, olay - 25, olay + 10)      # asıl pencere
    assert sec[0].bas <= olay - 25 < sec[0].bit and sec[-1].bas < olay + 10 <= sec[-1].bit
    assert len(sec) == 18 or len(sec) == 17 or len(sec) == 18   # 35 sn / 2 sn (+ sınır)
    assert 17 <= len(sec) <= 18
    genis = ks.kaynak.secim(segs, olay - 45, olay + 20)
    assert 32 <= len(genis) <= 34 and set(s.idx for s in sec) <= set(s.idx for s in genis)


def test_secim_sinirlari(ks):
    segs, _ = ks.kaynak.playlist_oku(Oturum([Yanit(200, m3u8(10))]), URL)
    t0 = ks.ortak.iso_unix(BAS)
    assert ks.kaynak.secim(segs, t0 - 100, t0 - 50) == []
    assert ks.kaynak.secim(segs, t0 + 100, t0 + 150) == []
    assert [s.idx for s in ks.kaynak.secim(segs, t0 - 10, t0 + 1)] == [0]          # başlangıç ilk segmentten önce
    assert [s.idx for s in ks.kaynak.secim(segs, t0 + 19, t0 + 40)] == [9]         # bitiş son segmentten sonra
    assert [s.idx for s in ks.kaynak.secim(segs, t0 + 2, t0 + 4)] == [1]           # tam segment sınırı: komşu girmez


def test_playlist_pdt_yoksa_onceki_bitis(ks):
    metin = "#EXTM3U\n#EXT-X-PROGRAM-DATE-TIME:" + BAS + "\n#EXTINF:2.0,\n0.ts\n#EXTINF:3.0,\n1.ts\n#EXT-X-ENDLIST"
    segs, _ = ks.kaynak.playlist_oku(Oturum([Yanit(200, metin)]), URL)
    assert segs[1].bas == segs[0].bit and segs[1].bit == segs[1].bas + 3


def test_playlist_vod_reklami_atlanir(ks):
    """2026-12: Kick VOD listesinin başına/ortasına sunucu taraflı reklam (uzantısız /v1/segment/...) koyuyor; süre ve zaman kaymamalı."""
    r = "../../../../segment/a837d8e4b9178bea1b3911d9b2fe01ff7553ef20/production-kick-vod/bae92975-949d-4c89-bf6d-070d3fcbba44/4/"
    rek = "#EXT-X-DISCONTINUITY\n" + "".join(f"#EXTINF:2.0,\n{r}{i}\n" for i in range(3)) + "#EXT-X-DISCONTINUITY\n"
    url = "https://stream.kick.com/v1/manifest/a837/production-kick-vod/x/4.m3u8"
    metin = ("#EXTM3U\n" + rek + "#EXT-X-PROGRAM-DATE-TIME:" + BAS + "\n#EXTINF:2.0,\nhttps://stream.kick.com/a/160p30/0.ts\n" + rek
             + "#EXTINF:2.0,\nhttps://stream.kick.com/a/160p30/1.ts\n#EXT-X-ENDLIST")
    segs, bitti = ks.kaynak.playlist_oku(Oturum([Yanit(200, metin)]), url)
    t0 = ks.ortak.iso_unix(BAS)
    assert bitti and [s.url.rsplit("/", 1)[1] for s in segs] == ["0.ts", "1.ts"]
    assert (segs[0].bas, segs[1].bas, segs[1].bit) == (t0, t0 + 2, t0 + 4)


def test_playlist_gecersiz(ks):
    with pytest.raises(ks.kaynak.Gecici):
        ks.kaynak.playlist_oku(Oturum([Yanit(200, "<html>")]), URL)
    with pytest.raises(ks.kaynak.VodYok):
        ks.kaynak.playlist_oku(Oturum([Yanit(200, "#EXTM3U\n#EXTINF:2,\n0.ts")]), URL)


def test_canli_playlist_bitmedi(ks):
    _, bitti = ks.kaynak.playlist_oku(Oturum([Yanit(200, m3u8(5, bitti=False))]), "https://a.playlist.live-video.net/p.m3u8", vod=False)
    assert bitti is False


# ----------------------------------------------------------------------------- segment indirme
def ts_bayt(n):
    b = bytearray(b"x" * n)
    b[0] = b[188] = 0x47
    return bytes(b)


def test_segment_indir_atomik_ve_atlama(ks, tmp_path):
    seg = ks.kaynak.Seg(0, "https://stream.kick.com/0.ts", 2.0, 0.0, 2.0)
    veri = ts_bayt(5000)
    o = Oturum([Yanit(200, veri=veri, tur="video/mp2t")])
    h = tmp_path / "0.ts"
    assert ks.kaynak.segment_indir(o, seg, h, 0, ks.kaynak.Hiz(), lambda: False) == 5000
    assert h.read_bytes() == veri and not list(tmp_path.glob("*.part"))
    o2 = Oturum([Yanit(500)])
    assert ks.kaynak.segment_indir(o2, seg, h, 0, ks.kaynak.Hiz(), lambda: False) == 5000 and o2.cagrilar == []


def test_segment_bos_ve_iptal(ks, tmp_path):
    seg = ks.kaynak.Seg(0, "https://stream.kick.com/0.ts", 2.0, 0.0, 2.0)
    with pytest.raises(ks.kaynak.Gecici):
        ks.kaynak.segment_indir(Oturum([Yanit(200, veri=b"x" * 10, tur="video/mp2t")]), seg, tmp_path / "a.ts", 0,
                                ks.kaynak.Hiz(), lambda: False)
    assert not list(tmp_path.glob("a.ts*"))
    with pytest.raises(ks.kaynak.Iptal):
        ks.kaynak.segment_indir(Oturum([Yanit(200, veri=ts_bayt(9000), tur="video/mp2t")]), seg, tmp_path / "b.ts", 0,
                                ks.kaynak.Hiz(), lambda: True)
    assert not (tmp_path / "b.ts").exists()


# ----------------------------------------------------------------------------- ayar
def test_ayar_varsayilan_ve_dogrulama(ks):
    a = ks.ayar.oku()
    assert (a["on_pay_sn"], a["son_pay_sn"], a["genis_on_sn"], a["genis_son_sn"]) == (25, 5, 60, 30)
    assert a["saatlik_sinir"] == 20 and a["acik"] is True
    assert a["yayincilar"] == {"tstyay": True, "tstdiger": True}
    for bad in ({"on_pay_sn": 2}, {"on_pay_sn": "x"}, {"saatlik_sinir": 0}, {"saatlik_sinir": 121},
                {"kalite": "4k"}, {"acik": "evet"}, {"genis_on_sn": 10}, {"son_pay_sn": True},
                {"yayincilar": {"a": 1}}):
        assert ks.ayar.dogrula(bad), bad
    assert ks.ayar.dogrula({"on_pay_sn": 30, "genis_on_sn": 50}) == {}


def test_ayar_kaydet_pencere_degisir_yorum_korunur(ks):
    a = ks.ayar.kaydet(on_pay_sn=30, son_pay_sn=12, yayincilar={"tstyay": False, "tstdiger": True})
    assert a["on_pay_sn"] == 30 and a["yayincilar"]["tstyay"] is False
    t = (ks.kok.root / "config.yaml").read_text(encoding="utf-8")
    assert "eşik yorumu korunmalı" in t and "proxy yorumu korunmalı" in t
    assert ks.ayar.oku()["son_pay_sn"] == 12
    # değişen pencere seçimi etkiler
    segs, _ = ks.kaynak.playlist_oku(Oturum([Yanit(200, m3u8(40))]), URL)
    t0 = ks.ortak.iso_unix(BAS) + 50
    n1 = len(ks.kaynak.secim(segs, t0 - 25, t0 + 10))
    n2 = len(ks.kaynak.secim(segs, t0 - a["on_pay_sn"], t0 + a["son_pay_sn"]))
    assert n2 > n1


def test_ayar_kaydet_gecersiz_dosyaya_yazmaz(ks):
    once = (ks.kok.root / "config.yaml").read_text(encoding="utf-8")
    with pytest.raises(Exception) as e:
        ks.ayar.kaydet(on_pay_sn=1)
    assert "on_pay_sn" in getattr(e.value, "hatalar", {})
    assert (ks.kok.root / "config.yaml").read_text(encoding="utf-8") == once


# ----------------------------------------------------------------------------- bildirim
def test_bildirim_yaz_ve_buyuk_dosya_kisalir(ks):
    ks.ortak.bildirim_yaz("kesit_hazir", tarih="2026-11-23", no=1)
    ks.ortak.BILDIRIMLER.write_text("\n".join(json.dumps({"tur": "x"}) for _ in range(200000)) + "\n")
    assert ks.ortak.BILDIRIMLER.stat().st_size > 2_000_000
    ks.ortak.bildirim_yaz("motor_degisti", durum="duraklatildi")
    satir = ks.ortak.BILDIRIMLER.read_text().splitlines()
    assert len(satir) <= 502 and json.loads(satir[-1])["tur"] == "motor_degisti"


# ============================================================================= MOTOR (kuyruk, engel, zincir...)
from datetime import datetime, timezone
from pathlib import Path


@pytest.fixture
def mt(ks, monkeypatch):
    """Motor (iş parçacığı yok) + olay klasörü üreticisi. Masaüstü bildirimi ve ağ taklit."""
    motor_mod = importlib.import_module("olayani.kesit.motor")
    api = importlib.import_module("olayani.kesit.api")
    masa = []
    monkeypatch.setattr(motor_mod.Motor, "masaustu", lambda self, b, m, acil=False, olay=None: masa.append((b, m, acil, olay)))
    monkeypatch.setattr(motor_mod.shutil, "disk_usage", lambda p: SimpleNamespace(free=50 * 1024 ** 3, total=1, used=0))
    sayac = [0]

    def olay(yayinci="tstyay", puan=8.0, saniye_once=100, no=None):
        sayac[0] += 1
        no = no or sayac[0]
        an = time.time() - saniye_once
        tarih = datetime.fromtimestamp(an, ks.ortak.TR).strftime("%Y-%m-%d")
        sa = datetime.fromtimestamp(an, ks.ortak.TR).strftime("%H-%M-%S")
        kl = ks.ortak.CIKTI / tarih / f"{no:03d}_{yayinci}_{sa}_puan{int(puan)}"
        kl.mkdir(parents=True, exist_ok=True)
        (kl / "meta.json").write_text(json.dumps({"kick_saati": datetime.fromtimestamp(an, timezone.utc).isoformat(),
                                                  "guc_puani": puan}))
        b = ks.ortak.klasor_bilgisi(kl)
        assert b and b["no"] == no
        return b

    def bildirimler():
        try:
            return [json.loads(s) for s in ks.ortak.BILDIRIMLER.read_text().splitlines()]
        except OSError:
            return []
    return SimpleNamespace(m=motor_mod, api=api, Motor=motor_mod.Motor, masa=masa, olay=olay, bildirimler=bildirimler, ks=ks)


def hata_firlat(e):
    def f(self, j, sonuc):
        raise e
    return f


# ---- kuyruk önceliği, tek indirme, kalıcılık
def test_oncelik_guc_puani_sonra_elle_en_onde(mt):
    mo = mt.Motor()
    a, b, c = mt.olay(puan=5), mt.olay(puan=9), mt.olay(puan=7)
    for x in (a, b, c):
        mo.ekle(x)
    assert mo.sec()["no"] == b["no"]
    mo.ekle(a, elle=True)                               # elle istenen en önde (puanı en düşük olsa da)
    assert mo.sec()["no"] == a["no"]
    mo.isler.remove(mo.is_bul(a["klasor"]))
    mo.isler.remove(mo.is_bul(b["klasor"]))
    assert mo.sec()["no"] == c["no"]


def test_klip_isi_kesitten_sonra(mt):
    mo = mt.Motor()
    x, y = mt.olay(puan=2), mt.olay(puan=9)
    mo.ekle(y, tur="klip")
    mo.ekle(x)
    assert mo.sec()["tur"] == "kesit"


def test_tek_indirme_aktif_is_secilmez(mt):
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    j["aktif"] = True
    assert mo.sec() is None
    j["aktif"] = False
    assert mo.sec() is j


def test_gecikme_olaydan_10_sn_sonra(mt):
    mo = mt.Motor()
    j = mo.ekle(mt.olay(saniye_once=2))
    assert j["sonraki"] > time.time() + 5            # an + 10 sn
    assert mo.sec() is None


def test_kalicilik_yeniden_acilista_devam(mt):
    mo = mt.Motor()
    a = mt.olay(puan=6)
    j = mo.ekle(a)
    j["aktif"] = True                                   # yarım kalmış iş
    mo.ardisik_engel, mo.engel_bitis, mo.duraklatildi = 2, time.time() + 900, ""
    mo.kaydet()
    yeni = mt.Motor()
    assert [x["no"] for x in yeni.isler] == [a["no"]] and yeni.isler[0]["aktif"] is False
    assert yeni.ardisik_engel == 2 and abs(yeni.engel_bitis - mo.engel_bitis) < 1
    mo.duraklatildi = "engel3"
    mo.kaydet()
    assert mt.Motor().duraklatildi == "engel3"


def test_kuyruktan_cikarilan_yol_dis_klasor_yuklenmez(mt, tmp_path):
    mo = mt.Motor()
    mo.ekle(mt.olay())
    d = json.loads(mt.ks.ortak.KUYRUK.read_text())
    d["isler"].append({**d["isler"][0], "klasor": str(tmp_path / "disarida"), "no": 99})
    mt.ks.ortak.KUYRUK.write_text(json.dumps(d))
    assert [x["no"] for x in mt.Motor().isler] != [] and all("disarida" not in x["klasor"] for x in mt.Motor().isler)


# ---- saatlik sınır
def test_saatlik_sinir(mt):
    mo = mt.Motor()
    mo.ekle(mt.olay())
    mo.gecmis = [{"zaman": time.time() - 60 * i, "tur": "kesit", "ok": True} for i in range(19)]
    assert mo.sec() is not None
    mo.gecmis.append({"zaman": time.time() - 30, "tur": "kesit", "ok": True})
    assert mo.saat_kullanim() == 20 and mo.sec() is None
    mo.gecmis = [{"zaman": time.time() - 3700, "tur": "kesit", "ok": True}] * 30     # 1 saatten eski sayılmaz
    assert mo.sec() is not None


def test_saatlik_sinir_ayardan_degisir(mt):
    mt.ks.ayar.kaydet(saatlik_sinir=2)
    mo = mt.Motor()
    mo.ekle(mt.olay())
    mo.gecmis = [{"zaman": time.time(), "tur": "kesit", "ok": True}] * 2
    assert mo.sec() is None


def test_disk_dolu_duraklatir(mt, monkeypatch):
    mo = mt.Motor()
    mo.ekle(mt.olay())
    monkeypatch.setattr(mt.m.shutil, "disk_usage", lambda p: SimpleNamespace(free=1024 ** 3))
    assert mo.sec() is None and mo.duraklatildi == "disk"


# ---- engel
def test_engel_30_dk_bekler_ve_kuyruk_durur(mt, monkeypatch):
    monkeypatch.setattr(mt.Motor, "kesit_isi", hata_firlat(mt.ks.kaynak.Engel("403")))
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    mo.calistir(j)
    assert mo.ardisik_engel == 1 and 1790 < mo.engel_bitis - time.time() <= 1800
    assert j["aktif"] is False and 1790 < j["sonraki"] - time.time() <= 1800
    assert mo.sec() is None and not mo.duraklatildi
    d = json.loads((mt.ks.ortak.olay_klasoru(j["tarih"], j["no"]) / "kesit_durumu.json").read_text())
    assert d["durum"] == "engel" and d["hata_kodu"] == "engel" and d["engel_bitis"] > time.time()
    assert any(b["tur"] == "motor_degisti" and b["durum"] == "bekliyor_engel" for b in mt.bildirimler())
    mo.engel_bitis = 0
    j["sonraki"] = 0
    assert mo.sec() is j                                 # süre dolunca yeniden denenir


def test_uc_engel_duraklatir_bildirir_ve_devam(mt, monkeypatch):
    monkeypatch.setattr(mt.Motor, "kesit_isi", hata_firlat(mt.ks.kaynak.Engel("429")))
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    for i in range(3):
        mo.engel_bitis = 0
        j["sonraki"] = 0
        mo.calistir(j)
    assert mo.ardisik_engel == 3 and mo.duraklatildi == "engel3"
    assert any(b["tur"] == "motor_degisti" and b.get("neden") == "engel3" and b["durum"] == "duraklatildi" for b in mt.bildirimler())
    assert len(mt.masa) == 1 and mt.masa[0][2] is True               # acil masaüstü bildirimi
    j["sonraki"] = 0
    mo.engel_bitis = 0
    assert mo.sec() is None                                          # duraklatıldı: iş seçilmez
    mt.api.motor_devam()                                             # arayüz "Devam et"
    mo.komutlari_isle()
    assert mo.duraklatildi == "" and mo.ardisik_engel == 0 and mo.engel_bitis == 0
    assert mo.sec() is j
    assert not list(mt.ks.ortak.KOMUTLAR.glob("*.json"))


def test_basari_engel_sayacini_sifirlar(mt, monkeypatch):
    mo = mt.Motor()
    mo.ardisik_engel = 2
    monkeypatch.setattr(mt.Motor, "kesit_isi", lambda self, j, s: s.update(ok=True))
    mo.calistir(mo.ekle(mt.olay()))
    assert mo.ardisik_engel == 0


def test_elle_duraklat_ve_komutlar(mt):
    mo = mt.Motor()
    mo.ekle(mt.olay())
    mt.api.motor_duraklat()
    mo.komutlari_isle()
    assert mo.duraklatildi == "kullanici" and mo.sec() is None


def test_bozuk_komut_dosyasi_motoru_dusurmez(mt):
    mo = mt.Motor()
    mt.ks.ortak.KOMUTLAR.mkdir(parents=True, exist_ok=True)
    (mt.ks.ortak.KOMUTLAR / "1_a.json").write_text("{bozuk")
    (mt.ks.ortak.KOMUTLAR / "2_b.json").write_text(json.dumps({"komut": "al", "tarih": "../..", "no": 1}))
    (mt.ks.ortak.KOMUTLAR / "3_c.json").write_text(json.dumps({"komut": "al", "tarih": "2026-11-23", "no": "x"}))
    mo.komutlari_isle()
    assert mo.isler == [] and not list(mt.ks.ortak.KOMUTLAR.glob("*.json"))


# ---- başarısızlık, alt kalite, VOD bekleniyor
def _sahte_kaynak(mt, monkeypatch, hata):
    cagri = []

    def kaynaktan_al(self, j, kay, ay, kademe, t_bas, t_bit, p, gecici, sonuc):
        cagri.append(SimpleNamespace(kay=kay, kademe=kademe, pencere=(t_bas, t_bit), p=p))
        if hata is not None:
            raise hata
        return ["x.ts"], t_bas, "1080p60", False
    monkeypatch.setattr(mt.Motor, "kaynaktan_al", kaynaktan_al)
    return cagri


def test_iki_basarisizlik_alt_kalite_ve_isaret(mt, monkeypatch):
    cagri = _sahte_kaynak(mt, monkeypatch, mt.ks.kaynak.Gecici("bozuk", "dosya_bozuk"))
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    kl = mt.ks.ortak.olay_klasoru(j["tarih"], j["no"])
    for _ in range(3):
        j["sonraki"] = 0
        mo.calistir(j)
    assert [c.kademe for c in cagri] == [0, 0, 1]
    d = json.loads((kl / "kesit_durumu.json").read_text())
    assert d["alt_kalite"] is True and d["deneme"] == 3 and d["durum"] == "kuyrukta" and d["hata_kodu"] == "dosya_bozuk"


def test_bes_basarisizlik_basarisiz_bildirim(mt, monkeypatch):
    _sahte_kaynak(mt, monkeypatch, mt.ks.kaynak.Gecici("ag koptu"))
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    kl = mt.ks.ortak.olay_klasoru(j["tarih"], j["no"])
    for _ in range(5):
        j["sonraki"] = 0
        mo.calistir(j)
    d = json.loads((kl / "kesit_durumu.json").read_text())
    assert d["durum"] == "basarisiz" and j not in mo.isler
    assert any(b["tur"] == "kesit_basarisiz" and b["hata_kodu"] == "ag" for b in mt.bildirimler())
    assert not (kl / ".kesit_gecici").exists()
    assert "kesit" in json.loads((kl / "meta.json").read_text())      # meta özeti


def test_vod_bekleniyor_tekrar_zamani(mt, monkeypatch):
    _sahte_kaynak(mt, monkeypatch, mt.ks.kaynak.VodYok("yok"))
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    mo.calistir(j)
    kl = mt.ks.ortak.olay_klasoru(j["tarih"], j["no"])
    d = json.loads((kl / "kesit_durumu.json").read_text())
    assert d["durum"] == "vod_bekleniyor" and 590 < d["sonraki_deneme"] - time.time() <= 600
    assert j in mo.isler and j["deneme"] == 0 and j["vod_bekle_basi"] > 0 and mo.sec() is None


def test_vod_bekleme_24_saat_sonra_basarisiz(mt, monkeypatch):
    _sahte_kaynak(mt, monkeypatch, mt.ks.kaynak.VodYok("yok"))
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    j["vod_bekle_basi"] = time.time() - 86400 - 5
    mo.calistir(j)
    d = json.loads((mt.ks.ortak.olay_klasoru(j["tarih"], j["no"]) / "kesit_durumu.json").read_text())
    assert d["hata_kodu"] == "vod_yok" and d["deneme"] == 1


def test_canli_yayinda_vod_yok_basarisiz_sayilir(mt, monkeypatch):
    p = mt.ks.kok.root / "data" / "durum"
    p.mkdir(parents=True)
    (p / "yayin_bilgisi.json").write_text(json.dumps({"yayincilar": {"tstyay": {"canli": True}}}))
    _sahte_kaynak(mt, monkeypatch, mt.ks.kaynak.VodYok("yok"))
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    mo.calistir(j)
    assert j["deneme"] == 0 and j in mo.isler and 200 < j["sonraki"] - time.time() <= 245     # hak yakılmaz, 4 dk'da bir beklenir


# ---- doğrulama başarısız → yeniden indir; zincir
def test_dogrulama_basarisiz_bir_kez_yeniden_indirir(mt, monkeypatch):
    cagri = _sahte_kaynak(mt, monkeypatch, None)
    sonuc = iter([None, {"dosyalar": {"kesit.mp4": {}}, "ofset": 0.4, "gercek_kesit": 1.0, "gercek_genis": 1.0}])
    monkeypatch.setattr(mt.Motor, "kes", lambda self, *a: next(sonuc))
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    mo.calistir(j)
    assert len(cagri) == 2
    assert mo.medya_k.qsize() == 1 and j not in mo.isler
    assert json.loads((mt.ks.ortak.olay_klasoru(j["tarih"], j["no"]) / "kesit_durumu.json").read_text())["durum"] == "isleniyor"


def test_dogrulama_iki_kez_basarisiz_dosya_bozuk(mt, monkeypatch):
    cagri = _sahte_kaynak(mt, monkeypatch, None)
    monkeypatch.setattr(mt.Motor, "kes", lambda self, *a: None)
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    mo.calistir(j)
    assert len(cagri) == 2 and mo.medya_k.empty() and j["deneme"] == 1
    d = json.loads((mt.ks.ortak.olay_klasoru(j["tarih"], j["no"]) / "kesit_durumu.json").read_text())
    assert d["hata_kodu"] == "dosya_bozuk"


def test_pencere_ayardan_ve_olaydan_degisir(mt, monkeypatch):
    cagri = _sahte_kaynak(mt, monkeypatch, mt.ks.kaynak.Gecici("x"))
    mo = mt.Motor()
    b = mt.olay()
    j = mo.ekle(b)
    mo.calistir(j)
    t_bas, t_bit = cagri[0].pencere
    assert (round(b["an"] - t_bas), round(t_bit - b["an"])) == (60, 30)       # kaynaktan geniş pencere istenir
    mt.ks.ayar.kaydet(on_pay_sn=30, genis_on_sn=60, genis_son_sn=25)
    j["sonraki"] = 0
    mo.calistir(j)
    assert (round(b["an"] - cagri[1].pencere[0]), round(cagri[1].pencere[1] - b["an"])) == (60, 25)
    p = mo.pencere({"pencere": {"on_pay_sn": 100, "genis_on_sn": 10}}, mt.ks.ayar.oku())
    assert p["on_pay_sn"] == 100 and p["genis_on_sn"] == 100            # geniş asla kesitten kısa olmaz
    p = mo.pencere({"pencere": {"on_pay_sn": -5, "son_pay_sn": 9999, "evil": 1}}, mt.ks.ayar.oku())
    assert p["on_pay_sn"] == 30 and p["son_pay_sn"] == 5 and "evil" not in p   # geçersiz değerler yok sayılır, ayar kalır


def test_zincir_kapak_kesit_isle_ve_bildirim(mt, monkeypatch):
    sira = []
    monkeypatch.setattr("olayani.medya.kapak.kapak_uret", lambda kl: sira.append(("kapak", str(kl))) or {"hata": None})
    monkeypatch.setattr("olayani.medya.kesit_isle", lambda kl, *a, **k: sira.append(("isle", str(kl))) or {"hatalar": []})
    # kapak artık kesit_isle'nin içinde üretilir; motor yalnız kapak yoksa/eskiyse tek yedek çağrı yapar
    _sahte_kaynak(mt, monkeypatch, None)
    monkeypatch.setattr(mt.Motor, "kes", lambda self, *a: {"dosyalar": {"kesit.mp4": {"sure": 35}}, "ofset": 0.2,
                                                            "gercek_kesit": 1.0, "gercek_genis": 1.0})
    mo = mt.Motor()
    j = mo.ekle(mt.olay(puan=8))
    mo.calistir(j)
    assert mo.medya_k.qsize() == 1
    mo.medya_isle(mo.medya_k.get())
    assert [s[0] for s in sira] == ["isle"]          # kesit.mp4 yok → yedek kapak çağrısı da yok
    assert sira[0][1] == j["klasor"]
    kl = mt.ks.ortak.olay_klasoru(j["tarih"], j["no"])
    d = json.loads((kl / "kesit_durumu.json").read_text())
    assert d["durum"] == "hazir" and d["yuzde"] == 100
    h = [b for b in mt.bildirimler() if b["tur"] == "kesit_hazir"]
    assert len(h) == 1 and h[0]["no"] == j["no"] and "hazır" in h[0]["baslik"]
    assert len(mt.masa) == 1 and mt.masa[0][3] == f"{j['tarih']}/{j['no']}"
    assert "kesit" in json.loads((kl / "meta.json").read_text())


def test_zincir_hata_uyari_olarak_kalir_hazir_olur(mt, monkeypatch):
    monkeypatch.setattr("olayani.medya.kapak.kapak_uret", lambda kl: {"hata": "kapak yok"})
    monkeypatch.setattr("olayani.medya.kesit_isle", lambda kl, *a, **k: (_ for _ in ()).throw(RuntimeError("patladı")))
    mo = mt.Motor()
    b = mt.olay()
    (Path(b["klasor"]) / "kesit.mp4").write_bytes(b"x" * 10)        # kesit var, kapak yok → yedek çağrı
    j = mo.ekle(b)
    mo.medya_isle(j)
    d = json.loads((mt.ks.ortak.olay_klasoru(j["tarih"], j["no"]) / "kesit_durumu.json").read_text())
    assert d["durum"] == "hazir" and "kapak yok" in d["hata"] and "patladı" in d["hata"]


def test_kesit_hazir_bildirimi_kapaliysa_masaustu_yok_akis_var(mt, monkeypatch):
    cfg = mt.ks.kok.root / "config.yaml"
    cfg.write_text(cfg.read_text() + "\nbildirim:\n  kesit_hazir: false\n")
    monkeypatch.setattr("olayani.medya.kapak.kapak_uret", lambda kl: {"hata": None})
    monkeypatch.setattr("olayani.medya.kesit_isle", lambda kl, *a, **k: {"hatalar": []})
    mo = mt.Motor()
    mo.medya_isle(mo.ekle(mt.olay()))
    assert mt.masa == [] and any(b["tur"] == "kesit_hazir" for b in mt.bildirimler())


# ---- yayıncı bazında kapalı / otomatik kapalı
def test_tara_yayinci_ve_genel_kapali(mt):
    mt.ks.ayar.kaydet(yayincilar={"tstyay": False, "tstdiger": True})
    mo = mt.Motor()
    a, b = mt.olay("tstyay"), mt.olay("tstdiger")
    mo.tara()
    assert [j["yayinci"] for j in mo.isler] == ["tstdiger"]
    mt.ks.ayar.kaydet(acik=False)
    mo2 = mt.Motor()
    mo2.isler.clear()
    mo2.tara()
    assert mo2.isler == []
    ay = mt.ks.ayar.oku()
    assert not mo2.aday_mi(b, ay) and ay["acik"] is False


def test_tara_eski_ve_kesitli_olay_atlanir(mt):
    mo = mt.Motor()
    eski = mt.olay(saniye_once=3600)
    var = mt.olay()
    (Path_ := __import__("pathlib").Path)(var["klasor"], "kesit.mp4").write_bytes(b"x" * 10)
    mo.tara()
    assert mo.isler == []


def test_tara_elle_konan_kesit_hazir_sayilir(mt):
    mo = mt.Motor()
    b = mt.olay()
    j = mo.ekle(b)
    (__import__("pathlib").Path(b["klasor"]) / "kesit.mp4").write_bytes(b"x" * 10)
    mo.son_tarama = 0
    mo.tara()
    assert j not in mo.isler
    d = json.loads((__import__("pathlib").Path(b["klasor"]) / "kesit_durumu.json").read_text())
    assert d["durum"] == "hazir" and d["kaynak"] == "elle"


def test_olay_akisindan_yeni_olay(mt):
    dr = importlib.import_module("olayani.durum")
    b = mt.olay()
    mo = mt.Motor()
    mo.son_tarama = time.time()                      # klasör taraması devre dışı: yalnız akış
    dr.OLAY_AKISI.parent.mkdir(parents=True, exist_ok=True)
    dr.OLAY_AKISI.write_text("")
    mo.akis_konum = None
    mo.tara()
    with open(dr.OLAY_AKISI, "a") as f:
        f.write(json.dumps({"tur": "olay", "klasor_yolu": b["klasor"]}) + "\n")
    mo.tara()
    assert [j["no"] for j in mo.isler] == [b["no"]]


# ---- izleyici klip eşlemesi
def _klip_log(mt, yayinci, b, kayitlar):
    d = mt.ks.kok.root / "data" / "klip_linkleri" / yayinci
    d.mkdir(parents=True, exist_ok=True)
    g = datetime.fromtimestamp(b["an"], timezone.utc).strftime("%Y-%m-%d")
    (d / f"{g}.jsonl").write_text("\n".join(json.dumps(k) for k in kayitlar) + "\n")


def _z(b, ofs):
    return datetime.fromtimestamp(b["an"] + ofs, timezone.utc).isoformat()


def test_klip_adaylari_kanal_ve_zaman_araligi(mt):
    mo = mt.Motor()
    b = mt.olay(saniye_once=300)
    j = mo.ekle(b)
    _klip_log(mt, "tstyay", b, [
        {"zaman": _z(b, -30), "klip_kanal": "tstyay", "klip_id": "clip_AAAAAAAA01", "nick": "a"},
        {"zaman": _z(b, 120), "klip_kanal": "tstyay", "klip_id": "clip_AAAAAAAA02", "nick": "b"},
        {"zaman": _z(b, 120), "klip_kanal": "tstyay", "klip_id": "clip_AAAAAAAA02", "nick": "b"},      # tekrar
        {"zaman": _z(b, 300), "klip_kanal": "tstyay", "klip_id": "clip_AAAAAAAA03", "nick": "c"},
        {"zaman": _z(b, -90), "klip_kanal": "tstyay", "klip_id": "clip_AAAAAAAA04", "nick": "d"},      # çok erken
        {"zaman": _z(b, 700), "klip_kanal": "tstyay", "klip_id": "clip_AAAAAAAA05", "nick": "e"},      # çok geç
        {"zaman": _z(b, 10), "klip_kanal": "baskasi", "klip_id": "clip_AAAAAAAA06", "nick": "f"},      # başka kanal
        {"zaman": _z(b, 10), "klip_kanal": "tstyay", "klip_id": "../etc", "nick": "g"},                # geçersiz id
    ])
    assert [a["klip_id"] for a in mo.klip_adaylari(j)] == ["clip_AAAAAAAA01", "clip_AAAAAAAA02", "clip_AAAAAAAA03"]


def test_klip_en_fazla_3(mt, monkeypatch):
    mo = mt.Motor()
    b = mt.olay(saniye_once=300)
    j = mo.ekle(b, tur="klip")
    _klip_log(mt, "tstyay", b, [{"zaman": _z(b, 10 * i), "klip_kanal": "tstyay", "klip_id": f"clip_BBBBBBBB0{i}", "nick": "n"}
                                for i in range(1, 6)])
    inen = []

    def klip_indir(slug, kid, hedef):
        inen.append(kid)
        p = __import__("pathlib").Path(str(hedef) + ".mp4")
        p.write_bytes(b"x" * 2000)
        return p
    monkeypatch.setattr(mt.ks.kaynak, "klip_indir", klip_indir)
    monkeypatch.setattr(mt.Motor, "klip_bilgi", lambda self, f, kd, n: {"sure_sn": 5, "cozunurluk": "1x1", "boyut_bayt": 2000, "kucuk_resim_yol": ""})
    sonuc = {"bayt": 0}
    mo.klip_isi(j, sonuc)
    kayit = json.loads((__import__("pathlib").Path(b["klasor"]) / "klipler" / "klipler.json").read_text())
    assert len(inen) == 3 and sum(1 for k in kayit if k["durum"] == "hazir") == 3
    assert kayit[0]["kick_url"] == "https://kick.com/tstyay/clips/clip_BBBBBBBB01" and j not in mo.isler
    mo.klip_isi(j, {"bayt": 0})
    assert len(inen) == 3                                              # ikinci çalışmada yeni indirme yok


def test_klip_kapali_ayar_indirmez(mt, monkeypatch):
    mt.ks.ayar.kaydet(izleyici_klipleri=False)
    mo = mt.Motor()
    b = mt.olay()
    j = mo.ekle(b, tur="klip")
    monkeypatch.setattr(mt.ks.kaynak, "klip_indir", lambda *a: pytest.fail("indirmemeli"))
    mo.klip_isi(j, {"bayt": 0})
    assert j not in mo.isler
    assert mo.klip_ekle(mo.ekle(mt.olay())) is None


def test_klip_engel_motora_yayilir(mt, monkeypatch):
    mo = mt.Motor()
    b = mt.olay(saniye_once=300)
    j = mo.ekle(b, tur="klip")
    _klip_log(mt, "tstyay", b, [{"zaman": _z(b, 10), "klip_kanal": "tstyay", "klip_id": "clip_CCCCCCCC01", "nick": "n"}])
    def patla(*a):
        raise mt.ks.kaynak.Engel("403")
    monkeypatch.setattr(mt.ks.kaynak, "klip_indir", patla)
    mo.calistir(j)
    assert mo.ardisik_engel == 1


# ---- eski geniş silme
def test_eski_genis_sil_sadece_kesit_genis(mt):
    ks = mt.ks
    eski = ks.ortak.CIKTI / "2020-01-01" / "001_tstyay_00-00-01_puan5"
    yeni = ks.ortak.CIKTI / datetime.now(ks.ortak.TR).strftime("%Y-%m-%d") / "002_tstyay_00-00-01_puan5"
    for k in (eski, yeni):
        (k / "klipler").mkdir(parents=True)
        for ad in ("kesit.mp4", "kesit_genis.mp4", "kapak.jpg", "chat_tam.pdf", "meta.json", "klipler/izleyici_01.mp4"):
            (k / ad).write_bytes(b"x" * 100)
    disarda = ks.kok.root / "disarda.mp4"
    disarda.write_bytes(b"x" * 100)
    eski2 = ks.ortak.CIKTI / "2020-01-02" / "003_tstyay_00-00-01_puan5"
    eski2.mkdir(parents=True)
    (eski2 / "kesit_genis.mp4").symlink_to(disarda)
    once = sorted(str(p) for p in ks.kok.root.rglob("*"))
    r = mt.api.eski_genis_sil(30, onay=False)
    assert r["silinen"] == 1 and r["bayt"] == 100
    assert sorted(str(p) for p in ks.kok.root.rglob("*")) == once            # onay=False: dokunmaz
    r = mt.api.eski_genis_sil(30, onay=True)
    assert r == {"silinen": 1, "bayt": 100}
    assert not (eski / "kesit_genis.mp4").exists() and disarda.exists()
    kalan = sorted(p.name for p in eski.rglob("*") if p.is_file())
    assert kalan == sorted(["kesit.mp4", "kapak.jpg", "chat_tam.pdf", "meta.json", "izleyici_01.mp4"])
    assert (yeni / "kesit_genis.mp4").exists()                              # yeni olaya dokunmaz


def test_disk_kullanimi_sembolik_bagi_saymaz(mt):
    ks = mt.ks
    d = ks.ortak.CIKTI / "2020-01-02" / "003_tstyay_00-00-01_puan5"
    d.mkdir(parents=True)
    dis = ks.kok.root / "disarda.mp4"
    dis.write_bytes(b"x" * 100)
    (d / "kesit_genis.mp4").symlink_to(dis)
    du = mt.api.disk_kullanimi(30)
    assert du["eski_genis_sayisi"] == 0 and du["genis_bayt"] == 0


# ---- API: kesit_al
def test_api_kesit_al_komut_ve_nedenler(mt):
    b = mt.olay()
    r = mt.api.kesit_al(b["tarih"], b["no"])
    assert r.girdi is True and r.reddedildi_nedeni == ""
    c = [json.loads(p.read_text()) for p in mt.ks.ortak.KOMUTLAR.glob("*.json")]
    assert c[0]["komut"] == "al" and c[0]["no"] == b["no"] and c[0]["yeniden"] is False
    mt.ks.ortak.yaz(mt.ks.ortak.MOTOR_DURUM, {"durum": "duraklatildi", "yazildi": time.time()})
    assert mt.api.kesit_al(b["tarih"], b["no"]).reddedildi_nedeni == "duraklatildi"
    mt.ks.ortak.yaz(mt.ks.ortak.MOTOR_DURUM, {"durum": "bekliyor_engel", "yazildi": time.time()})
    assert mt.api.kesit_al(b["tarih"], b["no"]).reddedildi_nedeni == "engel"
    mt.ks.ortak.yaz(mt.ks.ortak.MOTOR_DURUM, {"durum": "calisiyor", "saat_kullanim": 20, "saat_sinir": 20})
    r = mt.api.kesit_al(b["tarih"], b["no"])
    assert r.reddedildi_nedeni == "saatlik_sinir" and r.girdi is False
    (__import__("pathlib").Path(b["klasor"]) / "kesit.mp4").write_bytes(b"x")
    assert mt.api.kesit_al(b["tarih"], b["no"]).reddedildi_nedeni == "zaten_var"


def test_api_kesit_al_gecersiz_pencere_ve_yol(mt):
    b = mt.olay()
    with pytest.raises(Exception):
        mt.api.kesit_al(b["tarih"], b["no"], on_pay_sn=1)
    with pytest.raises(Exception):
        mt.api.kesit_al("../../etc", 1)


def test_motor_durumu_kapali_surec_yok(mt):
    d = mt.api.motor_durumu()
    assert d.durum == "kapali"
    mt.ks.ortak.yaz(mt.ks.ortak.MOTOR_DURUM, {"durum": "iniyor", "yazildi": time.time() - 100})
    assert mt.api.motor_durumu().durum == "kapali"                           # bayat durum dosyası


# ---- güvenlik
def test_olay_klasoru_disi_kesit_reddedilir(mt, tmp_path):
    mo = mt.Motor()
    b = mt.olay()
    j = mo.ekle(b)
    j["klasor"] = str(tmp_path / "baska")
    (tmp_path / "baska").mkdir()
    with pytest.raises(mt.ks.kaynak.Gecici):
        mo.kesit_isi(j, {"bayt": 0})
    assert not list((tmp_path / "baska").iterdir())


def test_ytdlp_ve_klip_girdi_dogrulama_subprocess_cagrilmaz(ks, monkeypatch, tmp_path):
    cagri = []
    monkeypatch.setattr("olayani.kesit.kaynak.subprocess.run", lambda *a, **k: cagri.append((a, k)))
    k = ks.kaynak
    for kotu in (("https://evil.com/v", "720p60"), ("https://stream.kick.com/v", "720p;rm -rf"), ("http://kick.com/v", "720p")):
        with pytest.raises(k.Gecici):
            k.ytdlp_bolum(kotu[0], kotu[1], 0, 10, tmp_path / "y")
    for slug, kid in (("../x", "clip_AAAAAAAA01"), ("a", "clip_x"), ("a b", "clip_AAAAAAAA01"), ("a", "clip_AAAAAAAA01; ls")):
        with pytest.raises(k.Gecici):
            k.klip_indir(slug, kid, tmp_path / "k")
    assert cagri == []


class _SahtePopen:
    """subprocess.Popen taklidi: ilk communicate(timeout) TimeoutExpired fırlatabilir."""
    kayit = []
    zaman_asimi = False

    def __init__(self, kmt, **kw):
        _SahtePopen.kayit.append((kmt, kw))
        self.pid, self.returncode, self.n = 4242, 1, 0

    def communicate(self, timeout=None):
        self.n += 1
        if _SahtePopen.zaman_asimi and self.n == 1:
            import subprocess
            raise subprocess.TimeoutExpired("x", timeout)
        return "", "HTTP Error 403"


@pytest.mark.skipif(os.name == "nt", reason="POSIX'e özgü")
def test_subprocess_liste_ve_shell_yok(ks, monkeypatch, tmp_path):
    _SahtePopen.kayit, _SahtePopen.zaman_asimi = [], False
    monkeypatch.setattr("olayani.kesit.kaynak.subprocess.Popen", _SahtePopen)
    with pytest.raises(ks.kaynak.Engel):
        ks.kaynak.ytdlp_bolum("https://kick.com/video/abc", "720p60", 5, 50, tmp_path / "y")
    with pytest.raises(ks.kaynak.Engel):
        ks.kaynak.klip_indir("tstyay", "clip_AAAAAAAA01", tmp_path / "k")
    assert len(_SahtePopen.kayit) == 2
    for kmt, kw in _SahtePopen.kayit:
        assert isinstance(kmt, list) and not kw.get("shell") and kw.get("start_new_session") is True
        assert all(isinstance(x, str) for x in kmt)


@pytest.mark.skipif(os.name == "nt", reason="POSIX'e özgü")
def test_zaman_asiminda_surec_grubu_oldurulur(ks, monkeypatch):
    import signal
    _SahtePopen.kayit, _SahtePopen.zaman_asimi = [], True
    oldur = []
    monkeypatch.setattr("olayani.kesit.kaynak.subprocess.Popen", _SahtePopen)
    monkeypatch.setattr("olayani.kesit.kaynak.os.killpg", lambda pid, sig: oldur.append((pid, sig)))
    import subprocess
    with pytest.raises(subprocess.TimeoutExpired):
        ks.kaynak._calistir(["yt-dlp", "x"], 1)
    assert oldur == [(4242, signal.SIGKILL)]


def test_kaynak_kodunda_shell_true_yok():
    import pathlib, re
    kok = pathlib.Path(__file__).resolve().parent.parent / "olayani"
    for p in list((kok / "kesit").glob("*.py")) + [kok / "kesit_servisi.py"]:
        t = p.read_text(encoding="utf-8")
        assert not re.search(r"shell\s*=\s*True|os\.system\(|os\.popen\(", t), p
        assert "yt-dlp" not in re.findall(r'subprocess\.\w+\(\s*f?"[^"]*"', t)


def test_kesim_yolu_olay_klasorunde(mt, monkeypatch):
    """kes(): ürettiği dosya yolları olay klasörü içinde (kesit.yeni.mp4 → kesit.mp4)."""
    mo = mt.Motor()
    b = mt.olay()
    j = mo.ekle(b)
    j["yeniden"] = False
    gorulen = []
    from olayani.medya import kesim

    def sahte(ts, pdt, hedef, hassas=False):
        gorulen.extend(h[0] for h in hedef)
        return [{"yol": str(h[0]), "hata": "yok", "sure": 0, "gercek_bas": 0} for h in hedef]
    monkeypatch.setattr(kesim, "segmentlerden_kes", sahte)
    assert mo.kes(j, __import__("pathlib").Path(b["klasor"]), ["a.ts"], 0.0, mo.pencere(j, mt.ks.ayar.oku()), False) is None
    assert gorulen and all(mt.ks.ortak.yol_icinde(g, b["klasor"]) for g in gorulen)
