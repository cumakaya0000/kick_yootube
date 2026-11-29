"""olayani/analiz/chat_sinyal.py ve puan.py birim testleri (ağsız; gerçek config.yaml'a yazılmaz)."""
import importlib

import pytest


@pytest.fixture
def cs(kok):
    return importlib.import_module("olayani.analiz.chat_sinyal")


@pytest.fixture
def pn(kok):
    return importlib.import_module("olayani.analiz.puan")


def _m(*icerikler, nick="n"):
    return [{"t": float(i), "nick": f"{nick}{i}", "icerik": ic} for i, ic in enumerate(icerikler)]


# ----------------------------------------------------------------------------------- chat_sinyal
def test_tepki_sayimlari(cs):
    ms = _m("ahahahaha", "sjsjsjsj", "ohaaaa", "ASDFGHJKL", "KESİNLİKLE İNANILMAZ", "hoş geldin", "!katıl", "merhaba", "normal laf")
    f = cs.tepki_ozellikleri(ms)
    s = f["sayac"]
    assert f["mesaj"] == 9 and f["yazar"] == 9
    assert s["gulme"] == 2 and s["sok"] == 1 and s["rutin"] == 3
    assert s["buyuk"] >= 1
    assert f["tepki_yazar"]["gulme"] == 2


def test_klavye_cirpmasi(cs):
    f = cs.tepki_ozellikleri(_m("asdkjhqwe", "qwpoeiruty"))
    assert f["sayac"].get("klavye", 0) >= 1


def test_klip_regex(cs):
    assert cs.KLIP_RE.search("bak https://kick.com/rraenee/clips/clip_01ABCDEFGHJK")
    assert cs.KLIP_RE.search("kick.com/rraenee?clip=clip_01ABCDEFGHJK")
    assert cs.KLIP_RE.search("clip_01ABCDEFGHJKLM")
    assert not cs.KLIP_RE.search("kick.com/rraenee") and not cs.KLIP_RE.search("clip_kisa")


def test_klip_linki_rutin_sayilmamali(cs):
    assert cs.tepki_ozellikleri(_m("https://kick.com/x/clips/clip_01ABCDEFGHJK"))["sayac"].get("klip") == 1


def test_buyuk_harf_esigi(cs):
    assert cs._buyuk_mu("HAYIR OLMAZ") and not cs._buyuk_mu("Hayır olmaz") and not cs._buyuk_mu("EVET")   # <5 harf sayılmaz


def test_rutin_tepkiye_girmez(cs):
    f = cs.tepki_ozellikleri(_m("hoş geldin", "hoşgeldin abi", "!komut", "teşekkürler abone"))
    assert f["sayac"] == {"rutin": 4} and f["en_buyuk_grup"] == 0


def test_bos_liste(cs):
    f = cs.tepki_ozellikleri([])
    assert f["mesaj"] == 0 and f["yazar"] == 0 and f["sayac"] == {} and f["en_buyuk_grup"] == 0
    r = cs.puanla([], 35)
    assert all(v == 0 for v in r["bilesen"].values())      # n=0 → bölme hatası yok


def test_normal_hiz_none_ise_hiz_sifir(cs):
    ms = _m(*["ohaaa"] * 50)
    r = cs.puanla(ms, 10, normal_hiz=None)
    assert r["bilesen"]["hiz"] == 0 and r["ham"]["hiz_kat"] == 0.0
    assert r["bilesen"]["sok"] == 1.0


def test_hiz_normale_gore(cs):
    ms = _m(*["x"] * 100)
    assert cs.puanla(ms, 10, normal_hiz=10)["bilesen"]["hiz"] == 0.0        # 1x normal
    assert cs.puanla(ms, 10, normal_hiz=2)["bilesen"]["hiz"] == 1.0         # 5x → tavan
    assert 0 < cs.puanla(ms, 10, normal_hiz=5)["bilesen"]["hiz"] < 1        # 2x


def test_bilesenler_0_1_araliginda(cs):
    r = cs.puanla(_m("ahaha", "ohaaa", "ASDFGHJK", "selam", "kick.com/a/clips/clip_0123456789AB"), 5, 0.1)
    assert all(0.0 <= v <= 1.0 for v in r["bilesen"].values())


def test_ortak_tepki_cok_kisi(cs):
    r = cs.puanla(_m(*["ohaaa"] * 15), 10, None)
    assert r["bilesen"]["ortak_tepki"] == 1.0
    assert cs.puanla(_m("ohaaa"), 10, None)["bilesen"]["ortak_tepki"] < 0.1


def test_pencere_sinyali_kayit_yok_none(cs):
    assert cs.pencere_sinyali("yok_yayinci", 1_700_000_000.0) is None


# ----------------------------------------------------------------------------------- puan
@pytest.fixture
def ayar(pn, monkeypatch):
    """puan.ayar_oku taklidi; gerçek config.yaml okunmaz/yazılmaz."""
    d = {}
    monkeypatch.setattr(pn, "ayar_oku", lambda: d)
    return d


def test_bilesen_yokken_sifir(pn, ayar):
    r = pn.puan()
    assert r["puan"] == 0.0 and "ölçülebilir" in r["gerekce"] and all(v is None for v in r["bilesen"].values())


def test_eksik_bilesende_agirlik_yeniden_dagilir(pn, ayar):
    sadece_chat = {"hiz": 1.0, "gulme": 1.0, "sok": 1.0, "klavye": 0, "buyuk": 0, "emote": 0, "klip": 0, "ortak_tepki": 1.0, "rutin": 0}
    p1 = pn.puan(chat=sadece_chat)["puan"]
    assert p1 == 100.0            # ses/transkript yok → yalnız chat ağırlıkları, hepsi tam → 100
    tam_ses = {"yukselme": 6, "bagirma": 6, "aki": 6}
    assert pn.puan(chat=sadece_chat, ses=tam_ses)["puan"] == 100.0
    yarim = pn.puan(chat={**sadece_chat, "hiz": 0.0, "gulme": 0, "sok": 0, "ortak_tepki": 0})["puan"]
    assert yarim == 0.0


def test_ses_eklenince_oran_degisir(pn, ayar):
    chat0 = {"hiz": 0, "gulme": 0, "ortak_tepki": 0, "rutin": 0}
    assert pn.puan(chat=chat0)["puan"] == 0.0
    assert pn.puan(chat=chat0, ses={"yukselme": 6, "bagirma": 6, "aki": 6})["puan"] == pytest.approx(100 * 35 / 75, abs=0.1)


def test_negatif_rutin_agirligi_dusurur(pn, ayar):
    c = {"hiz": 1.0, "gulme": 1.0, "ortak_tepki": 1.0}
    temiz = pn.puan(chat={**c, "rutin": 0.0})["puan"]
    rutinli = pn.puan(chat={**c, "rutin": 1.0})["puan"]
    assert rutinli < temiz and rutinli >= 0
    assert pn.puan(chat={"hiz": 0, "rutin": 1.0})["puan"] == 0.0        # 0'ın altına inmez
    assert "rutin" in pn.puan(chat={**c, "rutin": 0.8})["gerekce"]


def test_ayarda_agirlik_degisince_sonuc_degisir(pn, ayar):
    chat = {"hiz": 1.0, "gulme": 0.0, "ortak_tepki": 0.0, "rutin": 0}
    ses = {"yukselme": 0, "bagirma": 0, "aki": 0}
    varsayilan = pn.puan(chat=chat, ses=ses)["puan"]
    ayar["analiz"] = {"agirlik": {"chat_hiz": 80}}
    assert pn.agirliklar()["chat_hiz"] == 80.0
    assert pn.puan(chat=chat, ses=ses)["puan"] > varsayilan


def test_agirlik_parametresi_ve_bilinmeyen_anahtar(pn, ayar):
    ayar["analiz"] = {"agirlik": {"uydurma": 5, "ses_onset": "bozuk"}}   # bozuk değer → varsayılana düşer, çökmez
    assert pn.agirliklar() == pn.VARSAYILAN
    w = {**pn.VARSAYILAN, "chat_hiz": 0, "chat_tepki": 0, "ses_yukselme": 10, "ses_bagirma": 0, "ses_onset": 0}
    assert pn.puan(chat={"hiz": 1}, ses={"yukselme": 3}, agirlik=w)["puan"] == 50.0


def test_transkript_llm_yoksa_gerekce_belirtir(pn, ayar):
    ayar["analiz"] = {"agirlik": {"transkript": 10, "llm": 10}}
    r = pn.puan(chat={"hiz": 0.5, "gulme": 0.5, "ortak_tepki": 0.5, "rutin": 0})
    assert "Henüz yok" in r["gerekce"] and "konuşma içeriği" in r["gerekce"]
    assert pn.puan(chat={"hiz": 0}, transkript=1.0, llm=1.0)["puan"] > 0


def test_config_yazilmaz(pn, ayar, kok):
    onceki = (kok.root / "config.yaml").read_bytes()
    pn.puan(chat={"hiz": 1.0}); pn.agirliklar()
    assert (kok.root / "config.yaml").read_bytes() == onceki
