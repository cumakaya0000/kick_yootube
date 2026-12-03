"""Adres onayı/doğrulama (adres.py + servis.adres_*), sessizlik bandı verisi, tek dinleyici (dinle.py / servis.baslat)."""
import importlib
import json
import os
import sys
import time
from types import SimpleNamespace

import pytest

from yardim import YAYINCI, chat_yaz, akis

ADRES1 = "https://adres-bir.example/kick/webhook"
ADRES2 = "https://adres-iki.example/kick/webhook"


@pytest.fixture
def ao(kok, monkeypatch):
    """Sahte saat + sahte tünel durumu + sahte dinleyici süreci/durumu kurucuları."""
    saat = {"t": time.time()}
    fake = SimpleNamespace(time=lambda: saat["t"])
    monkeypatch.setattr(kok.sv.adres_mod, "time", fake)
    D = kok.dr.DURUM_KLASORU

    def tunel(adres=ADRES1, acik=True):
        kok.dr.atomik_yaz(D / "tunel_durum.json", {"acik": acik, "webhook_url": adres, "yazildi": saat["t"], "durum": "calisiyor"})

    def dinleyici(calisiyor=True, canli=True, baslangic=None, yayincilar=None):
        if not calisiyor:
            monkeypatch.setattr(kok.sv, "surec_bul", lambda: None)
            return
        pid = os.getpid()
        monkeypatch.setattr(kok.sv, "surec_bul", lambda: kok.sv.DinleyiciSurec(pid, saat["t"], "test", []))
        kok.dr.atomik_yaz(kok.dr.DURUM_DOSYASI, {
            "pid": pid, "yazildi": time.time(), "durum": "calisiyor", "baslangic_zamani": baslangic or saat["t"],
            "yayincilar": yayincilar or [{"ad": YAYINCI, "canli": canli}]})

    def mesaj_yaz(t):
        d = kok.root / "data" / "chat_logs" / YAYINCI
        d.mkdir(parents=True, exist_ok=True)
        f = d / "2026-01-10.jsonl"
        f.write_text("{}\n")
        os.utime(f, (t, t))
    return SimpleNamespace(saat=saat, tunel=tunel, dinleyici=dinleyici, mesaj=mesaj_yaz, sv=kok.sv, dr=kok.dr, root=kok.root)


def test_onay_yokken_bant_acik(ao):
    ao.tunel()
    ao.dinleyici(False)
    a = ao.sv.adres_durumu()
    assert a.mevcut == ADRES1 and a.onayli is None and a.degisti is True and a.onaylandi_mi is False
    assert a.adres_dogrulama == "bekliyor" and a.dogrulama is None


def test_tunel_yokken_adres_yok_ve_onay_hatasi(ao):
    ao.dinleyici(False)
    a = ao.sv.adres_durumu()
    assert a.mevcut is None and a.degisti is False
    with pytest.raises(ao.sv.ServisHatasi):
        ao.sv.adres_onaylandi()


def test_onay_dinleyici_kapali_dogrulanamiyor(ao):
    ao.tunel()
    ao.dinleyici(False)
    a = ao.sv.adres_onaylandi()
    assert a.onayli == ADRES1 and a.degisti is False and a.onaylandi_mi is True
    assert a.dogrulama == "dogrulanamiyor" and "dinleyici kapalı" in a.dogrulama_mesaj.lower()
    assert a.adres_dogrulama == "bekliyor"
    kayit = json.loads((ao.dr.DURUM_KLASORU / "adres_onay.json").read_text(encoding="utf-8"))   # kalıcı
    assert kayit["adres"] == ADRES1 and kayit["onay_zamani"] == ao.saat["t"]


def test_onay_canli_yayinci_yok_dogrulanamiyor(ao):
    ao.tunel()
    ao.dinleyici(True, canli=False)
    a = ao.sv.adres_onaylandi()
    assert a.dogrulama == "dogrulanamiyor" and "canlı yayıncı yok" in a.dogrulama_mesaj
    assert a.adres_dogrulama == "bekliyor"


def test_tam_akis_bekliyor_dogrulaniyor_cozuldu(ao):
    ao.tunel(ADRES2)
    ao.dinleyici(True, canli=True)
    a0 = ao.sv.adres_durumu()
    assert a0.degisti and a0.adres_dogrulama == "bekliyor"             # 1) bekliyor (onay yok)
    a1 = ao.sv.adres_onaylandi()
    assert a1.dogrulama == "dogrulaniyor" and a1.adres_dogrulama == "dogrulaniyor"   # 2)
    assert "bekleniyor" in a1.dogrulama_mesaj
    ao.saat["t"] += 60
    assert ao.sv.adres_durumu().adres_dogrulama == "dogrulaniyor"      # 60 sn: hâlâ bekle
    ao.mesaj(ao.saat["t"] + 1)                                         # onaydan SONRA ilk mesaj
    a2 = ao.sv.adres_durumu()
    assert a2.adres_dogrulama == "cozuldu" and a2.dogrulama == "dogrulandi"
    assert a2.ilk_mesaj_zamani_adres_sonrasi > a2.onay_zamani
    ao.saat["t"] += 10_000                                             # sonra mesaj kesilse de çözülmüş kalır
    assert ao.sv.adres_durumu().adres_dogrulama == "cozuldu"


def test_onaydan_once_gelen_mesaj_dogrulamaz(ao):
    ao.tunel()
    ao.dinleyici(True)
    ao.mesaj(ao.saat["t"] - 100)
    a = ao.sv.adres_onaylandi()
    assert a.adres_dogrulama == "dogrulaniyor" and a.ilk_mesaj_zamani_adres_sonrasi == 0.0


def test_uc_dakika_zaman_asimi(ao):
    ao.tunel()
    ao.dinleyici(True)
    ao.sv.adres_onaylandi()
    ao.saat["t"] += 179
    assert ao.sv.adres_durumu().adres_dogrulama == "dogrulaniyor"
    ao.saat["t"] += 2                                                   # 181 sn
    a = ao.sv.adres_durumu()
    assert a.adres_dogrulama == "zaman_asimi" and a.dogrulama == "mesaj_gelmedi" and "Mesaj gelmedi" in a.dogrulama_mesaj
    ao.mesaj(ao.saat["t"] + 1)                                          # geç de olsa mesaj gelirse çözülür
    assert ao.sv.adres_durumu().adres_dogrulama == "cozuldu"


def test_zaman_asimi_dinleyici_baslangicindan_sayilir(ao):
    ao.tunel()
    ao.dinleyici(True, baslangic=ao.saat["t"])
    ao.sv.adres_onaylandi()
    ao.saat["t"] += 170
    ao.dinleyici(True, baslangic=ao.saat["t"])                          # dinleyici yeniden başladı: sayaç sıfırlanır
    assert ao.sv.adres_durumu().adres_dogrulama == "dogrulaniyor"


def test_adres_degisince_bant_tekrar_acilir(ao):
    ao.tunel(ADRES1)
    ao.dinleyici(False)
    ao.sv.adres_onaylandi()
    assert ao.sv.adres_durumu().degisti is False
    ao.tunel(ADRES2)
    a = ao.sv.adres_durumu()
    assert a.degisti is True and a.mevcut == ADRES2 and a.onayli == ADRES1


def test_acik_adres_verilirse_o_onaylanir(ao):
    ao.tunel(ADRES1)
    ao.dinleyici(False)
    a = ao.sv.adres_onaylandi(ADRES2)
    assert a.onayli == ADRES2 and a.degisti is True


def test_tunel_kapaliyken_son_bilinen_adres(ao):
    ao.tunel(ADRES1, acik=False)
    ao.dinleyici(False)
    assert ao.sv.adres_durumu().mevcut == ADRES1                        # son_bilinen_adres


def test_bozuk_onay_dosyasi_dayanikli(ao):
    ao.tunel()
    ao.dinleyici(False)
    (ao.dr.DURUM_KLASORU / "adres_onay.json").write_text("[1,2]")
    a = ao.sv.adres_durumu()
    assert a.onaylandi_mi is False and a.degisti is True


def test_durum_oku_adres_ve_tunel_dolu_dinleyici_kapaliyken(ao):
    ao.tunel()
    ao.dinleyici(False)
    d = ao.sv.durum_oku()
    assert d.calisiyor is False and d.adres.mevcut == ADRES1 and d.tunel is not None


# ------------------------------------------------------------ sessizlik
def test_sessizlik_bant_verisi_servis(ao):
    ao.tunel()
    ao.dinleyici(True, yayincilar=[{"ad": "a", "canli": True, "sessiz_dk": 3}, {"ad": "b", "canli": True, "sessiz_dk": None},
                                   {"ad": "c", "canli": False, "sessiz_dk": None}])
    d = ao.sv.durum_oku()
    assert [(s.yayinci, s.dk) for s in d.sessizlik] == [("a", 3)]
    ya = {y.ad: y for y in d.yayincilar}
    assert ya["a"].sessiz_dk == 3 and ya["b"].sessiz_dk is None


def test_sessizlik_dinleyici_kapaliyken_bos(ao):
    ao.tunel()
    ao.dinleyici(False)
    assert ao.sv.durum_oku().sessizlik == []


def test_dinleyici_sessiz_dk_hesabi(dinle_mod, kok):
    mod, _ = dinle_mod
    d = mod.Dinleyici(["a", "b", "c"], 0)
    d.canli = {"a": True, "b": True, "c": False}
    d.baslangic = time.time() - 500
    d.alici = None
    d.sluglar = ["a", "b", "c"]
    ya = {y["ad"]: y for y in d.durum_sozlugu()["yayincilar"]}
    assert ya["a"]["sessiz_dk"] == 8 and ya["b"]["sessiz_dk"] == 8 and ya["c"]["sessiz_dk"] is None
    assert ya["a"]["sessiz"] is True
    d.baslangic = time.time() - 60                                      # 120 sn bandının altında
    ya = {y["ad"]: y for y in d.durum_sozlugu()["yayincilar"]}
    assert ya["a"]["sessiz_dk"] is None and ya["a"]["sessiz"] is False


def test_dinleyici_sessizlik_bandi_ayari(dinle_mod, kok):
    mod, _ = dinle_mod
    cfg = kok.root / "config.yaml"
    cfg.write_text(cfg.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    d = mod.Dinleyici(["a"], 0)
    assert d.ayar["sessiz_bant_sn"] == 120
    d.ayar["sessiz_bant_sn"] = 30
    d.canli = {"a": True}
    d.alici = None
    d.baslangic = time.time() - 100
    assert d.durum_sozlugu()["yayincilar"][0]["sessiz_dk"] == 1


# ------------------------------------------------------------ tek dinleyici
def test_dinle_ikinci_kopya_reddedilir(dinle_mod, kok, monkeypatch):
    mod, _ = dinle_mod
    kilit = importlib.import_module("olayani.kilit").Kilit(kok.dr.DURUM_KLASORU / "dinleyici.kilit")
    assert kilit.al()
    monkeypatch.setattr(sys, "argv", ["dinle.py", YAYINCI])
    with pytest.raises(SystemExit) as e:
        mod.main()
    assert "zaten çalışıyor" in str(e.value) and str(os.getpid()) in str(e.value)
    assert not kok.dr.PID_DOSYASI.exists()                              # ikinci kopya pid dosyasına dokunmadı
    kilit.birak()


def test_baslat_kilidi_tutuluyorsa_reddeder(kok):
    from olayani import sistem
    kok.dr.DURUM_KLASORU.mkdir(parents=True, exist_ok=True)
    with open(kok.dr.DURUM_KLASORU / "dinleyici_baslat.kilit", "a+") as f:
        assert sistem.dosya_kilitle(f, bekle=False)
        with pytest.raises(kok.sv.DinleyiciHatasi, match="başlatılıyor"):
            kok.sv.baslat()


def test_olu_pid_dosyasi_dinleyici_sayilmaz(kok):
    kok.dr.atomik_yaz(kok.dr.PID_DOSYASI, {"pid": 999999, "baslangic": 1})
    assert kok.sv.surec_bul() is None
