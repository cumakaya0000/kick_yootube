"""Güvenlik düzeltmeleri: kalıcı tekrar kimlikleri, dosya izinleri, slug doğrulama, sembolik bağ ile kesit_ekle."""
import importlib
import json
import os
import stat
from datetime import datetime, timezone

import pytest

from yardim import YAYINCI, chat_yaz, akis
from test_klip_webhook import Yazici, anahtarlar, basliklar, mesaj  # noqa: F401  (anahtarlar: fixture)


def _mod(p):
    return stat.S_IMODE(os.stat(p).st_mode)


def _alici(kok, anahtarlar, **kw):
    y = Yazici()
    a = kok.wh.Alici(anahtarlar[1], y, **kw)
    a.y = y
    return a


# ---------------------------------------------------------------- kalıcı tekrar kimlikleri
def test_tekrar_kimlikleri_yeniden_baslatmada_korunur(kok, anahtarlar):
    a = _alici(kok, anahtarlar)
    g = mesaj(mid="kalici1")
    a.isle(basliklar(anahtarlar[0], "kalici1", g), g)
    assert a.istatistik["gecerli"] == 1
    b = _alici(kok, anahtarlar)                                  # dinleyici yeniden başladı
    b.isle(basliklar(anahtarlar[0], "kalici1", g), g)
    assert b.istatistik["tekrar"] == 1 and b.istatistik["gecerli"] == 0 and b.y.kayitlar == []
    g2 = mesaj(mid="yeni2")
    b.isle(basliklar(anahtarlar[0], "yeni2", g2), g2)
    assert b.istatistik["gecerli"] == 1


@pytest.mark.skipif(os.name == "nt", reason="POSIX'e özgü")
def test_gorulen_idler_izin_ve_sinir(kok, anahtarlar):
    a = _alici(kok, anahtarlar, tekrar_hafiza=5)
    for i in range(12):
        g = mesaj(mid=f"id{i}")
        a.isle(basliklar(anahtarlar[0], f"id{i}", g), g)
    dosya = kok.wh.GORULEN_DOSYA
    assert _mod(dosya) == 0o600
    assert len(dosya.read_text().split()) <= 10                  # en çok 2N satır
    b = _alici(kok, anahtarlar, tekrar_hafiza=5)
    assert list(b.gorulen) == [f"id{i}" for i in range(7, 12)]   # son N
    assert len(dosya.read_text().split()) == 5


def test_gorulen_idler_bozuk_kimlik_yazilmaz(kok, anahtarlar):
    a = _alici(kok, anahtarlar)
    a._gorulen_yaz("a b\nc")                                     # alfasayısal olmayan: yazılmaz (dosya enjeksiyonu)
    a._gorulen_yaz("")
    assert kok.wh.GORULEN_DOSYA.read_text() == ""


# ---------------------------------------------------------------- slug doğrulama
@pytest.mark.parametrize("slug", ["../etc", "a/b", "A_Buyuk" , "", "x" * 41, "boş luk", "nok.ta", "ş"])
def test_webhook_gecersiz_slug_bilinmeyen(kok, anahtarlar, slug):
    import base64
    a = _alici(kok, anahtarlar)
    g = json.dumps({"message_id": "s1", "content": "x", "created_at": "2026-01-10T12:00:00.000000Z",
                    "sender": {"username": "n"}, "broadcaster": {"channel_slug": slug}}).encode()
    a.isle(basliklar(anahtarlar[0], "s1", g), g)
    assert len(a.y.kayitlar) == 1
    # büyük harf küçültülür; geçersiz olan "bilinmeyen"e düşer
    beklenen = "a_buyuk" if slug == "A_Buyuk" else "bilinmeyen"
    assert a.y.kayitlar[0][0] == beklenen


def test_jsonl_yazici_gecersiz_slug_klasor_acmaz(kok, tmp_path):
    y = kok.wh.JSONLYazici(tmp_path / "chat")
    y.yaz("../kacis", {"a": 1})
    y.yaz("a/b", {"a": 1})
    y.yaz(None, {"a": 1})
    assert sorted(p.name for p in (tmp_path / "chat").iterdir()) == ["bilinmeyen"]
    assert not (tmp_path / "kacis").exists()
    y.yaz("gecerli_ad-1", {"a": 1})
    assert (tmp_path / "chat" / "gecerli_ad-1").is_dir()


@pytest.mark.parametrize("ad", ["../x", "a/b", "a b", "ş", "x" * 41, "a.b"])
def test_ayarlari_kaydet_gecersiz_yayinciyi_reddeder(kok, ad):
    once = (kok.root / "config.yaml").read_text(encoding="utf-8")
    with pytest.raises(kok.sv.AyarHatasi):
        kok.sv.ayarlari_kaydet(yayincilar=["tstyay", ad])
    assert (kok.root / "config.yaml").read_text(encoding="utf-8") == once    # hiçbir şey yazılmadı


def test_ayarlari_kaydet_gecerli_yayinci(kok):
    kok.sv.ayarlari_kaydet(yayincilar=["Tstyay", "yeni_ad-2"])
    assert kok.sv.ayarlari_oku().yayincilar == ["tstyay", "yeni_ad-2"]


def test_izin_slug_yardimcilari(kok):
    iz = importlib.import_module("olayani.izin")
    assert iz.slug_gecerli("ab_c-9") and not iz.slug_gecerli("A") and not iz.slug_gecerli(None) and not iz.slug_gecerli("a\n")
    assert iz.guvenli_slug("  AbC ") == "abc"
    for kotu in ("../a", "", None, "a/b"):
        with pytest.raises(ValueError):
            iz.guvenli_slug(kotu)


def test_chat_fonksiyonlari_gecersiz_slug_reddeder(kok):
    for f in (lambda: kok.sv.chat_akisi("../x"), lambda: kok.sv.chat_yeni("a/b", "")):
        with pytest.raises(Exception):
            f()


def test_chat_yeni_imlecte_yol_gecisi_yok_sayilir(kok):
    chat_yaz(kok.root, YAYINCI, akis(1768046400.0, 5, 2))
    gizli = kok.root / "gizli.jsonl"
    gizli.write_text("SIR\n")
    for kotu in ("../../../gizli.jsonl:0", "a/b.jsonl:0", "..:0"):
        s = kok.sv.chat_yeni(YAYINCI, kotu)
        assert s.mesajlar and all("SIR" not in m.icerik for m in s.mesajlar)
        assert s.imlec.startswith("2026-01-10.jsonl:")             # güvenli dosyaya döndü, baştan okudu
        assert len(s.mesajlar) == 10


# ---------------------------------------------------------------- izinler
@pytest.mark.skipif(os.name == "nt", reason="POSIX'e özgü")
def test_atomik_yaz_0600(kok):
    yol = kok.dr.DURUM_KLASORU / "x.json"
    kok.dr.atomik_yaz(yol, {"a": 1})
    assert _mod(yol) == 0o600 and json.loads(yol.read_text()) == {"a": 1}


@pytest.mark.skipif(os.name == "nt", reason="POSIX'e özgü")
def test_izin_duzelt(kok):
    iz = importlib.import_module("olayani.izin")
    r = kok.root
    for d in ("data", "data/durum", "data/onbellek", "logs"):
        (r / d).mkdir(parents=True, exist_ok=True)
        os.chmod(r / d, 0o755)
    dosyalar = [r / "data/durum/a.json", r / "data/onbellek/b.json", r / "logs/c.log", r / "data/etiketler.jsonl"]
    for f in dosyalar:
        f.write_text("x")
        os.chmod(f, 0o644)
    hedef = r / "gizli_hedef"
    hedef.write_text("x")
    os.chmod(hedef, 0o644)
    (r / "logs" / "baglanti").symlink_to(hedef)
    iz.duzelt(r)
    for d in ("data", "data/durum", "data/onbellek", "logs"):
        assert _mod(r / d) == 0o700, d
    for f in dosyalar[:3]:
        assert _mod(f) == 0o600, f
    assert _mod(hedef) == 0o644                                     # sembolik bağın hedefine dokunulmaz
    iz.duzelt(r / "yok")                                            # olmayan kök: hata vermez
    assert not (r / "yok").exists()
    iz.duzelt(r / "yeni", olustur=True)
    assert _mod(r / "yeni" / "logs") == 0o700 and _mod(r / "yeni" / "data" / "durum") == 0o700


# ---------------------------------------------------------------- kesit_ekle sembolik bağ
def _olay(kok):
    from yardim import aday
    gun, no, kl = kok.ol.numara_ver(aday(), 60)
    kok.ol.meta_yaz(kl, gun, no, aday(), None)
    return (gun, no), kl


def test_kesit_ekle_sembolik_bag_kopyalar_tasimaz(kok, tmp_path, monkeypatch):
    olay, kl = _olay(kok)
    monkeypatch.setattr(kok.sv.uretim_k, "kesit_baslat", lambda k: 4242)
    gercek = tmp_path / "indirilen" / "gercek.mp4"
    gercek.parent.mkdir()
    gercek.write_bytes(b"klipverisi")
    bag = tmp_path / "indirilen" / "bag.mp4"
    bag.symlink_to(gercek)
    r = kok.sv.kesit_ekle(olay, bag)
    assert r.tasindi is False and r.pid == 4242
    assert gercek.read_bytes() == b"klipverisi" and bag.is_symlink()     # hedef yerinde
    k = kl / "kesit.mp4"
    assert k.read_bytes() == b"klipverisi" and not k.is_symlink()


# ---------------------------------------------------------------- webhook GET/POST yol kontrolü (sunucu başlatmadan)
class _Wfile:
    def __init__(self):
        self.veri = b""

    def write(self, b):
        self.veri += b

    def flush(self):
        pass


def _isleyici(kok, anahtarlar, monkeypatch):
    from types import SimpleNamespace
    yakalanan = []
    monkeypatch.setattr(kok.wh, "ThreadingHTTPServer", lambda adres, h: yakalanan.append((adres, h)) or SimpleNamespace(
        serve_forever=lambda: None, shutdown=lambda: None))
    a = _alici(kok, anahtarlar)
    a.baslat()
    assert yakalanan[0][0][0] == "127.0.0.1"                      # sadece yerel arayüz
    return a, yakalanan[0][1]


def _istek(cls, komut, yol, govde=b""):
    import io
    h = cls.__new__(cls)
    h.path, h.command, h.request_version, h.requestline = yol, komut, "HTTP/1.1", f"{komut} {yol} HTTP/1.1"
    h.client_address, h.close_connection = ("127.0.0.1", 1), True
    h.wfile, h._headers_buffer = _Wfile(), []
    h.rfile = io.BytesIO(govde)
    h.headers = {"Content-Length": str(len(govde))}
    getattr(h, "do_" + komut)()
    ham = h.wfile.veri
    return int(ham.split(b" ", 2)[1]), ham.split(b"\r\n\r\n", 1)[-1]


def test_webhook_get_sadece_kick_yolunda_ok(kok, anahtarlar, monkeypatch):
    a, cls = _isleyici(kok, anahtarlar, monkeypatch)
    assert _istek(cls, "GET", kok.wh.YOL) == (200, b"ok")
    for yol in ("/", "/kick/webhook/", "/admin", "/kick/webhook?x=1", "/../etc/passwd", "/health"):
        kod, govde = _istek(cls, "GET", yol)
        assert kod == 404 and govde == b"", yol


def test_webhook_post_yol_kontrolu(kok, anahtarlar, monkeypatch):
    a, cls = _isleyici(kok, anahtarlar, monkeypatch)
    isle = []
    monkeypatch.setattr(a, "isle", lambda b, g: isle.append(g))
    assert _istek(cls, "POST", "/baska", b"x")[0] == 404 and isle == []
    assert _istek(cls, "POST", kok.wh.YOL, b"govde")[0] == 200 and isle == [b"govde"]
    assert _istek(cls, "POST", kok.wh.YOL, b"x" * (kok.wh.AZAMI_GOVDE + 1))[0] == 413 and len(isle) == 1


# ---------------------------------------------------------------- izin.duzelt alt klasörler
@pytest.mark.skipif(os.name == "nt", reason="POSIX'e özgü")
def test_izin_duzelt_chat_klip_output_alt_klasorleri(kok):
    iz = importlib.import_module("olayani.izin")
    r = kok.root
    klasorler = ["data/chat_logs", "data/chat_logs/tstyay", "data/klip_linkleri", "data/klip_linkleri/tstyay",
                 "output", "output/2026-01-10", "output/2026-01-10/001_x"]
    for d in klasorler:
        (r / d).mkdir(parents=True, exist_ok=True)
        os.chmod(r / d, 0o755)
    iz.duzelt(r)
    for d in klasorler:
        assert _mod(r / d) == 0o700, d
