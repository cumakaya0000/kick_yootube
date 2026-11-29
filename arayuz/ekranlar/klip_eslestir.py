"""Klip eşleştirme diyaloğu (tasarım §8) + KlipEslestirYoneticisi.

~/Downloads'a yeni .mp4 inince: "Bu klip hangi olaya ait?" — adaylar zamana göre (servis.klip_tara).
Yönetici: `KlipEslestirYoneticisi(ana_pencere).baslat()`; sinyaller `eslesti(tarih, no)`, `bildirimIstegi(metin)`
(pencere arka plandaysa; sistem bildirimi/zil için), `detayIstegi(tarih, no)` (toast'taki [Detayı aç]).
"""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QRadioButton,
                               QVBoxLayout, QWidget, QButtonGroup)

from arayuz import depo_f2 as D
from arayuz.ortak import bicim as B
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import (DiyalogTaban, Dugme, KisaEtiket, Onay, dugme_kilitle, etiket, boyut_metni)
from arayuz.ortak.ikon import piksel


def _aday_tarih(a) -> str:
    return getattr(a, 'tarih', None) or Path(a.olay_klasoru).parent.name


def _kisa_yol(p: str) -> str:
    h = str(Path.home())
    return ("~" + p[len(h):]) if p.startswith(h) else p


def _fark_metni(fark_dk: float) -> str:
    d = abs(fark_dk)
    if d < 1:
        return "klip indirmeden hemen önce"
    return f"klip indirmeden {int(round(d))} dk önce" if fark_dk >= 0 else f"klipten {int(round(d))} dk sonra"


class OlaySecDiyalogu(DiyalogTaban):
    """'Başka olay seç…': son günlerin olayları, aramalı liste."""

    def __init__(self, parent, olaylar):
        super().__init__(parent, 520, "Hangi olaya eklensin?")
        self.olaylar = olaylar
        self.secilen = None
        self.ara = QLineEdit()
        self.ara.setPlaceholderText("Yayıncı ya da numara yaz")
        self.ara.textChanged.connect(self._filtre)
        self.govde.addWidget(self.ara)
        self.liste = QListWidget()
        self.liste.setFixedHeight(280)
        self.liste.setStyleSheet(f"QListWidget {{ background:{T.KART}; border:1px solid {T.CIZGI}; border-radius:{T.R_GIRIS}px; "
                                 f"padding:4px; }} QListWidget::item {{ padding:10px 12px; border-radius:6px; }}"
                                 f"QListWidget::item:selected {{ background:{T.SECILI_RGBA}; color:{T.YAZI}; }}"
                                 f"QListWidget::item:hover {{ background:{T.HOVER}; }}")
        self.liste.itemDoubleClicked.connect(lambda _: self.accept())
        self.govde.addWidget(self.liste)
        self._d1, self._d2 = self.butonlar("Vazgeç", "Bu olaya ekle")
        self._filtre("")

    def _filtre(self, t):
        t = t.strip().lower().lstrip("#")
        self.liste.clear()
        for o in self.olaylar:
            m = f"#{o.no:03d}  {B.gosterim_adi(o.yayinci)}  {o.tarih[5:]} {o.saat}  ·  {B.kat(o.puan)}"
            if t and t not in m.lower():
                continue
            it = QListWidgetItem(m)
            it.setData(Qt.UserRole, o)
            self.liste.addItem(it)
        if self.liste.count():
            self.liste.setCurrentRow(0)

    def accept(self):
        it = self.liste.currentItem()
        self.secilen = it.data(Qt.UserRole) if it else None
        if self.secilen is not None:
            super().accept()


class KlipEslestirDiyalogu(DiyalogTaban):
    """Sonuç: self.sonuc = 'evet' | 'hayir' | 'sonra' (Esc) ; self.eslesen = (tarih, no) (evet ise)."""

    def __init__(self, parent, klip, sira=""):
        super().__init__(parent, 560, None)
        self.klip = klip
        self.sonuc = "sonra"
        self.eslesen = None
        self._olaylar: dict = {}
        ust = QHBoxLayout()
        b = QLabel("Yeni klip bulundu")
        b.setStyleSheet(f"{T.tip_qss('baslik2')} color:{T.YAZI}; background:transparent;")
        ust.addWidget(b)
        ust.addStretch()
        if sira:
            s = QLabel(sira)
            s.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI2}; background:transparent;")
            ust.addWidget(s)
        self.govde.addLayout(ust)
        dizin = _kisa_yol(str(Path(klip.dosya).parent))
        yol_et = KisaEtiket(f"{dizin}'a yeni klip indi — bu klip hangi olaya ait?", orta=True)
        yol_et.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2}; background:transparent;")
        yol_et.setMinimumHeight(24)
        self.govde.addWidget(yol_et)
        # klip kutusu
        kutu = QFrame()
        kutu.setStyleSheet(f"background:{T.KART}; border:1px solid {T.CIZGI}; border-radius:{T.R_KART}px;")
        kutu.setMinimumHeight(122)
        kh = QHBoxLayout(kutu)
        kh.setContentsMargins(12, 12, 12, 12)
        kh.setSpacing(14)
        self.resim = QLabel()
        self.resim.setFixedSize(160, 90)
        self.resim.setAlignment(Qt.AlignCenter)
        self.resim.setStyleSheet(f"background:{T.ZEMIN}; border-radius:{T.R_KUCUK}px; border:none;")
        self.resim.setPixmap(piksel("film", 32, T.YAZI3))
        kh.addWidget(self.resim)
        kol = QVBoxLayout()
        kol.setSpacing(4)
        self.ad = KisaEtiket(Path(klip.dosya).name, orta=True)
        self.ad.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; background:transparent; border:none;")
        kol.addWidget(self.ad)
        self.bilgi = QLabel(f"{boyut_metni(klip.boyut)} · {B.goreli_sn(self._indi_sn())} indi")
        self.bilgi.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent; border:none;")
        kol.addWidget(self.bilgi)
        on = Dugme("Önizle", "ikincil", "play", 36)
        on.clicked.connect(lambda: D.dosya_ac(klip.dosya))
        kol.addSpacing(4)
        kol.addWidget(dugme_kilitle(on), 0, Qt.AlignmentFlag.AlignLeft)
        kol.addStretch()
        kh.addLayout(kol, 1)
        self.govde.addWidget(kutu)
        # adaylar
        self.govde.addSpacing(6)
        self.govde.addWidget(etiket("Olası olaylar (en yakın önce):", "kucuk", T.YAZI2))
        self.grup = QButtonGroup(self)
        self.adaylar = list(klip.adaylar or [])
        self.radyolar = []
        if self.adaylar:
            for i, a in enumerate(self.adaylar[:5]):
                r = QRadioButton()
                r.setStyleSheet(self._radyo_qss())
                r.setChecked(i == 0)
                self.grup.addButton(r, i)
                self.radyolar.append(r)
                self._radyo_yaz(r, a, i == 0, None)
                self.govde.addWidget(r)
        else:
            self.govde.addWidget(etiket("Son 30 dk'da yakalanan bir an yok. Klip yine de bir olaya eklenebilir.", "govde",
                                        T.YAZI2, kelime=True))
        # hata satırı
        self.hata = QLabel("")
        self.hata.setWordWrap(True)
        self.hata.setStyleSheet(f"{T.tip_qss('govde')} color:{T.HATA_YAZI}; background:{T.HATA_ZEMIN}; "
                                f"border:1px solid {T.HATA_CERCEVE}; border-radius:{T.R_GIRIS}px; padding:8px 12px;")
        self.hata.hide()
        self.govde.addWidget(self.hata)
        # düğmeler
        alt = QHBoxLayout()
        alt.setSpacing(8)
        self.b_hayir = dugme_kilitle(Dugme("Hayır, bu klip değil", "ikincil", None, 40))
        self.b_baska = dugme_kilitle(Dugme("Başka olay seç…", "ikincil", None, 40))
        ilk = self.adaylar[0] if self.adaylar else None
        self.b_evet = dugme_kilitle(Dugme(f"Evet, #{ilk.no:03d}'e ait" if ilk else "Olay seç…", "birincil", None, 40))
        alt.addWidget(self.b_hayir)
        alt.addWidget(self.b_baska)
        alt.addStretch()
        alt.addWidget(self.b_evet)
        self.govde.addSpacing(4)
        self.govde.addLayout(alt)
        self.b_hayir.clicked.connect(self._hayir)
        self.b_baska.clicked.connect(self._baska)
        self.b_evet.clicked.connect(self._evet)
        self.grup.idClicked.connect(self._radyo_degisti)
        self.b_evet.setDefault(True)
        self.b_evet.setFocus()
        D.arka(D.klip_bilgisi, klip.dosya, ok=self._bilgi_geldi)
        D.arka(self._olaylari_yukle, ok=self._olaylar_geldi)

    # ---- yardımcılar
    def _indi_sn(self):
        try:
            return max(0.0, __import__("time").time() - os.stat(self.klip.dosya).st_mtime)
        except OSError:
            return 0.0

    @staticmethod
    def _radyo_qss():
        return (f"QRadioButton {{ padding:8px 10px; border-radius:{T.R_GIRIS}px; color:{T.YAZI}; spacing:10px; }}"
                f"QRadioButton:hover {{ background:{T.HOVER}; }}"
                f"QRadioButton::indicator {{ width:12px; height:12px; border-radius:8px; border:2px solid {T.CIZGI_GUCLU}; "
                f"background:transparent; }}"
                f"QRadioButton::indicator:checked {{ width:6px; height:6px; border-radius:8px; border:5px solid {T.MARKA_DUGME}; background:#fff; }}"
                f"QRadioButton:focus {{ border:2px solid {T.SARI}; }}")

    def _radyo_yaz(self, r, a, onerilen, olay):
        guc = getattr(a, "guc", 0) or (olay.puan if olay else 0)
        puan = f" · {B.kat(guc)}" if guc else ""
        saat = a.kick_saati[11:19] if len(a.kick_saati) >= 19 else ""
        m = f"#{a.no:03d} {B.gosterim_adi(a.yayinci)} {saat}{puan} · {_fark_metni(a.fark_dk)}"
        if onerilen:
            m += "   [önerilen]"
        if a.kesit_var:
            m += "   (kesiti var)"
        r.setText(m)

    @staticmethod
    def _olaylari_yukle():
        return D.olaylari_yukle(D.gun_listesi()[:7])

    def _olaylar_geldi(self, liste):
        self._olaylar = {(o.tarih, o.no): o for o in liste}
        self._tum = liste
        for i, (r, a) in enumerate(zip(self.radyolar, self.adaylar)):
            self._radyo_yaz(r, a, i == 0, self._olaylar.get((_aday_tarih(a), a.no)))

    def _bilgi_geldi(self, b):
        parcalar = []
        if b.get("sure"):
            parcalar.append(B.sayac(b["sure"]))
        if b.get("cozunurluk"):
            parcalar.append(b["cozunurluk"])
        parcalar.append(boyut_metni(self.klip.boyut))
        parcalar.append(f"{B.goreli_sn(self._indi_sn())} indi")
        self.bilgi.setText(" · ".join(parcalar))
        if b.get("resim"):
            pm = QPixmap(b["resim"])
            if not pm.isNull():
                self.resim.setPixmap(pm.scaled(160, 90, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))

    def _radyo_degisti(self, i):
        if 0 <= i < len(self.adaylar):
            self.b_evet.setText(f"Evet, #{self.adaylar[i].no:03d}'e ait")
            self.b_evet.setMinimumWidth(self.b_evet.sizeHint().width() + 4)

    # ---- eylemler
    def _hayir(self):
        self.sonuc = "hayir"
        self.accept()

    def _baska(self):
        liste = getattr(self, "_tum", None)
        if liste is None:
            liste = D.olaylari_yukle(D.gun_listesi()[:7])
        d = OlaySecDiyalogu(self, liste)
        if d.exec() == QDialog.DialogCode.Accepted and d.secilen is not None:
            o = d.secilen
            self._eslestir(o.tarih, o.no, o.kesit_var)

    def _evet(self):
        if not self.adaylar:
            return self._baska()
        a = self.adaylar[max(0, self.grup.checkedId())]
        self._eslestir(_aday_tarih(a), a.no, a.kesit_var)

    def _eslestir(self, tarih, no, kesit_var):
        degistir = False
        if kesit_var:
            if not Onay.sor(self, f"#{no:03d} olayının kesiti zaten var", "Mevcut kesit yedeklenip yenisi kullanılsın mı?",
                            "Vazgeç", "Evet, değiştir"):
                return
            degistir = True
        for d in (self.b_evet, self.b_hayir, self.b_baska):
            d.setEnabled(False)
        self.b_evet.yukleniyor(True)
        self.hata.hide()

        def ok(_):
            self.sonuc, self.eslesen = "evet", (tarih, no)
            self.accept()

        def hata(e):
            for d in (self.b_evet, self.b_hayir, self.b_baska):
                d.setEnabled(True)
            self.b_evet.yukleniyor(False)
            self.hata.setText(f"Klip kopyalanamadı: {D.hata_metni(e)} Tekrar dene.")
            self.hata.show()
            self.adjustSize()
        D.arka(D.klip_eslestir, self.klip.dosya, tarih, no, degistir, ok=ok, hata=hata)

    def reject(self):          # Esc = Sonra sor
        self.sonuc = "sonra"
        super().reject()


class KlipEslestirYoneticisi(QObject):
    eslesti = Signal(str, int)
    bildirimIstegi = Signal(str)
    detayIstegi = Signal(str, int)

    def __init__(self, ana: QWidget, toast=None):
        super().__init__(ana)
        self.ana = ana
        self.toast = toast
        self.kuyruk: list = []
        self._gorulen: set = set()
        self._sonra: dict = {}
        self._acik = False
        self._tarama = False
        self._ac_bekliyor = True
        self.t = QTimer(self)
        self.t.setInterval(5000)
        self.t.timeout.connect(self._tara)

    def baslat(self):
        self.t.start()
        self._tara()

    def durdur(self):
        self.t.stop()

    def _sor_acik(self) -> bool:
        try:
            return bool((D.ayarlari_oku().bildirim or {}).get('klip_sor', True))
        except Exception:       # noqa
            return True

    def _tara(self):
        if self._tarama:
            return
        self._tarama = True
        D.arka(D.klip_tara, ok=self._tarandi, hata=lambda e: setattr(self, "_tarama", False))

    def _tarandi(self, liste):
        self._tarama = False
        yeni = [k for k in liste if k.dosya not in self._gorulen and k.dosya not in self._sonra]
        for k in yeni:
            self._gorulen.add(k.dosya)
            self.kuyruk.append(k)
        if yeni and not self.ana.isActiveWindow():
            self.bildirimIstegi.emit(f"~/İndirilenler'e yeni klip indi: {Path(yeni[0].dosya).name}. Hangi olaya ait?")
        self._isle()

    def sonrakileri_sor(self):
        """'Sonra'ya bırakılanları yeniden kuyruğa al (zilden/menüden)."""
        for d, k in list(self._sonra.items()):
            self.kuyruk.append(k)
        self._sonra.clear()
        self._isle()

    def bekleyen(self) -> int:
        return len(self.kuyruk) + len(self._sonra)

    def _isle(self):
        if self._acik or not self.kuyruk or not self.ana.isVisible() or not self.ana.isActiveWindow() or not self._sor_acik():
            return
        # dosya hâlâ var mı?
        while self.kuyruk and not os.path.exists(self.kuyruk[0].dosya):
            self.kuyruk.pop(0)
        if not self.kuyruk:
            return
        klip = self.kuyruk.pop(0)
        self._acik = True
        toplam = len(self.kuyruk) + 1
        d = KlipEslestirDiyalogu(self.ana, klip, f"1/{toplam}" if toplam > 1 else "")
        try:
            d.exec()
        finally:
            self._acik = False
        if d.sonuc == "evet" and d.eslesen:
            tarih, no = d.eslesen
            self.eslesti.emit(tarih, no)
            if self.toast:
                self.toast.goster("basari", f"Kesit #{no:03d}'e eklendi. Hazırlanıyor…",
                                  [("Detayı aç", lambda: self.detayIstegi.emit(tarih, no))])
        elif d.sonuc == "hayir":
            D.arka(D.klip_yoksay, klip.dosya)
        else:
            self._sonra[klip.dosya] = klip
            D.arka(D.klip_sonra, klip.dosya)
        QTimer.singleShot(300, self._isle)

    def odak_degisti(self):
        """Pencere öne gelince bekleyenleri göster."""
        QTimer.singleShot(200, self._isle)
