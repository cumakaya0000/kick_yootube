"""YouTube yükleme kuyruğu (tasarım v3.3): KuyrukSatiri (ortak v3 bileşeni) ile satırlar + Zamanla diyaloğu.
YuklemeKuyrugu.eylem(str, dict) sinyali: "yukle" | "zamanla" | "zamani_kaldir" | "durdur" | "devam" | "cikar" | "duzenle" | "ac" | "simdi" | "yeni_saat"."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QDateTime, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDateTimeEdit, QLabel, QVBoxLayout, QWidget

from arayuz import depo_youtube as Y
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import BosDurum, DiyalogTaban
from arayuz.ortak.v3_bilesenler import KuyrukSatiri

DURUMLAR = {"taslak": ("Taslak", "gri"), "zamanli": ("Zamanlı", "bilgi"), "yukleniyor": ("Yükleniyor", "sari"), "durdu": ("Durdu", "uyari"),
            "kesildi": ("Kesildi", "uyari"), "tamam": ("Tamam", "canli"), "hata": ("Hata", "hata")}


class ZamanlaDiyalogu(DiyalogTaban):
    """Tarih + saat. `.saat_iso()`. YouTube'a zamanlama gönderilmez; saat yalnız bu programda tutulur."""
    def __init__(self, parent, baslangic: datetime | None = None, baslik="Yüklemeyi zamanla"):
        super().__init__(parent, 460, baslik)
        m = QLabel("Program o saatte açıksa yükler; kapalıysa başlatmaz, sana haber verir. YouTube'a zamanlama gönderilmez.")
        m.setWordWrap(True)
        m.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2}; background:transparent;")
        self.govde.addWidget(m)
        b = baslangic or (datetime.now() + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        self.ed = QDateTimeEdit(QDateTime(b.year, b.month, b.day, b.hour, b.minute))
        self.ed.setDisplayFormat("dd.MM.yyyy  HH:mm")
        self.ed.setCalendarPopup(True)
        self.ed.setMinimumDateTime(QDateTime.currentDateTime())
        self.ed.setFixedHeight(40)
        self.ed.setAccessibleName("Yükleme saati")
        self.ed.setStyleSheet(f"QDateTimeEdit {{ background:{T.ZEMIN}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_GIRIS}px; "
                              f"color:{T.YAZI}; padding:0 12px; }} QDateTimeEdit:focus {{ border:2px solid {T.SARI}; }}")
        self.govde.addWidget(self.ed)
        self.butonlar("Vazgeç", "Zamanla")

    def saat_iso(self) -> str:
        return self.ed.dateTime().toString("yyyy-MM-ddTHH:mm:00")


class YuklemeKuyrugu(QWidget):
    eylem = Signal(str, dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._v = QVBoxLayout(self)
        self._v.setContentsMargins(0, 0, 0, 0)
        self._v.setSpacing(8)
        self._imza = None
        self._dar = False
        self._satirlar: dict[str, KuyrukSatiri] = {}

    def dar_ata(self, dar: bool):
        if dar != self._dar:
            self._dar = dar
            for s in self._satirlar.values():
                s.dar_ata(dar)

    # ------------------------------------------------------------ veri
    def ata(self, isler: list, kota_dolu=False, kota_saat=""):
        isler = list(isler or [])
        imza = (tuple(self._ozet(i) for i in isler), kota_dolu)
        if imza == self._imza:
            return
        self._imza = imza
        sirali = {i["id"] for i in isler}
        if not isler:
            self._temizle()
            bd = BosDurum("film", "Kuyruk boş.", "Bir olayın detayında 'YouTube'a hazırla'ya bas ya da '+ Kesit seç'i kullan.")
            bd.setMinimumHeight(240)
            self._v.addWidget(bd)
            return
        if any(k not in sirali for k in self._satirlar) or not self._satirlar or self._v.count() != len(isler):
            self._temizle()
        for n, i in enumerate(isler):
            args = self._satir_verisi(i, kota_dolu, kota_saat)
            s = self._satirlar.get(i["id"])
            if s is None:
                s = KuyrukSatiri(*args)
                s.dar_ata(self._dar)
                self._satirlar[i["id"]] = s
                self._v.insertWidget(n, s)
            else:
                s.ayarla(*args)

    @staticmethod
    def _ozet(i):
        return (i["id"], i.get("durum"), i.get("baslik"), (i.get("ilerleme") or {}).get("yuzde"), i.get("zamanlanmis_saat"), i.get("gecikti"),
                i.get("hata"), i.get("kucuk_resim"), i.get("gizlilik"))

    def _temizle(self):
        self._satirlar = {}
        while self._v.count():
            w = self._v.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()

    def _satir_verisi(self, i, kota_dolu, kota_saat):
        d = i.get("durum", "taslak")
        ad, ton = DURUMLAR.get(d, ("Taslak", "gri"))
        gecikti = bool(i.get("gecikti")) and d == "zamanli"
        if gecikti:
            ad, ton = "Gecikti", "uyari"
        il = i.get("ilerleme") or {}
        yuzde = il.get("yuzde") if d in ("yukleniyor", "durdu", "kesildi") else None
        alt = ""
        if d in ("yukleniyor", "durdu", "kesildi") and il.get("toplam"):
            alt = f"%{int(il.get('yuzde') or 0)} · {Y.mb(il.get('bayt'))} / {Y.mb(il.get('toplam'))}"
        if d == "zamanli" and not gecikti:
            alt = Y.saat_metni(i.get("zamanlanmis_saat"))
        if gecikti:
            alt = "Zamanı geçti, kendiliğinden başlamadı."
        if d == "kesildi":
            alt = "Yarım kaldı; Devam'a basarsan kaldığı yerden sürer."
        if d == "hata":
            alt = f"Yüklenemedi: {i.get('hata') or 'bilinmeyen sorun'}"
        if d == "taslak" and kota_dolu:
            alt = f"Bugünkü kota doldu; yarın {kota_saat or 'sabah'} yenilenir."
        elif d == "taslak" and len((i.get("baslik") or "")) > 60:
            alt = f"Başlık {len(i['baslik'])} karakter; en fazla 60 olmalı."
        elif d == "taslak" and not alt:
            alt = {"private": "Gizli başlayacak", "unlisted": "Listelenmemiş olacak", "public": "Herkese açık olacak"}.get(i.get("gizlilik"), "")
        elif d == "tamam":
            alt = "Yüklendi" + (" · Gizli" if i.get("gizlilik") == "private" else "")
        kr = i.get("kucuk_resim")
        kucuk = None
        if kr and Path(str(kr)).is_file():
            from arayuz.ortak import kucuk_resim as KR
            kucuk = KR.pixmap(kr, 320, 180, kapla=False)
        c = lambda eylem, ad_, tur="ikincil": (ad_, (lambda: self.eylem.emit(eylem, i)), tur)    # noqa: E731
        liste = []
        if d == "taslak":
            if not kota_dolu:
                liste.append(c("yukle", "Yükle", "birincil"))
            liste += [c("zamanla", "Zamanla…"), c("duzenle", "Düzenle"), c("cikar", "Kuyruktan çıkar", "hayalet")]
        elif d == "zamanli" and not gecikti:
            liste += [c("zamani_kaldir", "Zamanlamayı iptal"), c("simdi", "Şimdi yükle", "birincil"), c("duzenle", "Düzenle")]
        elif gecikti:
            liste += [c("simdi", "Şimdi yükle", "birincil"), c("yeni_saat", "Yeni saat…"), c("cikar", "Kuyruktan çıkar", "hayalet")]
        elif d == "yukleniyor":
            liste += [c("durdur", "Durdur")]
        elif d in ("durdu", "kesildi"):
            liste += [c("devam", "Devam", "birincil"), c("cikar", "Kuyruktan çıkar", "hayalet")]
        elif d == "tamam":
            liste += [c("ac", "YouTube'da aç"), c("cikar", "Kuyruktan çıkar", "hayalet")]
        elif d == "hata":
            liste += [c("devam", "Tekrar dene", "birincil"), c("duzenle", "Düzenle"), c("cikar", "Kuyruktan çıkar", "hayalet")]
        return (kucuk, i.get("baslik") or Path(str(i.get("video", ""))).name, (ad, ton), yuzde, alt, liste)
