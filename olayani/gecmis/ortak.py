"""Geçmiş yayın modülü ortak yardımcıları: yollar, ayar, günlük veri sayacı, kibar kullanım durumu, kesit motoruna öncelik."""
import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import durum as dr
from ..kick_api import KOK, ayar_oku

log = logging.getLogger("olayani.gecmis")
_TEST_KOK = os.environ.get("OLAYANI_GECMIS_VERI")      # yalnız test/deneme: veri + çıktı bu klasöre taşınır (gerçek data/ ve output/ bozulmaz)
DIZIN = Path(_TEST_KOK) / "data" if _TEST_KOK else KOK / "data" / "gecmis"
CIKTI = Path(_TEST_KOK) / "cikti" if _TEST_KOK else KOK / "output" / "gecmis"
KUYRUK = DIZIN / "kuyruk.json"
TARANAN = DIZIN / "taranan.json"
TARAMA_DURUM = DIZIN / "tarama_durum.json"
KIBAR = DIZIN / "kibar.json"
BOSTA_ISTEK = DIZIN / "bosta_istek.json"      # arayüz süreci -> boşta tarama süreci kalıcı istek (elle_duraklat)
KESIT_MOTOR_DURUM = KOK / "data" / "kesit" / "motor_durum.json"
BILDIRIMLER = KOK / "data" / "kesit" / "bildirimler.jsonl"
TR = timezone(timedelta(hours=3))
VARSAYILAN = {"gunluk_mb": 3000, "bosta_acik": True, "tarama_gun": 3, "yayincilar": [], "aday_sayisi": 12, "en_iyi_an": 8,
              "parca_dk": 30, "saatlik_indirme": 6, "engel_bekleme_dk": 30, "canli_kontrol_sn": 20, "cikti_kok": ""}
_kilit = threading.RLock()


def taklit():
    return os.environ.get("OLAYANI_GECMIS_TAKLIT") == "1"


def ayar():
    a = dict(VARSAYILAN)
    try:
        ham = ayar_oku().get("gecmis") or {}
        for k in VARSAYILAN:
            if k in ham and ham[k] is not None:
                a[k] = ham[k]
    except Exception:
        pass
    for k in ("gunluk_mb", "tarama_gun", "aday_sayisi", "en_iyi_an", "parca_dk", "saatlik_indirme", "engel_bekleme_dk", "canli_kontrol_sn"):
        try:
            a[k] = max(0, int(a[k]))
        except (TypeError, ValueError):
            a[k] = VARSAYILAN[k]
    a["en_iyi_an"] = min(max(a["en_iyi_an"], 1), 10)
    a["parca_dk"] = min(max(a["parca_dk"], 5), 120)
    if not a["yayincilar"]:
        try:
            a["yayincilar"] = [str(x) for x in (ayar_oku().get("yayincilar") or [])]
        except Exception:
            a["yayincilar"] = []
    return a


def oku(yol, varsayilan=None):
    d = dr.json_oku(yol)
    return d if d is not None else varsayilan


def yaz(yol, veri):
    dr.atomik_yaz(yol, veri)


def bildirim(tur, **alan):
    """Arayüz akışı (kesit ile aynı dosya, tur 'gecmis_*')."""
    try:
        import json
        BILDIRIMLER.parent.mkdir(parents=True, exist_ok=True)
        with open(BILDIRIMLER, "a", encoding="utf-8") as f:
            f.write(json.dumps({"zaman": time.time(), "tur": tur, **alan}, ensure_ascii=False) + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- günlük veri sayacı
def bugun():
    return datetime.now(TR).strftime("%Y-%m-%d")


def veri_yolu(gun=None):
    return DIZIN / f"veri_{gun or bugun()}.json"


def veri_ekle(bayt, tur="tarama"):
    """tur: tarama | indirme | kayit. Dönüş: o türün bugünkü toplam baytı."""
    with _kilit:
        d = oku(veri_yolu(), {}) or {}
        d[tur] = int(d.get(tur, 0)) + int(bayt)
        yaz(veri_yolu(), d)
        return d[tur]


def veri_bugun():
    d = oku(veri_yolu(), {}) or {}
    return {"gun": bugun(), "tarama_mb": round(int(d.get("tarama", 0)) / 1e6, 1), "indirme_mb": round(int(d.get("indirme", 0)) / 1e6, 1),
            "kayit_mb": round(int(d.get("kayit", 0)) / 1e6, 1), "sinir_mb": ayar()["gunluk_mb"]}


def tarama_limit_doldu():
    from .. import sinirlar
    lim = ayar()["gunluk_mb"]
    return sinirlar.acik() and lim > 0 and veri_bugun()["tarama_mb"] >= lim


# ---------------------------------------------------------------- kesit motoruna öncelik + kibar kullanım
def kesit_motoru_indiriyor():
    """Kesit motoru şu an indiriyor mu (durum dosyası taze ve 'iniyor')? Öyleyse geçmiş işler bekler."""
    d = oku(KESIT_MOTOR_DURUM, {}) or {}
    return d.get("durum") == "iniyor" and time.time() - float(d.get("yazildi") or 0) < 30


def kesit_engel_bekleniyor():
    d = oku(KESIT_MOTOR_DURUM, {}) or {}
    return time.time() < float(d.get("engel_bitis") or 0)


class Kibar:
    """403/429/Cloudflare -> engel_bekleme_dk (30) bekle; 3 üst üste engel -> duraklat (elle sürdür). Saatlik indirme işi sınırı.
    Durum data/gecmis/kibar.json'da kalıcıdır."""

    def __init__(self, yol=None):
        self.yol = yol or KIBAR
        d = oku(self.yol, {}) or {}
        self.ardisik = int(d.get("ardisik_engel") or 0)
        self.bitis = float(d.get("engel_bitis") or 0)
        self.duraklatildi = d.get("duraklatildi") or ""
        self.baslar = [float(x) for x in d.get("baslangiclar") or []]

    def kaydet(self):
        yaz(self.yol, {"ardisik_engel": self.ardisik, "engel_bitis": self.bitis, "duraklatildi": self.duraklatildi,
                       "baslangiclar": [t for t in self.baslar if t > time.time() - 3600]})

    def engel(self, mesaj=""):
        self.ardisik += 1
        self.bitis = time.time() + ayar()["engel_bekleme_dk"] * 60
        if self.ardisik >= 3:
            self.duraklatildi = "engel3"
            bildirim("gecmis_degisti", durum="duraklatildi", neden="engel3")
        log.warning("Kick engel verdi (%d. kez): %s", self.ardisik, mesaj[:100])
        self.kaydet()

    def basarili(self):
        if self.ardisik:
            self.ardisik = 0
            self.kaydet()

    def baslat_say(self):
        self.baslar.append(time.time())
        self.kaydet()

    def saatlik(self):
        return sum(1 for t in self.baslar if t > time.time() - 3600)

    def surdur(self):
        self.ardisik, self.bitis, self.duraklatildi = 0, 0.0, ""
        self.kaydet()

    def izin(self):
        """(izin_var, neden). neden: '', kesit_oncelik, engel_bekle, engel3, saatlik."""
        if self.duraklatildi:
            return False, self.duraklatildi
        if time.time() < self.bitis or kesit_engel_bekleniyor():
            return False, "engel_bekle"
        if kesit_motoru_indiriyor():
            return False, "kesit_oncelik"
        from .. import sinirlar
        if sinirlar.acik() and ayar()["saatlik_indirme"] and self.saatlik() >= ayar()["saatlik_indirme"]:
            return False, "saatlik"
        return True, ""

    def durum(self):
        return {"ardisik_engel": self.ardisik, "engel_bitis": self.bitis if self.bitis > time.time() else 0,
                "duraklatildi": self.duraklatildi, "saatlik_kullanim": self.saatlik(), "saatlik_sinir": ayar()["saatlik_indirme"]}


def ayar_kaydet(bolum, izinli, **alan):
    """config.yaml'daki `bolum` bölümüne (gecmis | kayit) yalnız izinli anahtarları yazar (ruamel; yorumlar korunur). -> kaydedilen anahtarlar."""
    from .. import config_yaz
    temiz = {}
    for k, v in alan.items():
        if k in izinli and v is not None:
            tur = izinli[k]
            if tur is bool and not isinstance(v, bool):
                continue
            if tur is int and (isinstance(v, bool) or not isinstance(v, int) or v < 0 or v > 10 ** 7):
                continue
            if tur is dict and not isinstance(v, dict):
                continue
            temiz[k] = v
    yazilan, _s, _a = config_yaz.yaz(KOK / "config.yaml", bolum, temiz, izinli)
    return yazilan


def bosta_istek_oku():
    """-> {'elle_duraklat': bool}. Dosya yok/bozuksa False."""
    try:
        d = json.loads(BOSTA_ISTEK.read_text(encoding="utf-8"))
        return {"elle_duraklat": bool(d.get("elle_duraklat"))}
    except (OSError, ValueError, AttributeError):
        return {"elle_duraklat": False}


def bosta_istek_yaz(elle_duraklat):
    """Kalıcı isteği atomik yazar (süreçler arası)."""
    DIZIN.mkdir(parents=True, exist_ok=True)
    g = BOSTA_ISTEK.with_suffix(".tmp")
    g.write_text(json.dumps({"elle_duraklat": bool(elle_duraklat), "zaman": time.time()}), encoding="utf-8")
    os.replace(g, BOSTA_ISTEK)
