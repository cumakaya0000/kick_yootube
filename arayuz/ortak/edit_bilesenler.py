"""Oto Edit ekranlarının ortak parçaları: Segment (büyük seçenek düğmeleri, dar yerde alta sarar), Tik (büyük kutucuk), anahtar satırı."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import AkisDuzeni, Anahtar, etiket
from arayuz.ortak.ikon import ikon


class Segment(QWidget):
    """Tek seçimli düğme sırası. secenekler = [(anahtar, yazı)]. `secildi(anahtar)`; `deger()` / `ata(anahtar)`."""
    secildi = Signal(str)

    def __init__(self, secenekler, baslangic=None, ad=""):
        super().__init__()
        self._d = {}
        self._deger = baslangic if baslangic is not None else secenekler[0][0]
        self.setAccessibleName(ad)
        self._lay = AkisDuzeni(self, 6, 6)
        for k, y in secenekler:
            b = QPushButton(y)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.TabFocus)          # fare tıklamasında halka yok, klavyede var
            b.setFixedHeight(38)
            b.setMinimumWidth(56)
            b.setAccessibleName(f"{ad}: {y}" if ad else y)
            b.setStyleSheet(f"QPushButton {{ background:{T.ZEMIN}; color:{T.YAZI2}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_GIRIS}px; padding:0 14px; font-weight:600; }}"
                            f"QPushButton:hover {{ background:{T.HOVER}; color:{T.YAZI}; }}"
                            f"QPushButton:checked {{ background:{T.rgba(T.MARKA, .24)}; color:{T.YAZI}; border:2px solid {T.MARKA}; }}"
                            f"QPushButton:focus {{ border:2px solid {T.SARI}; }}")
            b.clicked.connect(lambda _=False, kk=k: self._sec(kk, True))
            self._d[k] = b
            self._lay.addWidget(b)
        self.ata(self._deger)

    def _sec(self, k, yay):
        self._deger = k
        for kk, b in self._d.items():
            b.setChecked(kk == k)
        if yay:
            self.secildi.emit(str(k))

    def ata(self, k):
        if k in self._d:
            self._sec(k, False)

    def deger(self):
        return self._deger

    def etkin_ata(self, a):
        for b in self._d.values():
            b.setEnabled(a)


class Tik(QPushButton):
    """26x26 büyük kutucuk (tikle). `isChecked()`; tıklayınca `toggled`."""
    def __init__(self, acik=False, ad=""):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(acik)
        self.setFixedSize(26, 26)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.TabFocus)
        self.setAccessibleName(ad)
        self.setIconSize(QSize(16, 16))
        self.setStyleSheet(f"QPushButton {{ background:{T.ZEMIN}; border:2px solid {T.CIZGI_GUCLU}; border-radius:6px; padding:0; min-height:26px; min-width:26px; max-height:26px; max-width:26px; }}"
                           f"QPushButton:hover {{ border-color:{T.YAZI2}; }}"
                           f"QPushButton:checked {{ background:{T.MARKA_DUGME}; border-color:{T.MARKA_DUGME}; }}"
                           f"QPushButton:focus {{ border:2px solid {T.SARI}; }}")
        self.toggled.connect(self._ikon)
        self._ikon(acik)

    def _ikon(self, a):
        self.setIcon(ikon("check", 16, "#FFFFFF") if a else QIcon())


def anahtar_satiri(ad, acik, aciklama=""):
    """[Anahtar] Ad  → (QWidget, Anahtar)"""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(10)
    a = Anahtar(acik)
    a.setAccessibleName(ad)
    h.addWidget(a)
    e = etiket(ad, "govde")
    if aciklama:
        e.setToolTip(aciklama)
    h.addWidget(e, 1)
    return w, a
