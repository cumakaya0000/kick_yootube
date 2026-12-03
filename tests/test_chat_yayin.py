"""olayani.chat (chat_akisi/chat_yeni/olay_chat/mesaj_cevir) ve olayani.yayin_bilgisi (sahte Kick yanıtı + sahte oturum)."""
import importlib
import io
import json
import time

import pytest
from PIL import Image

from yardim import T0, YAYINCI, aday, iso


def _kayit(t, nick="n", icerik="x", mid=None, renk="#AABBCC", rozetler=(), yanit=None):
    return {"olay": "chat.message.sent", "mesaj_id": "k", "veri": {
        "message_id": mid or f"id{t}{nick}", "created_at": iso(t), "content": icerik, "replies_to": yanit,
        "broadcaster": {"channel_slug": YAYINCI},
        "sender": {"username": nick, "identity": {"username_color": renk, "badges": list(rozetler)}}}}


def _yaz(kok, kayitlar, ad="2026-01-10.jsonl", ham=False, yayinci=YAYINCI):
    d = kok.root / "data" / "chat_logs" / yayinci
    d.mkdir(parents=True, exist_ok=True)
    with open(d / ad, "a", encoding="utf-8") as f:
        for k in kayitlar:
            f.write((k if ham else json.dumps(k, ensure_ascii=False)) + ("" if ham and k.endswith("\n") else "\n"))
    return d / ad


@pytest.fixture
def ch(kok):
    return importlib.import_module("olayani.chat")


# ---------------------------------------------------------------- mesaj_cevir
def test_mesaj_alanlari_rozet_emote_yanit(kok, ch):
    k = _kayit(T0, "Elif", "selam [emote:123:KEKW] naber [emote:9:POG]", renk="#12ab34",
               rozetler=[{"text": "Subscriber", "type": "subscriber", "count": 7}, {"text": "Moderator", "type": "moderator"}],
               yanit={"message_id": "o1", "content": "eski", "sender": {"username": "baska"}})
    m = ch.mesaj_cevir(k)
    assert m.nick == "Elif" and m.renk == "#12ab34" and m.saat == "15:00:00" and m.zaman == T0
    assert [(r.tip, r.metin, r.adet) for r in m.rozetler] == [("subscriber", "Subscriber", 7), ("moderator", "Moderator", None)]
    assert [(p.tur, p.metin) for p in m.parcalar] == [("metin", "selam "), ("emote", "KEKW"), ("metin", " naber "), ("emote", "POG")]
    assert m.parcalar[1].emote_id == "123" and m.parcalar[1].ad == "KEKW"
    assert m.icerik.startswith("selam [emote:123:KEKW]")
    assert (m.yanit.mesaj_id, m.yanit.nick, m.yanit.icerik) == ("o1", "baska", "eski")


def test_mesaj_cevir_bozuk_none(kok, ch):
    for k in ({}, {"veri": {}}, {"olay": "baska", "veri": {}}, {"veri": {"created_at": "bozuk"}}, {"veri": None}):
        assert ch.mesaj_cevir(k) is None
    m = ch.mesaj_cevir(_kayit(T0, icerik=""))                       # boş içerik / kimliksiz gönderen
    assert m.parcalar == []
    k = _kayit(T0)
    k["veri"]["sender"] = {"username": "z"}
    assert ch.mesaj_cevir(k).renk is None and ch.mesaj_cevir(k).rozetler == []


def test_isaret_hassas(kok, ch):
    assert ch.mesaj_cevir(_kayit(T0, icerik="amk bu ne")).isaret == {"kufur": True, "kisisel": False}
    assert ch.mesaj_cevir(_kayit(T0, icerik="ara 0532 123 45 67")).isaret == {"kufur": False, "kisisel": True}
    assert ch.mesaj_cevir(_kayit(T0, icerik="güzel [emote:1:KEKW]")).isaret == {"kufur": False, "kisisel": False}
    assert ch.mesaj_cevir(_kayit(T0, icerik="[emote:1:KEKW]")).isaret == {"kufur": False, "kisisel": False}


def test_isaret_modul_yoksa_false(kok, ch, monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "olayani.uretim.hassas", None)
    monkeypatch.setitem(sys.modules, "olayani.uretim", None)
    assert ch.mesaj_cevir(_kayit(T0, icerik="amk")).isaret == {"kufur": False, "kisisel": False}


# ---------------------------------------------------------------- chat_akisi
def test_chat_akisi_bos(kok, ch):
    s = ch.chat_akisi(YAYINCI)
    assert s.mesajlar == [] and s.imlec == ":0"


def test_chat_akisi_son_300(kok, ch):
    f = _yaz(kok, [_kayit(T0 + i, "n", f"m{i}", mid=f"i{i}") for i in range(350)])
    s = ch.chat_akisi(YAYINCI)
    assert len(s.mesajlar) == 300 and s.mesajlar[0].icerik == "m50" and s.mesajlar[-1].icerik == "m349"
    assert [m.zaman for m in s.mesajlar] == sorted(m.zaman for m in s.mesajlar)
    assert s.imlec == f"{f.name}:{f.stat().st_size}"
    assert [m.icerik for m in ch.chat_akisi(YAYINCI, son=3).mesajlar] == ["m347", "m348", "m349"]
    assert len(kok.sv.chat_akisi(YAYINCI).mesajlar) == 300 and len(kok.sv.chat_son(YAYINCI, 5).mesajlar) == 5


def test_chat_akisi_iki_gune_yayilir(kok, ch):
    _yaz(kok, [_kayit(T0 + i, "n", f"a{i}") for i in range(10)], "2026-01-10.jsonl")
    _yaz(kok, [_kayit(T0 + 86400 + i, "n", f"b{i}") for i in range(10)], "2026-01-11.jsonl")
    s = ch.chat_akisi(YAYINCI, 15)
    assert [m.icerik for m in s.mesajlar] == [f"a{i}" for i in range(5, 10)] + [f"b{i}" for i in range(10)]
    assert s.imlec.startswith("2026-01-11.jsonl:")


def test_chat_akisi_bozuk_satirlar_atlanir(kok, ch):
    _yaz(kok, ["çöp", "{}", "[1]", json.dumps(_kayit(T0, icerik="tek"))], ham=True)
    assert [m.icerik for m in ch.chat_akisi(YAYINCI).mesajlar] == ["tek"]


# ---------------------------------------------------------------- chat_yeni
def test_chat_yeni_sadece_yeni_satirlar(kok, ch):
    _yaz(kok, [_kayit(T0 + i, "n", f"m{i}") for i in range(5)])
    imlec = ch.chat_akisi(YAYINCI).imlec
    assert ch.chat_yeni(YAYINCI, imlec).mesajlar == []
    _yaz(kok, [_kayit(T0 + 10 + i, "n", f"y{i}") for i in range(3)])
    s = ch.chat_yeni(YAYINCI, imlec)
    assert [m.icerik for m in s.mesajlar] == ["y0", "y1", "y2"] and not s.kesildi
    assert ch.chat_yeni(YAYINCI, s.imlec).mesajlar == []
    assert [m.icerik for m in kok.sv.chat_yeni(YAYINCI, imlec).mesajlar] == ["y0", "y1", "y2"]


def test_chat_yeni_yarim_satir_beklenir(kok, ch):
    f = _yaz(kok, [_kayit(T0, "n", "ilk")])
    imlec = ch.chat_akisi(YAYINCI).imlec
    tam = json.dumps(_kayit(T0 + 1, "n", "yarim"))
    with open(f, "a") as fh:
        fh.write(tam[:30])
    s = ch.chat_yeni(YAYINCI, imlec)
    assert s.mesajlar == [] and s.imlec == imlec
    with open(f, "a") as fh:
        fh.write(tam[30:] + "\n")
    assert [m.icerik for m in ch.chat_yeni(YAYINCI, s.imlec).mesajlar] == ["yarim"]


def test_chat_yeni_gun_gecisi(kok, ch):
    _yaz(kok, [_kayit(T0, "n", "dun1")], "2026-01-10.jsonl")
    imlec = ch.chat_akisi(YAYINCI).imlec
    _yaz(kok, [_kayit(T0 + 5, "n", "dun2")], "2026-01-10.jsonl")
    _yaz(kok, [_kayit(T0 + 86400, "n", "bugun1"), _kayit(T0 + 86401, "n", "bugun2")], "2026-01-11.jsonl")
    s = ch.chat_yeni(YAYINCI, imlec)
    assert [m.icerik for m in s.mesajlar] == ["dun2", "bugun1", "bugun2"]
    assert s.imlec.startswith("2026-01-11.jsonl:")
    _yaz(kok, [_kayit(T0 + 86500, "n", "bugun3")], "2026-01-11.jsonl")
    assert [m.icerik for m in ch.chat_yeni(YAYINCI, s.imlec).mesajlar] == ["bugun3"]


def test_chat_yeni_dosya_dondurulur_kuculur(kok, ch):
    f = _yaz(kok, [_kayit(T0 + i, "n", f"eski{i}") for i in range(20)])
    imlec = ch.chat_akisi(YAYINCI).imlec
    f.write_text(json.dumps(_kayit(T0 + 99, "n", "yenidosya")) + "\n")        # dosya yeniden başladı (imleç > boyut)
    s = ch.chat_yeni(YAYINCI, imlec)
    assert [m.icerik for m in s.mesajlar] == ["yenidosya"]


def test_chat_yeni_bos_imlec_son_dosyayi_bastan_okur_ve_bilinmeyen_ad(kok, ch):
    _yaz(kok, [_kayit(T0, "n", "a")], "2026-01-10.jsonl")
    _yaz(kok, [_kayit(T0 + 86400, "n", "b")], "2026-01-11.jsonl")
    for imlec in ("", None, "yok.jsonl:5", "bozuk", "2026-01-11.jsonl:abc"):
        s = ch.chat_yeni(YAYINCI, imlec)
        assert [m.icerik for m in s.mesajlar][-1] == "b", imlec


def test_chat_yeni_en_fazla_kesildi(kok, ch):
    _yaz(kok, [_kayit(T0 + i, "n", f"m{i}") for i in range(30)])
    s = ch.chat_yeni(YAYINCI, ":0", en_fazla=10)
    assert s.kesildi and len(s.mesajlar) == 10 and s.mesajlar[-1].icerik == "m29"


def test_chat_yeni_dinleyici_kapaliyken_bos(kok, ch):
    s = ch.chat_yeni(YAYINCI, "")
    assert s.mesajlar == [] and s.imlec == ":0"


# ---------------------------------------------------------------- olay_chat
def _olay_kur(kok):
    c = aday(an=T0 + 600)
    gun, no, kl = kok.ol.numara_ver(c, 60)
    kok.ol.meta_yaz(kl, gun, no, c, None)
    return (gun, no), c["an"]


def test_olay_chat_arti_eksi_60(kok):
    olay, an = _olay_kur(kok)
    kayitlar = [_kayit(an + d, "n", f"d{d}") for d in range(-100, 101, 5)]
    _yaz(kok, kayitlar)
    oc = kok.sv.olay_chat(olay)
    icerik = [m.icerik for m in oc.mesajlar]
    assert icerik[0] == "d-60" and icerik[-1] == "d60" and "d-65" not in icerik and "d65" not in icerik
    assert oc.olay_an == an and oc.bas == an - 60 and oc.son == an + 60 and not oc.kesildi
    assert oc.hiz.kova_sn == 5 and len(oc.hiz.sayilar) == 25 and oc.hiz.olay_kova == 12
    assert sum(oc.hiz.sayilar) == len(oc.mesajlar)
    oc2 = kok.sv.olay_chat(olay, once=10, sonra=10, kova_sn=2)
    assert [m.icerik for m in oc2.mesajlar][0] == "d-10" and oc2.hiz.kova_sn == 2


def test_olay_chat_veri_yok(kok):
    olay, _ = _olay_kur(kok)
    assert kok.sv.olay_chat(olay).mesajlar == []


def test_olay_bulunamazsa_hata(kok):
    with pytest.raises(kok.sv.ServisHatasi):
        kok.sv.olay_chat(("2026-01-10", 99))


# ---------------------------------------------------------------- yayin_bilgisi
def _jpeg(renk="red"):
    b = io.BytesIO()
    Image.new("RGB", (64, 36), renk).save(b, "JPEG")
    return b.getvalue()


class Yanit:
    def __init__(self, kod=200, icerik=b"", etag=None, tur="image/jpeg", konum=None):
        self.status_code, self.content = kod, icerik
        self.headers = {"Content-Type": tur} if tur else {}
        if etag:
            self.headers["ETag"] = etag
        if konum:
            self.headers["Location"] = konum
        self.kapandi = False

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def iter_content(self, n):
        for i in range(0, len(self.content), n):
            yield self.content[i:i + n]

    def close(self):
        self.kapandi = True


class Oturum:
    def __init__(self):
        self.istekler, self.kw, self.cevap = [], [], Yanit(200, _jpeg(), "e1")

    def get(self, url, headers=None, timeout=None, **kw):
        self.istekler.append((url, dict(headers or {})))
        self.kw.append(kw)
        if isinstance(self.cevap, Exception):
            raise self.cevap
        return self.cevap


def kanal(canli=True, izleyici=123, baslangic="2026-01-10T11:00:00Z", thumb="https://images.kick.com/a.jpg"):
    return {"slug": "TstYay", "stream_title": "Bugün oyun", "category": {"name": "Just Chatting"},
            "active_subscribers_count": 9,
            "stream": {"is_live": canli, "viewer_count": izleyici, "start_time": baslangic, "thumbnail": thumb, "language": "tr"}}


@pytest.fixture
def yb(kok):
    return importlib.import_module("olayani.yayin_bilgisi")


def test_isle_alanlar(kok, yb):
    o = Oturum()
    r = yb.isle([kanal()], o)["tstyay"]
    assert r["canli"] is True and r["baslik"] == "Bugün oyun" and r["kategori"] == "Just Chatting" and r["izleyici"] == 123
    assert r["dil"] == "tr" and r["abone_sayisi"] == 9 and r["izleyici_tepe"] == 123
    assert r["yayin_baslangic"] == pytest.approx(1768042800.0)       # 2026-01-10T11:00:00Z
    assert r["thumbnail_url"] == "https://images.kick.com/a.jpg" and r["thumb_etag"] == "e1"
    assert r["thumbnail_yol"].replace("\\", "/").endswith("thumb/tstyay.jpg") and Image.open(r["thumbnail_yol"]).format == "JPEG"
    veri, yas = yb.oku()
    assert veri["tstyay"]["canli"] is True and yas < 5
    sv = kok.sv.yayin_bilgisi_oku()["tstyay"]
    assert sv.canli and sv.izleyici == 123 and sv.baslik == "Bugün oyun" and sv.yayin_sn and sv.thumbnail_yol == r["thumbnail_yol"]


def test_thumbnail_sadece_degisince_indirilir(kok, yb):
    o = Oturum()
    yb.isle([kanal()], o)
    assert len(o.istekler) == 1
    yb.isle([kanal(izleyici=130)], o)                                  # 2 dk dolmadı: yeniden indirme yok
    assert len(o.istekler) == 1
    d = json.loads(yb.DOSYA.read_text())
    d["yayincilar"]["tstyay"]["thumb_zamani"] -= 300                   # süre doldu, aynı URL
    yb.DOSYA.write_text(json.dumps(d))
    o.cevap = Yanit(304)
    r = yb.isle([kanal()], o)["tstyay"]
    assert len(o.istekler) == 2 and o.istekler[1][1] == {"If-None-Match": "e1"}   # koşullu istek
    assert r["thumbnail_yol"] and r["thumb_etag"] == "e1"
    d = json.loads(yb.DOSYA.read_text())
    d["yayincilar"]["tstyay"]["thumb_zamani"] -= 300
    yb.DOSYA.write_text(json.dumps(d))
    o.cevap = Yanit(200, _jpeg("blue"), "e2")
    r = yb.isle([kanal(thumb="https://images.kick.com/b.jpg")], o)["tstyay"]    # URL değişti: koşulsuz indir
    assert o.istekler[2][1] == {} and r["thumb_etag"] == "e2" and r["thumbnail_url"].endswith("b.jpg")


def test_tepe_izleyici_ayni_yayinda_artar_yeni_yayinda_sifirlanir(kok, yb):
    o = Oturum()
    yb.isle([kanal(izleyici=100)], o)
    yb.isle([kanal(izleyici=150)], o)
    assert yb.isle([kanal(izleyici=120)], o)["tstyay"]["izleyici_tepe"] == 150
    assert yb.isle([kanal(izleyici=80, baslangic="2026-01-10T20:00:00Z")], o)["tstyay"]["izleyici_tepe"] == 80


def test_cevrimdisi_son_thumbnail_ve_tepe_kalir(kok, yb):
    o = Oturum()
    yb.isle([kanal(izleyici=200)], o)
    n = len(o.istekler)
    k = kanal(canli=False)
    k["stream"] = {"is_live": False, "viewer_count": 0, "start_time": "0001-01-01T00:00:00Z", "thumbnail": ""}
    r = yb.isle([k], o)["tstyay"]
    assert len(o.istekler) == n and r["canli"] is False and r["izleyici"] == 0 and r["yayin_baslangic"] is None
    assert r["izleyici_tepe"] == 200 and r["thumbnail_yol"] and r["son_canli_zamani"]
    k2 = {"slug": "bos", "stream": None}
    assert yb.isle([k2], o)["bos"]["canli"] is False


def test_thumbnail_hatasi_cokertmez(kok, yb):
    o = Oturum()
    o.cevap = ConnectionError("ag yok")
    assert yb.isle([kanal()], o)["tstyay"]["thumbnail_yol"] is None
    o.cevap = Yanit(200, b"resim degil", "x")
    assert yb.isle([kanal()], o)["tstyay"]["thumbnail_yol"] is None


def test_oku_bozuk_dosya(kok, yb):
    assert yb.oku() == ({}, None)
    yb.DOSYA.parent.mkdir(parents=True, exist_ok=True)
    yb.DOSYA.write_text("[1]")
    assert yb.oku() == ({}, None)
    assert kok.sv.yayin_bilgisi_oku() == {}


def test_yayin_basladi_kaydi(kok, yb):
    yb.isle([kanal()], Oturum())
    satir = [json.loads(s) for s in (kok.root / "data" / "durum" / "yayinlar.jsonl").read_text().splitlines()]
    assert satir and satir[0]["yayinci"] == "tstyay"


class SahteAPI:
    def __init__(self, kanallar):
        self.kanallar_listesi, self.s, self.cagri = kanallar, Oturum(), []

    def kanallar(self, sluglar):
        self.cagri.append(sluglar)
        return self.kanallar_listesi


def test_servis_yenile_aralik_ve_ag_yok(kok, monkeypatch):
    api = SahteAPI([kanal()])
    monkeypatch.setattr(kok.sv, "_kick_api", lambda: api)
    r = kok.sv.yayin_bilgisi_yenile()
    assert api.cagri == [["tstyay", "tstdiger"]] and r["tstyay"].canli
    kok.sv.yayin_bilgisi_yenile(en_az_aralik_sn=20)                    # taze: yeni istek yok
    assert len(api.cagri) == 1
    kok.sv.yayin_bilgisi_yenile(en_az_aralik_sn=0)
    assert len(api.cagri) == 2


def test_servis_yenile_ag_hatasi(kok, monkeypatch):
    import requests

    class Bozuk:
        s = None

        def kanallar(self, s):
            raise requests.ConnectionError("yok")
    monkeypatch.setattr(kok.sv, "_kick_api", lambda: Bozuk())
    with pytest.raises(kok.sv.AgHatasi):
        kok.sv.yayin_bilgisi_yenile()


def test_kick_url_canli_cevrimdisi(kok, yb):
    assert kok.sv.kick_url("tstyay") == "https://kick.com/tstyay/videos"       # bilgi yok
    yb.isle([kanal()], Oturum())
    assert kok.sv.kick_url("TstYay") == "https://kick.com/tstyay"
    d = json.loads(yb.DOSYA.read_text())
    d["yazildi"] -= 1000                                                        # 10 dk'dan eski bilgi: canlı sayılmaz
    yb.DOSYA.write_text(json.dumps(d))
    assert kok.sv.kick_url("tstyay") == "https://kick.com/tstyay/videos"
    k = kanal(canli=False)
    k["stream"] = None
    yb.isle([k], Oturum())
    assert kok.sv.kick_url("tstyay").endswith("/videos")


# ---------------------------------------------------------------- thumbnail güvenliği
def _thumb_dene(yb, url, cevap):
    o = Oturum()
    o.cevap = cevap
    r = yb.isle([kanal(thumb=url)], o)["tstyay"]
    return o, r


def test_thumbnail_istek_ayarlari(kok, yb):
    o = Oturum()
    yb.isle([kanal()], o)
    assert o.kw[0] == {"stream": True, "allow_redirects": False}
    assert o.cevap.kapandi is True                                         # bağlantı kapatıldı


@pytest.mark.parametrize("url", ["https://evil.example/a.jpg", "http://images.kick.com/a.jpg", "https://kick.com.evil.example/a.jpg",
                                 "https://notkick.com/a.jpg", "https://user@images.kick.com/a.jpg", "https://images.kick.com:8443/a.jpg",
                                 "file:///etc/passwd", "ftp://images.kick.com/a.jpg", "//images.kick.com/a.jpg"])
def test_thumbnail_guvensiz_url_istek_atilmaz(kok, yb, url):
    o, r = _thumb_dene(yb, url, Yanit(200, _jpeg(), "e"))
    assert o.istekler == [] and r["thumbnail_yol"] is None
    assert not yb.thumb_url_guvenli_mi(url)


@pytest.mark.parametrize("url", ["https://images.kick.com/a.jpg", "https://files.kick.com/x/y.webp", "https://kick.com/a.png",
                                 "https://IMAGES.KICK.COM/a.jpg"])
def test_thumbnail_guvenli_url(kok, yb, url):
    assert yb.thumb_url_guvenli_mi(url)


def test_thumbnail_yonlendirme_reddedilir(kok, yb):
    o, r = _thumb_dene(yb, "https://images.kick.com/a.jpg", Yanit(302, b"", None, tur="text/html", konum="http://169.254.169.254/"))
    assert len(o.istekler) == 1 and o.kw[0]["allow_redirects"] is False and r["thumbnail_yol"] is None
    o, r = _thumb_dene(yb, "https://images.kick.com/a.jpg", Yanit(301, _jpeg(), None, tur="text/html", konum="http://x"))
    assert r["thumbnail_yol"] is None


def test_thumbnail_3mb_asimi_reddedilir(kok, yb):
    buyuk = _jpeg() + b"\0" * 3_100_000
    o, r = _thumb_dene(yb, "https://images.kick.com/a.jpg", Yanit(200, buyuk, "e"))
    assert r["thumbnail_yol"] is None
    assert not (yb.THUMB / "tstyay.jpg").exists() and o.cevap.kapandi


def test_thumbnail_sinir_alti_kabul(kok, yb):
    o, r = _thumb_dene(yb, "https://images.kick.com/a.jpg", Yanit(200, _jpeg() + b"\0" * 100_000, "e"))
    assert r["thumbnail_yol"] and (yb.THUMB / "tstyay.jpg").exists()


@pytest.mark.parametrize("tur", ["text/html", "application/octet-stream", "", None, "video/mp4"])
def test_thumbnail_resim_olmayan_icerik_reddedilir(kok, yb, tur):
    o, r = _thumb_dene(yb, "https://images.kick.com/a.jpg", Yanit(200, _jpeg(), "e", tur=tur))
    assert r["thumbnail_yol"] is None


def test_thumbnail_resim_turu_buyuk_harf_ve_parametreli(kok, yb):
    o, r = _thumb_dene(yb, "https://images.kick.com/a.jpg", Yanit(200, _jpeg(), "e", tur="IMAGE/JPEG; charset=binary"))
    assert r["thumbnail_yol"]


def test_thumbnail_sahte_resim_pillow_dogrular(kok, yb):
    o, r = _thumb_dene(yb, "https://images.kick.com/a.jpg", Yanit(200, b"<html>" + b"x" * 500, "e", tur="image/jpeg"))
    assert r["thumbnail_yol"] is None and not (yb.THUMB / "tstyay.jpg").exists()
    kes = _jpeg()[:-200]                                                       # yarım/kesik JPEG
    o, r = _thumb_dene(yb, "https://images.kick.com/a.jpg", Yanit(200, kes, "e"))
    assert r["thumbnail_yol"] is None or Image.open(r["thumbnail_yol"]).size


def test_thumbnail_guvensiz_url_eski_resmi_korur(kok, yb):
    o = Oturum()
    yb.isle([kanal()], o)
    r = yb.isle([kanal(thumb="https://evil.example/x.jpg")], Oturum())["tstyay"]
    assert r["thumbnail_yol"] and (yb.THUMB / "tstyay.jpg").exists()


# ---------------------------------------------------------------- kick_dogrulandi / bulundu
def test_kick_dogrulandi_bilinmiyorsa_true_bulunmadiysa_false(kok, yb):
    assert kok.sv.yayinci_ozet("tstyay").kick_dogrulandi is True            # yayın bilgisi hiç alınmadı: bilinmiyor
    yb.isle([kanal()], Oturum(), ["tstyay"])
    assert kok.sv.yayinci_ozet("tstyay").kick_dogrulandi is True            # bulundu
    r = yb.isle([], Oturum(), ["tstyay", "tstdiger"])                        # Kick bu kanalları döndürmedi
    assert r["tstdiger"]["bulundu"] is False and r["tstdiger"]["canli"] is False
    assert kok.sv.yayinci_ozet("tstdiger").kick_dogrulandi is False
    assert kok.sv.yayinci_ozet("tstyay").kick_dogrulandi is False           # istenen ama bu turda dönmedi
    yb.isle([kanal()], Oturum(), ["tstyay"])
    assert kok.sv.yayinci_ozet("tstyay").kick_dogrulandi is True


def test_yenile_istenenleri_gecerli_slug_ile_sinirlar(kok, yb):
    api = SahteAPI([kanal()])
    yb.yenile(api, ["tstyay", "../kotu", "A B"])
    assert api.cagri == [["tstyay"]]
    s = yb.isle([], Oturum(), ["../kotu", "Gecerli"])
    assert list(s) == ["gecerli"]


def test_yayin_bilgisi_yenile_50sn_hiz_siniri(kok, monkeypatch):
    import requests

    class Bozuk:
        s, cagri = None, 0

        def kanallar(self, sl):
            Bozuk.cagri += 1
            raise requests.ConnectionError("yok")
    b = Bozuk()
    monkeypatch.setattr(kok.sv, "_kick_api", lambda: b)
    with pytest.raises(kok.sv.AgHatasi):
        kok.sv.yayin_bilgisi_yenile()
    assert Bozuk.cagri == 1
    assert kok.sv.yayin_bilgisi_yenile() == {} and Bozuk.cagri == 1          # başarısız denemeden sonra da 50 sn bekler
    assert kok.sv.yayin_bilgisi_yenile(en_az_aralik_sn=100) == {} and Bozuk.cagri == 1
    kok.sv._son_deneme["t"] -= 51
    with pytest.raises(kok.sv.AgHatasi):
        kok.sv.yayin_bilgisi_yenile()
    assert Bozuk.cagri == 2


def test_yayin_bilgisi_yenile_basarili_sonra_hiz_siniri(kok, monkeypatch):
    api = SahteAPI([kanal()])
    monkeypatch.setattr(kok.sv, "_kick_api", lambda: api)
    kok.sv.yayin_bilgisi_yenile()
    d = json.loads(kok.sv.yb_mod.DOSYA.read_text())
    d["yazildi"] -= 1000                                                       # dosya eski ama deneme taze
    kok.sv.yb_mod.DOSYA.write_text(json.dumps(d))
    kok.sv.yayin_bilgisi_yenile()
    assert len(api.cagri) == 1
    kok.sv._son_deneme["t"] -= 51
    kok.sv.yayin_bilgisi_yenile()
    assert len(api.cagri) == 2
