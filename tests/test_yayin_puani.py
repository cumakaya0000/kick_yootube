"""Model/ağ gerektirmeyen yayın potansiyeli sıralama testleri."""
from olayani.kesit.yayin_puani import degerlendir


def test_gercek_tepki_sessiz_ve_muzik_suphesini_gecer():
    tepki = degerlendir({"chat_tepki": .9, "katilimci": .8, "ortak_tepki": .9,
                         "ses_tepki": .9, "kanca": .8, "butunluk": .9, "konusma": .7})
    sessiz = degerlendir({"sessizlik_cezasi": 1})
    muzik = degerlendir({"muzik_cezasi": 1, "konusma": .05, "ses_tepki": .1})
    assert tepki["yayin_puani"] > muzik["yayin_puani"]
    assert tepki["yayin_puani"] > sessiz["yayin_puani"]
    assert muzik["yayin_puani"] < 20 and sessiz["yayin_puani"] < 20
    assert tepki["yayin_sinif"] == "A"
    assert sessiz["yayin_sinif"] == "C"


def test_rutin_ve_spam_cezasi_siralamayi_degistirir():
    normal = degerlendir({"chat_tepki": .8, "katilimci": .8, "ortak_tepki": .7,
                          "ses_tepki": .5, "kanca": .7, "butunluk": .8})
    rutin = degerlendir({"chat_tepki": .8, "katilimci": .8, "ortak_tepki": .7,
                         "ses_tepki": .5, "kanca": .7, "butunluk": .8,
                         "rutin_cezasi": 1, "spam_cezasi": 1})
    assert normal["yayin_puani"] > rutin["yayin_puani"]
