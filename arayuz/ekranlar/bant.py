"""Uyarı bandı (tasarım §3.3) — KAPATILAMAZ, sorun çözülmeden kalkmaz.

Satırlar (öncelik sırasıyla): A tünel adresi değişti (BEKLIYOR / DOGRULANIYOR / ZAMAN_ASIMI / COZULDU), C Kick webhook'u kapalı,
D bağlantı yok, B canlı yayıncı sessiz, E otomatik kesit duraklatıldı (engel/disk/kota/araç yok; tasarım §16.5). Aynı anda 2 satır görünür; fazlası "+N uyarı daha" ile açılır.

Kullanım (pencere.py): `bant = UyariBandi()`; her durum yenilemesinde `bant.guncelle(durum)` (servis.durum_oku() sonucu;
adres/sessizlik alanları içinde). Hiç çağrılmazsa `bant.izle()` kendi 2,5 sn'lik zamanlayıcısını başlatır (thread'de okur).
Sinyaller: `gezinIstegi(hedef, params)` (örn. "ayarlar", {"bolum": "tunel"}), `cozuldu(metin)`.
"""
from __future__ import annotations

import time

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QToolTip, QVBoxLayout, QWidget

from arayuz import depo_f2 as D
from arayuz.ortak import bicim as B
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import (AkisDuzeni, Dugme, KisaEtiket, dugme_kilitle, ikon_dugme, panoya, temizle)
from arayuz.ortak.ikon import piksel

KICK_AYAR_URL = "https://kick.com/settings/developer"
ZAMAN_ASIMI_SN = 180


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


from arayuz.ortak.sistem import onar_komutu as _onar
ONAR_KOMUTU = _onar()
ONARMA_KOMUTU_KOPYA = ONAR_KOMUTU


def _adres_alt(adres, eski=None):
    """'Yeni adres: [https://…]  [Kopyala]' tek satır."""
    w = QWidget()
    w.setStyleSheet("background:transparent;")
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(8)
    h.setAlignment(Qt.AlignmentFlag.AlignVCenter)
    e = QLabel("Adres:")
    e.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.HATA_YAZI}; background:transparent;")
    h.addWidget(e)
    a = KisaEtiket(adres, orta=True)
    a.setFont(T.tip("mono"))
    a.setStyleSheet(f"color:#FFFFFF; background:{T.ZEMIN}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_GIRIS}px; "
                    f"padding:4px 10px;")
    a.setFixedHeight(32)
    a.setMinimumWidth(170)
    a.setToolTip(adres + (f"\nEski adres: {eski}" if eski else ""))
    h.addWidget(a, 1)
    k = Dugme("Kopyala", "ikincil", "copy", 36)
    k.setStyleSheet("min-height:32px; padding:0 14px;")
    k.setFixedHeight(32)
    k.setMinimumWidth(k.sizeHint().width() + 34)

    def kopyala():
        panoya(adres)
        k.setText("Kopyalandı ✓")
        QTimer.singleShot(2000, lambda: k.setText("Kopyala") if k else None)
    k.clicked.connect(kopyala)
    h.addWidget(k)
    return w


def _yardim_dugmesi():
    d = ikon_dugme("info", "Kick'te uygulamanı seç → Webhook URL alanındaki eski adresi sil → yenisini yapıştır → Kaydet. "
                   "Sonra 'Güncelledim'e bas.", "hayalet", 36)
    d.clicked.connect(lambda: QToolTip.showText(d.mapToGlobal(d.rect().bottomLeft()), d.toolTip(), d))
    return d


def kota_metni(d):
    """Tünel Cloudflare'in günlük ücretsiz sınırı yüzünden kapalıysa servisin Türkçe mesajı, değilse None."""
    try:
        tn = getattr(d, "tunel", None)
        m = (getattr(tn, "hata_mesaji", None) or getattr(tn, "mesaj", None) or "") if tn and tn.durum == "hata" else ""
        return m if ("günlük" in m.lower() and "sınır" in m.lower()) else None
    except Exception:       # noqa
        return None


def _ikon_yap(b):
    """Dar bantta ikincil düğmeler yalnız ikon (ipucunda tam ad); birincil ('Güncelledim' vb.) metinli kalır."""
    try:
        if b.property("tur") == "birincil" or not b.text().strip() or b.icon().isNull(): return b
        b.setToolTip(b.text().strip()); b.setText(""); b.setFixedWidth(40); b.setStyleSheet("min-height:32px; padding:0;")
    except Exception:       # noqa
        pass
    return b


class UyariBandi(QWidget):
    gezinIstegi = Signal(str, dict)
    cozuldu = Signal(str)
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
        self._adres = None
        self._onceki_a = None            # son bilinen bant-A durumu
        self._yesil_bitis = 0.0
        self._yesil_metin = ""
        self._test_son = 0.0
        self._test_calisiyor = False
        self._test_sonuc = ""
        self._onay_bekliyor = False
        self._dogrulaniyor_baslangic = None
        self._sayac_etiket = None
        self._son_durum = None
        self._izle_t = None
        self._okuyor = False
        self._bag = None                 # servis.baglanti_durumu() (v3: panelde_guncelle / ngrok önerisi)
        self._bag_okuyor = False
        self._bag_t = QTimer(self)
        self._bag_t.setInterval(4000)
        self._bag_t.timeout.connect(self._bag_oku)
        self._sayac_t = QTimer(self)
        self._sayac_t.setInterval(1000)
        self._sayac_t.timeout.connect(self._saniye)      # yalnız geri sayım / yeşil bant / doğrulama varken çalışır (_saniye sonu)
        self.hide()
        self._bag_t.start()
        QTimer.singleShot(0, self._bag_oku)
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

    def _bag_oku(self):
        """v3 bağlantı durumu: ağ yok, hızlı; yine de iş parçacığında okunur."""
        if self._bag_okuyor:
            return
        try:
            if self.window().isMinimized():
                return
        except RuntimeError:
            return
        self._bag_okuyor = True

        def geldi(b):
            self._bag_okuyor = False
            eski = (self._bag or {}).get("panelde_guncelle"), (self._bag or {}).get("ngrok_anahtar_gerekli")
            self._bag = b if isinstance(b, dict) else None
            yeni = (self._bag or {}).get("panelde_guncelle"), (self._bag or {}).get("ngrok_anahtar_gerekli")
            if yeni != eski:
                self._imza = None
                self.guncelle(self._son_durum)
        D.arka(D.baglanti_durumu, ok=geldi, hata=lambda e: setattr(self, "_bag_okuyor", False))

    def _okundu(self, d):
        self._okuyor = False
        self.guncelle(d)

    def satir_sayisi(self) -> int:
        return self._kok.count()

    def guncelle(self, durum):
        """durum: servis.DinleyiciDurumu (adres + sessizlik + kick_webhook_acik + ag_durumu alanlarıyla)."""
        self._son_durum = durum
        adres = getattr(durum, "adres", None)
        self._adres = adres
        satirlar = self._hesapla(durum, adres)
        imza = tuple(s[0] for s in satirlar) + (self._tum, self._dar_mi())
        if imza != self._imza:
            self._imza = imza
            self._kur(satirlar)
        self._saniye()

    # ---- hesap
    def _a_durumu(self, adres):
        """None | bekliyor | dogrulaniyor | zaman_asimi | cozuldu"""
        if adres is None:
            return None
        dg = adres.dogrulama
        ilk = bool(getattr(adres, "ilk_kurulum", not adres.onaylandi_mi))
        if adres.degisti and not (adres.onaylandi_mi and dg == "dogrulaniyor"):
            return "ilk" if ilk else "bekliyor"
        if dg == "dogrulaniyor":
            gecen = time.time() - (adres.onay_zamani or time.time())
            return "zaman_asimi" if gecen > ZAMAN_ASIMI_SN else "dogrulaniyor"
        if dg in ("mesaj_gelmedi", "dogrulanamiyor"):
            return "zaman_asimi"
        return None

    def _hesapla(self, d, adres):
        """[(imza, tur, veri)] öncelik sırasıyla."""
        sonuc = []
        a = self._a_durumu(adres)
        if self._sabit_adres(d):                           # sabit adres (posta): "adres değişti" bandı/bildirimi HİÇ çıkmaz
            a = None; adres = None; self._yesil_bitis = 0.0
        panel = (self._bag or {}).get("panelde_guncelle")
        kota = kota_metni(d)
        if kota:                                            # Cloudflare günlük sınırı: adres sorunu DEĞİL; "Kick adresini güncelle" denmez
            a = None; panel = None
            sonuc.append((f"K:{kota}", "K", kota))
        if panel:
            a = None                                        # v3: tek kırmızı bant (P) eski adres bandının yerini alır
            sonuc.append((f"P:{panel}", "P", panel))
        simdi = time.time()
        if self._onceki_a in ("dogrulaniyor", "zaman_asimi") and a is None and adres is not None and adres.dogrulama == "dogrulandi":
            self._yesil_bitis = simdi + 5
            self._yesil_metin = "Adres doğrulandı, mesajlar geliyor ✓"
            self.cozuldu.emit(self._yesil_metin)
        self._onceki_a = a
        if a:
            sonuc.append((f"A:{a}:{adres.mevcut}", "A", (a, adres)))
        elif self._yesil_bitis > simdi:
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
        if self._ngrok_onerisi_var():
            sonuc.append(("N", "N", None))
        return sonuc

    def _sabit_adres(self, d) -> bool:
        sag = (self._bag or {}).get("saglayici") or getattr(getattr(d, "tunel", None), "saglayici", None)
        return sag == "posta"

    def _ngrok_onerisi_var(self) -> bool:
        b = self._bag or {}
        if not (b.get("ngrok_anahtar_gerekli") or b.get("uyari_turu") == "ngrok_anahtar") or b.get("panelde_guncelle"):
            return False
        try:
            return not QSettings("OlayAni", "arayuz").value("bant/ngrok_kapali", False, type=bool)
        except Exception:       # noqa
            return True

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
        self._sayac_etiket = None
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

    # ---- satır A (adres)
    def _satir_A(self, veri):
        a, adres = veri
        url = adres.mevcut or ""
        if a == "ilk":
            baslik = "Kick'e bu adresi bir kez girmelisin — girmezsen mesaj gelmez."
        elif a == "bekliyor":
            baslik = "Webhook adresi değişti — Kick'e yeni adresi girmezsen mesaj gelmez."
        elif a == "dogrulaniyor":
            baslik = "Kick'ten ilk mesaj bekleniyor… (0:00)"
        else:
            baslik = "Hâlâ mesaj gelmiyor. Adresi doğru yapıştırdığından ve Kaydet'e bastığından emin ol."
        alt = _adres_alt(url, getattr(adres, "eski", None))
        dar = self._dar_mi(); self._dar_son = dar
        tam_baslik = baslik
        if dar:            # 800x600: tek ince satır (~50 px); adres kopyala düğmesinde, tam metin ipucunda
            baslik = {"ilk": "Kick'e bu adresi bir kez gir.", "bekliyor": "Adres değişti — Kick'e yenisini gir.", "dogrulaniyor": baslik,
                      }.get(a, "Hâlâ mesaj gelmiyor. Adresi kontrol et.")
            alt = None
        butonlar = []
        if a in ("ilk", "bekliyor"):
            g = _dugme("Güncelledim", "birincil", "check", lambda: None)
            g.clicked.disconnect()
            g.clicked.connect(lambda: self._guncelledim(g))
            butonlar = [_dugme("Kick ayarlarını aç", "ikincil", "external-link", self._kick_ac), g, _yardim_dugmesi()]
        elif a == "dogrulaniyor":
            g = _dugme("Güncelledim", "birincil", "loader-2", lambda: None)
            g.setEnabled(False)
            butonlar = [_dugme("Kick ayarlarını aç", "ikincil", "external-link", self._kick_ac), g]
        else:
            t = _dugme("Tekrar kontrol et", "birincil", "refresh-cw", lambda: None)
            t.clicked.disconnect()
            t.clicked.connect(lambda: self._tekrar_kontrol(t))
            butonlar = [t, _dugme("Adresi tekrar kopyala", "ikincil", "copy", lambda: panoya(url)),
                        _dugme("Kick ayarlarını aç", "ikincil", "external-link", self._kick_ac)]
        if dar:
            kop = ikon_dugme("copy", "Adresi kopyala: " + url, "ikincil", 32); kop.clicked.connect(lambda: panoya(url))
            butonlar = [dugme_kilitle(kop)] + [_ikon_yap(b) for b in butonlar]
        s = _Satir("agir", "alert-triangle", baslik, alt, butonlar, 50 if dar else 74)
        if dar:
            s.baslik_et.setToolTip(tam_baslik + "\n" + url); s.baslik_et.setWordWrap(False)
        if a == "dogrulaniyor":
            self._sayac_etiket = s.baslik_et
        if self._test_sonuc and a in ("dogrulaniyor", "zaman_asimi"):
            s.baslik_et.setToolTip(self._test_sonuc)
            s.baslik_et.setText(s.baslik_et.text() + "  " + self._test_sonuc)
        return s

    # ---- satır P (v3: Kick paneline girilecek adres; kapatılamaz) ve N (ngrok önerisi; kapatılabilir)
    def _dar_mi(self):
        if self.parentWidget() is not None and self.parentWidget() is not self.pencere:
            return True                                    # üst katmandaki kart dar (≤560 px): satırlar her zaman dar düzende
        try:
            w = self.pencere.width() if self.pencere is not None else self.width()
        except Exception:
            w = self.width()
        return w < 1100

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self._imza is not None and self._son_durum is not None and getattr(self, "_dar_son", None) != self._dar_mi():
            self._imza = None
            QTimer.singleShot(0, lambda: self.guncelle(self._son_durum))

    def _satir_P(self, adres):
        dar = self._dar_mi()
        self._dar_son = dar
        g = _dugme("Güncelledim", "birincil", "check", lambda: None)
        g.clicked.disconnect()
        g.clicked.connect(lambda: self._panel_guncelledim(g))
        if dar:
            ac = ikon_dugme("external-link", "Kick panelini aç", "ikincil", 32)
            ac.clicked.connect(self._kick_ac)
            dugmeler = [dugme_kilitle(ac), g, _yardim_dugmesi()]
        else:
            dugmeler = [_dugme("Kick panelini aç", "ikincil", "external-link", self._kick_ac), g, _yardim_dugmesi()]
        for d in dugmeler:
            d.setFixedHeight(32)
        iskele = QWidget()
        iskele.setStyleSheet("background:transparent;")
        h = QHBoxLayout(iskele)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        s = _Satir("agir", "alert-triangle", "", iskele, dugmeler, 44 if dar else 56)
        s.kol.removeWidget(s.baslik_et)
        s.baslik_et.setWordWrap(False)
        s.baslik_et.setText("Kick paneline adresi gir:" if dar else "Kick paneline bu adresi gir:")
        h.addWidget(s.baslik_et, 0)
        a = KisaEtiket(adres, orta=True)
        a.setFont(T.tip("mono"))
        a.setStyleSheet(f"color:#FFFFFF; background:{T.ZEMIN}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_GIRIS}px; padding:2px 8px;")
        a.setFixedHeight(30)
        a.setMinimumWidth(80)
        a.setToolTip(adres)
        h.addWidget(a, 1)
        k = ikon_dugme("copy", "Adresi kopyala: " + adres, "ikincil", 30)

        def kopyala():
            panoya(adres)
            k.setToolTip("Kopyalandı ✓")
            QToolTip.showText(k.mapToGlobal(k.rect().bottomLeft()), "Kopyalandı ✓", k)
        k.clicked.connect(kopyala)
        h.addWidget(dugme_kilitle(k))
        s.setFixedHeight(44 if dar else 56)
        s.layout().setContentsMargins(16, 4, 12, 4)
        s.layout().setSpacing(10)
        s.baslik_et.setToolTip(adres)
        if self._test_sonuc:
            s.baslik_et.setText("Henüz mesaj gelmiyor." if dar else "Henüz mesaj gelmiyor. Adresi doğru yazdığından emin ol.")
        return s

    def _panel_guncelledim(self, dugme):
        dugme.yukleniyor(True)

        def bitti(_=None):
            dugme.yukleniyor(False)
            self._test_sonuc = ""
            self._bag_okuyor = False
            self._bag_oku()
            self._oku()

        def hata(e):
            dugme.yukleniyor(False)
            self._test_sonuc = D.hata_metni(e)
            self._imza = None
            self.guncelle(self._son_durum)
        D.arka(D.adres_onayla, ok=bitti, hata=hata)

    def _satir_N(self, _):
        kapat = _dugme("Kapat", "hayalet", "x", self._ngrok_kapat)
        return _Satir("turuncu", "key-round", "Adres her açılışta değişebilir. Bir kez sabit adres kurarsan Kick paneline bir daha girmezsin.", None, [
            _dugme("Ayarlar → Bağlantı", "ikincil", "link", lambda: self.gezinIstegi.emit("ayarlar", {"bolum": "baglanti"})), kapat], 50)

    def _ngrok_kapat(self):
        try:
            QSettings("OlayAni", "arayuz").setValue("bant/ngrok_kapali", True)
        except Exception:       # noqa
            pass
        self._imza = None
        self.guncelle(self._son_durum)

    def _kick_ac(self):
        QDesktopServices.openUrl(QUrl(KICK_AYAR_URL))

    def _guncelledim(self, dugme):
        dugme.yukleniyor(True)

        def ok(_):
            self._test_sonuc = ""
            self._imza = None
            self._dogrulaniyor_baslangic = time.time()
            self._oku()

        def hata(e):
            dugme.yukleniyor(False)
            self._test_sonuc = D.hata_metni(e)
            self._imza = None
            if self._son_durum is not None:
                self.guncelle(self._son_durum)
        D.arka(D.adres_onayla, ok=ok, hata=hata)

    def _tekrar_kontrol(self, dugme):
        dugme.yukleniyor(True)

        def ok(t):
            self._test_sonuc = ("Adres dışarıdan açılıyor ✓ (" + f"{t.ms} ms). Kick'in mesaj göndermesini bekle." if t.tamam
                                else "Adres dışarıdan açılmıyor. Tünelin açık olduğundan emin ol.")
            self._imza = None
            self._oku()

        D.arka(D.adres_testi, ok=ok, hata=lambda e: (setattr(self, "_test_sonuc", D.hata_metni(e)), dugme.yukleniyor(False)))

    def _saniye(self):
        """Sayaç + yeşil bantın bitişi + (doğrulanırken) 5 sn'de bir adres testi."""
        simdi = time.time()
        a = self._adres
        if self._sayac_etiket is not None and a is not None and a.onay_zamani:
            gecen = int(max(0, simdi - a.onay_zamani))
            try:
                self._sayac_etiket.setText(f"Kick'ten ilk mesaj bekleniyor… ({B.sayac(gecen)})")
            except RuntimeError:
                self._sayac_etiket = None
        if self._yesil_bitis and self._yesil_bitis <= simdi:
            self._yesil_bitis = 0
            self._imza = None
            if self._son_durum is not None:
                self.guncelle(self._son_durum)
        if self._onceki_a == "dogrulaniyor" and not self._test_calisiyor and simdi - self._test_son > 5:
            self._test_son = simdi
            self._test_calisiyor = True
            D.arka(D.adres_testi, ok=lambda _: setattr(self, "_test_calisiyor", False),
                   hata=lambda e: setattr(self, "_test_calisiyor", False))
        gerek = self._sayac_etiket is not None or self._yesil_bitis > 0 or self._onceki_a == "dogrulaniyor"
        if gerek != self._sayac_t.isActive():
            self._sayac_t.start() if gerek else self._sayac_t.stop()

    # ---- yeşil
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
    def _satir_K(self, metin):
        return _Satir("agir", "x-circle", metin, None, [
            _dugme("Ayrıntı", "ikincil", None, lambda: self.gezinIstegi.emit("ayarlar", {"bolum": "tunel"}))], 50)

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
