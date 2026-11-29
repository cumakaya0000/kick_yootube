"""Uyarı bandı — KAPATILAMAZ, sorun çözülmeden kalkmaz.

Satırlar: C Kick webhook'u kapalı, D bağlantı yok, B canlı yayıncı sessiz,
E otomatik kesit duraklatıldı (engel/disk/kota/araç yok). Aynı anda 2 satır görünür; fazlası "+N uyarı daha" ile açılır.

Kullanım (pencere.py): `bant = UyariBandi()`; her durum yenilemesinde `bant.guncelle(durum)` (servis.durum_oku() sonucu;
sessizlik ve servis alanları içinde). Hiç çağrılmazsa `bant.izle()` kendi 2,5 sn'lik zamanlayıcısını başlatır (thread'de okur).
Sinyal: `gezinIstegi(hedef, params)` (örn. "ayarlar", {"bolum": "tunel"}).
"""
from __future__ import annotations

import time
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from arayuz import depo_f2 as D
from arayuz.ortak import bicim as B
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import (AkisDuzeni, Dugme, dugme_kilitle, ikon_dugme, temizle)
from arayuz.ortak.ikon import piksel



class _Satir(QFrame):
    """Kompakt uyarı satırı: [ikon] [başlık + isteğe bağlı alt satır] ........ [düğmeler]. tur: agir | turuncu | yesil."""

    def __init__(self, tur="agir", ikon_ad="alert-triangle", baslik="", alt: QWidget | None = None, dugmeler=(), yuksek=60):
        super().__init__()
        self.tur_ = tur
        self.tahmin = yuksek
        self.setObjectName("BantSatir")
        zemin, cerceve, serit = {"agir": (T.HATA_BANT, T.HATA_CERCEVE, T.MARKA),
                                 "turuncu": (T.UYARI_SOLUK, T.UYARI, T.UYARI),
                                 "yesil": (T.CANLI_SOLUK, T.CANLI, T.CANLI)}[tur]
        self.yazi_renk = {"agir": T.HATA_YAZI, "turuncu": T.YAZI, "yesil": T.YAZI}[tur]
        self.baslik_renk = "#FFFFFF" if tur == "agir" else T.YAZI
        self.setStyleSheet(f"QFrame#BantSatir {{ background:{zemin}; border:none; border-bottom:1px solid {cerceve}; "
                           f"border-left:4px solid {serit}; }}")
        kok = QHBoxLayout(self)
        kok.setContentsMargins(20, 8, 20, 8)
        kok.setSpacing(14)
        ik = QLabel()
        ik.setPixmap(piksel(ikon_ad, 22, {"agir": T.HATA_CERCEVE, "turuncu": T.UYARI, "yesil": T.CANLI}[tur]))
        ik.setFixedSize(22, 22)
        kok.addWidget(ik, 0, Qt.AlignmentFlag.AlignVCenter)
        self.kol = QVBoxLayout()
        self.kol.setSpacing(4)
        self.baslik_et = QLabel(baslik)
        self.baslik_et.setWordWrap(True)
        self.baslik_et.setStyleSheet(f"{T.tip_qss('govde_k')} color:{self.baslik_renk}; background:transparent;")
        self.kol.addWidget(self.baslik_et)
        if alt is not None:
            self.kol.addWidget(alt)
        kok.addLayout(self.kol, 1)
        for d in dugmeler:
            kok.addWidget(d, 0, Qt.AlignmentFlag.AlignVCenter)


def _dugme(metin, tur, ikon_ad, cb):
    d = Dugme(metin, tur, ikon_ad, 36)
    d.setStyleSheet("min-height:32px; padding:0 14px;")
    d.setFixedHeight(32)
    d.clicked.connect(cb)
    return dugme_kilitle(d)


_PROJE = Path(__file__).resolve().parents[2]
ONAR_KOMUTU = (f'"{_PROJE / ".venv/Scripts/python.exe"}" "{_PROJE / "kur.py"}" --onar'
               if sys.platform.startswith("win") else ".venv/bin/python kur.py --onar")
ONARMA_KOMUTU_KOPYA = ONAR_KOMUTU


class UyariBandi(QWidget):
    gezinIstegi = Signal(str, dict)
    degisti = Signal(int)          # görünür satır sayısı (0 = bant yok)

    def __init__(self, depo=None, pencere=None):
        super().__init__(pencere)
        self.depo, self.pencere = depo, pencere
        self.setObjectName("UyariBandi")
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self._kok = QVBoxLayout(self)
        self._kok.setContentsMargins(0, 0, 0, 0)
        self._kok.setSpacing(0)
        self._imza = None
        self._tum = False
        self._yesil_bitis = 0.0
        self._yesil_metin = ""
        self._son_durum = None
        self._izle_t = None
        self._okuyor = False
        self._sayac_t = QTimer(self)
        self._sayac_t.setInterval(1000)
        self._sayac_t.timeout.connect(self._saniye)      # geçici yeşil durum bandı
        self.hide()
        if pencere is not None and hasattr(pencere, "gezin"):
            self.gezinIstegi.connect(lambda h, p: pencere.gezin(h, **p))
        self.kesit = None
        self._e_devam_bekliyor = False
        self.kesit_bagla(getattr(pencere, "kesit", None))
        if depo is not None and hasattr(depo, "durum_degisti"):
            depo.durum_degisti.connect(self.guncelle)
            if getattr(depo, "durum", None) is not None:
                self.guncelle(depo.durum)
        else:
            QTimer.singleShot(0, self.izle)

    # ---- dış API
    def kesit_bagla(self, kd):
        """KesitDeposu (arayuz.kesit_depo): motor durumu değişince Bant E yeniden hesaplanır."""
        self.kesit = kd
        if kd is not None and hasattr(kd, "motor_degisti"):
            kd.motor_degisti.connect(self._motor_degisti)

    def _motor_degisti(self):
        m = self.kesit.motor if self.kesit is not None else None
        if self._e_devam_bekliyor and m is not None and m.durum not in ("duraklatildi", "hata"):
            self._e_devam_bekliyor = False
            self._yesil_metin, self._yesil_bitis = "Düzeldi ✓ Otomatik kesit devam ediyor.", time.time() + 5
            self._sayac_t.start()
        self._imza = None
        self.guncelle(self._son_durum)

    def izle(self, ac=True, aralik_ms=2500):
        """Kendi zamanlayıcısıyla durumu okur (pencere guncelle() çağırmıyorsa)."""
        if ac and self._izle_t is None:
            self._izle_t = QTimer(self)
            self._izle_t.setInterval(aralik_ms)
            self._izle_t.timeout.connect(self._oku)
            self._izle_t.start()
            self._oku()
        elif not ac and self._izle_t is not None:
            self._izle_t.stop()
            self._izle_t = None

    def _oku(self):
        if self._okuyor:
            return
        self._okuyor = True
        D.arka(D.durum, ok=self._okundu, hata=lambda e: setattr(self, "_okuyor", False))

    def _okundu(self, d):
        self._okuyor = False
        self.guncelle(d)

    def satir_sayisi(self) -> int:
        return self._kok.count()

    def guncelle(self, durum):
        """durum: servis.DinleyiciDurumu (adres + sessizlik + kick_webhook_acik + ag_durumu alanlarıyla)."""
        self._son_durum = durum
        satirlar = self._hesapla(durum)
        imza = tuple(s[0] for s in satirlar) + (self._tum,)
        if imza != self._imza:
            self._imza = imza
            self._kur(satirlar)
        self._saniye()

    # ---- hesap
    def _hesapla(self, d):
        """[(imza, tur, veri)] öncelik sırasıyla."""
        sonuc = []
        if self._yesil_bitis > time.time():
            sonuc.append((f"Y:{self._yesil_metin}", "Y", self._yesil_metin))
        if d is not None and d.calisiyor and not getattr(d, "kick_webhook_acik", True):
            sonuc.append(("C", "C", None))
        if d is not None and getattr(d, "ag_durumu", None) == "yok":
            sonuc.append(("D", "D", None))
        ses = list(getattr(d, "sessizlik", None) or [])
        if ses:
            sonuc.append(("B:" + ",".join(x.yayinci for x in ses), "B", ses))
        e = self._e_durumu()
        if e:
            sonuc.append((f"E:{e[0]}:{e[1]}", "E", e))
        return sonuc

    def _e_durumu(self):
        """(tur, bekleyen) | None. tur: engel3 | disk | kota | arac_yok. Elle duraklatma ve 30 dk engel beklemesi bant açmaz."""
        m = self.kesit.motor if self.kesit is not None else None
        if m is None:
            return None
        if m.durum == "duraklatildi" and m.neden in ("engel3", "disk", "kota"):
            return (m.neden, int(m.bekleyen_sayi or 0))
        if m.durum == "hata" and m.neden == "arac_yok":
            return ("arac_yok", int(m.bekleyen_sayi or 0))
        return None

    # ---- çizim
    def _kur(self, satirlar):
        temizle(self._kok)
        if not satirlar:
            self.hide()
            self.degisti.emit(0)
            return
        yap = [getattr(self, "_satir_" + tur)(veri) for _, tur, veri in satirlar]
        if self._tum:
            gorunen = yap
        else:                       # yaklaşık 124 px bütçe (tasarım §2.1: 56-120)
            gorunen, kullanilan = [], 0
            for i, w in enumerate(yap):
                kalan = len(yap) - i - 1
                ihtiyac = w.tahmin + (32 if kalan > 0 else 0)
                if i == 0 or kullanilan + ihtiyac <= 126:
                    gorunen.append(w)
                    kullanilan += w.tahmin
            for w in yap[len(gorunen):]:
                w.deleteLater()
        for w in gorunen:
            self._kok.addWidget(w)
        if len(yap) > len(gorunen):
            self._kok.addWidget(self._daha(len(yap) - len(gorunen)))
        self.show()
        self._kok.invalidate()
        self._kok.activate()
        self.updateGeometry()
        self.degisti.emit(len(satirlar))

    def _daha(self, n):
        f = QFrame()
        f.setStyleSheet(f"background:{T.HATA_BANT}; border-bottom:1px solid {T.HATA_CERCEVE};")
        h = QHBoxLayout(f)
        h.setContentsMargins(40, 0, 24, 0)
        f.setFixedHeight(32)
        d = Dugme(f"+{n} uyarı daha", "hayalet", "chevron-down", 32)
        d.clicked.connect(self._hepsini_ac)
        h.addWidget(dugme_kilitle(d))
        h.addStretch()
        return f

    def _hepsini_ac(self):
        self._tum = True
        self._imza = None
        if self._son_durum is not None:
            self.guncelle(self._son_durum)

    def _saniye(self):
        """Geçici yeşil durum bandının bitişini yönet."""
        simdi = time.time()
        if self._yesil_bitis and self._yesil_bitis <= simdi:
            self._yesil_bitis = 0
            self._imza = None
            if self._son_durum is not None:
                self.guncelle(self._son_durum)
        if not self._yesil_bitis and self._sayac_t.isActive():
            self._sayac_t.stop()

    def _satir_Y(self, metin):
        return _Satir("yesil", "check-circle-2", metin, None, [], 48)

    # ---- satır B (sessiz yayıncı)
    def _satir_B(self, ses):
        ad = [B.gosterim_adi(x.yayinci) for x in ses]
        if len(ses) == 1:
            m = f"{ad[0]} canlı ama {ses[0].dk} dk'dır mesaj gelmiyor. Adres değişmiş ya da Kick'te webhook kapanmış olabilir."
        else:
            m = (f"{', '.join(ad)}: canlı ama {min(x.dk for x in ses)} dk'dır mesaj gelmiyor. "
                 f"Adres değişmiş ya da Kick'te webhook kapanmış olabilir.")
        return _Satir("turuncu", "alert-triangle", m, None, [
            _dugme("Durumu kontrol et", "ikincil", "refresh-cw", lambda: self.gezinIstegi.emit("ayarlar", {"bolum": "tunel"})),
            _dugme("Yayıncıyı aç", "ikincil", "external-link", lambda: self.gezinIstegi.emit("yayinci", {"ad": ses[0].yayinci}))], 50)

    # ---- satır C
    def _satir_C(self, _):
        yeniden = _dugme("Yeniden aç", "birincil", "refresh-cw", lambda: None)
        yeniden.clicked.disconnect()
        yeniden.clicked.connect(lambda: self._yeniden_ac(yeniden))
        return _Satir("agir", "x-circle", "Kick webhook'u kapatmış. Mesaj gelmiyor.", None, [
            yeniden, _dugme("Ayrıntı", "ikincil", None, lambda: self.gezinIstegi.emit("ayarlar", {"bolum": "tunel"}))], 50)

    def _yeniden_ac(self, d):
        d.yukleniyor(True)
        D.arka(D.webhook_yeniden_ac, ok=lambda _: d.yukleniyor(False), hata=lambda e: d.yukleniyor(False))

    # ---- satır E (otomatik kesit duraklatıldı)
    def _satir_E(self, e):
        tur, n = e
        m = self.kesit.motor
        if tur == "disk":
            from arayuz.ortak.kesit import boyut_metni
            bos = boyut_metni(m.bos_alan_bayt)
            baslik = f"Diskte yer azaldı ({bos} kaldı) — otomatik kesit duraklatıldı."
        elif tur == "kota":
            baslik = "Günlük indirme sınırına ulaşıldı — otomatik kesit duraklatıldı."
        elif tur == "arac_yok":
            baslik = "Kesit programı eksik. Otomatik kesit çalışmıyor."
        else:
            baslik = "Otomatik kesit duraklatıldı — Kick 3 kez engelledi."
        alt_metin = "Chat dinleme etkilenmedi." + (f" Kuyrukta {n} kesit bekliyor." if n else "")
        if tur == "arac_yok":
            alt_metin = "Onarmak için terminalde şunu çalıştır: " + ONAR_KOMUTU + "  Chat dinleme etkilenmedi."
        alt = QLabel(alt_metin)
        alt.setTextInteractionFlags(Qt.TextSelectableByMouse)
        alt.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2}; background:transparent;")
        alt.setWordWrap(True)
        dugmeler = []
        if tur == "disk":
            dugmeler.append(_dugme("Ayarlar'da gör", "ikincil", None, lambda: self.gezinIstegi.emit("ayarlar", {"bolum": "kesit"})))
        else:
            dugmeler.append(_dugme("Ayrıntı", "ikincil", None, lambda: self.gezinIstegi.emit("ayarlar", {"bolum": "kesit"})))
        if tur == "arac_yok":
            def kopyala_k(_=False, b=None):
                panoya(ONARMA_KOMUTU_KOPYA)
                b.setText("Kopyalandı ✓")
                QTimer.singleShot(2000, lambda: b.setText("Komutu kopyala") if b else None)
            kb = _dugme("Komutu kopyala", "birincil", "copy", lambda: None)
            kb.clicked.disconnect()
            kb.clicked.connect(lambda _=False, b=kb: kopyala_k(b=b))
            dugmeler.append(kb)
        if tur != "arac_yok":
            d = _dugme("Devam Et", "birincil", "play", lambda: None)
            d.clicked.disconnect()
            d.clicked.connect(lambda: self._e_devam(d))
            dugmeler.append(d)
        return _Satir("turuncu", "pause" if tur != "arac_yok" else "alert-triangle", baslik, alt, dugmeler, 66)

    def _e_devam(self, dugme):
        from arayuz import kesit_depo as KD
        dugme.yukleniyor(True)
        self._e_devam_bekliyor = True

        def hata(e):
            self._e_devam_bekliyor = False
            dugme.yukleniyor(False)
            if self.pencere is not None and hasattr(self.pencere, "toast"):
                self.pencere.toast("hata", "Devam edilemedi", D.hata_metni(e))

        def ok(_):
            dugme.yukleniyor(False)
            if self.kesit is not None:
                self.kesit.yenile()
        D.arka(KD.motor_devam, ok=ok, hata=hata)

    # ---- satır D
    def _satir_D(self, _):
        try:
            proxy = D.ayarlari_oku().proxy
        except Exception:       # noqa
            proxy = ""
        t = _dugme("Tekrar dene", "birincil", "refresh-cw", lambda: None)
        t.clicked.disconnect()
        t.clicked.connect(lambda: (t.yukleniyor(True), D.arka(D.ag_testi, ok=lambda _: t.yukleniyor(False),
                                                             hata=lambda e: t.yukleniyor(False))))
        return _Satir("agir", "x-circle", "İnternete ulaşılamıyor. Telefon proxy'si açık mı?" + (f" ({proxy})" if proxy else ""), None, [
            t, _dugme("Ağ ayarları", "ikincil", None, lambda: self.gezinIstegi.emit("ayarlar", {"bolum": "ag"}))], 50)
