import base64
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from yardim import iso, T0


# ------------------------------------------------------------------ klip regex
@pytest.mark.parametrize("metin,beklenen", [
    ("bak https://kick.com/elraenn/clips/clip_01ABC", [("elraenn", "clip_01ABC")]),
    ("kick.com/RRaenee/clips/clip_x-1_y", [("rraenee", "clip_x-1_y")]),
    ("www.kick.com/abc?clip=clip_99", [("abc", "clip_99")]),
    ("https://kick.com/abc/?clip=clip_99&x=1", [("abc", "clip_99")]),
    ("https://kick.com/abc?foo=1&clip=clip_7", [("abc", "clip_7")]),
    ("iki: kick.com/a/clips/c1 ve kick.com/b/clips/c2", [("a", "c1"), ("b", "c2")]),
    ("kick.com/elraenn", []),
    ("https://notkick.com/a/clips/c1", []),
    ("evilkick.com/a/clips/c1", []),
    ("youtube.com/clips/abc", []),
    ("", []), (None, []),
])
def test_klip_regex(kok, metin, beklenen):
    assert [(k, i) for k, i, _ in kok.kl.klipleri_bul(metin)] == beklenen


def test_klip_kaydedici(kok):
    kk = kok.kl.KlipKaydedici()
    veri = {"content": "kick.com/a/clips/c1 kick.com/a/clips/c2", "created_at": iso(T0),
            "sender": {"username": "nick"}, "message_id": "m1"}
    assert kk.isle("tstyay", veri) == 2
    assert kk.isle("tstyay", {"content": "merhaba"}) == 0
    (dosya,) = list((kok.root / "data" / "klip_linkleri" / "tstyay").glob("*.jsonl"))
    satirlar = [json.loads(s) for s in dosya.read_text().splitlines()]
    assert [s["klip_id"] for s in satirlar] == ["c1", "c2"] and satirlar[0]["nick"] == "nick"
    assert kk.ozet() == {"tstyay": "2 paylaşım/2 farklı"}


# ------------------------------------------------------------------ webhook imza
class Yazici:
    def __init__(self):
        self.kayitlar = []

    def yaz(self, slug, kayit):
        self.kayitlar.append((slug, kayit))


@pytest.fixture(scope="module")
def anahtarlar():
    ozel = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = ozel.public_key().public_bytes(serialization.Encoding.PEM,
                                         serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return ozel, pem


def imzala(ozel, mid, ts, govde):
    return base64.b64encode(ozel.sign(f"{mid}.{ts}.".encode() + govde, padding.PKCS1v15(), hashes.SHA256())).decode()


def mesaj(slug="tstyay", icerik="oha", mid="m1"):
    govde = json.dumps({"message_id": mid, "content": icerik, "created_at": iso(T0),
                        "sender": {"username": "n"}, "broadcaster": {"channel_slug": slug}}).encode()
    return govde


def basliklar(ozel, mid, govde, ts=None, imza=None):
    ts = ts or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")   # webhook artık eski/ileri zamanı reddeder
    return {"Kick-Event-Message-Id": mid, "Kick-Event-Message-Timestamp": ts, "Kick-Event-Type": "chat.message.sent",
            "Kick-Event-Signature": imza if imza is not None else imzala(ozel, mid, ts, govde)}


@pytest.fixture
def alici(kok, anahtarlar):
    y = Yazici()
    a = kok.wh.Alici(anahtarlar[1], y)
    a.y = y
    return a


def test_imzali_mesaj_kabul(alici, anahtarlar):
    g = mesaj()
    alici.isle(basliklar(anahtarlar[0], "m1", g), g)
    assert alici.istatistik["gecerli"] == 1 and len(alici.y.kayitlar) == 1
    slug, k = alici.y.kayitlar[0]
    assert slug == "tstyay" and k["olay"] == "chat.message.sent" and k["mesaj_id"] == "m1" and k["veri"]["content"] == "oha"
    assert alici.hiz.son_dakika("tstyay") >= 0 and "tstyay" in alici.son_mesaj


def test_imzasiz_ve_hatali_imza_reddedilir(alici, anahtarlar):
    g = mesaj()
    alici.isle(basliklar(anahtarlar[0], "m1", g, imza=""), g)
    alici.isle(basliklar(anahtarlar[0], "m1", g, imza="!!!bozuk-base64"), g)
    baska = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    alici.isle(basliklar(baska, "m1", g), g)                                        # başka anahtarla imza
    alici.isle(basliklar(anahtarlar[0], "m1", g, ts="2026-01-10T12:00:01Z", imza=imzala(anahtarlar[0], "m1", "x", g)), g)
    alici.isle({"Kick-Event-Message-Id": "m1"}, g)                                   # başlıksız
    assert alici.istatistik["imza_hatali"] == 5 and alici.istatistik["gecerli"] == 0 and alici.y.kayitlar == []


def test_govde_degisirse_reddedilir(alici, anahtarlar):
    g = mesaj()
    b = basliklar(anahtarlar[0], "m1", g)
    alici.isle(b, g.replace(b"oha", b"ohb"))
    assert alici.istatistik["imza_hatali"] == 1 and alici.y.kayitlar == []


def test_tekrar_mesaj_ayiklanir(alici, anahtarlar):
    g = mesaj()
    b = basliklar(anahtarlar[0], "m1", g)
    alici.isle(b, g)
    alici.isle(b, g)
    alici.isle(basliklar(anahtarlar[0], "m2", g), g)    # farklı Message-Id, geçerli
    assert alici.istatistik == {"gecerli": 2, "imza_hatali": 0, "tekrar": 1, "klip": 0, "eski_zaman": 0} and len(alici.y.kayitlar) == 2


def test_tekrar_hafizasi_sinirli(kok, anahtarlar):
    a = kok.wh.Alici(anahtarlar[1], Yazici(), tekrar_hafiza=3)
    for i in range(5):
        assert a.tekrar_mi(f"m{i}") is False
    assert len(a.gorulen) == 3 and a.tekrar_mi("m4") is True and a.tekrar_mi("m0") is False


def test_klip_iceren_mesaj(alici, anahtarlar, kok):
    g = mesaj(icerik="kick.com/tstyay/clips/clip_1", mid="k1")
    alici.isle(basliklar(anahtarlar[0], "k1", g), g)
    assert alici.istatistik["klip"] == 1
    assert list((kok.root / "data" / "klip_linkleri" / "tstyay").glob("*.jsonl"))


def test_yayinci_bilinmiyorsa(alici, anahtarlar):
    g = json.dumps({"content": "x", "created_at": iso(T0)}).encode()
    alici.isle(basliklar(anahtarlar[0], "z", g), g)
    assert alici.y.kayitlar[0][0] == "bilinmeyen"


def test_imzali_ama_bozuk_json_istisna_atar(alici, anahtarlar):
    # webhook.py do_POST bunu try/except ile yakalıyor; isle() kendisi istisna atar (belgeleme testi)
    g = b"{bozuk"
    with pytest.raises(ValueError):
        alici.isle(basliklar(anahtarlar[0], "b1", g), g)


def test_jsonl_yazici(kok):
    y = kok.wh.JSONLYazici()
    y.yaz("tstyay", {"a": 1})
    y.yaz("tstyay", {"a": 2})
    (dosya,) = list((kok.root / "data" / "chat_logs" / "tstyay").glob("*.jsonl"))
    assert [json.loads(s)["a"] for s in dosya.read_text().splitlines()] == [1, 2] and y.sayac["tstyay"] == 2


def test_sunucu_baslatilmadi(alici):
    assert alici.sunucu is None
    alici.durdur()          # sunucu yokken hata vermez


def test_eski_ve_ileri_zaman_damgasi_reddedilir(alici, anahtarlar):
    g = mesaj()
    simdi = datetime.now(timezone.utc)
    for ts in ((simdi - timedelta(hours=2)), (simdi + timedelta(hours=2))):
        alici.isle(basliklar(anahtarlar[0], "m1", g, ts=ts.strftime("%Y-%m-%dT%H:%M:%SZ")), g)
    assert alici.istatistik["eski_zaman"] == 2 and alici.istatistik["gecerli"] == 0 and alici.y.kayitlar == []
    alici.isle(basliklar(anahtarlar[0], "m1", g), g)                       # taze: kabul
    assert alici.istatistik["gecerli"] == 1


def test_zaman_taze_mi_bicimleri(alici):
    import time
    assert alici.zaman_taze_mi(datetime.now(timezone.utc).isoformat())
    assert alici.zaman_taze_mi(str(time.time()))
    assert not alici.zaman_taze_mi("bozuk") and not alici.zaman_taze_mi("") and not alici.zaman_taze_mi(None)
