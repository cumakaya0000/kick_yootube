"""Yorum havuzu: öneri, seçim, görsel üretimi, hassas mesajların elenmesi (ağsız, LLM'siz, sahte chat)."""
import importlib
import json

import pytest


def _m(i, nick, icerik, t=1000.0):
    return {"id": "m%d" % i, "t": t + i, "saat": "00:%02d:00" % (i % 60), "nick": nick, "renk": "#ff8800", "rozetler": [], "icerik": icerik, "yanit": False}


@pytest.fixture
def yh(kok, monkeypatch):
    m = importlib.import_module("olayani.uretim.yorum_havuz")
    from olayani.uretim import hassas
    olay = kok.root / "output" / "2026-12-01" / "001_burakoyunda_00-01-02_puan5"
    olay.mkdir(parents=True)
    (olay / "meta.json").write_text(json.dumps({"yayinci": "burakoyunda", "kick_saati": "2026-12-01T00:01:02+03:00"}), encoding="utf-8")
    (olay / "neden_olay.txt").write_text("tracker işi bırakıldı", encoding="utf-8")
    ms = [_m(i, "kisi%d" % i, "ohaaaa") for i in range(10)] + [_m(20 + i, "g%d" % i, "sjsjsjsj") for i in range(6)]
    ms += [_m(40, "tek1", "tracker neydi"), _m(41, "tek2", "gerizekalı"), _m(42, "tek3", "ara 05551234567"), _m(43, "tek4", "@baskasi selam"), _m(44, "tek5", "x" * 200),
           _m(45, "amkcocu", "güzel yayın"), _m(46, "tek6", "bu oyun çok sıkıcı")]
    monkeypatch.setattr(m, "_mesajlar", lambda k: [dict(x, isaret=hassas.isaretler(x["icerik"])) for x in ms])
    m._ONBELLEK.clear()
    return m, olay


def test_havuz(yh):
    m, olay = yh
    h = m.havuz(olay)
    metinler = [y["metin"] for y in h["hepsi"]]
    for yasak in ("gerizekalı", "ara 05551234567", "güzel yayın"):
        assert yasak not in " ".join(metinler)
    assert not any("@" in t for t in metinler) and not any(len(t) > 120 for t in metinler)
    assert h["hepsi"][0]["sayi"] == 10 and h["hepsi"][0]["metin"] == "ohaaaa"
    assert metinler.count("ohaaaa") == 1            # aynı metin tek satır
    assert h["onerilen"] and len(h["onerilen"]) <= 40 and {y["id"] for y in h["onerilen"]} <= {y["id"] for y in h["hepsi"]}
    y = h["hepsi"][0]
    assert set(y) == {"id", "nick", "renk", "metin", "saat", "sayi", "komik", "neden"} and "10 kişi" in y["neden"]
    assert y["nick"].startswith("k***")         # varsayılan: maskeli nick


def test_otomatik_sec_ve_gorsel(yh):
    m, olay = yh
    a = m.otomatik_sec(olay, 3, tohum=7)
    assert a == m.otomatik_sec(olay, 3, tohum=7) and len(set(a)) == len(a) <= 3
    assert len(m.otomatik_sec(olay, 500, tohum=1)) == len(m.havuz(olay)["hepsi"])
    yol = m.gorseller(olay, a + ["../../etc/pw", "zzzzzzzzzz", a[0]])
    assert len(yol) == len(a) and all(p.parent == olay / "yorumlar" / "yagmur" and p.suffix == ".png" and p.stat().st_size > 200 for p in yol)
    assert yol[0].name.startswith("01_" + a[0])
    yol2 = m.gorseller(olay, a[:1])
    assert [p.name for p in (olay / "yorumlar" / "yagmur").glob("*.png")] == [yol2[0].name]       # eskiler silinir


def test_secim(yh):
    m, olay = yh
    assert m.secim_oku(olay) == {"mod": "yagmur", "idler": [], "tohum": None}
    s = m.secim_yaz(olay, mod="elle", idler=["0123456789", "../x", 5], tohum=42)
    assert s == {"mod": "elle", "idler": ["0123456789"], "tohum": 42} and m.secim_oku(olay) == s
    assert m.secim_yaz(olay, mod="saçma")["mod"] == "elle"
