"""olayani/analiz: birlesik, gorsel, etiket_agirlik, puan, ornekler, llm.Sunucu, modeller (ağsız, GPU'suz, geçici kök)."""
import importlib
import json

import pytest


def _m(ad):
    return importlib.import_module("olayani.analiz." + ad)


def _cfg(kok, metin):
    with open(kok.root / "config.yaml", "a", encoding="utf-8") as f:
        f.write("\n" + metin + "\n")


# ------------------------------------------------------------------ birlesik.son_puan
def test_son_puan_llm_yok(kok):
    assert _m("birlesik").son_puan(62.34, None) == 62.3


def test_son_puan_varsayilan_agirlik(kok):
    assert _m("birlesik").son_puan(50, 100) == 80.0            # 0.4*50 + 0.6*100


def test_son_puan_agirlik_sifir(kok):
    b = _m("birlesik")
    assert b.son_puan(40, 90, agirlik={"sinyal": 0, "llm": 0}) == 40.0
    assert b.son_puan(40, 90, agirlik={"sinyal": 0, "llm": 1}) == 90.0


def test_son_puan_chatsiz(kok):
    assert _m("birlesik").son_puan(40, 80, chat_var=False) == 70.0   # 0.25*40 + 0.75*80


def test_sonuc_chatsiz_gerekce_notu(kok):
    b = _m("birlesik")
    ad = {"sinyal": {"puan": 40.0, "gerekce": "s", "bilesen": {}}, "llm": {"puan": 80, "neden": "komik", "saniye": 12, "kanca": "k"},
          "chat": None, "segmentler": [], "kareler": [], "sure": 30.0}
    s = b._sonuc(ad)
    assert s["puan"] == 70.0 and s["chat_var"] is False and "Chat kaydı yok" in s["gerekce"]
    ad["chat"] = {"bilesen": {}}
    assert "Chat kaydı yok" not in b._sonuc(ad)["gerekce"]


def test_ayar_config_ezer(kok):
    _cfg(kok, "analiz:\n  son: {sinyal: 1, llm: 0}\n  videoluk_esik: 70")
    b = _m("birlesik")
    assert b.ayar()["son"]["llm"] == 0.0 and b.ayar()["videoluk_esik"] == 70
    assert b.son_puan(33, 99) == 33.0


# ------------------------------------------------------------------ metin süzme / sinyal
def test_temiz_segmentler_halusinasyon(kok):
    b = _m("birlesik")
    seg = [{"bas": 0, "metin": "Altyazı M.K."}, {"bas": 1, "metin": "abone ol"}, {"bas": 2, "metin": "oha ne bu"},
           {"bas": 3, "metin": "oha ne bu"}, {"bas": 4, "metin": "gerçekten güzel"}]
    out = b.temiz_segmentler(seg)
    assert [s["metin"] for s in out] == ["oha ne bu", "gerçekten güzel"]


def test_transkript_sinyali(kok):
    b = _m("birlesik")
    assert b.transkript_sinyali([]) is None and b.transkript_sinyali(None) is None
    sakin = b.transkript_sinyali([{"bas": 0, "metin": "bugün hava güzel"}])
    gul = b.transkript_sinyali([{"bas": 0, "metin": "ahahaha ahaha hehehe"}])
    assert sakin == 0.0 and gul > 0.4
    assert 0 <= b.transkript_sinyali([{"bas": 0, "metin": "oha! vay! yok artık! lan! ahahaha ahaha hehehe"}] * 8) <= 1.0


# ------------------------------------------------------------------ gorsel.kare_zamanlari
@pytest.mark.parametrize("n", [1, 2, 3, 4, 5, 6])
def test_kare_zamanlari_sinirlar(kok, n):
    g = _m("gorsel")
    z = g.kare_zamanlari(30.0, 20.0, n)
    assert 1 <= len(z) <= n and z == sorted(z) and all(0.3 <= t <= 29.7 for t in z)


def test_kare_zamanlari_kenar(kok):
    g = _m("gorsel")
    assert g.kare_zamanlari(0) == [0.0]
    assert len(g.kare_zamanlari(30, None, 99)) <= 6 and len(g.kare_zamanlari(30, None, -3)) == 1
    z = g.kare_zamanlari(5.0, 100.0, 5)           # vurgu kesit dışında -> kırpılır
    assert all(0.3 <= t <= 4.7 for t in z)


# ------------------------------------------------------------------ etiket_agirlik
def _etiket_yaz(kok, satirlar):
    d = kok.root / "data"
    d.mkdir(exist_ok=True)
    (d / "etiketler.jsonl").write_text("\n".join(json.dumps(s) for s in satirlar) + "\n", encoding="utf-8")


def _sahte_sinyal(monkeypatch, tablo):
    cs = _m("chat_sinyal")

    def pencere_sinyali(yayinci, an):
        return {"bilesen": tablo[an]}
    monkeypatch.setattr(cs, "pencere_sinyali", pencere_sinyali)


def test_etiket_yok_carpan_bir(kok):
    ea = _m("etiket_agirlik")
    h = ea.hesapla(zorla=True)
    assert h["n"] == 0 and set(h["carpan"].values()) == {1.0}
    assert "Etiket yok" in ea.ozet_metin()


def test_etiket_tek_sinif_carpan_bir(kok, monkeypatch):
    ea = _m("etiket_agirlik")
    _etiket_yaz(kok, [{"olay_id": "a", "yayinci": "y", "an": 1, "etiket": "gercek"}])
    _sahte_sinyal(monkeypatch, {1: {"hiz": 0.9, "gulme": 0.8, "rutin": 0.1}})
    h = ea.hesapla(zorla=True)
    assert h["n_gercek"] == 1 and h["n_sahte"] == 0 and set(h["carpan"].values()) == {1.0}


def test_etiket_guven_ve_carpan(kok, monkeypatch):
    ea = _m("etiket_agirlik")
    _etiket_yaz(kok, [{"olay_id": "a", "yayinci": "y", "an": 1, "etiket": "gercek"},
                      {"olay_id": "b", "yayinci": "y", "an": 2, "etiket": "sahte"},
                      {"olay_id": "c", "yayinci": "y", "an": 3, "etiket": "kaldirildi"}])
    _sahte_sinyal(monkeypatch, {1: {"hiz": 1.0, "gulme": 1.0, "rutin": 0.0}, 2: {"hiz": 0.0, "gulme": 0.0, "rutin": 1.0}})
    h = ea.hesapla(zorla=True)
    assert h["n"] == 2 and h["guven"] == round(2 / 32, 3)
    assert h["carpan"]["chat_hiz"] > 1.0 and h["carpan"]["chat_rutin"] > 1.0       # rutin ağırlığı negatif: sahtede yüksekse ceza büyür
    assert all(0.5 <= v <= 1.5 for v in h["carpan"].values())


def test_etiket_kapali_bos(kok):
    _cfg(kok, "analiz:\n  etiketten_ogren: {aktif: false}")
    assert _m("etiket_agirlik").carpanlar() == {}


def test_puan_agirliklar_carpan_uygular(kok, monkeypatch):
    pn, ea = _m("puan"), _m("etiket_agirlik")
    monkeypatch.setattr(ea, "carpanlar", lambda: {"chat_hiz": 1.5, "chat_rutin": 0.5, "yok_anahtar": 9})
    w = pn.agirliklar()
    assert w["chat_hiz"] == pytest.approx(30.0) and w["chat_rutin"] == pytest.approx(-2.5) and "yok_anahtar" not in w
    assert w["ses_yukselme"] == 15


def test_puan_hicbir_sinyal_yok(kok):
    assert _m("puan").puan()["puan"] == 0.0


# ------------------------------------------------------------------ ornekler (leave-one-out)
def test_ornekler_leave_one_out(kok):
    ob = _m("ornekler")
    k1, k2 = "2026-11-27/001_burakoyunda_00-00-49_puan6", "2026-11-27/002_burakoyunda_01-00-10_puan9"
    ob.kaydet(k1, segmentler=[{"bas": 1, "metin": "BIRINCI_KONUSMA"}], tepe=1.0)
    ob.kaydet(k2, segmentler=[{"bas": 1, "metin": "IKINCI_KONUSMA"}], tepe=1.0)
    ob.kaydet("ALTIN", segmentler=[{"bas": 1, "metin": "ALTIN_KONUSMA"}], tepe=1.0)
    _etiket_yaz(kok, [{"olay_id": "burakoyunda_2026-11-27_00-00-49", "etiket": "gercek", "etiket_zamani": "1"},
                      {"olay_id": "burakoyunda_2026-11-27_01-00-10", "etiket": "gercek", "etiket_zamani": "2"},
                      {"olay_id": "x_2026-11-27_02-00-00", "etiket": "sahte", "sebep": "raid", "etiket_zamani": "3"}])
    m1 = ob.ornek_metni(k1)
    assert "BIRINCI_KONUSMA" not in m1 and "IKINCI_KONUSMA" in m1 and "ALTIN_KONUSMA" in m1 and "raid" in m1
    m2 = ob.ornek_metni(k2)
    assert "IKINCI_KONUSMA" not in m2 and "BIRINCI_KONUSMA" in m2
    assert "ALTIN_KONUSMA" not in ob.ornek_metni("ALTIN_x")
    assert ob.anahtar(k1) == "2026-11-27|burakoyunda|00-00-49"      # puan değişse de sabit


def test_ornekler_bos(kok):
    assert _m("ornekler").ornek_metni("2026-11-27/001_a_00-00-01_puan1") == ""


# ------------------------------------------------------------------ klasore_yaz
def test_klasore_yaz(kok, tmp_path):
    b = _m("birlesik")
    kl = kok.root / "output" / "2026-11-27" / "001_tstyay_00-00-49_puan6"
    kl.mkdir(parents=True)
    (kl / "meta.json").write_text(json.dumps({"yayinci": "tstyay", "eski": 1}), encoding="utf-8")
    (kl / ".kareler").mkdir()
    s = {"puan": 72.5, "sinyal_puani": 50.0, "llm_puani": 90.0, "videoluk": True, "gerekce": "Komik an.", "saniye": 65.4, "kanca": "Bak ne oldu",
         "hesap_zamani": 1, "bilesen": {}}
    b.klasore_yaz({"klasor": kl, "sonuc": s, "segmentler": [{"bas": 61, "metin": "ahaha"}]})
    assert json.loads((kl / "neden_olay.json").read_text())["puan"] == 72.5
    txt = (kl / "neden_olay.txt").read_text()
    assert "72/100" in txt or "73/100" in txt
    assert "Asıl an: kesitin 1:05" in txt and "Kanca: Bak ne oldu" in txt
    assert (kl / "hook.txt").read_text().strip() == "Bak ne oldu"
    assert (kl / "transkript.txt").read_text().startswith("[1:01] ahaha")
    m = json.loads((kl / "meta.json").read_text())
    assert m["eski"] == 1 and m["video_puani"] == 72.5 and m["video_degeri"]["videoluk"] is True and "gerekce" not in m["video_degeri"]
    assert not (kl / ".kareler").exists()


def test_klasore_yaz_kancasiz(kok):
    b = _m("birlesik")
    kl = kok.root / "o"
    kl.mkdir()
    (kl / "meta.json").write_text("{}", encoding="utf-8")
    s = {"puan": 10.0, "sinyal_puani": 10.0, "llm_puani": None, "videoluk": False, "gerekce": "", "saniye": None, "kanca": "", "hesap_zamani": 1}
    b.klasore_yaz({"klasor": kl, "sonuc": s})
    assert not (kl / "hook.txt").exists() and not (kl / "transkript.txt").exists() and "yorum analizi yok" in (kl / "neden_olay.txt").read_text()


# ------------------------------------------------------------------ llm.Sunucu / modeller
def test_sunucu_gorsel_model_yok(kok, monkeypatch):
    llm, mo = _m("llm"), _m("modeller")
    monkeypatch.setattr(mo, "yol", lambda ad: None if ad == "gemma_gorsel" else "/yok")
    with pytest.raises(FileNotFoundError, match="mmproj"):
        llm.Sunucu(gorsel=True).baslat()


def test_sunucu_model_yok(kok, monkeypatch):
    llm, mo = _m("llm"), _m("modeller")
    monkeypatch.setattr(mo, "yol", lambda ad: None)
    with pytest.raises(FileNotFoundError):
        llm.Sunucu().baslat()


def test_modeller_durum_gemma_gorsel(kok):
    d = _m("modeller").durum()
    assert d["gemma_gorsel"] is False and isinstance(d["whisper"], bool) and "dizin" in d


# ---------------------------------------------------------------- 2026-12-02: teknik etiketler ve kanca kuralı
@pytest.mark.parametrize("sebep,teknik", [("video yok", True), ("indirilememiş", True), ("VİDEO YÜKLENMEMİŞ", True), ("ses yok", True),
                                          ("AÇILIŞ SADECE BİRŞEY YOK", False), ("yayına giriş/selamlaşma", False), ("", False), ("komik değil", False),
                                          ("çekiliş", False)])
def test_teknik_sebep_icerik_ogrenmesine_girmez(sebep, teknik):
    from olayani.analiz import etiket_agirlik
    assert etiket_agirlik.teknik_mi(sebep) is teknik


@pytest.mark.parametrize("kanca,iyi", [("Rooftop'ta ne buldu?", False), ("Mary Jane'in sırrı neydi?", False), ("Yayıncı şoktaydı", False), ("", False),
                                       ("Burak motordan düşüp karısını suçladı", True), ("'Yayından sonra oraya gidicem' dedi", True)])
def test_bos_kanca_kurali(kanca, iyi):
    from olayani.analiz import llm
    assert llm.kanca_iyi_mi(kanca) is iyi
