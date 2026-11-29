"""Canlı önizleme servisi (olayani/onizleme.py): ağ yok. Vekil testlerinde 127.0.0.1 sahte 'proxy' kullanılır; kare/playlist
yanıtları taklit; sahte mod ağsız. Her şey geçici kökte (kok fixture'ı): gerçek data/ ve output/'a yazılmaz."""
import importlib
import json
import socket
import threading
import time
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.filterwarnings("ignore")


@pytest.fixture
def oz(kok):
    m = importlib.import_module("olayani.onizleme")
    assert str(m.KULLANIM_DOSYASI).startswith(str(kok.root)) and str(m.KARE_KLASORU).startswith(str(kok.root))
    m.durdur()
    yield m
    m.durdur()


@pytest.fixture
def y(oz, kok):
    """İş parçacıksız Yonetici (geçici kare/kullanım yolları), tekil olarak kaydedilir."""
    yon = oz.Yonetici(sahte=False, kare_klasoru=kok.root / "kare", kullanim_yolu=kok.root / "data" / "onizleme_kullanim.json")
    yon.ayar = {**oz.VARSAYILAN, "detay_video": False}
    oz._y = yon
    yield yon
    oz._y = None


# ----------------------------------------------------------------------------- ayar
@pytest.mark.parametrize("v", [4, 6, 10, 15, 60])
def test_siklik_gecerli(oz, v):
    assert oz.ayar_dogrula({"kart_sikligi_sn": v}) == ({**oz.VARSAYILAN, "kart_sikligi_sn": v}, {})


@pytest.mark.parametrize("v", [5, 0, 30, -6, "6", 6.0, True, None])
def test_siklik_gecersiz(oz, v):
    temiz, h = oz.ayar_dogrula({"kart_sikligi_sn": v})
    assert "kart_sikligi_sn" in h and temiz["kart_sikligi_sn"] == 6


def test_ayar_varsayilan_ve_alanlar(oz):
    assert oz.VARSAYILAN == {"kart_sikligi_sn": 6, "detay_video": True, "kapali": False, "gunluk_sinir_mb": None, "bekci_mb": 1024}
    assert oz.ayar_dogrula({}) == (oz.VARSAYILAN, {})
    assert oz.ayar_oku() == oz.VARSAYILAN
    for a in ("detay_video", "kapali"):
        assert oz.ayar_dogrula({a: False})[1] == {} and a in oz.ayar_dogrula({a: "evet"})[1] and a in oz.ayar_dogrula({a: 1})[1]
    assert "eski_ad" in oz.ayar_dogrula({"eski_ad": 1})[1]


@pytest.mark.parametrize("v,ok,sonuc", [(None, True, None), (0, True, None), (10, True, 10), (500.5, True, 500.5), (100000, True, 100000),
                                        (9, False, None), (100001, False, None), (-5, False, None), (True, False, None), ("50", False, None)])
def test_gunluk_sinir(oz, v, ok, sonuc):
    temiz, h = oz.ayar_dogrula({"gunluk_sinir_mb": v})
    assert (h == {}) is ok
    if ok:
        assert temiz["gunluk_sinir_mb"] == sonuc


def test_ayar_kaydet_okur_olay_ve_gecersiz(oz, kok):
    from olayani.servis import AyarHatasi
    i0 = oz.olaylari_al(0)[1]
    r = oz.ayar_kaydet(kart_sikligi_sn=15, gunluk_sinir_mb=250)
    assert r["kaydedildi"] and set(r["degisenler"]) == {"kart_sikligi_sn", "gunluk_sinir_mb"}
    assert oz.ayar_oku()["kart_sikligi_sn"] == 15 and oz.ayar_oku()["gunluk_sinir_mb"] == 250
    assert "eşik yorumu korunmalı" in (kok.root / "config.yaml").read_text(encoding="utf-8")        # yorumlar korunur
    olaylar, _ = oz.olaylari_al(i0)
    assert [o["tur"] for o in olaylar] == ["ayar_degisti"]
    assert oz.ayar_kaydet(kart_sikligi_sn=15)["degisenler"] == []                                 # aynı değer: olay yok
    once = (kok.root / "config.yaml").read_text(encoding="utf-8")
    with pytest.raises(AyarHatasi) as e:
        oz.ayar_kaydet(kart_sikligi_sn=7)
    assert "kart_sikligi_sn" in e.value.hatalar
    assert (kok.root / "config.yaml").read_text(encoding="utf-8") == once
    assert oz.ayar_kaydet(gunluk_sinir_mb=None)["ayar"]["gunluk_sinir_mb"] is None


def test_bozuk_ayar_degeri_okunurken_varsayilana_doner(oz, kok):
    cfg = kok.root / "config.yaml"
    cfg.write_text(cfg.read_text() + "\nonizleme:\n  kart_sikligi_sn: 7\n  detay_video: false\n", encoding="utf-8")
    a = oz.ayar_oku()
    assert a["kart_sikligi_sn"] == 6 and a["detay_video"] is False


def test_servis_sarmalayicilari(kok):
    sv = kok.sv
    assert sv.onizleme_ayar_dogrula({"kart_sikligi_sn": 4})[1] == {} and sv.onizleme_ayar_oku()["kart_sikligi_sn"] == 6
    assert sv.onizleme_bayt_bildir("tstyay", 1000) is False
    assert sv.onizleme_ayar_kaydet(detay_video=False)["ayar"]["detay_video"] is False


# ----------------------------------------------------------------------------- tahmin
def test_tahmin(y, oz):
    t = y and oz.tahmin(4)
    assert t == {"kart_mb_saat": round(4 * 600 * 38000 / 1e6, 1), "detay_mb_saat": 324.0, "sinirla_kalan_sn": 0}
    assert oz.tahmin(4, kart_sn=60)["kart_mb_saat"] == round(4 * 60 * 38000 / 1e6, 1)
    assert oz.tahmin(0)["kart_mb_saat"] == 0 and oz.tahmin(-3)["kart_mb_saat"] == 0
    y.sayac.sinir_bayt = 1_000_000_000
    k = oz.tahmin(4)
    hiz = (k["kart_mb_saat"] + 324.0) / 3600 * 1e6
    assert k["sinirla_kalan_sn"] == int(1e9 / hiz)
    y.sayac.kart = 2_000_000_000                                 # sınır aşılmış → kalan 0
    assert oz.tahmin(4)["sinirla_kalan_sn"] == 0


def test_tahmin_olculen_ortalamayi_kullanir(y, oz):
    k = y.kanal("tstyay")
    k.kart_bayt.extend([100_000] * 5)
    assert oz.tahmin(1)["kart_mb_saat"] == round(600 * 100_000 / 1e6, 1)


def test_servis_tahmin(kok):
    assert kok.sv.onizleme_tahmin(2)["detay_mb_saat"] == 324.0


# ----------------------------------------------------------------------------- sayaç
def test_tr_tarih_gece_yarisi(oz):
    t = datetime(2026, 11, 24, 20, 59, 59, tzinfo=timezone.utc).timestamp()        # 23:59:59 TR
    assert oz.tr_tarih(t) == "2026-11-24" and oz.tr_tarih(t + 1) == "2026-11-25"


def test_sayac_toplar_kalici_ve_gece_sifirlanir(oz, kok, monkeypatch):
    yol = kok.root / "data" / "onizleme_kullanim.json"
    monkeypatch.setattr(oz, "tr_tarih", lambda t=None: "2026-11-24")
    s = oz.KullanimSayaci(yol)
    s.ekle("kart", 1000)
    s.ekle("video", 500)
    s.ekle("kart", 0)
    s.ekle("kart", -5)
    o = s.ozet()
    assert (o["bugun_bayt"], o["bugun_kart_bayt"], o["bugun_video_bayt"]) == (1500, 1000, 500) and o["tarih"] == "2026-11-24"
    assert o["bugun_mb"] == 0.0 and o["gunluk_sinir_bayt"] == 0 and o["doldu"] is False
    s.bitir()
    d = json.loads(yol.read_text())
    assert d["kart_bayt"] == 1000 and d["video_bayt"] == 500 and d["tarih"] == "2026-11-24"
    s2 = oz.KullanimSayaci(yol)                                   # yeniden açılışta aynı gün: devam
    assert s2.ozet()["bugun_bayt"] == 1500
    monkeypatch.setattr(oz, "tr_tarih", lambda t=None: "2026-11-25")      # TR 00:00
    assert s2.ozet()["bugun_bayt"] == 0 and s2.ozet()["tarih"] == "2026-11-25"
    assert s2.gecmis["2026-11-24"] == {"kart_bayt": 1000, "video_bayt": 500}
    s3 = oz.KullanimSayaci(yol)                                   # yeni gün dosyası: bugün 0, geçmiş korunur
    assert s3.ozet()["bugun_bayt"] == 0 and "2026-11-24" in s3.gecmis


def test_sayac_bozuk_dosya_sorun_cikarmaz(oz, kok):
    yol = kok.root / "data" / "onizleme_kullanim.json"
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text("{bozuk")
    assert oz.KullanimSayaci(yol).ozet()["bugun_bayt"] == 0


def test_sinir_dolunca_olay_bir_kez_ve_kart_video_durur(y, oz):
    oz.ayar_kaydet(gunluk_sinir_mb=10)                     # 10 MB: sınır ayardan gelir (döngü ayarı yeniler)
    s = y.sayac
    assert s.sinir_bayt == 10_000_000
    i0 = oz.olaylari_al(0)[1]
    s.ekle("kart", 6_000_000)
    assert not s.doldu() and y.durum("tstdiger")["durum"] != "sinir_doldu"
    s.ekle("video", 5_000_000)
    s.ekle("video", 500)
    assert s.doldu() and s.ozet()["doldu"] and s.ozet()["durdu"]
    assert [o["tur"] for o in oz.olaylari_al(i0)[0]].count("sinir_doldu") == 1        # günde 1
    assert y.durum("tstdiger")["durum"] == "sinir_doldu"
    y.ayar = {**y.ayar, "detay_video": True}
    with pytest.raises(RuntimeError, match="sınırı doldu"):
        oz.adresi("tstdiger")
    y.sahte = True                                         # kart döngüsü: yeni kare çekilmez
    _dongu_calistir(y, 0.5)
    assert not y.kare_yolu("tstyay").exists()


def test_sinir_ayardan_gelir(y, oz, kok):
    oz.ayar_kaydet(gunluk_sinir_mb=100)
    assert oz.kullanim()["gunluk_sinir_bayt"] == 100_000_000 and oz.kullanim()["sinir_mb"] == 100.0
    oz.ayar_kaydet(gunluk_sinir_mb=None)
    assert oz.kullanim()["gunluk_sinir_bayt"] == 0


# ----------------------------------------------------------------------------- vekil
class SahteProxy:
    """Hedefe CONNECT'i kabul eden, N bayt gönderen yerel 'proxy'."""

    def __init__(self, bayt=5000):
        self.s = socket.socket()
        self.s.bind(("127.0.0.1", 0))
        self.s.listen(8)
        self.port = self.s.getsockname()[1]
        self.bayt, self.istekler = bayt, []
        threading.Thread(target=self._dongu, daemon=True).start()

    def _dongu(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            threading.Thread(target=self._is, args=(c,), daemon=True).start()

    def _is(self, c):
        try:
            buf = b""
            while b"\r\n\r\n" not in buf:
                d = c.recv(4096)
                if not d:
                    return
                buf += d
            self.istekler.append(buf.split(b"\r\n", 1)[0].decode())
            c.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            time.sleep(0.05)
            for _ in range(self.bayt // 1000):
                c.sendall(b"x" * 1000)
            c.shutdown(socket.SHUT_WR)
            time.sleep(0.3)
        except OSError:
            pass
        finally:
            c.close()

    def kapat(self):
        self.s.close()


def _proxy_ayarla(kok, proxy_kullan=True, proxy=""):
    import re
    cfg = kok.root / "config.yaml"
    yeni = f'ag:\n  proxy_kullan: {str(proxy_kullan).lower()}\n  proxy_otomatik: false\n  proxy: "{proxy}"\n\n'
    cfg.write_text(re.sub(r"(?s)ag:\n.*?\n\n", lambda m: yeni, cfg.read_text(encoding="utf-8"), count=1), encoding="utf-8")


def _bos_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _connect(vekil, hedef, oku=True):
    c = socket.socket()
    c.settimeout(5)
    c.connect(("127.0.0.1", vekil.port))
    c.sendall(f"CONNECT {hedef} HTTP/1.1\r\nHost: {hedef}\r\n\r\n".encode())
    veri = b""
    try:
        while True:
            d = c.recv(65536)
            if not d:
                break
            veri += d
            if not oku and b"\r\n\r\n" in veri:
                break
    except OSError:
        pass
    c.close()
    return veri


@pytest.fixture
def vekil(oz, kok):
    sayac = oz.KullanimSayaci(kok.root / "data" / "vk.json")
    v = oz.Vekil("kart", sayac)
    v.baslat()
    p = SahteProxy(5000)
    _proxy_ayarla(kok, True, f"http://127.0.0.1:{p.port}")
    yield SimpleNamespace(v=v, sayac=sayac, proxy=p)
    v.durdur()
    p.kapat()


def test_vekil_izinli_alan_baytlar_sayilir(vekil):
    r = _connect(vekil.v, "kick.com:443")
    assert r.startswith(b"HTTP/1.1 200")
    assert vekil.proxy.istekler == ["CONNECT kick.com:443 HTTP/1.1"]
    time.sleep(0.2)
    assert vekil.sayac.kart == 5000 and vekil.sayac.video == 0
    r = _connect(vekil.v, "a.playlist.live-video.net:443")      # alt alan da izinli
    assert r.startswith(b"HTTP/1.1 200") and vekil.proxy.istekler[-1].startswith("CONNECT a.playlist.live-video.net:443")


@pytest.mark.parametrize("hedef", ["evil.com:443", "kick.com.evil.com:443", "notkick.com:443", "kick.com:8080", "kick.com:80",
                                   "127.0.0.1:443", "live-video.net:443"])
def test_vekil_izin_disi_403(vekil, hedef):
    assert _connect(vekil.v, hedef).startswith(b"HTTP/1.1 403")
    assert vekil.proxy.istekler == [] and vekil.sayac.kart == 0


def test_vekil_connect_disi_yontem_405(vekil):
    c = socket.create_connection(("127.0.0.1", vekil.v.port), timeout=5)
    c.sendall(b"GET http://kick.com/ HTTP/1.1\r\nHost: kick.com\r\n\r\n")
    assert c.recv(100).startswith(b"HTTP/1.1 405")
    c.close()


def test_vekil_proxy_reddederse_502(vekil, kok):
    _proxy_ayarla(kok, True, f"http://127.0.0.1:{_bos_port()}")       # proxy portu kapalı
    r = _connect(vekil.v, "kick.com:443")
    assert r == b"" or not r.startswith(b"HTTP/1.1 200")


def test_vekil_sinirda_503_ve_ortada_keser(vekil):
    vekil.sayac.sinir_bayt = 100
    vekil.sayac.kart = 100
    assert _connect(vekil.v, "kick.com:443").startswith(b"HTTP/1.1 503")
    assert vekil.proxy.istekler == []
    vekil.sayac.kart, vekil.sayac.sinir_bayt = 0, 2500           # akış sırasında dolar
    r = _connect(vekil.v, "kick.com:443")
    assert vekil.sayac.doldu() and len(r) < 5000 + 40


def test_vekil_durdurunca_kapanir(oz, kok):
    s = oz.KullanimSayaci(kok.root / "data" / "vk2.json")
    v = oz.Vekil("video", s)
    adres = v.baslat()
    assert adres.startswith("http://127.0.0.1:") and v.baslat() == adres
    v.durdur()
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", int(adres.rsplit(":", 1)[1])), timeout=1)


# ----------------------------------------------------------------------------- kart karesi
class Yanit:
    def __init__(self, kod=200, metin="", veri=b"", chunk=16384):
        self.status_code, self.text, self.veri, self.chunk, self.headers = kod, metin, veri, chunk, {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.veri), n):
            yield self.veri[i:i + n]

    def close(self):
        pass


PL = ("#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:10\n#EXT-X-NET-LIVE-VIDEO-ELAPSED-SECS:100\n"
      "#EXT-X-PROGRAM-DATE-TIME:2026-11-25T10:00:00Z\n#EXTINF:2.000,\nhttps://playlist.live-video.net/s10.ts\n"
      "#EXTINF:2.000,\nhttps://playlist.live-video.net/s11.ts\n#EXT-X-PREFETCH:https://playlist.live-video.net/s12.ts\n")


def _kare_kur(y, monkeypatch, ts_yanitlari, jpeg):
    cagri = []
    k = y.kanal("tstyay")
    monkeypatch.setattr(y, "_cikar", lambda kk, v: setattr(kk, "url160", "https://playlist.live-video.net/160.m3u8")
                        or setattr(kk, "url360", "https://playlist.live-video.net/360.m3u8") or setattr(kk, "alinma", time.time()))
    ts = list(ts_yanitlari)

    def _al(vekil, url, kk, **kw):
        cagri.append((url, (kw.get("headers") or {}).get("Range")))
        if url.endswith(".m3u8"):
            return Yanit(200, PL)
        return ts.pop(0) if len(ts) > 1 else ts[0]
    monkeypatch.setattr(y, "_al", _al)
    girdi = []

    def _jpeg(veri):
        girdi.append(len(veri))
        return jpeg(len(girdi), veri)
    monkeypatch.setattr(type(y), "_jpeg", staticmethod(_jpeg))
    return k, cagri, girdi


JPG = b"\xff\xd8" + b"j" * 2000


def test_kare_range_24kb_206_ile(y, monkeypatch):
    k, cagri, girdi = _kare_kur(y, monkeypatch, [Yanit(206, veri=b"t" * 100_000)], lambda n, v: JPG)
    yol = y.kare_al(k)
    assert yol.read_bytes() == JPG and yol == y.kare_yolu("tstyay")
    assert cagri[-1] == ("https://playlist.live-video.net/s11.ts", "bytes=0-24575")      # son TAMAMLANMIŞ parça, prefetch değil
    assert 24576 <= girdi[0] <= 24576 + 16384 and len(girdi) == 1


def test_kare_206_gelmezse_tam_parca(y, monkeypatch):
    k, cagri, girdi = _kare_kur(y, monkeypatch, [Yanit(200, veri=b"t" * 900_000)], lambda n, v: JPG)
    y.kare_al(k)
    assert girdi[0] >= 400_000 and girdi[0] < 400_000 + 16384       # tüm parça (üst sınır KART_TAM_MAX), Range yok sayıldı


def test_kare_bozuksa_buyuk_aralikla_yeniden_dener(y, monkeypatch):
    k, cagri, girdi = _kare_kur(y, monkeypatch, [Yanit(206, veri=b"t" * 200_000)], lambda n, v: None if n == 1 else JPG)
    y.kare_al(k)
    assert [c[1] for c in cagri if c[0].endswith(".ts")] == ["bytes=0-24575", "bytes=0-65535"]


def test_kare_hep_bozuksa_reddedilir_dosya_yazilmaz(y, monkeypatch):
    k, cagri, girdi = _kare_kur(y, monkeypatch, [Yanit(206, veri=b"t" * 500_000)], lambda n, v: None)
    with pytest.raises(RuntimeError, match="çözülemedi"):
        y.kare_al(k)
    assert len(girdi) == 3 and not y.kare_yolu("tstyay").exists()
    assert [c[1] for c in cagri if c[0].endswith(".ts")] == ["bytes=0-24575", "bytes=0-65535", None]


def test_kare_playlist_bos_ya_da_160p_yok(y, monkeypatch):
    k, *_ = _kare_kur(y, monkeypatch, [Yanit(206, veri=b"t")], lambda n, v: JPG)
    monkeypatch.setattr(y, "_al", lambda *a, **kw: Yanit(200, "#EXTM3U\n"))
    with pytest.raises(RuntimeError, match="Playlist boş"):
        y.kare_al(k)
    monkeypatch.setattr(y, "_cikar", lambda kk, v: setattr(kk, "url160", "") or setattr(kk, "url360", "u") or setattr(kk, "alinma", time.time()))
    k2 = y.kanal("tstdiger")
    with pytest.raises(RuntimeError, match="160p"):
        y.kare_al(k2)


def test_kare_yer_tutucu_bozuk_veri_gercek_ffmpeg_reddeder(oz):
    assert oz.Yonetici._jpeg(b"bu bir mpegts degil" * 100) is None


def test_izin_disi_adres_cekilmez(y):
    with pytest.raises(ValueError):
        y._al(y.kart_vekil, "https://evil.com/x.ts", y.kanal("tstyay"))
    with pytest.raises(ValueError):
        y._al(y.kart_vekil, "http://kick.com/x", y.kanal("tstyay"))


def _dongu_calistir(y, sn):
    """Kart döngüsünü sn saniye çalıştırır (sahte mod: ağsız)."""
    y._dur.clear()
    t = threading.Thread(target=y._kart_dongusu, daemon=True)
    t.start()
    time.sleep(sn)
    y._dur.set()
    t.join(5)


def test_kart_yalniz_canlida(y, oz):
    y.sahte, y.sahte_canli = True, {"tstdiger"}
    _dongu_calistir(y, 0.6)
    assert y.kare_yolu("tstdiger").exists() and not y.kare_yolu("tstyay").exists()
    assert y.durum("tstyay")["durum"] == "cevrimdisi"


def test_kart_detay_acik_kanalda_durur(y, oz):
    y.sahte = True
    y.ayar = {**y.ayar, "detay_video": True}
    y.detay_kanal = "tstyay"
    _dongu_calistir(y, 0.6)
    assert y.kare_yolu("tstdiger").exists() and not y.kare_yolu("tstyay").exists()
    y.detay_kanal = ""


def test_kart_detay_video_kapaliysa_kart_surer(y, oz):
    y.sahte = True
    oz.ayar_kaydet(detay_video=False)
    y.detay_kanal = "tstyay"                       # detay_video kapalı → o kanalın kartı durmaz
    _dongu_calistir(y, 0.6)
    assert y.kare_yolu("tstyay").exists()
    assert y.durum("tstyay")["durum"] == "detay_kapali"


def test_kart_kapali_ve_kesit_inerken_cekilmez(y, oz, monkeypatch):
    y.sahte = True
    y.ayar = {**y.ayar, "kapali": True}
    monkeypatch.setattr(y, "_ayar_yenile", lambda zorla=False: None)
    _dongu_calistir(y, 0.4)
    assert not y.kare_yolu("tstyay").exists() and y.durum("tstyay")["durum"] == "kapali"
    y.ayar = {**y.ayar, "kapali": False}
    y._kesit_t = (time.time() + 100, True)
    assert y.kesit_iniyor() is True and y.durum("tstyay")["kesit_iniyor"] is True
    _dongu_calistir(y, 0.4)
    assert not y.kare_yolu("tstyay").exists()


def test_kart_gorunmezken_60sn_ve_aralik(y, oz):
    assert y.kart_araligi() == 6
    oz.gorunur(False)
    assert y.kart_araligi() == 60 and y.durum("tstyay")["kart_aralik_sn"] == 60
    oz.gorunur(True)
    y.ayar = {**y.ayar, "kart_sikligi_sn": 15}
    assert y.kart_araligi() == 15
    y.sahte = True
    y.gorunur = False                       # ilk kare hemen, ikinci kare 60 sn dolmadan YOK
    _dongu_calistir(y, 0.4)
    ilk = y.kare_yolu("tstyay").stat().st_mtime_ns
    y.kanal("tstyay").kart_deneme = time.time() - 30
    _dongu_calistir(y, 0.4)
    assert y.kare_yolu("tstyay").stat().st_mtime_ns == ilk


def test_kart_hata_geri_cekilme_ve_engel(y, oz, monkeypatch):
    k = y.kanal("tstyay")
    y.sahte = True
    y.sahte_canli = {"tstyay"}
    y._hata_yaz(k, oz._Engel("Kick 429 verdi"), True)
    assert k.engel_bitis > time.time() + 1700 and y.durum("tstyay")["durum"] == "hata"
    _dongu_calistir(y, 0.4)
    assert not y.kare_yolu("tstyay").exists()                    # 30 dk geri çekilme: kare yok


# ----------------------------------------------------------------------------- konum
def _konum_ham(y, geride, slug="tstyay", fark=1_700_000_000.0):
    k = y.kanal(slug)
    k.pts_pdt_farki = fark
    return y.konum(slug, time.time() - geride - fark)


def test_konum_gecerli_ve_atlama_esigi(y):
    r = _konum_ham(y, 6.0)
    assert r["gecerli"] and r["canli_geride_sn"] == pytest.approx(6.0, abs=0.3) and r["atla"] is False
    r = _konum_ham(y, 3.0)                                       # en düşük gecikme 3 oldu
    assert r["en_dusuk_geride_sn"] == pytest.approx(3.0, abs=0.3) and r["atla"] is False
    assert _konum_ham(y, 6.5)["atla"] is False                   # 3 + 4 = 7 altında
    assert _konum_ham(y, 7.5)["atla"] is True                    # 3 + 4 aşıldı
    assert _konum_ham(y, 2.0)["en_dusuk_geride_sn"] == pytest.approx(2.0, abs=0.3)
    assert _konum_ham(y, 5.5)["atla"] is False and _konum_ham(y, 6.5)["atla"] is True      # eşik = yeni en düşük + 4


def test_konum_aralik_disi_gecersiz(y):
    for g in (200.0, 181.0, -5.0):
        r = _konum_ham(y, g)
        assert r["gecerli"] is False and r["atla"] is False and r["canli_geride_sn"] == 0.0
    assert y.kanal("tstyay").en_dusuk is None                   # geçersiz konum en düşük gecikmeyi bozmaz
    assert y.konum("tstyay", None)["gecerli"] is False
    assert y.konum("tstdiger", 12.0)["gecerli"] is False         # eşleme (pts_pdt_farki) hiç yok


def test_konum_sinirlari(y):
    assert _konum_ham(y, 179.0)["gecerli"] is True and _konum_ham(y, -2.0)["gecerli"] is True
    assert _konum_ham(y, -2.0)["canli_geride_sn"] == 0.0           # hafif negatif → 0


def test_atlandi_en_dusuk_sifirlanir_ve_olay(y, oz):
    _konum_ham(y, 3.0)
    i0 = oz.olaylari_al(0)[1]
    oz.canliya_atlandi("tstyay")
    assert y.kanal("tstyay").en_dusuk is None
    o = oz.olaylari_al(i0)[0]
    assert o[0]["tur"] == "canliya_atlandi" and o[0]["kanal"] == "tstyay" and o[0]["sayi"] == 1
    assert _konum_ham(y, 9.0)["atla"] is False                  # yeni oturum: en düşük = 9


def test_chat_kaymasi(y, oz):
    k = y.kanal("tstyay")
    assert y.chat_gecikmesi(k) == 1.5 and y.chat_kaymasi(k, 0.5) == 1.0 and y.chat_kaymasi(k, 6) == 0.0
    k.chat_gecikme.extend([2.0, 2.0, 4.0])
    assert y.chat_gecikmesi(k) == 2.0
    _konum_ham(y, 1.0)
    assert oz.canli_geride_sn("tstyay") == pytest.approx(1.0, abs=0.3) and oz.chat_kaymasi_sn("tstyay") == pytest.approx(1.0, abs=0.3)


# ----------------------------------------------------------------------------- chat
def _m(t, n):
    return SimpleNamespace(zaman=t, mesaj_id=f"m{n}", nick="n", icerik="x")


def test_chat_al_tek_tek_ve_sirali(y, oz, monkeypatch):
    sayfalar = [SimpleNamespace(imlec="i1", mesajlar=[_m(100.0, 1), _m(100.5, 2), _m(101.0, 3)]),
                SimpleNamespace(imlec="i2", mesajlar=[_m(102.0, 4)])]
    cagrilar = []
    monkeypatch.setattr(oz.chat_mod, "chat_akisi", lambda s, n: SimpleNamespace(imlec="i0", mesajlar=[_m(1, 0)]))
    monkeypatch.setattr(oz.chat_mod, "chat_yeni", lambda s, imlec, n: cagrilar.append(imlec) or sayfalar.pop(0))
    k = y.kanal("tstyay")
    y._chat_cek(k)                                   # ilk çağrı yalnız imleci alır, geçmişi dökmez
    assert k.chat_imlec == "i0" and oz.chat_al("tstyay") == []
    y._chat_cek(k)
    y._chat_cek(k)
    assert cagrilar == ["i0", "i1"]
    ilk = oz.chat_al("tstyay", en_fazla=2)
    assert [m.mesaj_id for m in ilk] == ["m1", "m2"]
    kalan = oz.chat_al("tstyay")
    assert [m.mesaj_id for m in kalan] == ["m3", "m4"] and [m.zaman for m in ilk + kalan] == sorted(m.zaman for m in ilk + kalan)
    assert oz.chat_al("tstyay") == []                # her mesaj bir kez
    assert len(k.chat_gecikme) == 0 or all(g >= 0 for g in k.chat_gecikme)


def test_chat_detay_degisince_kuyruk_ve_imlec_sifirlanir(y, oz):
    oz.detay_acik("tstyay")
    k = y.kanal("tstyay")
    k.chat_imlec = "x"
    k.chat_kuyruk.append(_m(1, 1))
    oz.detay_acik("tstdiger")
    assert k.chat_imlec is None and not k.chat_kuyruk and y.detay_kanal == "tstdiger"
    assert oz.detay_acik("")["detay_kanal"] == ""
    with pytest.raises(ValueError):
        oz.detay_acik("../../etc")


# ----------------------------------------------------------------------------- olaylar / imleç
def test_olaylar_imlec_ve_dinleyici(oz):
    gelen = []
    oz.dinle(gelen.append)
    l0, i0 = oz.olaylari_al(0)
    a = oz.olay("durum_degisti", kanal="a")
    b = oz.olay("canliya_atlandi", kanal="b")
    assert b["no"] == a["no"] + 1 and gelen == [a, b]
    l1, i1 = oz.olaylari_al(i0)
    assert [o["no"] for o in l1] == [a["no"], b["no"]] and i1 == b["no"]
    assert oz.olaylari_al(i1) == ([], i1)
    oz.dinle(lambda o: 1 / 0)                         # bozuk dinleyici akışı bozmaz
    assert oz.olay("x")["tur"] == "x"
    for _ in range(600):
        oz.olay("dolgu")
    assert len(oz.olaylari_al(0)[0]) == 500           # kuyruk üst sınırı


# ----------------------------------------------------------------------------- sahte mod
def _bekle(f, sn=6):
    t = time.time()
    while time.time() - t < sn:
        v = f()
        if v:
            return v
        time.sleep(0.1)
    return f()


def test_sahte_mod_uctan_uca(kok):
    sv = kok.sv
    oz = importlib.import_module("olayani.onizleme")
    i0 = sv.onizleme_olaylari(0)[1]
    try:
        assert sv.onizleme_baslat(sahte=True) is True and oz.calisiyor_mu()
        sv.onizleme_sahte_canli(["tstyay"])
        kare = _bekle(lambda: sv.kart_kare("tstyay")["yol"])
        assert kare and kare.startswith(str(kok.root)) and (kok.root / "data" / "onbellek" / "onizleme" / "tstyay.jpg").exists()
        d = sv.kart_kare("tstyay")
        assert d["canli"] is True and sv.kart_kare("tstdiger")["canli"] is False and sv.kart_kare("tstdiger")["yol"] == ""
        assert sv.onizleme_durumu("tstdiger")["durum"] == "cevrimdisi" and sv.onizleme_durumu("tstyay")["durum"] == "calisiyor"
        assert any(o["tur"] == "kart_kare_hazir" for o in sv.onizleme_olaylari(i0)[0])
        assert sv.onizleme_kullanim()["bugun_kart_bayt"] >= oz.KART_BAYT_ORTALAMA
        sv.onizleme_detay_acik("tstyay")
        msj = _bekle(lambda: sv.onizleme_chat_al("tstyay"))
        assert msj and all(m.mesaj_id.startswith("sahte-") for m in msj)
        a = sv.onizleme_adresi("tstyay")
        assert a["sahte"] is True and a["url"].startswith("av://lavfi:") and "http-proxy" not in a["mpv"]
        assert a["mpv"]["rebase-start-time"] == "no"
        r = sv.onizleme_konum("tstyay", 0.0)
        assert r["gecerli"] is True and r["canli_geride_sn"] == pytest.approx(6.0, abs=1.0)
        assert sv.canli_geride_sn("tstyay") == pytest.approx(6.0, abs=1.0)
        assert "http-proxy" not in sv.onizleme_mpv_secenekleri()
    finally:
        sv.onizleme_durdur()
    assert not oz.calisiyor_mu()
    assert not [t for t in threading.enumerate() if t.name in ("onizleme-kart", "onizleme-chat") and t.is_alive()]


def test_sahte_mod_ortam_degiskeni_ve_ikinci_baslat(kok, monkeypatch):
    oz = importlib.import_module("olayani.onizleme")
    monkeypatch.setenv("ONIZLEME_SAHTE", "1")
    try:
        y1 = oz.baslat()
        assert y1.sahte is True and oz.baslat(sahte=False) is y1       # tek örnek
    finally:
        oz.durdur()


def test_sahte_mod_adresi_kapali_ayarda_hata(kok):
    sv = kok.sv
    oz = importlib.import_module("olayani.onizleme")
    try:
        sv.onizleme_baslat(sahte=True)
        sv.onizleme_ayar_kaydet(detay_video=False)
        with pytest.raises(RuntimeError, match="kapalı"):
            sv.onizleme_adresi("tstyay")
        assert oz.durumu("tstyay")["durum"] in ("calisiyor", "cevrimdisi")
        sv.onizleme_ayar_kaydet(detay_video=True, kapali=True)
        assert sv.onizleme_durumu("tstyay")["durum"] == "kapali"
    finally:
        sv.onizleme_durdur()


# ----------------------------------------------------------------------------- güvenlik düzeltmeleri v2.2.1
@pytest.fixture
def dogrudan(oz, kok):
    """proxy KAPALI (varsayılan test config'i): vekil alanı kendi çözümler. getaddrinfo + create_connection taklit."""
    sayac = oz.KullanimSayaci(kok.root / "data" / "vk3.json")
    v = oz.Vekil("kart", sayac)
    v.baslat()
    yield SimpleNamespace(v=v, sayac=sayac)
    v.durdur()


@pytest.mark.parametrize("cozum", [["127.0.0.1"], ["10.0.0.5"], ["192.168.1.7"], ["172.16.0.1"], ["169.254.169.254"], ["::1"],
                                   ["0.0.0.0"], ["240.0.0.1"], ["224.0.0.1"], ["8.8.8.8", "127.0.0.1"], []])
def test_vekil_ozel_ip_cozulurse_403(dogrudan, monkeypatch, cozum):
    cagri = []
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, **kw: [(0, 0, 0, "", (a, p)) for a in cozum])
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: cagri.append(a) or (_ for _ in ()).throw(OSError("yok")))
    assert _connect(dogrudan.v, "kick.com:443").startswith(b"HTTP/1.1 403")
    assert cagri == []                                           # özel adrese hiç bağlanılmaz


def test_vekil_genel_ip_cozulurse_o_ipye_baglanir(dogrudan, monkeypatch):
    cagri = []
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p, **kw: [(0, 0, 0, "", ("8.8.8.8", p))])
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: cagri.append(a) or (_ for _ in ()).throw(OSError("yok")))
    _connect(dogrudan.v, "playlist.live-video.net:443")
    assert cagri and cagri[0][0] == ("8.8.8.8", 443)             # çözülen IP'ye bağlanır (ikinci DNS çözümü yok)


def test_vekil_tunel_siniri_64_sonra_503(dogrudan):
    for _ in range(64):
        assert dogrudan.v._yer.acquire(blocking=False)
    assert _connect(dogrudan.v, "kick.com:443").startswith(b"HTTP/1.1 503")
    dogrudan.v._yer.release()
    with pytest.raises(ValueError):                              # BoundedSemaphore: fazladan release hata (sızıntı yok)
        for _ in range(70):
            dogrudan.v._yer.release()


def test_vekil_bosta_zaman_asimi_60(vekil, monkeypatch):
    kayit = []
    gercek = socket.create_connection

    class Sarma:
        def __init__(self, s):
            self.s = s

        def settimeout(self, t):
            kayit.append(t)
            return self.s.settimeout(t)

        def __getattr__(self, a):
            return getattr(self.s, a)
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: Sarma(gercek(*a, **k)))
    assert _connect(vekil.v, "kick.com:443").startswith(b"HTTP/1.1 200")
    assert 60 in kayit


def test_metni_temizle(oz):
    t = oz.metni_temizle("HTTPError https://playlist.live-video.net/v1/x.m3u8?token=abc123&sig=zzz failed")
    assert "https://" not in t and "<url>" in t and "abc123" not in t
    assert "<gizli>" in oz.metni_temizle("hata token=SECRET123 oldu") and "SECRET123" not in oz.metni_temizle("hata token=SECRET123 oldu")
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.abcdefSIG"
    assert jwt not in oz.metni_temizle(f"Bearer {jwt}") and "<gizli>" in oz.metni_temizle(f"Bearer {jwt}")
    assert "<gizli>" in oz.metni_temizle("anahtar " + "A" * 50) and "A" * 40 not in oz.metni_temizle("anahtar " + "A" * 50)
    assert oz.metni_temizle("düz   metin\nkalır") == "düz metin kalır"
    assert len(oz.metni_temizle("x " * 500)) <= 140 and len(oz.metni_temizle("y " * 500, 20)) <= 20


def test_kontrol_mesaji_yalniz_kod(oz):
    oz._kontrol(SimpleNamespace(status_code=200))
    with pytest.raises(RuntimeError) as e:
        oz._kontrol(SimpleNamespace(status_code=503, url="https://playlist.live-video.net/x?token=zzz"))
    assert "503" in str(e.value) and "http" not in str(e.value).lower().replace("http 503", "") and "token" not in str(e.value)


def test_kare_hatasi_url_sizdirmaz(y, monkeypatch):
    k, *_ = _kare_kur(y, monkeypatch, [Yanit(206, veri=b"t")], lambda n, v: JPG)
    monkeypatch.setattr(y, "_al", lambda *a, **kw: Yanit(500, ""))
    with pytest.raises(RuntimeError) as e:
        y.kare_al(k)
    assert "500" in str(e.value) and "live-video" not in str(e.value) and "://" not in str(e.value)


def test_mpv_secenekleri_protokol_beyaz_listesi(y, oz):
    try:
        s = oz.mpv_secenekleri()
        assert s["http-proxy"].startswith("http://127.0.0.1:")
        for a in ("demuxer-lavf-o", "stream-lavf-o"):
            assert "protocol_whitelist=" in s[a] and "file" not in s[a].split("protocol_whitelist=")[1] and "pipe" not in s[a]
        assert s["rebase-start-time"] == "no" and s["load-unsafe-playlists"] == "no" and s["ytdl"] == "no" and s["config"] == "no"
        y.sahte = True                                            # sahte modda av://lavfi: beyaz liste ve vekil yok
        s2 = oz.mpv_secenekleri()
        assert "protocol_whitelist" not in str(s2) and "http-proxy" not in s2 and s2["rebase-start-time"] == "no"
    finally:
        y.video_vekil.durdur()


def test_vekil_durdur_sonra_yeniden_baslar(oz, kok):
    s = oz.KullanimSayaci(kok.root / "data" / "vk4.json")
    v = oz.Vekil("kart", s)
    a1 = v.baslat()
    v.durdur()
    with pytest.raises(OSError):
        c = socket.socket()
        c.settimeout(2)
        c.connect(("127.0.0.1", int(a1.rsplit(":", 1)[1])))
    a2 = v.baslat()
    assert a2.startswith("http://127.0.0.1:")
    c = socket.socket()
    c.settimeout(2)
    c.connect(("127.0.0.1", int(a2.rsplit(":", 1)[1])))
    c.close()
    v.durdur()


def test_kaydet_sonrasi_sinir_aninda_gecerli(y, oz):
    oz.ayar_kaydet(gunluk_sinir_mb=100)
    assert y.sayac.sinir_bayt == 100_000_000
    oz.ayar_kaydet(gunluk_sinir_mb=None)
    assert y.sayac.sinir_bayt == 0


# ----------------------------------------------------------------------------- adresi(zorla)
@pytest.fixture
def ysahte(y):
    y.sahte = True
    return y


def test_adres_detay_video_kapaliyken_zorla_verir(ysahte, oz, kok):
    ysahte.ayar = {**ysahte.ayar, "detay_video": False}
    with pytest.raises(RuntimeError, match="kapalı"):
        oz.adresi("tstyay")
    a = oz.adresi("tstyay", zorla=True)
    assert a["sahte"] is True and a["url"].startswith("av://lavfi:")
    assert kok.sv.onizleme_adresi("tstyay", zorla=True)["sahte"] is True          # servis sarmalayıcı


def test_adres_kapaliysa_zorla_etkisiz(ysahte, oz, kok):
    ysahte.ayar = {**ysahte.ayar, "kapali": True, "detay_video": False}
    for z in (False, True):
        with pytest.raises(RuntimeError, match="kapalı"):
            oz.adresi("tstyay", zorla=z)
    with pytest.raises(RuntimeError, match="kapalı"):
        kok.sv.onizleme_adresi("tstyay", zorla=True)


def test_adres_sinir_dolduysa_zorla_etkisiz(ysahte, oz):
    ysahte.ayar = {**ysahte.ayar, "detay_video": False}
    ysahte.sayac.sinir_bayt = 1000
    ysahte.sayac.ekle("video", 2000)
    for z in (False, True):
        with pytest.raises(RuntimeError, match="(sınırı doldu|kapalı)"):
            oz.adresi("tstyay", zorla=z)
    with pytest.raises(RuntimeError, match="sınırı doldu"):
        oz.adresi("tstyay", zorla=True)
