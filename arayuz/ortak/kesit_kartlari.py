"""Kesit kartları (tasarım §16.3.4-§16.3.6): KesitDurumKarti, KlipListesi (+KlipSatiri), PencereDiyalogu."""
from __future__ import annotations

import os
import time

from . import sinirlar as SN
from PySide6.QtCore import QPoint, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QLabel, QMenu, QPlainTextEdit, QPushButton, QSizePolicy, QSpinBox,
                               QVBoxLayout, QWidget)

from arayuz.kesit_depo import KesitDurumu, KlipKaydi, kalite_kisa, varsayilan_pencere
from arayuz.ortak import bicim as B
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import (AkisDuzeni, BosDurum, Dugme, DiyalogTaban, HataPaneli, Iskelet, KisaEtiket, dugme_kilitle,
                                      ikon_dugme, temizle)
from arayuz.ortak.ikon import ikon, piksel
from arayuz.ortak.kesit import KesitCipi, boyut_metni, cip_stili, saat_dk

KAYNAK = {"dvr": "Canlı yayın (DVR)", "vod": "Yayın kaydı (VOD)", "elle": "Elle eklendi"}


def _et(metin, tip="kucuk", renk=T.YAZI2):
    l = QLabel(metin)
    l.setStyleSheet(f"{T.tip_qss(tip)} color:{renk}; background:transparent;")
    return l


# --------------------------------------------------------------------------- Kesit durum kartı
class KesitDurumKarti(QFrame):
    """istek(str): yeniden_al | pencere | tekrar | al | ayrinti."""
    istek = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Kart")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 16)
        v.setSpacing(10)
        v.addWidget(_et("KESİT", "mikro", T.YAZI3))
        ust = QHBoxLayout()
        ust.setSpacing(12)
        self.cip = KesitCipi("buyuk", ikinci_satir=False)
        self.cip.eylem_acik = False
        ust.addWidget(self.cip, 0, Qt.AlignLeft)
        ust.addStretch(1)
        self.kaynak = _et("", "govde", T.YAZI)
        ust.addWidget(self.kaynak)
        v.addLayout(ust)
        sat2 = QHBoxLayout()
        sat2.setSpacing(12)
        self.kalite = _et("", "govde", T.YAZI)
        self.deneme = _et("", "govde", T.YAZI)
        sat2.addWidget(self.kalite)
        sat2.addStretch(1)
        sat2.addWidget(self.deneme)
        v.addLayout(sat2)
        self.ikinci = KisaEtiket("")
        self.ikinci.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        v.addWidget(self.ikinci)
        # alt kalite uyarısı
        self.uyari = QFrame()
        self.uyari.setStyleSheet(f"QFrame {{ background:{T.UYARI_SOLUK}; border:1px solid {T.UYARI_CERCEVE}; border-radius:{T.R_GIRIS}px; }}")
        uh = QHBoxLayout(self.uyari)
        uh.setContentsMargins(12, 8, 12, 8)
        uh.setSpacing(8)
        ui = QLabel()
        ui.setPixmap(piksel("alert-triangle", 16, T.UYARI))
        ui.setStyleSheet("border:none; background:transparent;")
        uh.addWidget(ui, 0, Qt.AlignTop)
        self.uyari_et = QLabel("")
        self.uyari_et.setWordWrap(True)
        self.uyari_et.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI}; border:none; background:transparent;")
        uh.addWidget(self.uyari_et, 1)
        v.addWidget(self.uyari)
        # hata satırı
        self.hata = QFrame()
        self.hata.setStyleSheet(f"QFrame {{ background:{T.HATA_ZEMIN}; border:1px solid {T.HATA_CERCEVE}; border-radius:{T.R_GIRIS}px; }}")
        hh = QHBoxLayout(self.hata)
        hh.setContentsMargins(12, 8, 8, 8)
        hh.setSpacing(8)
        hi = QLabel()
        hi.setPixmap(piksel("x-circle", 16, T.HATA_CERCEVE))
        hi.setStyleSheet("border:none; background:transparent;")
        hh.addWidget(hi, 0, Qt.AlignTop)
        self.hata_et = QLabel("")
        self.hata_et.setWordWrap(True)
        self.hata_et.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.HATA_YAZI}; border:none; background:transparent;")
        hh.addWidget(self.hata_et, 1)
        self.b_ayrinti = Dugme("Ayrıntı", "hayalet", None, 36)
        self.b_ayrinti.clicked.connect(lambda: self.istek.emit("ayrinti"))
        hh.addWidget(dugme_kilitle(self.b_ayrinti), 0, Qt.AlignTop)
        v.addWidget(self.hata)
        self.sonraki = QLabel()
        self.sonraki.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        v.addWidget(self.sonraki)
        # düğmeler
        self.dugme_w = QWidget()
        ak = AkisDuzeni(self.dugme_w, 8, 8)
        self.b_yeniden = Dugme("Kesiti yeniden al", "ikincil", "refresh-cw", 36)
        self.b_yeniden.clicked.connect(lambda: self.istek.emit("yeniden_al"))
        self.b_pencere = Dugme("Pencereyi değiştirip al…", "ikincil", "scissors", 36)
        self.b_pencere.clicked.connect(lambda: self.istek.emit("pencere"))
        for b in (self.b_yeniden, self.b_pencere):
            ak.addWidget(dugme_kilitle(b))
        v.addWidget(self.dugme_w)
        self.d = KesitDurumu()

    def yukleniyor(self, b=True):
        for w in (self.b_yeniden, self.b_pencere):
            w.setEnabled(not b)

    def ata(self, d: KesitDurumu, motor=None, kuyruk=None, yayinci=""):
        self.d = d
        self.cip.ata(d, motor, yayinci)
        self.kaynak.setText(("Kaynak  " + KAYNAK[d.kaynak]) if d.kaynak in KAYNAK else "")
        parca = []
        if d.durum == "hazir" or d.kalite:
            parca = [x for x in (d.kalite, boyut_metni(d.boyut_bayt) if d.boyut_bayt else "", B.sure(d.sure_sn) if d.sure_sn else "") if x]
        self.kalite.setText(("Kalite  " + " · ".join(parca)) if parca else "")
        self.kalite.setVisible(bool(parca))
        self.deneme.setText(f"Deneme {d.deneme}" if d.deneme else "")
        self.ikinci.setTam(cip_stili(d, motor, yayinci).ikinci if d.durum not in ("hazir", "basarisiz") else "")
        self.ikinci.setVisible(bool(self.ikinci.tam()))
        self.uyari.setVisible(d.durum == "hazir" and d.alt_kalite)
        if d.alt_kalite:
            self.uyari_et.setText(f"Alt kalite kullanıldı ({d.kalite}). En yüksek kalite 2 denemede alınamadı.")
        self.hata.setVisible(d.durum == "basarisiz")
        if d.durum == "basarisiz":
            self.hata_et.setText("Hata: " + (d.hata or d.hata_kisa or "Beklenmeyen hata."))
        gecikme = d.durum in ("basarisiz", "vod_bekleniyor") and d.sonraki_deneme
        self.sonraki.setText(f"Sonraki deneme {saat_dk(d.sonraki_deneme)}" if gecikme else "")
        self.sonraki.setVisible(bool(gecikme))
        # düğme durumu
        varsa = d.durum == "hazir"
        self.b_yeniden.metin_ata("Kesiti yeniden al" if varsa else "Kesiti al") if hasattr(self.b_yeniden, "metin_ata") else self.b_yeniden.setText(
            "Kesiti yeniden al" if varsa else "Kesiti al")
        self.b_yeniden.setMinimumWidth(self.b_yeniden.sizeHint().width() + 4)
        nedeni = ""
        m_d = getattr(motor, "durum", "")
        if m_d == "bekliyor_engel" or d.durum == "engel":
            bit = d.engel_bitis or getattr(motor, "engel_bitis", 0)
            dk = max(1, int((bit - time.time()) / 60 + .99)) if bit else 30
            nedeni = f"Kick engelledi. {dk} dk sonra denenebilir."
        elif m_d == "duraklatildi" or d.durum == "duraklatildi":
            nedeni = "Otomatik kesit duraklatıldı. Önce Devam et."
        elif kuyruk is not None and SN.acik() and kuyruk.saat_sinir and kuyruk.saat_kullanim >= kuyruk.saat_sinir:
            nedeni = f"Bu saatlik indirme sınırı doldu ({kuyruk.saat_kullanim}/{kuyruk.saat_sinir}). {time.strftime('%H:00', time.localtime(time.time() + 3600))}'te açılır."
        elif d.durum in ("iniyor", "kuyrukta", "isleniyor"):
            nedeni = "Kesit zaten sırada ya da iniyor."
        for b in (self.b_yeniden, self.b_pencere):
            b.setEnabled(not nedeni)
            b.setToolTip(nedeni)


# --------------------------------------------------------------------------- Klip listesi
class _KucukResim(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(80, 45)
        self.pm = None
        self.sure = 0

    def ata(self, yol, sure):
        self.pm = QPixmap(yol).scaled(160, 90, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation) if yol and os.path.isfile(yol) else None
        self.sure = sure
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(0, 0, 80, 45)
        from PySide6.QtGui import QPainterPath
        yol = QPainterPath()
        yol.addRoundedRect(r.adjusted(.5, .5, -.5, -.5), T.R_KUCUK, T.R_KUCUK)
        p.fillPath(yol, QColor(T.YUKSELTILMIS))
        if self.pm:
            p.setClipPath(yol)
            p.drawPixmap(QRectF(0, 0, 80, 45), self.pm, QRectF((self.pm.width() - 160) / 2, (self.pm.height() - 90) / 2, 160, 90))
            p.setClipping(False)
        else:
            p.drawPixmap(32, 14, piksel("film", 16, T.YAZI3))
        if self.sure:
            f = T.font(11, 600, mono=True)
            p.setFont(f)
            m = B.sayac(self.sure)
            w = QFontMetrics(f).horizontalAdvance(m) + 8
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(0, 0, 0, 170))
            p.drawRoundedRect(QRectF(r.right() - w - 3, r.bottom() - 17, w, 14), 4, 4)
            p.setPen(QColor("#FFFFFF"))
            p.drawText(QRectF(r.right() - w - 3, r.bottom() - 17, w, 14), Qt.AlignCenter, m)
        from PySide6.QtGui import QPen
        p.setPen(QPen(QColor(T.CIZGI), 1))
        p.setBrush(Qt.NoBrush)
        p.drawPath(yol)


class KlipSatiri(QFrame):
    oynat = Signal(object)
    menu = Signal(object, QPoint)

    def __init__(self, k: KlipKaydi, parent=None):
        super().__init__(parent)
        self.k = k
        self.setObjectName("KlipSatiri")
        self.setFixedHeight(88)
        self.setCursor(Qt.PointingHandCursor if k.durum == "hazir" else Qt.ArrowCursor)
        self.setStyleSheet(f"QFrame#KlipSatiri {{ background:transparent; border:none; border-bottom:1px solid {T.CIZGI}; }}"
                           f"QFrame#KlipSatiri:hover {{ background:{T.HOVER}; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(4, 0, 4, 0)
        h.setSpacing(12)
        self.res = _KucukResim()
        self.res.ata(k.kucuk_resim_yol, k.sure_sn)
        h.addWidget(self.res)
        kol = QVBoxLayout()
        kol.setSpacing(1)
        kol.setContentsMargins(0, 6, 0, 6)
        s1 = KisaEtiket("")
        renk = T.nick_rengi(k.paylasan_renk).name() if k.paylasan_renk else T.YAZI
        s1.setTam((k.paylasan or "Bir izleyici") + " paylaştı")
        s1.setStyleSheet(f"{T.tip_qss('govde_k')} color:{renk}; background:transparent;")
        kol.addWidget(s1)
        bilgi = " · ".join(x for x in (time.strftime("%H:%M:%S", time.localtime(k.paylasim_zamani)) if k.paylasim_zamani else "",
                                       B.sayac(k.sure_sn) if k.sure_sn else "", k.cozunurluk, boyut_metni(k.boyut_bayt) if k.boyut_bayt else "") if x)
        s2 = KisaEtiket(bilgi)
        s2.setStyleSheet(f"{T.tip_qss('mono')} font-size:12px; color:{T.YAZI2}; background:transparent;")
        kol.addWidget(s2)
        self.cip = KesitCipi("satir", ikinci_satir=False)
        self.cip.eylem_acik = False
        d = KesitDurumu(durum=k.durum, yuzde=k.yuzde, hata_kisa=k.hata_kisa, kalite="", sira=0)
        st = cip_stili(d)
        if k.durum == "basarisiz":
            st.metin = "Başarısız · " + (k.hata_kisa or "Klip açılamadı")
        elif k.durum == "hazir":
            st.metin = "Hazır"
        self.cip.ata(d)
        self.cip.stil_ata(st)
        kol.addWidget(self.cip, 0, Qt.AlignLeft)
        h.addLayout(kol, 1)
        self.b_oynat = ikon_dugme("play", "Oynatıcıda aç")
        self.b_oynat.setEnabled(k.durum == "hazir" and bool(k.yol) and os.path.isfile(k.yol))
        self.b_oynat.clicked.connect(lambda: self.oynat.emit(self.k))
        h.addWidget(self.b_oynat)
        self.b_daha = ikon_dugme("ellipsis", "Diğer işlemler")
        self.b_daha.clicked.connect(lambda: self.menu.emit(self.k, self.b_daha.mapToGlobal(QPoint(0, self.b_daha.height()))))
        h.addWidget(self.b_daha)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.b_oynat.isEnabled():
            self.oynat.emit(self.k)
        super().mouseReleaseEvent(e)


class KlipListesi(QFrame):
    """İZLEYİCİ KLİPLERİ. oynat(KlipKaydi) · istek(str, KlipKaydi): klasor|tekrar|kick · ayarlar_ac()."""
    oynat = Signal(object)
    istek = Signal(str, object)
    ayarlar_ac = Signal()
    tekrar_oku = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Kart")
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 14, 16, 12)
        v.setSpacing(8)
        ust = QHBoxLayout()
        ust.addWidget(_et("İZLEYİCİ KLİPLERİ", "mikro", T.YAZI3))
        from arayuz.ortak.bilesenler import Rozet
        self.rozet = Rozet("Klip 0", "sari")
        ust.addWidget(self.rozet)
        ust.addStretch(1)
        v.addLayout(ust)
        self.yer = QVBoxLayout()
        self.yer.setSpacing(0)
        v.addLayout(self.yer)
        self.tumu = Dugme("Tümünü göster", "hayalet", None, 36)
        self.tumu.clicked.connect(self._tumunu)
        v.addWidget(dugme_kilitle(self.tumu), 0, Qt.AlignLeft)
        self.tumu.hide()
        self._liste = []
        self._hepsi = False
        self._ozel = None
        self.yukleniyor()

    def _bosalt(self):
        temizle(self.yer)

    def yukleniyor(self):
        self._bosalt()
        for _ in range(2):
            s = Iskelet(None, 56)
            s.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.yer.addWidget(s)
            self.yer.addSpacing(6)
        self.tumu.hide()

    def _kucuk_bos(self, ik, metin, dugme=None):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 16, 0, 16)
        v.setSpacing(10)
        h = QHBoxLayout()
        h.setSpacing(10)
        i = QLabel()
        i.setPixmap(piksel(ik, 24, T.YAZI3))
        i.setFixedSize(24, 24)
        h.addWidget(i, 0, Qt.AlignTop)
        t = QLabel(metin)
        t.setWordWrap(True)
        t.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2}; background:transparent;")
        h.addWidget(t, 1)
        v.addLayout(h)
        if dugme:
            d = Dugme(dugme[0], "ikincil", None, 36)
            d.clicked.connect(lambda: dugme[1]())
            v.addWidget(dugme_kilitle(d), 0, Qt.AlignLeft)
        self.yer.addWidget(w)

    def hata(self):
        self._bosalt()
        self._kucuk_bos("alert-circle", "Klip listesi okunamadı.", ("Tekrar dene", self.tekrar_oku.emit))
        self.tumu.hide()

    def kapali(self):
        self._bosalt()
        self.rozet.ayarla("Kapalı", "kapali")
        self._kucuk_bos("power", "İzleyici klipleri indirilmiyor.", ("Ayarlar'dan aç", self.ayarlar_ac.emit))
        self.tumu.hide()

    def ata(self, klipler: list):
        self._liste = sorted(klipler, key=lambda k: k.paylasim_zamani)
        self.rozet.ayarla(f"Klip {len(klipler)}", "sari")
        self._ciz()

    def _tumunu(self):
        self._hepsi = True
        self._ciz()

    def _ciz(self):
        self._bosalt()
        if not self._liste:
            self._kucuk_bos("film", "Bu olayda chat'te klip paylaşılmadı.")
            self.tumu.hide()
            return
        goster = self._liste if self._hepsi else self._liste[:4]
        for k in goster:
            s = KlipSatiri(k)
            s.oynat.connect(self.oynat.emit)
            s.menu.connect(self._menu)
            self.yer.addWidget(s)
        gizli = len(self._liste) - len(goster)
        self.tumu.setText(f"Tümünü göster ({len(self._liste)})")
        self.tumu.setMinimumWidth(self.tumu.sizeHint().width() + 4)
        self.tumu.setVisible(gizli > 0)

    def _menu(self, k, pos):
        m = QMenu(self)
        m.addAction("Klasörü aç").triggered.connect(lambda: self.istek.emit("klasor", k))
        if k.durum == "basarisiz":
            m.addAction("Tekrar dene").triggered.connect(lambda: self.istek.emit("tekrar", k))
        if k.kick_url:
            m.addAction("Kick'te aç").triggered.connect(lambda: self.istek.emit("kick", k))
        m.exec(pos)


# --------------------------------------------------------------------------- Pencere diyaloğu
class PencereDiyalogu(DiyalogTaban):
    """'Kesit penceresini değiştir' (§16.3.5, yeni model). `sonuc` = dict(kesit, genis, on_pay_sn, son_pay_sn, min_sure_sn,
    max_sure_sn, genis_on_sn, genis_son_sn, kaydet)."""

    def __init__(self, parent, olay, d: KesitDurumu, ayar: dict | None = None):
        super().__init__(parent, 520, "Kesit penceresini değiştir")
        self.olay, self.d = olay, d
        pen = varsayilan_pencere(d, ayar)
        a = _et(f"Olay anına göre kaç saniye alınsın? Kayıt: {olay.saat}", "govde", T.YAZI2)
        a.setWordWrap(True)
        self.govde.addWidget(a)
        self.cb = {}
        self.k = {}
        self.hata = {}
        self.cb["kesit"] = self._baslik("Kesit")
        self._satir("Başlangıç payı", [("Önce", 5, 120, pen["kesit"]["once_sn"], "on_pay_sn")], "sn önce başlar")
        self._satir("Bitiş payı", [("Sonra", 0, 60, pen["kesit"]["son_pay_sn"], "son_pay_sn")],
                                           "sn (chat normale döndüğü an ile tepkiden geç olanın sonrası)")
        self._satir("Süre", [("En az", 5, 180, pen["kesit"]["min_sure_sn"], "min_sure_sn"),
                                                       ("En çok", 5, 300, pen["kesit"]["max_sure_sn"], "max_sure_sn")], "sn")
        self.hata["kesit"] = self._hata_et()
        self.cb["genis"] = self._baslik("Geniş")
        self._satir("Geniş kesit", [("Önce", 5, 180, pen["genis"]["once_sn"], "genis_on_sn"),
                                                              ("Sonra", 3, 120, pen["genis"]["sonra_sn"], "genis_son_sn")], "sn")
        self.hata["genis"] = self._hata_et()
        self.aralik = _et("", "mono", T.YAZI)
        self.aralik.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI}; background:transparent;")
        self.aralik.setWordWrap(True)
        self.govde.addWidget(self.aralik)
        self.kaydet = QCheckBox("Bu pencereleri ayarlara da kaydet")
        self.kaydet.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI}; spacing:8px;")
        self.govde.addWidget(self.kaydet)
        if d.durum == "hazir":
            self.govde.addWidget(_et("Mevcut dosyalar yedeklenecek.", "kucuk", T.UYARI))
        nt = QHBoxLayout()
        nt.setSpacing(6)
        ni = QLabel()
        ni.setPixmap(piksel("info", 14, T.BILGI))
        ni.setFixedSize(14, 14)
        nt.addWidget(ni, 0, Qt.AlignTop)
        n = _et("Kesit bitişi chat ve tepkiye göre belirlenir; süre en az / en çok değerleri arasında kalır. Yayın sürüyorsa bitiş dolana kadar beklenir.", "kucuk", T.YAZI2)
        n.setWordWrap(True)
        nt.addWidget(n, 1)
        self.govde.addLayout(nt)
        _, self.b_tamam = self.butonlar("Vazgeç", "Kesitleri Al")
        self._degisti()

    def _baslik(self, metin):
        cb = QCheckBox(metin)
        cb.setChecked(True)
        cb.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; spacing:8px;")
        cb.toggled.connect(self._degisti)
        self.govde.addWidget(cb)
        return cb

    def _hata_et(self):
        h = _et("", "kucuk", T.HATA_YAZI)
        h.setContentsMargins(26, 0, 0, 0)
        h.setWordWrap(True)
        h.hide()
        self.govde.addWidget(h)
        return h

    def _satir(self, ad, kutular, birim):
        h = QHBoxLayout()
        h.setContentsMargins(26, 0, 0, 0)
        h.setSpacing(8)
        yz = _et(ad, "govde", T.YAZI2)
        yz.setMinimumWidth(110)
        h.addWidget(yz)
        sp = {}
        for et, mn, mx, v, anahtar in kutular:
            h.addWidget(_et(et, "kucuk", T.YAZI2))
            sp[anahtar] = self._kutu(mn, mx, v)
            h.addWidget(sp[anahtar])
        bl = _et(birim, "kucuk")
        bl.setWordWrap(True)
        h.addWidget(bl, 1)
        self.govde.addLayout(h)
        self.k.update(sp)
        return sp

    def _kutu(self, mn, mx, v):
        s = QSpinBox()
        s.setRange(mn, mx)
        s.setSingleStep(5)
        s.setValue(int(v))
        s.setFixedWidth(72)
        s.setAccessibleName("saniye")
        s.valueChanged.connect(self._degisti)
        return s

    def _v(self, ad):
        return self.k[ad].value()

    def _degisti(self, *_):
        for h in self.hata.values():
            h.hide()
        for sp in self.k.values():
            if isinstance(sp, QSpinBox):
                sp.setStyleSheet("")
        hatali = False
        kes, gen = self.cb["kesit"].isChecked(), self.cb["genis"].isChecked()

        def hata(grup, metin, kutular):
            self.hata[grup].setText("✕ " + metin)
            self.hata[grup].show()
            for ad in kutular:
                self.k[ad].setStyleSheet(f"QSpinBox {{ border:1px solid {T.HATA_CERCEVE}; }}")
        if kes and self._v("min_sure_sn") > self._v("max_sure_sn"):
            hata("kesit", "En çok süre, en az süreden kısa olamaz.", ("min_sure_sn", "max_sure_sn"))
            hatali = True
        if kes and gen and self._v("genis_on_sn") < self._v("on_pay_sn"):
            hata("genis", "Geniş kesit, kesitten kısa olamaz.", ("genis_on_sn",))
            hatali = True
        vs = getattr(self.olay, "vod_sn", None)
        on, mn, mx = self._v("on_pay_sn"), self._v("min_sure_sn"), self._v("max_sure_sn")
        if vs:
            self.aralik.setText(f"Kesit VOD {B.vod(vs - on)}'den başlar, {mn}–{mx} sn sürer")
            self.aralik.setToolTip(f"Geniş kesit: VOD {B.vod(vs - self._v('genis_on_sn'))} – {B.vod(vs + self._v('genis_son_sn'))}")
        else:
            self.aralik.setText(f"Kesit olaydan {on} sn önce başlar, {mn}–{mx} sn sürer")
            self.aralik.setToolTip("")
        self.b_tamam.setEnabled(not hatali and (kes or gen))

    def sonuc(self) -> dict:
        r = {"kesit": self.cb["kesit"].isChecked(), "genis": self.cb["genis"].isChecked(), "kaydet": self.kaydet.isChecked()}
        for ad in ("on_pay_sn", "son_pay_sn", "min_sure_sn", "max_sure_sn", "genis_on_sn", "genis_son_sn"):
            r[ad] = self._v(ad)
        return r
