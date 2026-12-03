"""Başlık/açıklama: elle yazma, tam açıklama sırası, yapay zekâ çıktısı denetimi + yeniden deneme + şablon (ağsız, sahte sunucu)."""
import importlib
import json

import pytest


class SahteSunucu:
    port = 1


@pytest.fixture
def ym(kok, monkeypatch):
    monkeypatch.setenv("OLAYANI_YOUTUBE_LLM", "0")
    m = importlib.import_module("olayani.yayin_metni")
    olay = kok.root / "output" / "2026-12-01" / "001_burakoyunda_00-01-02_puan5"
    olay.mkdir(parents=True)
    (olay / "meta.json").write_text(json.dumps({"yayinci": "burakoyunda", "kick_saati": "2026-12-01T00:01:02+03:00",
                                                "en_cok_yazilanlar": [{"mesaj": "Sadge", "adet": 9}]}), encoding="utf-8")
    (olay / "transkript.txt").write_text("[0:34] Tracker işini yapacağız diye girdik kardeşim.\n[0:36] Başka işlere kaydık.", encoding="utf-8")
    (olay / "neden_olay.json").write_text(json.dumps({"gerekce": "Tracker işinden vazgeçildi.", "kanca": "Tracker'dan vazgeçti"}), encoding="utf-8")
    return m, olay


IYI_BASLIK = "Burak Oyunda tracker işini bıraktı"
IYI_ACIKLAMA = "Burak Oyunda yayının sonunda tracker işine ara verdiklerini söylüyor. Chat bu habere Sadge yazarak tepki veriyor."


def test_oku_yaz_tam(ym):
    m, olay = ym
    d = m.oku(olay)
    assert d["baslik"] == "" and d["tesekkur"].startswith("Teşekkürler Burak Oyunda!") and d["kaynak"] == "" and d["elle_duzenlendi"] is False
    k = m.yaz(olay, baslik="  Benim\nbaşlığım \x07", aciklama="Kendi yazdığım açıklama.")
    assert k["baslik"] == "Benim başlığım" and k["kaynak"] == "elle" and k["elle_duzenlendi"] is True
    tam = m.tam_aciklama(olay)
    assert tam.startswith("Kendi yazdığım açıklama.") and m.oneri.DISCLAIMER in tam
    assert tam.rstrip().endswith(m.oneri.o.json_oku(olay / "yayin_metni.json")["tesekkur"].splitlines()[-1])        # teşekkür EN ALTTA
    assert tam.index(m.oneri.DISCLAIMER) < tam.index("Teşekkürler Burak Oyunda!")
    k = m.yaz(olay, hashtagler=["kick", "#burak oyunda"])
    assert k["hashtagler"] == ["#kick", "#burakoyunda"]


def test_uret_sablon_ve_elle_korunur(ym):
    m, olay = ym
    r = m.uret(olay)                                # model yok (env) -> şablon
    assert r["durum"] == "yazildi" and r["kaynak"] == "sablon" and r["baslik"] and r["aciklama"] and r["elle_duzenlendi"] is False
    m.yaz(olay, baslik="Elle başlık yazdım ben", aciklama="Elle açıklama.")
    r = m.uret(olay)
    assert r["durum"] == "atlandi" and r["baslik"] == "Elle başlık yazdım ben"
    r = m.uret(olay, uzerine_yaz=True)
    assert r["durum"] == "yazildi" and r["baslik"] != "Elle başlık yazdım ben"


def test_uret_llm_yeniden_dene(ym, monkeypatch):
    m, olay = ym
    cevaplar = [{"baslik": "İnanılmaz!", "aciklama": "İzleyin, inanılmaz bir an. Kaçırmayın bu videoyu.", "hashtagler": ["#a", "#b", "#c"]},
                {"baslik": IYI_BASLIK, "aciklama": IYI_ACIKLAMA, "hashtagler": ["burakoyunda", "kick", "tracker"]}]
    istemler = []
    monkeypatch.setattr(m, "_llm_cagir", lambda s, b, kacin, sic: istemler.append((kacin, b["not"])) or cevaplar.pop(0))
    r = m.uret(olay, not_metni="tracker konusu\nönemli", sunucu=SahteSunucu(), llm=True)
    assert r["kaynak"] == "llm" and r["deneme"] == 2 and r["baslik"] == IYI_BASLIK and r["hashtagler"][0] == "#burakoyunda"
    assert istemler[1][0] and istemler[0][1] == "tracker konusu önemli"           # ikinci denemeye sorunlar iletilir; not tek satıra indirilir
    assert any("reddedildi" in x for x in r["sorunlar"])


def test_uret_llm_hep_kotu_sablona_duser(ym, monkeypatch):
    m, olay = ym
    monkeypatch.setattr(m, "_llm_cagir", lambda *a: {"baslik": "x", "aciklama": "Aynı cümle burada. Aynı cümle burada.", "hashtagler": ["#a", "#b", "#c"]})
    r = m.uret(olay, sunucu=SahteSunucu(), llm=True)
    assert r["kaynak"] == "sablon" and r["deneme"] == 3 and len([x for x in r["sorunlar"] if "reddedildi" in x]) == 3


def test_llm_hatasi_sablon(ym, monkeypatch):
    m, olay = ym

    def patla(*a):
        raise ConnectionError("x")
    monkeypatch.setattr(m, "_llm_cagir", patla)
    r = m.uret(olay, sunucu=SahteSunucu(), llm=True)
    assert r["kaynak"] == "sablon" and any("LLM hatası" in x for x in r["sorunlar"])


@pytest.mark.parametrize("baslik,aciklama,parca", [
    (IYI_BASLIK, "Kesinlikle izleyin, burada çok şey oluyor ve hepsi çok ilginç gelişiyor sonunda.", "boş kalıp"),
    (IYI_BASLIK, "Burak Oyunda tracker işine ara verdiklerini söylüyor. Burak Oyunda tracker işine ara verdiklerini söylüyor.", "tekrar"),
    (IYI_BASLIK, "Burak Oyunda 42 kişiyle tracker işine ara verdiklerini söylüyor, chat Sadge yazıyor bu duruma.", "sayı"),
    (IYI_BASLIK, "Burak Oyunda tracker işine ara verdiklerini söylüyor, ayrıntı: https://x.com/a chat Sadge yazıyor.", "link"),
    (IYI_BASLIK, 'Burak Oyunda "bunu hiç söylemedi" diyor, tracker işine ara verdiklerini anlatıyor chat Sadge yazıyor.', "alıntı"),
    ("Resmi kanaldan tracker haberi", IYI_ACIKLAMA, "yasak"),
])
def test_kontrol_kotu(ym, baslik, aciklama, parca):
    m, _ = ym
    kaynak = "tracker işini yapacağız diye girdik Başka işlere kaydık Sadge Burak Oyunda"
    s = " ".join(m.kontrol(baslik, aciklama, kaynak, "Burak Oyunda"))
    assert s and (parca in s or parca == "yasak" and "yasak" in s)


def test_kontrol_iyi(ym):
    m, _ = ym
    assert m.kontrol(IYI_BASLIK, IYI_ACIKLAMA, "tracker Sadge ara verdik yayın sonunda Burak Oyunda", "Burak Oyunda") == []
