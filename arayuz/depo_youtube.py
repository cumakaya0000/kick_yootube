"""YouTube ekranları için ince servis katmanı (Qt'siz iş fonksiyonları + uygulama açıkken çalışan zamanlayıcılar).
Sahibi: frontend-2. Arayüz yalnız bu modülü kullanır; ağ/diske dokunanlar iş parçacığında (`depo_f2.arka`) çağrılır.
Mantık olayani.youtube'dadır (docs/servis_api.md 'YouTube'); burada yalnız sarmalayıcı + sade Türkçe hata + zamanlayıcı bağlantısı."""
from __future__ import annotations

import os
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer

from arayuz import depo_f2 as D


def yt():
    from olayani import youtube
    return youtube


def taklit_mi() -> bool:
    return os.environ.get("OLAYANI_YOUTUBE_TAKLIT", "").strip().lower() in ("1", "true", "evet", "yes")


# ---------------------------------------------------------------- okumalar (iş parçacığı)
def durum() -> dict:
    return yt().kimlik.durum()


def hepsini_oku() -> dict:
    """Ekranın ihtiyacı olan her şey tek çağrıda. Hata veren parça None kalır (ekran kalanını gösterir)."""
    y = yt()
    cik = {"zaman": time.time(), "hata": None}
    for ad, fn in (("durum", y.kimlik.durum), ("kanal", y.panel.kanal_ozeti), ("videolar", lambda: y.panel.son_videolar(8)),
                   ("perf", y.panel.performans_48s), ("kota", y.panel.kota_durumu), ("kuyruk", y.kuyruk.liste),
                   ("sinirlar", y.sinirlar.metinler)):
        try:
            cik[ad] = fn()
        except Exception as e:       # noqa
            cik[ad] = None
            cik["hata"] = cik["hata"] or D.hata_metni(e)
    return cik


def kuyruk_liste() -> list:
    return yt().kuyruk.liste()


# ---------------------------------------------------------------- bağlantı
def istemci_dosyasi_kaydet(yol: str) -> dict:
    return yt().kimlik.istemci_gizli_kaydet(str(yol))


def baglan_baslat() -> bool:
    return bool(yt().kimlik.baglan_arka_planda())


def baglan_isi() -> dict:
    return yt().kimlik.baglan_isi()


def baglantiyi_kes():
    return yt().kimlik.baglantiyi_kes()


# ---------------------------------------------------------------- kuyruk
def is_ekle(video, baslik, aciklama="", etiketler=None, kucuk_resim=None, gizlilik="private", gizlilik_onay=False, oneri_meta=None):
    return yt().kuyruk.is_ekle(str(video), baslik, aciklama, list(etiketler or []), kucuk_resim, gizlilik, gizlilik_onay, None, oneri_meta)


def is_guncelle(is_id, **alan):
    return yt().kuyruk.guncelle(is_id, **alan)


def gizlilik_ayarla(is_id, deger, kullanici_secti=True):
    return yt().kuyruk.gizlilik_ayarla(is_id, deger, kullanici_secti=kullanici_secti)


def zamanla(is_id, saat_iso):
    return yt().kuyruk.zamanla(is_id, saat_iso)


def zamani_kaldir(is_id):
    return yt().kuyruk.zamani_kaldir(is_id)


def iptal(is_id) -> bool:
    return bool(yt().kuyruk.iptal(is_id))


def yukle_baslat(is_id) -> dict:
    return yt().yukleme.yukle_baslat(is_id)


def yukle_durdur(is_id):
    return yt().yukleme.yukle_durdur(is_id)


def temizle_biten():
    return yt().kuyruk.temizle_biten()


# ---------------------------------------------------------------- düzenleyici
def kucuk_resim_adaylari(video: str, sayi=6, dikey=True) -> list:
    return yt().kucuk_resim.adaylar(str(video), sayi=sayi, dikey=dikey)


def kucuk_resim_dosyasi(yol: str) -> dict:
    return yt().kucuk_resim.kullanici_dosyasi(str(yol))


def taslak_uret(olay_klasoru=None) -> dict:
    return yt().oneri.taslak_uret(str(olay_klasoru) if olay_klasoru else None)


def denetle(baslik, aciklama, etiketler) -> list:
    return list(yt().oneri.denetle_taslak(baslik, aciklama, list(etiketler or [])) or [])


# ---------------------------------------------------------------- config (youtube / oto_edit / gecmis / kayit) — ortak yazıcı
def config_yaz(bolum: str, **alan):
    """config.yaml'daki bolum'e (yorumlar korunur, atomik) yalnız verilen alanları yazar. EKSİK SERVİS: servis.py'de genel yazıcı yok;
    olayani.gecmis.ortak.ayar_kaydet kullanılır (patrona bildirildi)."""
    from olayani.gecmis import ortak
    return ortak.ayar_kaydet(bolum, {k: type(v) for k, v in alan.items()}, **alan)


def config_oku(bolum: str) -> dict:
    return dict(D.sv._duz(D.sv._config_yukle().get(bolum) or {}))


# ---------------------------------------------------------------- uygulama açıkken zamanlayıcılar
class _Zamanlayicilar(QObject):
    """kuyruk.zamanlayici_tik (20 sn) ve panel.anlik_tik (60 sn). Servis tarafında süreç yok: yalnız uygulama açıkken çalışır."""
    def __init__(self, ebeveyn):
        super().__init__(ebeveyn)
        self._kuyruk = QTimer(self); self._kuyruk.setInterval(20_000); self._kuyruk.timeout.connect(self._kuyruk_tik)
        self._anlik = QTimer(self); self._anlik.setInterval(60_000); self._anlik.timeout.connect(self._anlik_tik)
        self._calisiyor = {"k": False, "a": False}
        self._kuyruk.start(); self._anlik.start()
        QTimer.singleShot(5000, self._anlik_tik)

    def _tik(self, anahtar, fn):
        if self._calisiyor[anahtar]:
            return
        self._calisiyor[anahtar] = True

        def bitti(_=None):
            self._calisiyor[anahtar] = False
        D.arka(fn, ok=bitti, hata=bitti)

    def _kuyruk_tik(self):
        def is_():
            y = yt()
            if not (y.kuyruk.liste() or []):
                return None
            return y.kuyruk.zamanlayici_tik()
        self._tik("k", is_)

    def _anlik_tik(self):
        def is_():
            y = yt()
            d = y.kimlik.durum()
            if d.get("bagli") or d.get("taklit"):
                return y.panel.anlik_tik()
            return None
        self._tik("a", is_)


_ZAMAN = None


def zamanlayicilari_baslat(ebeveyn):
    """Idempotent. İlk çağıran (UyariBandi: uygulama açılışında) sahip olur; YouTube ekranı da çağırır."""
    global _ZAMAN
    if _ZAMAN is None:
        _ZAMAN = _Zamanlayicilar(ebeveyn)
    return _ZAMAN


# ---------------------------------------------------------------- biçim yardımcıları
def sayi(n) -> str:
    try:
        return f"{int(n):,}".replace(",", ".")
    except (TypeError, ValueError):
        return "0"


def mb(b) -> str:
    try:
        b = float(b)
    except (TypeError, ValueError):
        return "0 MB"
    return f"{b / (1 << 20):.0f} MB" if b < (1 << 30) else f"{b / (1 << 30):.1f} GB".replace(".", ",")


def saat_metni(iso) -> str:
    """'2026-12-01T21:30:00' -> 'Bugün 21:30' / '3 Ara 21:30'."""
    if not iso:
        return ""
    try:
        from datetime import datetime
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        d = d.replace(tzinfo=None) if d.tzinfo is None else d.astimezone().replace(tzinfo=None)
        simdi = datetime.now()
        if d.date() == simdi.date():
            return f"Bugün {d:%H:%M}"
        ay = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"][d.month - 1]
        return f"{d.day} {ay} {d:%H:%M}"
    except Exception:       # noqa
        return str(iso)
