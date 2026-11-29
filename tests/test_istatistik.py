"""olayani.istatistik (diskten, artımlı önbellek) ve servis.istatistik_oku / yayinci_ozet / hiz_serisi."""
import importlib
import json
import os
import time

import pytest

from yardim import YAYINCI, iso

# Önbellek 72 saatten eski sayaçları atar → zamanlar GERÇEK "bugün"e göre kurulur (TR günü başı = G).
G = int((time.time() + 3 * 3600) // 86400) * 86400 - 3 * 3600
T0 = G + 15 * 3600
SIMDI = T0 + 3600 + 20          # bugün 16:00:20 TR (30 sn'nin katı + 20)
GUN_BASI = G


@pytest.fixture
def ist(kok):
    m = importlib.import_module("olayani.istatistik")
    m.sifirla()
    return m


def _yaz_ham(kok, ad, t_listesi, yayinci=YAYINCI):
    d = kok.root / "data" / "chat_logs" / yayinci
    d.mkdir(parents=True, exist_ok=True)
    with open(d / ad, "a", encoding="utf-8") as f:
        for t in t_listesi:
            f.write(json.dumps({"olay": "chat.message.sent", "veri": {"created_at": iso(t), "content": "x"}}) + "\n")
    return d / ad


def test_bugun_dun_sayilari(kok, ist):
    _yaz_ham(kok, "2026-01-10.jsonl", [T0 - 20 * 3600] * 5 + [T0 + i for i in range(10)])
    ist.guncelle()
    r = ist.yayinci_istatistigi(YAYINCI, SIMDI)
    assert r["bugun_mesaj"] == 10 and r["dun_mesaj"] == 5
    assert r["son_mesaj_zamani"] == T0 + 9


def test_artimli_sadece_yeni_baytlar_okunur(kok, ist, monkeypatch):
    f = _yaz_ham(kok, "2026-01-10.jsonl", [T0 + i for i in range(10)])
    cagrilar = []
    gercek = ist._tara_dosya
    monkeypatch.setattr(ist, "_tara_dosya", lambda yol, kayit, yb: (cagrilar.append(kayit.get("ofs", 0)), gercek(yol, kayit, yb))[1])
    assert ist.guncelle() is True
    boyut1 = f.stat().st_size
    assert ist.guncelle() is False and len(cagrilar) == 1            # değişmeyen dosya hiç taranmadı
    _yaz_ham(kok, "2026-01-10.jsonl", [T0 + 100 + i for i in range(5)])
    assert ist.guncelle() is True
    assert cagrilar == [0, boyut1]                                    # ikinci tarama eski kısmı atladı
    assert ist.yayinci_istatistigi(YAYINCI, SIMDI)["bugun_mesaj"] == 15


def test_yarim_satir_sayilmaz_tamamlaninca_sayilir(kok, ist):
    f = _yaz_ham(kok, "2026-01-10.jsonl", [T0])
    tam = json.dumps({"olay": "chat.message.sent", "veri": {"created_at": iso(T0 + 5), "content": "y"}})
    with open(f, "a") as fh:
        fh.write(tam[:40])                                            # satır yarıda
    ist.guncelle()
    assert ist.yayinci_istatistigi(YAYINCI, SIMDI)["bugun_mesaj"] == 1
    with open(f, "a") as fh:
        fh.write(tam[40:] + "\n")
    ist.guncelle()
    assert ist.yayinci_istatistigi(YAYINCI, SIMDI)["bugun_mesaj"] == 2


def test_onbellek_diske_yazilir_ve_yeniden_yuklenir(kok, ist, monkeypatch):
    _yaz_ham(kok, "2026-01-10.jsonl", [T0 + i for i in range(7)])
    ist.guncelle()
    d = json.loads(ist.ONBELLEK.read_text(encoding="utf-8"))
    assert d["surum"] == 2 and list(d["dosyalar"].values())[0]["ofs"] > 0 and YAYINCI in d["yayincilar"]
    ist.sifirla()                                                     # süreç yeniden başladı
    assert ist.guncelle() is False                                    # dosya zaten taranmış: hiç okunmaz
    assert ist.yayinci_istatistigi(YAYINCI, SIMDI)["bugun_mesaj"] == 7


def test_bozuk_onbellek_yeniden_kurulur(kok, ist):
    _yaz_ham(kok, "2026-01-10.jsonl", [T0 + i for i in range(3)])
    ist.ONBELLEK.parent.mkdir(parents=True, exist_ok=True)
    for bozuk in ("{bozuk", "[1,2]", '{"surum": 1}'):
        ist.ONBELLEK.write_text(bozuk)
        ist.sifirla()
        ist.guncelle()
        assert ist.yayinci_istatistigi(YAYINCI, SIMDI)["bugun_mesaj"] == 3


def test_gun_gecisi(kok, ist):
    _yaz_ham(kok, "2026-01-10.jsonl", [T0 + i for i in range(10)])
    _yaz_ham(kok, "2026-01-11.jsonl", [T0 + 86400 + i for i in range(4)])
    ist.guncelle()
    ertesi = SIMDI + 86400
    r = ist.yayinci_istatistigi(YAYINCI, ertesi)
    assert r["bugun_mesaj"] == 4 and r["dun_mesaj"] == 10
    assert r["hiz_bugun_baslangic"] == GUN_BASI + 86400
    assert ist.tr_gun_basi(SIMDI) == GUN_BASI and ist.tr_gun_basi(SIMDI, 1) == GUN_BASI - 86400


def test_seri_uzunluklari_ve_kova_yerlesimi(kok, ist):
    _yaz_ham(kok, "2026-01-10.jsonl", [SIMDI - 15] * 3 + [SIMDI - 25] * 2 + [SIMDI - 400])
    ist.guncelle()
    r = ist.yayinci_istatistigi(YAYINCI, SIMDI)
    assert len(r["hiz_30dk"]) == 60 and len(r["hiz_2sa"]) == 60 and len(r["hiz_bugun_saatlik"]) == 24
    assert len(r["son30dk"]) == 30 and len(r["son2sa"]) == 120
    assert len(r["hiz_bugun"]) == int((SIMDI - GUN_BASI) // 600) + 1
    assert r["hiz_30dk"][-1] == 3 and r["hiz_30dk"][-2] == 2          # son 30 sn'lik kova / bir önceki
    assert sum(r["hiz_30dk"]) == 6 and sum(r["hiz_2sa"]) == 6
    assert sum(r["hiz_bugun_saatlik"]) == 6 and r["hiz_bugun_saatlik"][16] == 3 and r["hiz_bugun_saatlik"][15] == 3   # TR saatleri
    assert sum(r["hiz_bugun"]) == 6


def test_olmayan_yayinci_bos_ama_dogru_uzunlukta(kok, ist):
    r = ist.yayinci_istatistigi("yok", SIMDI)
    assert r["bugun_mesaj"] == 0 and len(r["hiz_30dk"]) == 60 and r["son_mesaj_zamani"] is None


def test_yayin_araliklari_bosluk(kok, ist):
    _yaz_ham(kok, "2026-01-10.jsonl", [T0 + i * 10 for i in range(10)] + [T0 + 4000 + i * 10 for i in range(5)])
    ist.guncelle()
    ar = ist.yayinci_istatistigi(YAYINCI, T0 + 4200)["yayin_araliklari"]
    assert len(ar) == 2 and ar[0][0] == T0 and T0 + 3960 <= ar[1][0] <= T0 + 4000   # 30 sn kova
    assert ist.aralik_bul({}) == []


def test_cok_eski_dosya_taranmaz(kok, ist):
    f = _yaz_ham(kok, "2026-01-10.jsonl", [T0])
    eski = time.time() - 5 * 86400
    os.utime(f, (eski, eski))
    ist.guncelle()
    assert ist.tum_yayincilar() == []


def test_tum_yayincilar_ve_birden_cok(kok, ist):
    _yaz_ham(kok, "2026-01-10.jsonl", [T0], "bbb")
    _yaz_ham(kok, "2026-01-10.jsonl", [T0], "aaa")
    ist.guncelle()
    assert ist.tum_yayincilar() == ["aaa", "bbb"]


def test_kucuk_dosya_baslangica_doner(kok, ist):
    f = _yaz_ham(kok, "2026-01-10.jsonl", [T0 + i for i in range(5)])
    ist.guncelle()
    f.write_text(f.read_text().splitlines()[0] + "\n")                # dosya küçüldü/yeniden yazıldı
    ist.guncelle()                                                    # çökmemeli
    assert ist.yayinci_istatistigi(YAYINCI, SIMDI)["bugun_mesaj"] >= 1


# ------------------------------------------------------------ servis katmanı (gerçek "şimdi" ile)
def _simdiye_yaz(kok, n, yayinci=YAYINCI):
    t = time.time()
    return _yaz_ham(kok, time.strftime("%Y-%m-%d") + ".jsonl", [t - 5 - i * 0.01 for i in range(n)], yayinci)


def test_servis_istatistik_dinleyici_kapaliyken_dolu(kok, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: None)
    _simdiye_yaz(kok, 12, "tstyay")
    _simdiye_yaz(kok, 3, "tstdiger")
    ist = kok.sv.istatistik_oku()
    assert [o.ad for o in ist.yayincilar] == ["tstyay", "tstdiger"]   # config sırası
    assert ist.genel.mesaj_bugun_disk == 15 and ist.genel.kayip_bugun == 0 and ist.genel.kayip_orani == 0.0
    assert ist.genel.dakika_toplam_mesaj == 15
    o = ist.yayincilar[0]
    assert o.bugun_mesaj == 12 and len(o.hiz_30dk) == 60 and len(o.hiz_2sa) == 60 and len(o.hiz_bugun_saatlik) == 24
    assert o.canli is False and o.sessiz_sn == 0 and o.son_mesaj_sn_once > 0 and o.kick_dogrulandi is True       # yayın bilgisi hiç alınmadı: bilinmiyor → True


def test_servis_kayip_orani(kok, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: None)
    _simdiye_yaz(kok, 8)
    kok.dr.atomik_yaz(kok.dr.DURUM_KLASORU / "tunel_durum.json", {"yazildi": time.time(), "kayip_gunluk": {kok.sv.bugun(): 2}})
    g = kok.sv.istatistik_oku().genel
    assert g.kayip_bugun == 2 and g.kayip_orani == pytest.approx(0.2)


def test_servis_onbellek_artimli_sonuc_dogru(kok):
    _simdiye_yaz(kok, 5)
    assert kok.sv.yayinci_ozet(YAYINCI).bugun_mesaj == 5
    _simdiye_yaz(kok, 4)
    assert kok.sv.yayinci_ozet(YAYINCI).bugun_mesaj == 9


def test_servis_hiz_serisi(kok):
    _simdiye_yaz(kok, 6)
    for aralik, kova, n in (("30dk", 30, 60), ("2sa", 120, 60), ("saatlik", 3600, 24)):
        s = kok.sv.hiz_serisi(YAYINCI, aralik)
        assert s["kova_sn"] == kova and len(s["sayilar"]) == n and sum(s["sayilar"]) == 6 and "baslangic" in s, aralik
    b = kok.sv.hiz_serisi(YAYINCI, "bugun")
    assert b["kova_sn"] == 600 and sum(b["sayilar"]) == 6
    with pytest.raises(kok.sv.AyarHatasi):
        kok.sv.hiz_serisi(YAYINCI, "yıl")


def test_servis_yayinci_ozet_bos(kok):
    o = kok.sv.yayinci_ozet("hic_yok")
    assert o.bugun_mesaj == 0 and o.son_an is None and len(o.hiz_30dk) == 60 and o.yayin_araliklari == []


def test_son_yayin_bitis_cevrimdisi(kok):
    _simdiye_yaz(kok, 3)
    o = kok.sv.yayinci_ozet(YAYINCI)
    assert o.canli is False and abs(o.son_yayin_bitis - (time.time() - 5)) < 5


def test_dinleyici_mesaj_bugun_diskten(dinle_mod, kok):
    """Dinleyici yeniden başlasa da (alici=None, bellek sıfır) sayaç diskten gelir."""
    mod, _ = dinle_mod
    _simdiye_yaz(kok, 21)
    d = mod.Dinleyici([YAYINCI], 0)
    d.alici = None
    s = d.durum_sozlugu()
    assert s["sayac"]["mesaj_bugun"] == 21 and s["yayincilar"][0]["bugun_mesaj"] == 21


def test_dun_ayni_saate_kadar(kok, ist):
    # dün 10:00 TR (bugün 16:00:20'ye kadar sayılır) x4, dün 20:00 TR (henüz o saate gelinmedi) x6
    _yaz_ham(kok, "2026-01-10.jsonl", [G - 14 * 3600] * 4 + [G - 4 * 3600] * 6 + [T0] * 2)
    ist.guncelle()
    r = ist.yayinci_istatistigi(YAYINCI, SIMDI)
    assert r["dun_mesaj"] == 10 and r["dun_ayni_saate"] == 4 and r["bugun_mesaj"] == 2
    erken = ist.yayinci_istatistigi(YAYINCI, G + 60)                        # bugün 00:01 → dünden sadece ilk dakika
    assert erken["dun_ayni_saate"] == 0
    assert ist.yayinci_istatistigi("yok", SIMDI)["dun_ayni_saate"] == 0


def test_servis_mesaj_dun_ayni_saate_kadar(kok, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: None)
    gec = time.time() - G_BUGUN()
    if not 1800 < gec < 82800:
        pytest.skip("gün başına/sonuna çok yakın; dünün 'aynı saatine kadar' ayrımı yapılamaz")
    gb = G_BUGUN()
    _yaz_ham(kok, "2026-01-09.jsonl", [gb - 86400 + 600] * 3 + [gb - 600] * 4, "tstyay")
    _yaz_ham(kok, "2026-01-09.jsonl", [gb - 86400 + 900] * 2, "tstdiger")
    g = kok.sv.istatistik_oku().genel
    assert g.mesaj_dun == 9 and g.mesaj_dun_ayni_saate_kadar == 5


def G_BUGUN():
    return int((time.time() + 3 * 3600) // 86400) * 86400 - 3 * 3600
