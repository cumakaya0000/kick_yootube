"""Kart içi küçük grafikler (QPainter, hafif): pyqtgraph + numpy (~50 MB) açılışta yüklenmesin diye Ana Ekran kartları bunu kullanır.
Arayüz HizGrafigi'nin 'mini' / 'saatlik' modlarıyla aynıdır: veri_ata(x, y, normal), saatlik_ata([24], simdi_saat), bos_ayarla, hemen_uygula.
Büyük/eksenli grafikler (Yayıncı Detay, Olay Detay) hâlâ ortak/grafik.py (pyqtgraph) ve yalnız o sayfa açılınca yüklenir."""
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLabel, QWidget

from . import bicim as B
from . import tema as T
from .gorunur import Ertele, _KAYIT as _GK

GUNCELLEME_SN = 1.0        # grafik en çok 1 Hz güncellenir


class MiniGrafik(Ertele, QWidget):
    def __init__(self, mod="mini", parent=None):
        super().__init__(parent)
        self.mod = mod; self.x = (); self.y = (); self.normal = 0.0; self.cubuk_h = (); self._cubuk_r = (); self._simdi = 0
        self._son_imza = {}; self._son_t = {}; self._bekleyen = {}
        self._gec_t = QTimer(self); self._gec_t.setSingleShot(True); self._gec_t.timeout.connect(self._bekleyenleri_uygula)
        self.setMinimumHeight(56)
        self.tepe = QLabel("", self); self.tepe.setStyleSheet(f"color:{T.YAZI3}; font-size:10px; font-weight:600; background:transparent;")
        self.tepe.hide(); self.tepe.setAttribute(Qt.WA_TransparentForMouseEvents); self.tepe.move(4, 0)
        self.bos = QLabel("", self); self.bos.setAlignment(Qt.AlignCenter); self.bos.setStyleSheet(f"color:{T.YAZI2}; font-size:13px; background:transparent;"); self.bos.hide()

    # ---- 1 Hz kapısı (HizGrafigi ile aynı kural: değişmediyse çizme, görünmezken ertele, görünürken en çok 1 Hz)
    def _kapi(self, ad, imza, *arg):
        bek = self._bekleyen.get(ad)
        if bek is not None:
            if bek[0] == imza: return
        elif self._son_imza.get(ad) == imza: return
        if self._goruldu:
            simdi = time.monotonic()
            if not self.cizilebilir() or simdi - self._son_t.get(ad, 0) < GUNCELLEME_SN:
                self._bekleyen[ad] = (imza, arg); self._kirli = True; _GK.add(self)
                if self.cizilebilir(): self._gec_t.start(int(max(50, (GUNCELLEME_SN - (simdi - self._son_t.get(ad, 0))) * 1000)))
                return
        self._uygula(ad, imza, arg)

    def _uygula(self, ad, imza, arg):
        self._bekleyen.pop(ad, None); self._son_imza[ad] = imza; self._son_t[ad] = time.monotonic()
        getattr(self, "_" + ad)(*arg)

    def _bekleyenleri_uygula(self):
        if not self.cizilebilir(): return
        simdi = time.monotonic(); kal = None
        for ad, (imza, arg) in list(self._bekleyen.items()):
            gec = GUNCELLEME_SN - (simdi - self._son_t.get(ad, 0))
            if gec > 0.02: kal = gec if kal is None else min(kal, gec); continue
            self._uygula(ad, imza, arg)
        if kal is not None: self._gec_t.start(int(kal * 1000) + 20)

    def yenile_ekran(self): self._bekleyenleri_uygula()
    def hemen_uygula(self): self._son_t.clear(); self._bekleyenleri_uygula()
    def kirli_bosalt(self):
        if self.cizilebilir(): self._kirli = False; self._bekleyenleri_uygula()

    # ---- veri
    def veri_ata(self, x, y, normal=0.0, bos_metin=""):
        xs, ys = tuple(float(v) for v in (x or ())), tuple(float(v) for v in (y or ()))
        self._kapi("veri_ata_", ("v", xs, ys, float(normal or 0)), xs, ys, normal)

    def _veri_ata_(self, xs, ys, normal):
        self.x, self.y, self.normal = xs, ys, float(normal or 0); self.cubuk_h = ()
        if xs and any(v > 0 for v in ys):
            self.tepe.setText(f"tepe {B.sayi(max(1, round(max(ys))))}"); self.tepe.adjustSize(); self.tepe.show()
        else:
            self.tepe.hide()
        self.update()

    def saatlik_ata(self, degerler, simdi_saat=None):
        simdi_saat = time.localtime().tm_hour if simdi_saat is None else simdi_saat
        self._kapi("saatlik_ata_", ("s", tuple(degerler or ()), simdi_saat), degerler, simdi_saat)

    def _saatlik_ata_(self, degerler, simdi_saat):
        degerler = list(degerler or [0] * 24)
        mx = max(max(degerler) if degerler else 0, 1)
        self.cubuk_h = tuple(max(v, mx * 0.04) if i <= simdi_saat else 0 for i, v in enumerate(degerler))
        self._cubuk_r = tuple(degerler); self._simdi = simdi_saat; self._cubuk_mx = mx
        self.x = (); self.y = (); self.tepe.hide(); self.update()

    def bos_ayarla(self, m):
        self.bos.setText(m); self.bos.setVisible(bool(m)); self.bos.setGeometry(0, 0, self.width(), self.height())

    def resizeEvent(self, e):
        super().resizeEvent(e); self.bos.setGeometry(0, 0, self.width(), self.height())

    # ---- çizim
    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        if self.cubuk_h:
            n = 24; adim = w / (n + 0.6); gen = adim * 0.8
            for i, hh in enumerate(self.cubuk_h):
                if hh <= 0: continue
                r = self._cubuk_r[i] if i < len(self._cubuk_r) else 0
                renk = QColor(255, 209, 102, 255 if i == self._simdi else 178) if r > 0 else QColor(T.CIZGI)
                yuk = hh / (self._cubuk_mx * 1.15) * h
                p.fillRect(QRectF(adim * (i + 0.1) + adim * 0.1, h - yuk, gen, yuk), renk)
            return
        if len(self.x) < 2: return
        x0, x1 = self.x[0], self.x[-1]
        ust = max(10.0, max(self.y) * 1.15, self.normal * 1.15) if any(v > 0 for v in self.y) else 10.0
        gx = lambda t: (t - x0) / max(x1 - x0, 1e-9) * (w - 4) + 2
        gy = lambda v: h - 2 - v / ust * (h - 4)
        yol = QPainterPath(); yol.moveTo(gx(self.x[0]), gy(self.y[0]))
        for t, v in zip(self.x[1:], self.y[1:]): yol.lineTo(gx(t), gy(v))
        dolgu = QPainterPath(yol); dolgu.lineTo(gx(x1), h - 2); dolgu.lineTo(gx(x0), h - 2); dolgu.closeSubpath()
        g = QLinearGradient(0, 0, 0, h); g.setColorAt(0, QColor(255, 209, 102, 56)); g.setColorAt(1, QColor(255, 209, 102, 0))
        p.fillPath(dolgu, QBrush(g)); p.setPen(QPen(QColor(T.SARI), 1.5)); p.drawPath(yol)
        if any(v > 0 for v in self.y):
            c = QPointF(gx(x1), gy(self.y[-1])); p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 209, 102, 64)); p.drawEllipse(c, 7, 7); p.setBrush(QColor(T.SARI)); p.drawEllipse(c, 3, 3)
