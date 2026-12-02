import os
import time

from yardim import T0, YAYINCI, akis, chat_yaz, klip_yaz, sicrama, yayin_yaz


def tespit(K, **ayar):
    return K.tp.tespit_et(YAYINCI, {**K.tp.VARSAYILAN, **ayar})


def test_klasor_yoksa_bos(kok):
    assert tespit(kok) == []


def test_sicrama_tek_aday(kok):
    chat_yaz(kok.root, YAYINCI, sicrama())
    a = tespit(kok)
    assert len(a) == 1
    c = a[0]
    assert c["tur"] == "hiz" and T0 + 598 <= c["an"] <= T0 + 612
    assert c["an"] < c["tepki_merkez"] <= c["an"] + 12
    assert 8 < c["guc"] < 11
    assert c["pencere_mesaj"] > 100 and c["en_cok"]


def test_esik_anı_tepki_merkezinden_bagimsiz(kok):
    normal = akis(T0, 600, 1)
    burst = []
    for s in range(20):
        for k in range(10):
            icerik = "ohaaa" if s >= 15 else "normal"
            burst.append((T0 + 600 + s + k / 10, f"izleyici_{s}_{k}", icerik))
    son = akis(T0 + 620, 100, 1)
    chat_yaz(kok.root, YAYINCI, normal + burst + son)
    c = tespit(kok)[0]
    assert T0 + 600 <= c["an"] <= T0 + 603
    assert c["tepki_merkez"] > c["an"]


def test_tekrarlanabilir(kok):
    chat_yaz(kok.root, YAYINCI, sicrama())
    a1, a2 = tespit(kok), tespit(kok)
    assert a1 == a2


def test_esik_alti_aday_yok(kok):
    chat_yaz(kok.root, YAYINCI, sicrama(hiz=2))
    assert tespit(kok) == []


def test_esik_ayari_etkili(kok):
    chat_yaz(kok.root, YAYINCI, sicrama(hiz=4, sicrama_sn=20))
    assert len(tespit(kok, esik_kat=3.0)) == 1
    assert tespit(kok, esik_kat=20.0) == []


def test_soguma_icinde_iki_sicrama_tek_aday(kok):
    m = akis(T0, 600, 1) + akis(T0 + 600, 10, 10) + akis(T0 + 610, 30, 1) + akis(T0 + 640, 10, 10) + akis(T0 + 650, 100, 1)
    chat_yaz(kok.root, YAYINCI, m)
    assert len(tespit(kok)) == 1


def test_uzak_iki_sicrama_iki_aday(kok):
    m = sicrama(sonra_sn=400) + akis(T0 + 1100, 10, 10) + akis(T0 + 1110, 60, 1)
    chat_yaz(kok.root, YAYINCI, m)
    assert len(tespit(kok)) == 2


def test_dinleyici_boslugu_tabana_katilmaz(kok):
    # 300 sn 1/sn, 600 sn dinleyici kapalı, 200 sn 1/sn, sonra 2/sn (normalin 2 katı)
    m = akis(T0, 300, 1) + akis(T0 + 900, 200, 1) + akis(T0 + 1100, 40, 2) + akis(T0 + 1140, 60, 1)
    chat_yaz(kok.root, YAYINCI, m)
    assert tespit(kok) == []                      # boşluk atlanır: normal ~1, 2 kat < 3 kat
    assert len(tespit(kok, bosluk_sn=100000)) >= 1  # boşluk 0 mesajlı saniye sayılırsa normal düşer, sahte aday


def test_taban_min_dk_dolmadan_aday_yok(kok):
    chat_yaz(kok.root, YAYINCI, akis(T0, 100, 1) + akis(T0 + 100, 10, 10) + akis(T0 + 110, 50, 1))
    assert tespit(kok) == []
    chat_yaz(kok.root, "tstb", akis(T0, 100, 1) + akis(T0 + 100, 10, 10) + akis(T0 + 110, 50, 1))
    assert len(kok.tp.tespit_et("tstb", {**kok.tp.VARSAYILAN, "taban_min_dk": 1})) == 1


def test_klip_linki_tek_basina_aday(kok):
    chat_yaz(kok.root, YAYINCI, akis(T0, 400, 1))
    klip_yaz(kok.root, YAYINCI, [T0 + 200, T0 + 230])
    a = tespit(kok)
    assert len(a) == 1 and a[0]["tur"] == "klip" and a[0]["klip_sayisi"] == 2


def test_tek_klip_linki_aday_degil(kok):
    chat_yaz(kok.root, YAYINCI, akis(T0, 400, 1))
    klip_yaz(kok.root, YAYINCI, [T0 + 200])
    assert tespit(kok) == []


def test_olay_sonrasi_klipler_sayiya_eklenir(kok):
    chat_yaz(kok.root, YAYINCI, sicrama(sonra_sn=300))
    klip_yaz(kok.root, YAYINCI, [T0 + 400, T0 + 630, T0 + 660, T0 + 720, T0 + 900])  # 400: 25 sn'den önce, 900: 180 sn'den sonra
    a = tespit(kok)
    assert len(a) == 1 and a[0]["tur"] == "hiz"   # klip sinyali ayrı aday üretmez
    assert a[0]["klip_sayisi"] == 3 and len(a[0]["klip_linkleri"]) == 3


def test_son_sn(kok):
    t = time.time() - 800
    chat_yaz(kok.root, YAYINCI, sicrama(t0=t, sonra_sn=80))
    assert len(kok.tp.tespit_et(YAYINCI, kok.tp.ayarlar(), son_sn=3600)) == 1
    assert len(kok.tp.tespit_et(YAYINCI, kok.tp.ayarlar(), son_sn=500)) == 1
    assert kok.tp.tespit_et(YAYINCI, kok.tp.ayarlar(), son_sn=60) == []


def test_son_sn_eski_dosya_atlanir(kok):
    t = time.time() - 800
    f = chat_yaz(kok.root, YAYINCI, sicrama(t0=t, sonra_sn=80))
    eski = time.time() - 2 * 86400
    os.utime(f, (eski, eski))
    assert kok.tp.tespit_et(YAYINCI, kok.tp.ayarlar(), son_sn=3600) == []
    assert len(kok.tp.tespit_et(YAYINCI, kok.tp.ayarlar())) == 1


def test_vod_hesabi(kok):
    chat_yaz(kok.root, YAYINCI, sicrama())
    yayin_yaz(kok.root, YAYINCI, T0 - 1800)
    yayin_yaz(kok.root, YAYINCI, T0 + 5000)   # olaydan sonra başlayan yayın yok sayılır
    c = tespit(kok)[0]
    assert abs(c["vod_sn"] - (c["an"] - (T0 - 1800))) < 1
    assert 2390 < c["vod_sn"] < 2420
    assert c["yayin_baslangic"].startswith("2026-01-10T11:30:00")
    assert kok.tp.sure_yaz(2400) == "0:40:00"


def test_vod_bilinmiyorsa_none(kok):
    chat_yaz(kok.root, YAYINCI, sicrama())
    assert tespit(kok)[0]["vod_sn"] is None
