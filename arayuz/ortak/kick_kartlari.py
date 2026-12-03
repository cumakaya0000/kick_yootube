"""3 Aralık: Kick hesabı kartı, kurulum denetimi (Ayarlar + ilk açılış sihirbazı ortak bileşeni) ve Tailscale sabit adres kartı.

Hepsi `sv_al()` ile servis modülünü ister (gerçek: olayani.servis, taklit: TaklitServis, test: sahte). Her servis çağrısı arka iş parçacığında
(`depo_f2.arka`); geri çağrılar ana iş parçacığında ve pencere kapanmışsa sessizce düşer. Bildirimler `toast(tur, baslik, metin)` ile üst katmana gider,
içeriği zıplatmaz. Kopya/Aç düğmeleri panoya/tarayıcıya gider; hiçbir gizli değer ekrana ya da loga yazılmaz."""
from __future__ import annotations

import sys
import time

import shiboken6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from arayuz import depo_f2 as D
from . import tema as T
from .bilesenler import Dugme
from .bilesenler2 import AyarBolumu, KopyalaAlani, Onay, avatar_pixmap, dugme_kilitle, etiket, panoya, temizle
from .ikon import piksel
from .v3_bilesenler import _IlerlemeCubugu

KICK_PANEL = "https://kick.com/settings/developer"
GERI_ADRESI = "http://localhost:8765/kick/geri"


def _gecerli(w):
    try:
        return shiboken6.isValid(w)
    except Exception:       # noqa
        return False


def _girdi_qss():
    return (f"QLineEdit {{ background:{T.ZEMIN}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_GIRIS}px; color:{T.YAZI}; padding:6px 10px; }}"
            f"QLineEdit:focus {{ border:2px solid {T.SARI}; }}")


def _hata_et():
    l = QLabel("")
    l.setWordWrap(True)
    l.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.HATA_YAZI}; background:transparent;")
    l.hide()
    return l


def hata_cumlesi(e):
    """İstisna -> kullanıcıya ne yapacağını söyleyen sade Türkçe."""
    m = getattr(e, "mesaj", None)
    if m:
        return str(m)
    ad = type(e).__name__
    if "Timeout" in ad or "Connection" in ad or "Ag" in ad:
        return "İnternete ulaşılamadı. Bağlantını (ya da proxy ayarını) denetleyip tekrar dene."
    return f"Beklenmeyen bir sorun oldu ({ad}). Tekrar dene; sürerse Ayarlar → Kayıt bölümüne bak."


def tarayici_ac(url):
    return D.dosya_ac(url)


# =========================================================================== adım satırı (ortak)
_DURUM_IKON = {"tamam": ("check-circle-2", T.CANLI), "eksik": ("circle", T.YAZI3), "hata": ("x-circle", T.HATA_CERCEVE),
               "bekliyor": ("loader-2", T.SARI), "uyari": ("alert-triangle", T.UYARI)}


class AdimSatiri(QFrame):
    """[ikon] Başlık / açıklama / yapılacak     [eylem düğmeleri]. Dar alanda düğmeler alta iner (AkisDuzeni yerine iki satır)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("AdimSatiri")
        self.setStyleSheet(f"QFrame#AdimSatiri {{ border:none; border-bottom:1px solid {T.CIZGI}; background:transparent; }}")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 10, 0, 10)
        v.setSpacing(6)
        ust = QHBoxLayout()
        ust.setSpacing(12)
        self.ik = QLabel()
        self.ik.setFixedSize(22, 22)
        self.ik.setStyleSheet("border:none; background:transparent;")
        ust.addWidget(self.ik, 0, Qt.AlignTop)
        m = QVBoxLayout()
        m.setSpacing(2)
        self.baslik = etiket("", "govde_k", T.YAZI, kelime=True)
        self.metin = etiket("", "kucuk", T.YAZI2, kelime=True)
        self.yapilacak = etiket("", "kucuk", T.YAZI, kelime=True)
        m.addWidget(self.baslik)
        m.addWidget(self.metin)
        m.addWidget(self.yapilacak)
        ust.addLayout(m, 1)
        v.addLayout(ust)
        self.cubuk = _IlerlemeCubugu()
        self.cubuk.hide()
        v.addWidget(self.cubuk)
        self.eylem_yer = QHBoxLayout()
        self.eylem_yer.setContentsMargins(34, 0, 0, 0)
        self.eylem_yer.setSpacing(8)
        v.addLayout(self.eylem_yer)
        self._eylemler = []

    def ayarla(self, durum, baslik, metin="", yapilacak="", eylemler=(), yuzde=None):
        ad, renk = _DURUM_IKON.get(durum, _DURUM_IKON["eksik"])
        self.ik.setPixmap(piksel(ad, 20, renk))
        self.baslik.setText(baslik)
        self.metin.setText(metin)
        self.metin.setVisible(bool(metin))
        self.yapilacak.setText(yapilacak)
        self.yapilacak.setVisible(bool(yapilacak))
        if yuzde is None:
            self.cubuk.hide()
        else:
            self.cubuk.show()
            self.cubuk.ata(yuzde)
        self.setProperty("durum", durum)
        self._cb = [e[1] for e in eylemler]
        anahtar = [(e[0], e[2], e[3] if len(e) > 3 else None) for e in eylemler]
        if anahtar == getattr(self, "_anahtar", None):      # aynı düğmeler: yeniden yaratılmaz (göz kırpma / kaçan tıklama yok)
            return self
        self._anahtar = anahtar
        temizle(self.eylem_yer)
        self._eylemler = []
        for i, (m, _cb, tur, *ik) in enumerate(eylemler):
            d = dugme_kilitle(Dugme(m, tur, ik[0] if ik else None, 36))
            d.clicked.connect(lambda _=False, i=i: self._cb[i]() if i < len(self._cb) else None)
            self.eylem_yer.addWidget(d)
            self._eylemler.append(d)
        self.eylem_yer.addStretch(1)
        return self

    def eylem(self, i=0):
        return self._eylemler[i] if len(self._eylemler) > i else None


def _kopyala_dugmesi(metin, toast):
    def f():
        panoya(metin)
        toast("bilgi", "Kopyalandı", "")
    return f


# =========================================================================== KICK HESABI
class KickHesapKarti(AyarBolumu):
    """Hesap bağlama (OAuth). Bağlı olmasa da chat dinleme çalışır."""

    def __init__(self, sv_al, toast, parent=None):
        super().__init__("Kick hesabı", "Hesap bağlamak isteğe bağlıdır: bağlı olmasan da chat dinleme ve kesitler aynen çalışır.", parent)
        self._sv, self._toast = sv_al, toast
        self._d = {}
        self._bekliyor = False
        self._url = ""
        # --- hesap satırı
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 4, 0, 8)
        h.setSpacing(12)
        self.avatar = QLabel()
        self.avatar.setFixedSize(44, 44)
        self.avatar.setStyleSheet("border:none; background:transparent;")
        h.addWidget(self.avatar)
        m = QVBoxLayout()
        m.setSpacing(2)
        self.ad = etiket("", "govde_k", T.YAZI, kelime=True)
        self.durum = etiket("", "kucuk", T.YAZI2, kelime=True)
        m.addWidget(self.ad)
        m.addWidget(self.durum)
        h.addLayout(m, 1)
        self.b_baglan = dugme_kilitle(Dugme("Kick'e bağlan", "birincil", "link", 40))
        self.b_iptal = dugme_kilitle(Dugme("Vazgeç", "ikincil", "x", 40))
        self.b_kes = dugme_kilitle(Dugme("Bağlantıyı kes", "ikincil", "x", 40))
        for b in (self.b_baglan, self.b_iptal, self.b_kes):
            h.addWidget(b)
        self.b_baglan.clicked.connect(self._baglan)
        self.b_iptal.clicked.connect(self._iptal)
        self.b_kes.clicked.connect(self._kes)
        self.ekle(w, False)
        self.url_alan = None
        self.hata = _hata_et()
        self.ekle(self.hata, False)
        # --- panel adresi
        self.panel_not = etiket("Kick geliştirici panelinde uygulamanın 'Redirect URL' alanına bu adresi AYNEN ekle (bir kez). Eklemeden bağlanma çalışmaz.", "kucuk", T.YAZI2, kelime=True)
        self.ekle(self.panel_not)
        self.redirect = KopyalaAlani(GERI_ADRESI)
        self.panel_not.setContentsMargins(0, 6, 0, 8)
        self.ekle(self.redirect, False)
        kw = QWidget()
        kh = QHBoxLayout(kw)
        kh.setContentsMargins(0, 8, 0, 8)
        self.b_panel = dugme_kilitle(Dugme("Kick panelini aç", "hayalet", "external-link", 36))
        self.b_panel.clicked.connect(lambda: tarayici_ac(KICK_PANEL))
        kh.addWidget(self.b_panel)
        kh.addStretch(1)
        self.ekle(kw, False)
        self._t = QTimer(self)
        self._t.setInterval(1500)
        self._t.timeout.connect(self.yenile)
        self._yaz({})

    # ---- yaşam
    def showEvent(self, e):
        super().showEvent(e)
        self.yenile()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._t.stop()

    def yenile(self):
        if not self.isVisible() or getattr(self, "_okuyor", False):
            return
        self._okuyor = True
        n = self._istek

        def ok(d):
            self._okuyor = False
            if not _gecerli(self):
                return
            if n != self._istek:            # okuma sürerken bağlan/iptal/kes yapıldı: sonuç eski, yeniden oku
                return self.yenile()
            self._yaz(d or {})

        def hata(e):
            self._okuyor = False
        D.arka(lambda: self._sv().kick_hesap_durumu(), ok=ok, hata=hata)

    _istek = 0

    # ---- yazım
    def _yaz(self, d):
        self._d = d
        durum = d.get("durum") or "bagli_degil"
        baglaniyor = bool(d.get("baglaniyor"))
        kullanici = d.get("kullanici") or ""
        adres = d.get("redirect_adresi") or GERI_ADRESI
        self.redirect.setMetin(adres)
        hata = d.get("hata") or ""
        self.hata.hide()
        if baglaniyor:
            self._bekliyor = True
        elif self._bekliyor:                                        # bekleme bitti
            self._bekliyor = False
            if durum == "bagli":
                self._toast("basari", "Kick hesabı bağlandı", kullanici)
        if baglaniyor:
            self.avatar.setPixmap(piksel("loader-2", 28, T.SARI))
            self.ad.setText("Tarayıcıda izin verilmesi bekleniyor…")
            self.durum.setText("Açılan Kick sayfasında 'İzin ver' de; bu pencereye kendiliğinden dönülür. En çok 5 dakika beklenir.")
        elif durum == "bagli":
            self.avatar.setPixmap(avatar_pixmap(kullanici or "kick", 44))
            self.ad.setText(kullanici or "Kick hesabı")
            self.durum.setText("Bağlı ✓")
        elif durum == "yeniden_baglan":
            self.avatar.setPixmap(piksel("alert-triangle", 28, T.UYARI))
            self.ad.setText(f"{kullanici} · bağlantı süresi doldu" if kullanici else "Bağlantı süresi doldu")
            self.durum.setText("Yeniden bağlanman gerekiyor. Chat dinleme bundan etkilenmez.")
        else:
            self.avatar.setPixmap(piksel("user", 28, T.YAZI3))
            self.ad.setText("Kick hesabı bağlı değil")
            self.durum.setText("Chat dinleme hesapsız da çalışır." if d.get("kimlik_var", True)
                               else "Önce aşağıdaki kurulumdan Kick anahtarlarını kaydet; sonra hesabı bağlayabilirsin.")
        bagli = durum == "bagli" and not baglaniyor
        self.b_baglan.setVisible(not bagli and not baglaniyor)
        self.b_baglan.setEnabled(bool(d.get("kimlik_var", True)))
        self.b_baglan.setToolTip("" if d.get("kimlik_var", True) else "Önce Kick anahtarlarını kaydet (aşağıdaki kurulum).")
        self.b_baglan.metin_ata("Yeniden bağlan" if durum == "yeniden_baglan" else "Kick'e bağlan")
        self.b_iptal.setVisible(baglaniyor)
        self.b_kes.setVisible(bagli or durum == "yeniden_baglan")
        if hata and not baglaniyor and durum != "bagli":
            self.hata.setText(self._hata_metni(hata))
            self.hata.show()
        if baglaniyor:
            if not self._t.isActive():
                self._t.start()
        else:
            self._t.stop()

    @staticmethod
    def _hata_metni(h):
        h = str(h)
        dusuk = h.lower()
        if "zaman" in dusuk or "timeout" in dusuk or "süre" in dusuk:
            return "Kick'ten dönüş gelmedi (5 dakika doldu). 'Kick'e bağlan'a yeniden bas ve açılan sayfada izin ver."
        if "redirect" in dusuk or "uri" in dusuk:
            return "Kick adresi kabul etmedi. Yukarıdaki Redirect URL'yi Kick panelinde AYNEN ekle, kaydet ve tekrar dene."
        if "reddet" in dusuk or "denied" in dusuk:
            return "Kick'te izni vermedin, bağlantı kurulmadı. İstersen tekrar dene; hesap bağlamak zorunlu değil."
        return f"Bağlantı kurulamadı: {h} Redirect URL'nin Kick panelindekiyle aynı olduğunu denetleyip tekrar dene."

    # ---- eylemler
    def _baglan(self):
        self.hata.hide()
        self.b_baglan.yukleniyor(True)

        def ok(r):
            self.b_baglan.yukleniyor(False)
            if not _gecerli(self):
                return
            r = r or {}
            if not r.get("ok"):
                neden = r.get("neden") or "Bağlantı başlatılamadı."
                if "zaten" in neden.lower():
                    self.yenile()
                    return
                self.hata.setText(neden)
                self.hata.show()
                return
            self._url = r.get("url") or ""
            if self._url:
                tarayici_ac(self._url)
                panoya(self._url)
            self._toast("bilgi", "Tarayıcı açıldı", "Kick sayfasında 'İzin ver' de. Açılmadıysa adres panoya kopyalandı.")
            self._bekliyor = True
            self._istek += 1
            self._yaz(dict(self._d, baglaniyor=True))          # hemen bekleme görünümü + yoklama; asıl durum sonraki yoklamada gelir
        D.arka(lambda: self._sv().kick_bagla_baslat(), ok=ok, hata=lambda e: (self.b_baglan.yukleniyor(False), _gecerli(self) and (self.hata.setText(hata_cumlesi(e)), self.hata.show())))

    def _iptal(self):
        def f():
            sv = self._sv()
            fn = getattr(sv, "kick_bagla_iptal", None)
            if fn is None:
                try:
                    from olayani import kick_hesap
                    fn = kick_hesap.baglan_iptal
                except Exception:       # noqa
                    fn = None
            if fn:
                fn()
        self._bekliyor = False
        self._istek += 1

        def bitti(_):
            if _gecerli(self):
                self._istek += 1
                self.yenile()
        D.arka(f, ok=bitti, hata=bitti)
        self._toast("bilgi", "Bağlanma iptal edildi", "")

    def _kes(self):
        if not Onay.sor(self, "Kick bağlantısı kesilsin mi?", "İzin Kick'te de iptal edilir. Chat dinleme ve kesitler etkilenmez; istediğin zaman yeniden bağlanabilirsin.", "Vazgeç", "Bağlantıyı kes", True):
            return
        self.b_kes.yukleniyor(True)

        def ok(r):
            self.b_kes.yukleniyor(False)
            if _gecerli(self):
                self._istek += 1
                self._toast("bilgi", "Bağlantı kesildi", "" if (r or {}).get("iptal_edildi", True) else "Kick'te izin iptal edilemedi; yerel bağlantı silindi.")
                self.yenile()
        D.arka(lambda: self._sv().kick_baglanti_kes(), ok=ok,
               hata=lambda e: (self.b_kes.yukleniyor(False), self._toast("hata", "Bağlantı kesilemedi", hata_cumlesi(e))))


# =========================================================================== KURULUM DENETİMİ
class KurulumDenetimi(QFrame):
    """kick_kurulum_denetle() adımları + anahtar girişi. Ayarlar → Kick ve ilk açılış sihirbazında aynı bileşen."""

    def __init__(self, sv_al, toast, otomatik=False, parent=None):
        super().__init__(parent)
        self.setObjectName("KurulumDenetimi")
        self.setStyleSheet("QFrame#KurulumDenetimi { background:transparent; border:none; }")
        self._sv, self._toast, self._otomatik = sv_al, toast, otomatik
        self.adimlar = []
        self.anahtar_tamam = False
        self._ilk = True
        self._calisiyor = False
        self.degisti = None                       # isteğe bağlı geri çağrı(adimlar)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(8)
        ust = QHBoxLayout()
        ust.setSpacing(8)
        self.durum = etiket("Henüz denetlenmedi.", "kucuk", T.YAZI2, kelime=True)
        ust.addWidget(self.durum, 1)
        self.b_denetle = dugme_kilitle(Dugme("Kurulumu denetle", "ikincil", "refresh-cw", 36))
        self.b_denetle.clicked.connect(lambda: self.denetle())
        ust.addWidget(self.b_denetle)
        v.addLayout(ust)
        self.liste = QVBoxLayout()
        self.liste.setSpacing(0)
        v.addLayout(self.liste)
        # --- anahtar girişi
        self.anahtar_kutu = QFrame()
        self.anahtar_kutu.setObjectName("AnahtarKutu")
        self.anahtar_kutu.setStyleSheet(f"QFrame#AnahtarKutu {{ background:{T.YUKSELTILMIS}; border:1px solid {T.CIZGI}; border-radius:{T.R_KART}px; }}")
        a = QVBoxLayout(self.anahtar_kutu)
        a.setContentsMargins(14, 12, 14, 12)
        a.setSpacing(6)
        a.addWidget(etiket("Kick anahtarları", "govde_k", T.YAZI))
        a.addWidget(etiket("kick.com → Ayarlar → Geliştirici'de bir uygulama oluştur; Client ID ve Secret'ı buraya yapıştır. Secret ekranda gizli kalır, bilgisayarında yalnız senin okuyabileceğin dosyaya yazılır.",
                           "kucuk", T.YAZI2, kelime=True))
        self.cid = QLineEdit()
        self.cid.setPlaceholderText("Client ID")
        self.cid.setAccessibleName("Client ID")
        self.sec = QLineEdit()
        self.sec.setPlaceholderText("Client Secret")
        self.sec.setEchoMode(QLineEdit.Password)
        self.sec.setAccessibleName("Client Secret")
        for g in (self.cid, self.sec):
            g.setStyleSheet(_girdi_qss())
            g.setFixedHeight(38)
            g.textChanged.connect(self._yazildi)
            a.addWidget(g)
        satir = QHBoxLayout()
        satir.setSpacing(8)
        self.b_panel = dugme_kilitle(Dugme("Kick panelini aç", "hayalet", "external-link", 36))
        self.b_panel.clicked.connect(lambda: tarayici_ac(KICK_PANEL))
        self.b_kaydet = dugme_kilitle(Dugme("Kaydet ve doğrula", "birincil", "check", 36))
        self.b_kaydet.setEnabled(False)
        self.b_kaydet.clicked.connect(self._kaydet)
        satir.addWidget(self.b_panel)
        satir.addStretch(1)
        satir.addWidget(self.b_kaydet)
        a.addLayout(satir)
        self.anahtar_hata = _hata_et()
        a.addWidget(self.anahtar_hata)
        v.addWidget(self.anahtar_kutu)
        self.b_degistir = dugme_kilitle(Dugme("Anahtarları değiştir", "hayalet", "key-round", 36))
        self.b_degistir.clicked.connect(lambda: (self.anahtar_kutu.show(), self.b_degistir.hide(), self.cid.setFocus()))
        v.addWidget(self.b_degistir, 0, Qt.AlignLeft)
        self.anahtar_kutu.hide()
        self.b_degistir.hide()

    def showEvent(self, e):
        super().showEvent(e)
        if self._ilk and self._otomatik:
            self._ilk = False
            self.denetle()

    # ---- denetim
    def denetle(self, disaridan=True):
        if self._calisiyor:
            return
        self._calisiyor = True
        self.b_denetle.yukleniyor(True)
        self.durum.setText("Denetleniyor… (internet gerekir, birkaç sn sürebilir)")

        def ok(r):
            self._calisiyor = False
            if not _gecerli(self):
                return
            self.b_denetle.yukleniyor(False)
            self.b_denetle.metin_ata("Yeniden denetle")
            self.yaz(r or [])

        def hata(e):
            self._calisiyor = False
            if not _gecerli(self):
                return
            self.b_denetle.yukleniyor(False)
            self.durum.setText("Denetlenemedi: " + hata_cumlesi(e))
        D.arka(lambda: self._sv().kick_kurulum_denetle(disaridan), ok=ok, hata=hata)

    def yaz(self, adimlar):
        self.adimlar = list(adimlar)
        temizle(self.liste)
        say = {"tamam": 0, "eksik": 0, "hata": 0}
        for s in self.adimlar:
            d = s.get("durum", "eksik")
            say[d] = say.get(d, 0) + 1
            eylem = []
            if s.get("kopyala"):
                eylem.append(("Kopyala", _kopyala_dugmesi(s["kopyala"], self._toast), "ikincil", "copy"))
            if s.get("baglanti"):
                eylem.append(("Aç", (lambda _=False, u=s["baglanti"]: tarayici_ac(u)), "ikincil", "external-link"))
            r = AdimSatiri().ayarla(d, s.get("ad", ""), s.get("aciklama", ""), s.get("yapilacak", "") if d != "tamam" else s.get("yapilacak", ""), eylem)
            self.liste.addWidget(r)
        ilk = self.adimlar[0] if self.adimlar else {}
        self.anahtar_tamam = bool(ilk) and ilk.get("durum") == "tamam"
        anahtar_sorunlu = not self.anahtar_tamam or (len(self.adimlar) > 1 and self.adimlar[1].get("durum") == "hata")
        self.anahtar_kutu.setVisible(anahtar_sorunlu)
        self.b_degistir.setVisible(not anahtar_sorunlu)
        if say["hata"]:
            self.durum.setText(f"{say['hata']} adımda sorun var. Aşağıda her birinin ne yapılacağı yazıyor.")
        elif say["eksik"]:
            self.durum.setText(f"{say['tamam']} adım tamam, {say['eksik']} adım eksik.")
        else:
            self.durum.setText("Her şey tamam ✓")
        if self.degisti:
            self.degisti(self.adimlar)

    # ---- anahtar
    def _yazildi(self):
        self.anahtar_hata.hide()
        self.b_kaydet.setEnabled(bool(self.cid.text().strip() and self.sec.text().strip()))

    def _kaydet(self):
        cid, sec = self.cid.text().strip(), self.sec.text().strip()
        self.b_kaydet.yukleniyor(True)
        self.anahtar_hata.hide()

        def ok(r):
            self.b_kaydet.yukleniyor(False)
            if not _gecerli(self):
                return
            r = r or {}
            if r.get("ok"):
                self.cid.clear()
                self.sec.clear()
                self._toast("basari", "Kick anahtarları kaydedildi", "Kick anahtarı kabul etti.")
                self.denetle()
            else:
                self.anahtar_hata.setText((r.get("neden") or "Kick bu anahtarı kabul etmedi.") + " Kopyalarken boşluk kalmış olabilir; yeniden yapıştırıp dene.")
                self.anahtar_hata.show()

        def hata(e):
            self.b_kaydet.yukleniyor(False)
            if _gecerli(self):
                self.anahtar_hata.setText(hata_cumlesi(e))
                self.anahtar_hata.show()
        D.arka(lambda: self._sv().kick_anahtar_kaydet(cid, sec), ok=ok, hata=hata)


# =========================================================================== TAILSCALE
def _funnel_ac(sv):
    """Funnel iznini açar. Servis API'sinde ayrı çağrı yok (yalnız tailscale_sec içinde); varsa onu, yoksa yönetici modülünü kullanır."""
    fn = getattr(sv, "tailscale_funnel_ac", None)
    if fn:
        return fn()
    from olayani.tailscale import yonetici
    return yonetici.funnel_ac()


class TailscaleKarti(AyarBolumu):
    """Sabit, ücretsiz, sınırsız adres: İndir/kur → Giriş → Funnel izni → Dışarıdan dene → Kullan."""

    def __init__(self, sv_al, toast, kota_al=None, parent=None):
        super().__init__("Sınırsız sabit adres (Tailscale)", "Ücretsiz ve günlük sınırı yok. Adres bir kez kurulur, bir daha değişmez; yalnız Kick'in mesaj yolu dışarı açılır.", parent)
        self._sv, self._toast, self._kota_al = sv_al, toast, kota_al or (lambda: False)
        self._d = {}
        self._saglik = None
        self._giris_url = ""
        self._kuruyor = False
        self._giris_bekliyor = False
        self._deniyor = False
        self._kullaniyor = False
        self._funnel_mesaj = ""
        self._funnel_link = ""
        self._oto = False                        # "Aç" denince: izin → funnel → dışarıdan deneme → kullan kendiliğinden ilerler
        self._oto_t0 = 0.0
        self._izin_bekle = False
        self._funnel_suruyor = False
        self._oto_deneme = 0
        self._ilk_mesaj = None                   # None: bekleme yok | False: bekleniyor | True: geldi
        self._ilk_t0 = 0.0
        # kota kısayolu
        self.kota_kutu = QFrame()
        self.kota_kutu.setObjectName("KotaKutu")
        self.kota_kutu.setStyleSheet(f"QFrame#KotaKutu {{ background:{T.UYARI_SOLUK}; border:1px solid {T.UYARI_CERCEVE}; border-radius:{T.R_KART}px; }}")
        kh = QHBoxLayout(self.kota_kutu)
        kh.setContentsMargins(14, 10, 14, 10)
        kh.setSpacing(12)
        kh.addWidget(etiket("Cloudflare'in günlük ücretsiz sınırı doldu. Tailscale ile sınırsız bağlantıya geçebilirsin.", "govde", T.YAZI, kelime=True), 1)
        self.b_kota = dugme_kilitle(Dugme("Sınırsız bağlantıya geç", "birincil", "zap", 36))
        self.b_kota.clicked.connect(self.vurgula)
        kh.addWidget(self.b_kota)
        self.kota_kutu.hide()
        self.ekle(self.kota_kutu, False)
        self.satirlar = [AdimSatiri() for _ in range(5)]
        for s in self.satirlar:
            self.ekle(s, False)
        # sonuç alanı
        self.sonuc_kutu = QWidget()
        sv_ = QVBoxLayout(self.sonuc_kutu)
        sv_.setContentsMargins(0, 8, 0, 4)
        sv_.setSpacing(8)
        self.sonuc_et = etiket("", "govde", T.YAZI, kelime=True)
        self.adres_alan = KopyalaAlani("")
        self.b_kick_panel = dugme_kilitle(Dugme("Kick panelini aç", "ikincil", "external-link", 36))
        self.b_kick_panel.clicked.connect(lambda: tarayici_ac(KICK_PANEL))
        self.ilk_et = etiket("", "kucuk", T.YAZI2, kelime=True)
        sv_.addWidget(self.sonuc_et)
        sv_.addWidget(self.adres_alan)
        sv_.addWidget(self.b_kick_panel, 0, Qt.AlignLeft)
        sv_.addWidget(self.ilk_et)
        self.sonuc_kutu.hide()
        self.ekle(self.sonuc_kutu, False)
        self.yedek = etiket("Yedek: Cloudflare posta kutusu aşağıdaki 'Sabit adres' satırında görünür; Tailscale seçilse de yedek olarak açık kalır.", "kucuk", T.YAZI3, kelime=True)
        self.ekle(self.yedek, False)
        self.hata = _hata_et()
        self.ekle(self.hata, False)
        self._t = QTimer(self)
        self._t.setInterval(2500)
        self._t.timeout.connect(self._tik)
        self._ilk_tik = QTimer(self)
        self._ilk_tik.setInterval(15000)
        self._ilk_tik.timeout.connect(self._ilk_mesaj_yokla)
        self._yaz({"kurulu": False, "giris": "yok"})

    # ---- yaşam
    def showEvent(self, e):
        super().showEvent(e)
        self.yenile()

    def hideEvent(self, e):
        super().hideEvent(e)
        self._t.stop()
        self._ilk_tik.stop()

    def _tik(self):
        self.yenile()

    def yenile(self, disaridan=False):
        if not self.isVisible() or getattr(self, "_okuyor", False):
            return
        self._okuyor = True

        def ok(d):
            self._okuyor = False
            if _gecerli(self):
                self._yaz(d or {})

        def hata(e):
            self._okuyor = False
        D.arka(lambda: self._sv().tailscale_durumu(disaridan), ok=ok, hata=hata)

    def vurgula(self):
        """Kısayol: kartı görünür yap ve ilk eksik adımın düğmesine odaklan."""
        self.setFocus()
        p = self.parent()
        while p is not None:
            if hasattr(p, "ensureWidgetVisible"):
                p.ensureWidgetVisible(self, 0, 40)
                break
            p = p.parent()
        for s in self.satirlar:
            if s.property("durum") != "tamam":
                b = s.eylem(0)
                if b is not None:
                    b.setFocus()
                break
        self.yenile()

    # ---- yazım
    def _yaz(self, d):
        self._d = d
        kurulu, giris, calisiyor = bool(d.get("kurulu")), d.get("giris"), bool(d.get("calisiyor"))
        kur = d.get("kurulum") or {}
        funnel, secili = bool(d.get("funnel_acik")), bool(d.get("secili"))
        windows = bool(d.get("kurulum_baglantisi"))
        self.kota_kutu.setVisible(bool(self._kota_al()) and not secili)
        # 1 kur
        if kurulu:
            self.satirlar[0].ayarla("tamam", "1 · Tailscale kurulu", "Bu bilgisayarda hazır.")
        elif self._kuruyor or kur.get("calisiyor"):
            self.satirlar[0].ayarla("bekliyor", "1 · Tailscale indiriliyor ve kuruluyor…", kur.get("metin") or "Başlıyor…", "Küçük bir indirme; bilgisayarı kapatma.", yuzde=kur.get("yuzde") or 0)
        elif windows:
            self.satirlar[0].ayarla("eksik", "1 · Tailscale kurucusunu indir", "Windows'ta resmi kurucu yönetici izni ister. Kurulunca bu ekrana dön.", "",
                                    [("Kurucuyu aç", lambda: tarayici_ac(d.get("kurulum_baglantisi")), "birincil", "download"),
                                     ("Kurdum, yeniden denetle", lambda: self.yenile(), "ikincil", "refresh-cw")])
        else:
            self.satirlar[0].ayarla("eksik", "1 · Tailscale'i indir ve kur", "Resmi paket indirilir, doğrulanır ve yalnız senin klasörüne kurulur (yönetici izni gerekmez).", "",
                                    [("İndir ve kur", self._kur, "birincil", "download")])
        # 2 giriş
        if giris == "tamam":
            self.satirlar[1].ayarla("tamam", "2 · Tailscale girişi yapıldı", d.get("adres") and f"Adresin: {d.get('adres')}" or "")
        elif not kurulu:
            self.satirlar[1].ayarla("eksik", "2 · Giriş yap", "Önce kurulum gerekli.")
        else:
            url = self._giris_url or d.get("giris_url") or ""
            ey = [("Giriş yap", self._giris, "birincil", "link")]
            if url:
                ey.append(("Bağlantıyı kopyala", _kopyala_dugmesi(url, self._toast), "ikincil", "copy"))
            self.satirlar[1].ayarla("bekliyor" if self._giris_bekliyor else "eksik", "2 · Tailscale hesabınla giriş yap",
                                    "Tarayıcıda Google, Microsoft ya da GitHub ile ücretsiz giriş yapılır. Bitince bu ekran kendiliğinden devam eder." if not self._giris_bekliyor
                                    else "Tarayıcıda girişi tamamla; bu ekran bekliyor…", "", ey)
        # 3 funnel
        if funnel:
            self.satirlar[2].ayarla("tamam", "3 · Funnel izni açık", "Yalnız Kick'in mesaj yolu internete açık.")
        elif giris != "tamam":
            self.satirlar[2].ayarla("eksik", "3 · Funnel izni", "Girişten sonra açılır.")
        else:
            ey = [] if self._funnel_suruyor else [("Yeniden dene" if self._izin_bekle else "Funnel'ı aç", self._funnel, "birincil", "zap")]
            if self._funnel_link:
                ey.append(("İzin sayfasını aç", lambda: tarayici_ac(self._funnel_link), "ikincil", "external-link"))
                ey.append(("Bağlantıyı kopyala", _kopyala_dugmesi(self._funnel_link, self._toast), "ikincil", "copy"))
            bek = self._izin_bekle or self._funnel_suruyor
            self.satirlar[2].ayarla("bekliyor" if bek else ("hata" if self._funnel_mesaj else "eksik"), "3 · Funnel iznini aç",
                                    self._funnel_mesaj or ("Açılıyor…" if self._funnel_suruyor else "'Funnel'ı aç'a bas. İzin gerekirse Tailscale sayfası açılır, orada 'Enable' düğmesine bir kez basarsın; gerisini program yapar."), "", ey)
        # 4 dışarıdan
        if self._saglik == "alici_var":
            self.satirlar[3].ayarla("tamam", "4 · Adres dışarıdan çalışıyor", "İnternetten gelen deneme istediği dinleyiciye ulaştı.")
        elif not funnel:
            self.satirlar[3].ayarla("eksik", "4 · Dışarıdan dene", "Funnel açılınca denenebilir.")
        else:
            m = {"tunel_var": "Adres açık ama dinleyici cevap vermiyor. Üst çubuktan dinleyiciyi başlat, sonra tekrar dene.",
                 "bozuk": "Adres dışarıdan açılmıyor. Birkaç dakika bekleyip tekrar dene; sürerse internet/proxy ayarına bak."}.get(self._saglik,
                                                                                                                                      "Adresin internetten gerçekten açıldığını denetler.")
            self.satirlar[3].ayarla("bekliyor" if self._deniyor else ("hata" if self._saglik in ("tunel_var", "bozuk") else "eksik"),
                                    "4 · Dışarıdan dene", m, "", [("Dışarıdan dene", self._dene, "birincil", "refresh-cw")])
        # 5 kullan
        if secili:
            self.satirlar[4].ayarla("tamam", "5 · Tailscale kullanılıyor", "Chat bu sabit adresten gelir; adres bir daha değişmez.")
        elif self._saglik != "alici_var":
            self.satirlar[4].ayarla("eksik", "5 · Bu adresi kullan", "Önce dışarıdan denemenin geçmesi gerekir.")
        else:
            self.satirlar[4].ayarla("bekliyor" if self._kullaniyor else "eksik", "5 · Bu adresi kullan",
                                    "Adres panoya kopyalanır ve Kick paneli açılır; Webhook URL'ye bir kez yapıştırırsın.", "", [("Bu adresi kullan", self._kullan, "birincil", "check")])
        # sonuç
        if secili or self._ilk_mesaj is not None:
            self.sonuc_kutu.show()
            self.sonuc_et.setText("Kick panelinde 'Webhook URL' alanına bu adresi yapıştır ve kaydet:")
            self.adres_alan.setMetin(d.get("webhook_url") or "", d.get("webhook_url") or "")
            self.ilk_et.setText({None: "", False: "İlk mesaj bekleniyor… Adresi Kick'e yazınca ve bir yayıncı yazdırınca burada ✓ olur.",
                                 True: "İlk mesaj geldi ✓ Yeni adres çalışıyor."}[self._ilk_mesaj])
        else:
            self.sonuc_kutu.hide()
        # zamanlayıcı: yalnız bir şey sürerken
        if self._oto and (secili or time.time() - self._oto_t0 > 900):
            self._oto = self._izin_bekle = False
        self._oto_ilerle(d, funnel, secili)
        suruyor = bool((self._oto and not secili) or self._kuruyor or kur.get("calisiyor") or self._giris_bekliyor or (kurulu and giris != "tamam"))
        if self._giris_bekliyor and giris == "tamam":
            self._giris_bekliyor = False
            self._toast("basari", "Tailscale girişi tamam", "")
        if suruyor and self.isVisible():
            self._t.start()
        else:
            self._t.stop()

    # ---- eylemler
    def _hata(self, m):
        self.hata.setText(m)
        self.hata.setVisible(bool(m))

    def _kur(self):
        self._hata("")
        self._kuruyor = True
        self._yaz(self._d)

        def ok(r):
            self._kuruyor = False
            if not _gecerli(self):
                return
            r = r or {}
            if not r.get("ok"):
                if r.get("baglanti"):
                    tarayici_ac(r["baglanti"])
                self._hata(r.get("neden") or "Tailscale kurulamadı. İnterneti denetleyip tekrar dene.")
            else:
                self._toast("basari", "Tailscale kuruldu", "Şimdi giriş yap.")
            self.yenile()

        def hata(e):
            self._kuruyor = False
            if _gecerli(self):
                self._hata(hata_cumlesi(e))
                self.yenile()
        D.arka(lambda: self._sv().tailscale_kur(None), ok=ok, hata=hata)
        self._t.start()

    def _giris(self):
        self._hata("")

        def ok(r):
            if not _gecerli(self):
                return
            r = r or {}
            if not r.get("ok") or not r.get("url"):
                self._hata(r.get("neden") or "Giriş bağlantısı alınamadı. Birkaç sn sonra tekrar dene.")
                return
            self._giris_url = r["url"]
            self._giris_bekliyor = True
            tarayici_ac(self._giris_url)
            self._toast("bilgi", "Tarayıcı açıldı", "Girişi tamamla. Açılmadıysa 'Bağlantıyı kopyala'yı kullan.")
            self._yaz(self._d)
            self._t.start()
        D.arka(lambda: self._sv().tailscale_giris_baslat(), ok=ok, hata=lambda e: _gecerli(self) and self._hata(hata_cumlesi(e)))

    def _funnel(self, *_, sessiz=False):
        if self._funnel_suruyor:
            return
        self._hata("")
        self._funnel_mesaj, self._funnel_link, self._izin_bekle = "", "", False
        self._funnel_suruyor = True
        if not sessiz:
            self._oto, self._oto_t0, self._oto_deneme = True, time.time(), 0
        self._yaz(self._d)

        def ok(r):
            self._funnel_suruyor = False
            if not _gecerli(self):
                return
            r = r or {}
            if r.get("ok"):
                self._toast("basari", "Funnel açıldı", "Adres dışarıdan deneniyor; bekle.")
            elif r.get("baglanti"):                                 # izin sayfası: aç, onayı bekle, sonra kendiliğinden sür
                self._izin_bekle = True
                self._funnel_link = r["baglanti"]
                self._funnel_mesaj = "Açılan Tailscale sayfasında 'Enable' düğmesine bas (bir kez). Onaylayınca gerisini program yapar; sayfa açılmadıysa aşağıdan aç."
                if not sessiz:
                    tarayici_ac(self._funnel_link)
            else:
                self._oto = False
                self._funnel_mesaj = (r.get("neden") or "Funnel açılamadı.")
            self._yaz(self._d)
            self.yenile()

        def hata(e):
            self._funnel_suruyor = self._oto = False
            if _gecerli(self):
                self._hata(hata_cumlesi(e))
                self._yaz(self._d)
        D.arka(lambda: _funnel_ac(self._sv()), ok=ok, hata=hata)

    def _oto_ilerle(self, d, funnel, secili):
        """'Funnel'ı aç' bir kez basılınca kalan adımlar kendiliğinden: izin geldi → funnel → dışarıdan deneme → kullan."""
        if not self._oto or secili or self._funnel_suruyor or self._deniyor or self._kullaniyor:
            return
        if not funnel:
            if self._izin_bekle and d.get("funnel_izni"):
                QTimer.singleShot(0, lambda: _gecerli(self) and self._funnel(sessiz=True))
        elif self._saglik == "alici_var":
            QTimer.singleShot(0, lambda: _gecerli(self) and not self._kullaniyor and self._kullan())
        elif self._oto_deneme < 40 and time.time() - getattr(self, "_son_oto", 0) > (0 if not self._oto_deneme else 8):     # sertifika/DNS ilk açılışta 1-2 dk sürebilir
            self._son_oto = time.time()
            self._oto_deneme += 1
            QTimer.singleShot(0, lambda: _gecerli(self) and not self._deniyor and self._dene())

    def _dene(self):
        self._deniyor = True
        self._hata("")
        self._yaz(self._d)

        def ok(d):
            self._deniyor = False
            if _gecerli(self):
                d = d or {}
                self._saglik = d.get("saglik")
                self._yaz(d if d else self._d)

        def hata(e):
            self._deniyor = False
            if _gecerli(self):
                self._saglik = "bozuk"
                self._hata(hata_cumlesi(e))
                self._yaz(self._d)
        D.arka(lambda: self._sv().tailscale_durumu(True), ok=ok, hata=hata)

    def _kullan(self):
        self._kullaniyor = True
        self._hata("")
        self._yaz(self._d)

        def ok(r):
            self._kullaniyor = self._oto = False
            if not _gecerli(self):
                return
            r = r or {}
            if not r.get("ok"):
                self._hata((r.get("neden") or "Adres seçilemedi.") + (" " + r["baglanti"] if r.get("baglanti") else ""))
                self._yaz(self._d)
                return
            url = r.get("webhook_url") or self._d.get("webhook_url") or ""
            if url:
                panoya(url)
            tarayici_ac(r.get("kick_paneli") or KICK_PANEL)
            self._d = dict(self._d, secili=True, webhook_url=url)
            self._ilk_mesaj = False
            self._ilk_t0 = time.time()
            self._toast("basari", "Yeni adres panoya kopyalandı", "Açılan Kick sayfasında Webhook URL alanına yapıştır (Ctrl+V) ve kaydet.")
            self._yaz(self._d)
            self._ilk_tik.start()
            self._ilk_mesaj_yokla()

        def hata(e):
            self._kullaniyor = self._oto = False
            if _gecerli(self):
                self._hata(hata_cumlesi(e))
                self._yaz(self._d)
        D.arka(lambda: self._sv().tailscale_sec(), ok=ok, hata=hata)

    def _ilk_mesaj_yokla(self):
        if self._ilk_mesaj is not False or not self.isVisible() or time.time() - self._ilk_t0 > 1800:
            self._ilk_tik.stop()
            return

        def ok(adimlar):
            if not _gecerli(self):
                return
            son = next((a for a in (adimlar or []) if a.get("ad") == "Son webhook"), None)
            if son and son.get("durum") == "tamam":
                self._ilk_mesaj = True
                self._ilk_tik.stop()
                self._toast("basari", "İlk mesaj geldi", "Yeni adres çalışıyor.")
                self._yaz(self._d)
        D.arka(lambda: self._sv().kick_kurulum_denetle(False), ok=ok, hata=lambda e: None)
