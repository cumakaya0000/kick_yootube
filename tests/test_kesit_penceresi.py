"""Kesit penceresi kararı: bitis_karari, normale dönüş, an işareti, CDN izni, yetim işler, pencere_sonuc, ayar kuralları.
Ağ ve gerçek data/output yok (kok fixture'ı geçici kök kurar)."""
import importlib
import json
import time

import pytest

from test_kesit_motoru import ks, mt, hizli, _sahte_kaynak  # noqa: F401  (fixture'lar)
from yardim import T0, akis

P = {"on_pay_sn": 25, "son_pay_sn": 5, "min_sure_sn": 20, "max_sure_sn": 45}


# ----------------------------------------------------------------------------- bitis_karari
@pytest.mark.parametrize("p,chat,tepki,beklenen", [
    (P, 8, 3, (13, "chat_normal")),                  # chat normale geç döndü
    (P, 8, 12, (17, "tepki")),                       # tepki geç
    (P, -8, -3, (5, "tepki")),                       # ikisi de sıçramadan önce → en az olay + son_pay
    (P, -3, None, (5, "chat_normal")),
    (P, None, None, (15, "yedek")),                  # chat de tepki de yok → olay + 10, + son_pay
    (P, None, 2, (15, "yedek")),                     # tepki yedekten erken → yedek kazanır
    ({**P, "min_sure_sn": 40}, 0, None, (15, "min_sure")),
    (P, 30, None, (20, "max_sure")),
    (P, 15, None, (20, "chat_normal")),              # tam max sınırı (20+25=45) kırpılmaz
])
def test_bitis_karari(mt, p, chat, tepki, beklenen):
    assert mt.Motor.bitis_karari(p, chat, tepki) == beklenen


# ----------------------------------------------------------------------------- normale dönüş
def _chat(burst_sn, an):
    # 1 msj/sn taban, an'dan itibaren burst_sn boyunca 10/sn, sonra yine 1/sn (an sonrası 200 sn)
    return (akis(an - 700, 700, 1) + akis(an, burst_sn, 10) + akis(an + burst_sn, 200, 1))


def test_normale_donus_doner(kok):
    an = T0 + 700
    r = kok.tp.hiz_normale_donus(_chat(10, an), an, kok.tp.ayarlar())
    assert r["neden"] == "" and r["an"] is not None and an + 5 <= r["an"] <= an + 40
    assert r["tepe_an"] >= an and r["esik"] > r["taban"] >= 0.2


def test_normale_donus_donmez(kok):
    an = T0 + 700
    r = kok.tp.hiz_normale_donus(_chat(100, an), an, kok.tp.ayarlar(), ara_sn=60)
    assert r["an"] is None and r["neden"] == "donmedi"


def test_normale_donus_veri_yok(kok):
    an = T0 + 700
    r = kok.tp.hiz_normale_donus(akis(an - 700, 700, 1), an, kok.tp.ayarlar())
    assert r["an"] is None and r["neden"] == "veri_yok" and r["tepe_an"] is None


def test_normale_donus_tekrarlanabilir(kok):
    an = T0 + 700
    a = kok.tp.ayarlar()
    assert kok.tp.hiz_normale_donus(_chat(10, an), an, a) == kok.tp.hiz_normale_donus(_chat(10, an), an, a)


# ----------------------------------------------------------------------------- an işareti
@pytest.fixture
def ai(kok, mt, monkeypatch):
    m = importlib.import_module("olayani.an_isaret")
    monkeypatch.setattr(m, "DOSYA", kok.root / "data" / "an_isaretleri.jsonl")
    m.hata = importlib.import_module("olayani.servis").ServisHatasi
    return m


def _olay_kur(mt, **durum):
    durum = None if durum.pop("_yok", False) else durum
    b = mt.olay()
    from pathlib import Path
    kl = Path(b["klasor"])
    if durum is not None:
        (kl / "kesit_durumu.json").write_text(json.dumps(durum))
    return b, f"{b['yayinci']}_{b['tarih']}_{kl.name.split('_')[2]}"


def test_isaret_yaz_ve_en_son_gecerli(ai, mt):
    b, oid = _olay_kur(mt, kaynak="vod", pencere={"kesit": {"once_sn": 25}, "genis": {"once_sn": 60}})
    r = ai.an_isaretle(oid, "kesit", 10)
    assert r["fark_sn"] == pytest.approx(15, abs=0.01) and r["dosya"] == "kesit" and r["yayinci"] == b["yayinci"]
    ai.an_isaretle(oid, "kesit_genis", 50)          # geniş: başlangıç an-60 → isaret an-10 → fark 10
    liste = ai.an_isaretleri(oid)
    assert len(liste) == 1 and liste[0]["dosya"] == "kesit_genis" and liste[0]["fark_sn"] == pytest.approx(10, abs=0.01)
    assert len(ai.DOSYA.read_text().splitlines()) == 2        # eski satır dosyada kalır


def test_isaret_silindi_satiri(ai, mt):
    _, oid = _olay_kur(mt, kaynak="vod", pencere={"kesit": {"once_sn": 25}})
    ai.an_isaretle(oid, "kesit", 5)
    assert ai.an_isareti_sil(oid) is True and ai.an_isaretleri() == []
    assert ai.an_isareti_sil(oid) is False
    assert any(json.loads(s).get("silindi") for s in ai.DOSYA.read_text().splitlines())
    ai.an_isaretle(oid, "kesit", 6)                  # silindikten sonra yeniden işaretlenebilir
    assert len(ai.an_isaretleri(oid)) == 1


def test_isaret_bozuk_satir_atlanir(ai, mt):
    _, oid = _olay_kur(mt, kaynak="vod", pencere={"kesit": {"once_sn": 25}})
    ai.an_isaretle(oid, "kesit", 5)
    with open(ai.DOSYA, "a", encoding="utf-8") as f:
        f.write("{bozuk json\n[1,2]\n\n" + json.dumps({"fark_sn": 3}) + "\n")
    assert len(ai.an_isaretleri()) == 1


def test_isaret_elle_kesit_ve_gecersiz_girdi(ai, mt):
    _, oid = _olay_kur(mt, kaynak="elle")
    with pytest.raises(ai.hata):
        ai.an_isaretle(oid, "kesit", 5)
    for dosya, v in (("x", 5), ("kesit", -1), ("kesit", 99999), ("kesit", "abc"), ("kesit", float("nan"))):
        with pytest.raises(ai.hata):
            ai.an_isaretle(oid, dosya, v)
    with pytest.raises(ai.hata):
        ai.an_isaretle("../../etc", "kesit", 5)
    assert ai.an_isaretleri() == []


def _farklar(ai, yayinci, liste, ofset=0):
    for i, f in enumerate(liste, ofset):
        ai._ekle({"zaman": f"2026-11-25T10:00:{i:02d}+03:00", "olay_id": f"{yayinci}_2026-11-25_10-00-{i:02d}",
                  "yayinci": yayinci, "fark_sn": f})


def test_oneri_esik_alti_ve_ustu(ai):
    _farklar(ai, "tstyay", [15] * 19)
    r = ai.onerilen_on_pay("tstyay")
    assert r["isaret_sayisi"] == 19 and r["esik"] == 20 and r["onerilen_sn"] is None and r["medyan_fark_sn"] == 15
    _farklar(ai, "tstyay", [15], ofset=30)          # farklı olay_id'ler: 20. kayıt
    assert ai.onerilen_on_pay("tstyay")["onerilen_sn"] == 20       # P80(15)+5


@pytest.mark.parametrize("farklar,beklenen", [([100] * 20, 60), ([0] * 20, 10), ([-30] * 20, 10), ([5] * 10 + [30] * 10, 35)])
def test_oneri_sinirlari(ai, farklar, beklenen):
    _farklar(ai, "tstyay", farklar)
    assert ai.onerilen_on_pay("tstyay")["onerilen_sn"] == beklenen


def test_oneri_isaret_yok(ai):
    assert ai.onerilen_on_pay("tstyay") == {"isaret_sayisi": 0, "esik": 20, "onerilen_sn": None, "medyan_fark_sn": 0.0}


# ----------------------------------------------------------------------------- CDN izni
@pytest.fixture
def cdn(ks, monkeypatch):
    monkeypatch.setattr(ks.ortak, "_ek_izin", [])
    return ks.ortak


def test_cdn_gecerli_dagitim_kabul(cdn):
    u = "https://d26yk4abcd12.cloudfront.net/v/playlist.m3u8"
    assert cdn.url_gecerli(u) is False
    assert cdn.cdn_ekle(u) is True and cdn.url_gecerli(u) is True
    assert cdn.url_gecerli("https://d26yk4abcd12.cloudfront.net/baska.ts") is True
    assert cdn.url_gecerli("https://d99other0000.cloudfront.net/x") is False      # öbür dağıtım hâlâ kapalı


@pytest.mark.parametrize("u", [
    "https://evil.cloudfront.net/x", "https://x.cloudfront.net/x", "http://d26yk4abcd12.cloudfront.net/x",
    "https://a.d26yk4abcd12.cloudfront.net/x", "https://d26yk4abcd12.cloudfront.net.evil.com/x",
    "https://evil.com/d26yk4abcd12.cloudfront.net", "https://d26yk4abcd12.cloudfront.net@evil.com/x",
    "https://d26yk4abcd12.cloudfront.org/x", "https://cloudfront.net/x", "ftp://d26yk4abcd12.cloudfront.net/x", "", "::::"])
def test_cdn_reddedilir(cdn, u):
    assert cdn.cdn_ekle(u) is False and cdn.url_gecerli(u) is False


def test_cdn_en_cok_8_dinamik(cdn):
    urller = [f"https://d{i:010d}.cloudfront.net/x" for i in range(9)]
    for u in urller:
        assert cdn.cdn_ekle(u)
    assert len(cdn._ek_izin) == 8 and not cdn.url_gecerli(urller[0]) and cdn.url_gecerli(urller[8])
    assert cdn.url_gecerli("https://kick.com/x") and not cdn.url_gecerli("https://evil.com/x")   # sabit liste etkilenmez


# ----------------------------------------------------------------------------- yetim işler
def test_yetim_isleniyor_yeniden_baslar(mt):
    b = mt.olay()
    from pathlib import Path
    kl = Path(b["klasor"])
    (kl / "kesit_durumu.json").write_text(json.dumps({"durum": "isleniyor"}))
    (kl / "kesit.mp4").write_bytes(b"x")
    b2 = mt.olay()                                    # kesit.mp4 yok → alınmaz
    (Path(b2["klasor"]) / "kesit_durumu.json").write_text(json.dumps({"durum": "isleniyor"}))
    b3 = mt.olay()                                    # hazır → alınmaz
    (Path(b3["klasor"]) / "kesit_durumu.json").write_text(json.dumps({"durum": "hazir"}))
    (Path(b3["klasor"]) / "kesit.mp4").write_bytes(b"x")
    mo = mt.Motor()
    mo.yetim_isleri_topla()
    assert mo.medya_k.qsize() == 1
    assert mo.medya_k.get()["klasor"] == str(kl)


# ----------------------------------------------------------------------------- pencere_sonuc, medya zinciri, bildirim
PS = {"kesit_baslangic_sn": -25.0, "kesit_bitis_sn": 13.0, "bitis_nedeni": "chat_normal", "notlar": []}


def test_pencere_sonuc_durum_ve_meta_ve_api(mt, monkeypatch):
    monkeypatch.setattr("olayani.medya.kapak.kapak_uret", lambda kl: {"hata": None})
    monkeypatch.setattr("olayani.medya.kesit_isle", lambda kl, *a, **k: {"hatalar": []})
    _sahte_kaynak(mt, monkeypatch, None)
    monkeypatch.setattr(mt.Motor, "kes", lambda self, *a: {"dosyalar": {"kesit.mp4": {"sure": 38}}, "ofset": 0.2,
                                                            "gercek_kesit": 1.0, "gercek_genis": 1.0, "pencere_sonuc": dict(PS)})
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    mo.calistir(j)
    mo.medya_isle(mo.medya_k.get())
    kl = mt.ks.ortak.olay_klasoru(j["tarih"], j["no"])
    assert json.loads((kl / "kesit_durumu.json").read_text())["pencere_sonuc"] == PS
    assert json.loads((kl / "meta.json").read_text())["kesit"]["pencere_sonuc"] == PS
    assert mt.api.kesit_durumu(j["tarih"], j["no"]).pencere_sonuc == PS


def _medya_calistir(mt, monkeypatch, sonuclar, dosyalar=()):
    monkeypatch.setattr("olayani.kesit.motor.time.sleep", lambda s: None)
    monkeypatch.setattr("olayani.medya.kapak.kapak_uret", lambda kl: {"hata": None})
    cagri = []

    def isle(kl, *a, **k):
        cagri.append(1)
        return sonuclar[min(len(cagri), len(sonuclar)) - 1]
    monkeypatch.setattr("olayani.medya.kesit_isle", isle)
    b = mt.olay()
    from pathlib import Path
    for d in dosyalar:
        (Path(b["klasor"]) / d).write_bytes(b"x")
    mo = mt.Motor()
    mo.medya_isle(mo.ekle(b))
    return cagri, [x for x in mt.bildirimler() if x["tur"] == "kesit_hazir"][0]


def test_medya_zinciri_hata_bir_kez_yeniden_dener(mt, monkeypatch):
    cagri, bd = _medya_calistir(mt, monkeypatch, [{"hatalar": ["tepki: ffmpeg -9"]}, {"hatalar": []}],
                                ("taslak.mp4", "tepki.mp4", "ses_kurgu.wav"))
    assert len(cagri) == 2 and "taslak hazır" in bd["baslik"]
    cagri, _ = _medya_calistir(mt, monkeypatch, [{"hatalar": ["x"]}])
    assert len(cagri) == 2                              # hata sürerse de en çok 2 deneme


def test_bildirim_dosya_yok_ya_da_hata_uretilemedi(mt, monkeypatch):
    _, bd = _medya_calistir(mt, monkeypatch, [{"hatalar": []}], ("taslak.mp4",))
    assert "tepki" in bd["baslik"] and "ses" in bd["baslik"] and "taslak" not in bd["baslik"].split("—")[1]
    assert "üretilemedi" in bd["baslik"]


def test_bildirim_dosya_var_ama_hata_uretilemedi(mt, monkeypatch):
    _, bd = _medya_calistir(mt, monkeypatch, [{"hatalar": ["tepki: bulunamadı"]}] * 2, ("taslak.mp4", "tepki.mp4", "ses_kurgu.wav"))
    assert "tepki üretilemedi" in bd["baslik"] and "ses" not in bd["baslik"].split("—")[1]


# ----------------------------------------------------------------------------- ayar
def test_ayar_capraz_kurallar(ks):
    d = ks.ayar.dogrula
    assert "min_sure_sn" in d({"min_sure_sn": 50, "max_sure_sn": 40})
    assert "max_sure_sn" in d({"max_sure_sn": 20})                      # 20 < 25 + 5
    assert d({"max_sure_sn": 30}) == {}
    assert "genis_on_sn" in d({"genis_on_sn": 20})                      # < on_pay 25
    assert "genis_son_sn" in d({"genis_on_sn": 30, "genis_son_sn": 10})  # 40 < max 45
    assert d({"on_pay_sn": 40, "max_sure_sn": 50}) == {}                # 40+5=45 ≤ 50, genis_on 60 ≥ 40
    assert d({"on_pay_sn": 40}) == {}                                  # 40+5=45 ≤ 45 sınırda geçerli
    assert "max_sure_sn" in d({"on_pay_sn": 41})
    assert "hedef_sure_sn" in d({"hedef_sure_sn": 14})
    assert d({"hedef_sure_sn": 30, "mantikli_sinirlar": True, "whisper_sinirlar": False}) == {}
    assert "whisper_sinirlar" in d({"whisper_sinirlar": "evet"})
    assert "yayin_a_esik" in d({"yayin_a_esik": 40, "yayin_b_esik": 60})
    assert "yayin_puani_agirlik" in d({"yayin_puani_agirlik": {"uydurma": -1}})


def test_eski_ayar_adlari_cevrilir(ks):
    c = ks.ayar.eski_adlari_cevir({"kesit_once_sn": 30, "kesit_sonra_sn": 9, "genis_once_sn": 50, "genis_sonra_sn": 20})
    assert c == {"on_pay_sn": 30, "genis_on_sn": 50, "genis_son_sn": 20}             # kesit_sonra_sn atılır
    assert ks.ayar.eski_adlari_cevir({"kesit_once_sn": 30, "on_pay_sn": 28}) == {"on_pay_sn": 28}   # yeni ad kazanır
    assert ks.ayar.dogrula({"kesit_once_sn": 2}).keys() == {"on_pay_sn"}
    cfg = ks.kok.root / "config.yaml"
    cfg.write_text(cfg.read_text() + "\nkesit:\n  kesit_once_sn: 33\n  kesit_sonra_sn: 99\n  genis_sonra_sn: 40\n", encoding="utf-8")
    a = ks.ayar.oku()
    assert (a["on_pay_sn"], a["son_pay_sn"], a["genis_son_sn"]) == (33, 5, 40) and "kesit_once_sn" not in a
    assert ks.ayar.kaydet(kesit_once_sn=30)["on_pay_sn"] == 30
    assert "on_pay_sn: 30" in cfg.read_text()


@pytest.mark.parametrize("durum", [{"_yok": True}, {}, {"kaynak": ""}, {"kaynak": "elle"}, {"kaynak": "vod"},
                                   {"kaynak": "vod", "pencere": {"kesit": {}}}])
def test_isaret_baslangic_bilgisi_yoksa_hata(ai, mt, durum):
    _, oid = _olay_kur(mt, **durum)
    with pytest.raises(ai.hata):
        ai.an_isaretle(oid, "kesit", 5)
    assert ai.an_isaretleri() == []


def test_isaret_gercek_baslangic_ve_olay_kimligi_bicimleri(ai, mt):
    b, _ = _olay_kur(mt, kaynak="vod", gercek_bas_kesit=1_800_000_000.0)
    r = ai.an_isaretle(f"{b['tarih']}/{b['no']}", "kesit", 10)
    assert r["isaret_an"] == 1_800_000_010.0 and r["yayinci"] == b["yayinci"]
    r2 = ai.an_isaretle((b["tarih"], b["no"]), "kesit", 20)
    assert r2["video_sn"] == 20 and len(ai.an_isaretleri()) == 1 and ai.an_isaretleri()[0]["video_sn"] == 20


# ----------------------------------------------------------------------------- chat_durum, yeni_temizle, klip sayacı
@pytest.mark.parametrize("chat,tepki,durum,beklenen", [
    (None, None, "donmedi", (20, "chat_donmedi")),        # max_sure - on_pay (+son_pay kırpılır)
    (None, 3, "donmedi", (20, "chat_donmedi")),
    (None, None, "veri_yok", (15, "yedek")),
    (None, None, "", (15, "yedek")),
    (8, None, "donmedi", (13, "chat_normal")),            # chat_normal varsa durum yok sayılır
])
def test_bitis_karari_chat_durumu(mt, chat, tepki, durum, beklenen):
    assert mt.Motor.bitis_karari(P, chat, tepki, durum) == beklenen


def test_normale_donus_veri_erken_biterse_donmedi(kok):
    an = T0 + 700
    # sıçrama sonrası kayıt 12 sn'de kesilir (hâlâ yoğun) → sonrası "0 mesaj" sayılıp sahte dönüş OLMAMALI
    msj = akis(an - 700, 700, 1) + akis(an, 12, 10)
    r = kok.tp.hiz_normale_donus(msj, an, kok.tp.ayarlar())
    assert r["an"] is None and r["neden"] == "donmedi"


def test_yeni_temizle_dogrudan(mt, tmp_path):
    tmp_path = tmp_path / "kl"
    tmp_path.mkdir()
    for ad in ("kesit.yeni.mp4", "kesit_genis.yeni.mp4", "kesit.yeni.gecici.mp4", "kesit.mp4"):
        (tmp_path / ad).write_bytes(b"x")
    mt.Motor.yeni_temizle(tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["kesit.mp4"]


@pytest.mark.parametrize("tur", ["iptal", "engel", "gecici_son", "dogrulama"])
def test_basarisizlikta_yeni_mp4_silinir(mt, monkeypatch, tur):
    from pathlib import Path
    kn = mt.ks.kaynak
    mo = mt.Motor()
    b = mt.olay()
    kl = Path(b["klasor"])
    j = mo.ekle(b)

    def yeni_yaz():
        for ad in ("kesit.yeni.mp4", "kesit_genis.yeni.mp4"):
            (kl / ad).write_bytes(b"x")
    if tur == "dogrulama":
        _sahte_kaynak(mt, monkeypatch, None)
        monkeypatch.setattr(mt.Motor, "kes", lambda self, *a: yeni_yaz())      # None → bozuk çıktı
    else:
        hata = {"iptal": kn.Iptal(), "engel": kn.Engel("e"), "gecici_son": kn.Gecici("g")}[tur]

        def isi(self, j, sonuc):
            yeni_yaz()
            raise hata
        monkeypatch.setattr(mt.Motor, "kesit_isi", isi)
        if tur == "gecici_son":
            j["deneme"] = 99
    mo.calistir(j)
    assert not (kl / "kesit.yeni.mp4").exists() and not (kl / "kesit_genis.yeni.mp4").exists()


def test_her_izleyici_klibi_saatlik_sayaca_ayri_yazilir(mt, monkeypatch):
    from pathlib import Path
    mo = mt.Motor()
    b = mt.olay(saniye_once=300)
    j = mo.ekle(b, tur="klip")
    from test_kesit_motoru import _klip_log, _z
    _klip_log(mt, "tstyay", b, [{"zaman": _z(b, 10 * i), "klip_kanal": "tstyay", "klip_id": f"clip_CCCCCCCC0{i}", "nick": "n"}
                                for i in range(1, 4)])

    def klip_indir(slug, kid, hedef):
        p = Path(str(hedef) + ".mp4")
        p.write_bytes(b"x" * 2000)
        return p
    monkeypatch.setattr(mt.ks.kaynak, "klip_indir", klip_indir)
    monkeypatch.setattr(mt.Motor, "klip_bilgi", lambda self, f, kd, n: {"sure_sn": 5, "cozunurluk": "1x1", "boyut_bayt": 2000, "kucuk_resim_yol": ""})
    once = mo.saat_kullanim()
    mo.klip_isi(j, {"bayt": 0})
    ek = [g for g in mo.gecmis if g.get("tur") == "klip" and "/izleyici_" in g["olay"]]
    assert len(ek) == 3 and len({g["olay"] for g in ek}) == 3 and mo.saat_kullanim() >= once + 3
