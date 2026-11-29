"""HizGrafigi — pyqtgraph tabanlı tek grafik ailesi (docs/tasarim.md §1.4.1). Modlar:
  'mini'    kart içi (eksensiz, 64 px)        veri_ata(x, y, normal)
  'buyuk'   Yayıncı Detay (eksenli)           veri_ata(x, y, normal) + olaylari_ata([...]) + yayin_yok_ata([(t0,t1)])
  'olay'    Olay Detay (±60 sn, F2)           veri_ata(x, y, normal) + olay_penceresi_ata(t_olay) + olaylari_ata
  'saatlik' çevrimdışı kart sütunları         saatlik_ata([24 değer], simdi_saat)
x: unix saniyesi (saatlik hariç), y: msj/dk."""
import time
import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QLinearGradient, QPen, QGradient
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from . import tema as T
from . import bicim as B
from .gorunur import Ertele

from .gorunur import _KAYIT as _GK
def _kayit_ekle(w): _GK.add(w)
GUNCELLEME_SN = 1.0        # grafik en çok 1 Hz güncellenir

pg.setConfigOptions(antialias=True, background=None, foreground=T.YAZI2)

def _guzel_adim(aralik, hedef):
    ham = max(aralik / max(hedef, 1), 1e-9); import math
    ust = 10 ** math.floor(math.log10(ham))
    for k in (1, 2, 5, 10):
        if k * ust >= ham: return k * ust
    return 10 * ust

class _Eksen(pg.AxisItem):
    def __init__(self, yon, zaman=False, saat=False, **kw):
        super().__init__(yon, **kw); self.zaman = zaman; self.saat = saat
        self.setPen(None); self.setTextPen(pg.mkPen(T.YAZI2)); self.setStyle(tickLength=0, tickTextOffset=8, autoExpandTextSpace=True)
        f = T.font(11, 400); self.setTickFont(f)
    def tickValues(self, mn, mx, size):
        if self.saat: return [(6, [0, 6, 12, 18])]
        if self.zaman:
            adimlar = [60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600]
            a = next((x for x in adimlar if (mx - mn) / x <= max(2, min(6, size / 80))), adimlar[-1])
            b = int(mn // a + 1) * a
            return [(a, list(np.arange(b, mx, a)))]
        a = max(1.0, _guzel_adim(mx - mn, 5)); b = np.ceil(mn / a) * a
        return [(a, [v for v in np.arange(b, mx + a / 2, a)])]
    def tickStrings(self, values, scale, spacing):
        if self.saat: return [f"{int(v):02d}:00" for v in values]
        if self.zaman: return [time.strftime("%H:%M", time.localtime(v)) for v in values]
        return [B.sayi(v) for v in values]


class HizGrafigi(Ertele, pg.PlotWidget):
    olay_tiklandi = Signal(object)        # olay sözlüğü ({'no','tarih',...})

    def __init__(self, mod="buyuk", parent=None):
        eksenler = {}
        if mod in ("buyuk", "olay"):
            eksenler = {"bottom": _Eksen("bottom", zaman=True), "left": _Eksen("left")}
        elif mod == "saatlik":
            eksenler = {"bottom": _Eksen("bottom", saat=True)}
        super().__init__(parent, axisItems=eksenler, background=None)
        self._son_imza = {}; self._son_t = {}; self._bekleyen = {}
        self._gec_t = QTimer(self); self._gec_t.setSingleShot(True); self._gec_t.timeout.connect(self._bekleyenleri_uygula)
        self.mod = mod; self._x = []; self._y = []; self._olaylar = []; self._normal = 0.0
        self.setBackground(None); self.setFrameShape(pg.QtWidgets.QFrame.NoFrame)
        pi = self.getPlotItem(); self.pi = pi; vb = pi.vb
        vb.setMouseEnabled(False, False); vb.setMenuEnabled(False); pi.setMenuEnabled(False); pi.hideButtons()
        self.setMouseTracking(True)
        pi.setContentsMargins(0, 0, 0, 0)
        for ad in ("top", "right"): pi.hideAxis(ad)
        if mod in ("mini", "saatlik"):
            pi.hideAxis("left")
            if mod == "mini": pi.hideAxis("bottom")
            pi.showGrid(x=False, y=False)
        else:
            pi.showAxis("bottom"); pi.showAxis("left"); pi.showGrid(x=False, y=True, alpha=0.18)
            pi.setLabel("left", "msj/dk", color=T.YAZI3, **{"font-size": "10px"})
        self.setMinimumHeight({"mini": 56, "buyuk": 200, "olay": 180, "saatlik": 56}[mod])
        # çizgi + dolgu
        kal = 1.5 if mod == "mini" else 2
        g = QLinearGradient(0, 0, 0, 1); g.setCoordinateMode(QGradient.ObjectBoundingMode)
        g.setColorAt(0, QColor(255, 209, 102, 56)); g.setColorAt(1, QColor(255, 209, 102, 0))
        self.egri = pg.PlotDataItem(pen=pg.mkPen(T.SARI, width=kal, cosmetic=True), fillLevel=0, brush=QBrush(g))
        self.egri.setZValue(2); pi.addItem(self.egri)
        self.son_nokta = pg.ScatterPlotItem(pxMode=True); self.son_nokta.setZValue(5); pi.addItem(self.son_nokta)
        self.normal_cizgi = pg.InfiniteLine(angle=0, pen=pg.mkPen(T.YAZI3, width=1, style=Qt.DashLine))
        self.normal_cizgi.setZValue(1); self.normal_cizgi.hide(); pi.addItem(self.normal_cizgi)
        self.normal_et = None
        if mod in ("buyuk", "olay"):
            self.normal_et = pg.TextItem("normal", color=T.YAZI3, anchor=(1, 1)); self.normal_et.setFont(T.font(11, 400)); self.normal_et.setZValue(3)
            pi.addItem(self.normal_et); self.normal_et.hide()
        self.bar = None
        self._ek = []                        # olay işaretleri, bölgeler
        self.bos = QLabel("", self); self.bos.setAlignment(Qt.AlignCenter); self.bos.setStyleSheet(f"color:{T.YAZI2}; font-size:13px; background:transparent;")
        self.bos.hide()
        self.ipucu = QLabel("", self); self.ipucu.setStyleSheet(f"background:{T.YUKSELTILMIS}; color:{T.YAZI}; border:1px solid {T.CIZGI_GUCLU}; border-radius:6px; padding:5px 8px; font-size:12px;")
        self.ipucu.hide(); self.ipucu.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.etk_tepe = QLabel("", self); self.etk_sol = QLabel("", self); self.etk_sag = QLabel("", self)
        for l in (self.etk_tepe, self.etk_sol, self.etk_sag):
            l.setStyleSheet(f"color:{T.YAZI3}; font-size:10px; font-weight:600; background:transparent;"); l.hide(); l.setAttribute(Qt.WA_TransparentForMouseEvents)
        if mod in ("buyuk", "olay"):
            self.dikey = pg.InfiniteLine(angle=90, pen=pg.mkPen(T.YAZI3, width=1)); self.dikey.setZValue(4); self.dikey.hide(); pi.addItem(self.dikey)
            self.imlec = pg.ScatterPlotItem(size=7, brush=pg.mkBrush(T.SARI), pen=pg.mkPen(T.ZEMIN, width=1)); self.imlec.setZValue(6); pi.addItem(self.imlec)
            self._proxy = pg.SignalProxy(self.scene().sigMouseMoved, rateLimit=60, slot=self._fare)
        self.bos_ayarla("")

    # ------------------------------------------------------------ veri
    # Her genel veri yöntemi aynı kapıdan geçer: (1) veri değişmediyse çizilmez, (2) görünmezken ertelenir (görününce bir kez çizilir),
    # (3) görünürken en çok 1 Hz. İlk gösterimden önce (kurulum/test) hemen uygulanır.
    def _kapi(self, ad, imza, *arg):
        bek = self._bekleyen.get(ad)
        if bek is not None:
            if bek[0] == imza: return                       # aynı veri zaten sırada
        elif self._son_imza.get(ad) == imza: return          # veri değişmedi: yeniden çizilmez
        if self._goruldu:
            simdi = time.monotonic()
            if not self.cizilebilir() or simdi - self._son_t.get(ad, 0) < GUNCELLEME_SN:
                self._bekleyen[ad] = (imza, arg); self._kirli = True; _kayit_ekle(self)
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
    def hemen_uygula(self):
        """Kullanıcı eylemi (aralık değişimi): 1 Hz sınırı beklenmeden bekleyen çizim hemen yapılır."""
        self._son_t.clear(); self._bekleyenleri_uygula()
    def kirli_bosalt(self):
        if self.cizilebilir(): self._kirli = False; self._bekleyenleri_uygula()

    def veri_ata(self, x, y, normal=0.0, bos_metin="Bu aralıkta mesaj yok"):
        xa = np.asarray(x, dtype=float); ya = np.asarray(y, dtype=float)
        self._kapi("veri_ata_", ("v", xa.tobytes(), ya.tobytes(), float(normal or 0), bos_metin, self.width() // 8), xa, ya, normal, bos_metin)
    def _veri_ata_(self, x, y, normal, bos_metin):
        self._x = np.asarray(x, dtype=float); self._y = np.asarray(y, dtype=float); self._normal = float(normal or 0)
        if len(self._x) == 0 or not np.any(self._y > 0):
            self.egri.setData(self._x, np.zeros(len(self._x))) if (self.mod == "mini" and len(self._x) >= 2) else self.egri.setData([], [])
            self.son_nokta.setData([], []); self.normal_cizgi.hide()
            if self.normal_et: self.normal_et.hide()
            if len(self._x) >= 2: self._eksen_ayarla(self._x, np.zeros(1))
            self.bos_ayarla(bos_metin if self.mod in ("buyuk", "olay") else ""); self._etiketler(); return
        self.bos_ayarla("")
        self.egri.setData(self._x, self._y)
        ust = max(10.0, float(self._y.max()) * 1.15, self._normal * 1.15)
        self._eksen_ayarla(self._x, self._y, ust)
        if self._normal >= 1 and self.mod != "mini":
            self.normal_cizgi.setValue(self._normal); self.normal_cizgi.show()
            if self.normal_et: self.normal_et.setPos(self._x[-1], self._normal); self.normal_et.show()
        else: self.normal_cizgi.hide()
        if self.normal_et and self._normal < 1: self.normal_et.hide()
        self.son_nokta.setData([self._x[-1]] * 2, [self._y[-1]] * 2, size=[14, 6],
                               brush=[pg.mkBrush(255, 209, 102, 64), pg.mkBrush(T.SARI)], pen=[pg.mkPen(None), pg.mkPen(None)])
        self._ust = ust; self._etiketler(); self._olay_yenile()

    def _eksen_ayarla(self, x, y, ust=10.0):
        self.pi.setXRange(float(x[0]), float(x[-1]), padding=0.02 if self.mod != "mini" else 0)
        self.pi.setYRange(0, ust, padding=0); self._ust = ust

    def saatlik_ata(self, degerler, simdi_saat=None):
        """24 saatlik sütunlar (çevrimdışı kart). Boş saat 2 px çizgi."""
        simdi_saat = time.localtime().tm_hour if simdi_saat is None else simdi_saat
        self._kapi("saatlik_ata_", ("s", tuple(degerler or ()), simdi_saat), degerler, simdi_saat)
    def _saatlik_ata_(self, degerler, simdi_saat):
        simdi_saat = time.localtime().tm_hour if simdi_saat is None else simdi_saat
        if self.bar is not None: self.pi.removeItem(self.bar)
        mx = max(max(degerler) if degerler else 0, 1)
        h = [max(v, mx * 0.04) if i <= simdi_saat else 0 for i, v in enumerate(degerler)]
        fr = [pg.mkBrush(255, 209, 102, 255 if i == simdi_saat else 178) if degerler[i] > 0 else pg.mkBrush(T.CIZGI) for i in range(24)]
        self.bar = pg.BarGraphItem(x=np.arange(24) + .5 - .5, height=h, width=0.8, brushes=fr, pen=pg.mkPen(None)); self.pi.addItem(self.bar)
        self.pi.setXRange(-.5, 24.1, padding=0); self.pi.setYRange(0, mx * 1.15, padding=0)
        self.egri.setData([], []); self.son_nokta.setData([], [])

    def bos_ayarla(self, m):
        self.bos.setText(m); self.bos.setVisible(bool(m)); self._yerlestir()

    def olaylari_ata(self, olaylar):
        """olaylar: [{'no':6,'tarih':..,'zaman':unix,'puan':4.2,'etiket':None|'gercek'|'sahte','metin':'oha ×142','saat':'12:41:07'}]"""
        self._kapi("olaylari_ata_", ("o", repr(olaylar or [])), olaylar)
    def _olaylari_ata_(self, olaylar):
        self._olaylar = list(olaylar or []); self._olay_yenile()

    def _olay_yenile(self):
        for it in self._ek:
            if getattr(it, "_olay", False): self.pi.removeItem(it)
        self._ek = [it for it in self._ek if not getattr(it, "_olay", False)]
        if self.mod not in ("buyuk", "olay") or len(self._x) < 2: return
        x0, x1 = float(self._x[0]), float(self._x[-1]); ust = getattr(self, "_ust", 10)
        liste = sorted([o for o in self._olaylar if o.get("zaman") and x0 <= o["zaman"] <= x1], key=lambda o: o["zaman"])
        w = max(self.width() - 60, 200); pxs = lambda t: (t - x0) / max(x1 - x0, 1) * w
        kumeler = []
        for o in liste:
            if kumeler and pxs(o["zaman"]) - pxs(kumeler[-1][-1]["zaman"]) < 60: kumeler[-1].append(o)
            else: kumeler.append([o])
        pts = []
        for k in kumeler:
            for o in k:
                ln = pg.InfiniteLine(pos=o["zaman"], angle=90, pen=pg.mkPen(T.MARKA, width=1)); ln.setZValue(3); ln._olay = True; self.pi.addItem(ln); self._ek.append(ln)
            t = sum(o["zaman"] for o in k) / len(k); en = max(k, key=lambda o: o.get("puan", 0))
            ad = f"#{int(k[0]['no']):03d}" if len(k) == 1 else f"{len(k)} an"
            et = pg.TextItem(ad, color=T.YAZI2, anchor=(0, 1), fill=pg.mkBrush(T.KART)); et.setFont(T.font(10, 600)); et.setPos(t, ust * .90); et.setZValue(4); et._olay = True
            self.pi.addItem(et); self._ek.append(et)
            ger = en.get("etiket"); alfa = 100 if (len(k) == 1 and ger == "sahte") else 255
            veri = dict(en); veri["liste"] = k
            pts.append({"pos": (t, ust * .95), "data": veri, "size": 11 if len(k) == 1 else 14, "symbol": "d", "brush": pg.mkBrush(255, 209, 102, alfa),
                        "pen": pg.mkPen(T.CANLI, width=1.5) if (len(k) == 1 and ger == "gercek") else pg.mkPen(None)})
        if pts:
            sc = pg.ScatterPlotItem(pts, pxMode=True); sc.setZValue(6); sc._olay = True; sc.sigClicked.connect(self._olay_tik)
            sc.setAcceptHoverEvents(True); sc.sigHovered.connect(self._olay_hover); self.pi.addItem(sc); self._ek.append(sc)

    def _olay_tik(self, sc, pts, ev=None):
        if len(pts): self.olay_tiklandi.emit(pts[0].data())
    def _olay_hover(self, sc, pts, ev=None):
        if len(pts):
            o = pts[0].data()
            satir = lambda x: f"#{int(x['no']):03d} · {x.get('saat','')} · {B.kat(x.get('puan',0))}" + (f" · {x['metin']}" if x.get("metin") else "")
            self.ipucu.setText("\n".join(satir(x) for x in o.get("liste", [o])[:8])); self.ipucu.adjustSize()
            p = self.mapFromGlobal(self.cursor().pos()); self.ipucu.move(max(4, min(p.x() + 12, self.width() - self.ipucu.width() - 4)), max(4, p.y() - 34)); self.ipucu.show()
        else: self.ipucu.hide()

    def olay_penceresi_ata(self, t_olay, once=25, sonra=10):
        self._kapi("olay_penceresi_ata_", ("p", t_olay, once, sonra), t_olay, once, sonra)
    def _olay_penceresi_ata_(self, t_olay, once, sonra):
        for it in list(self._ek):
            if getattr(it, "_pencere", False): self.pi.removeItem(it); self._ek.remove(it)
        r = pg.LinearRegionItem((t_olay - once, t_olay + sonra), movable=False, brush=pg.mkBrush(232, 38, 79, 34), pen=pg.mkPen(None))
        for l in r.lines: l.setPen(pg.mkPen(None)); l.setHoverPen(pg.mkPen(None))
        r.setZValue(0); r._pencere = True; self.pi.addItem(r); self._ek.append(r)

    def yayin_yok_ata(self, araliklar):
        self._kapi("yayin_yok_ata_", ("y", repr(araliklar or []), len(self._x)), araliklar)
    def _yayin_yok_ata_(self, araliklar):
        for it in list(self._ek):
            if getattr(it, "_yok", False): self.pi.removeItem(it); self._ek.remove(it)
        for a, b in araliklar or []:
            r = pg.LinearRegionItem((a, b), movable=False, brush=QBrush(QColor(102, 115, 128, 64), Qt.BDiagPattern), pen=pg.mkPen(None))
            for l in r.lines: l.setPen(pg.mkPen(None)); l.setHoverPen(pg.mkPen(None))
            r.setZValue(0); r._yok = True; self.pi.addItem(r); self._ek.append(r)
            x0, x1 = (float(self._x[0]), float(self._x[-1])) if len(self._x) > 1 else (a, b)
            if (b - a) < 0.15 * max(x1 - x0, 1): continue
            t = pg.TextItem("YAYIN YOK", color=T.YAZI3, anchor=(.5, .5)); t.setFont(T.font(10, 600)); t.setPos((a + b) / 2, getattr(self, "_ust", 10) * .72); t._yok = True
            self.pi.addItem(t); self._ek.append(t)

    # ------------------------------------------------------------ mini kenar etiketleri
    def _etiketler(self):
        if self.mod != "mini" or len(self._x) < 2 or not np.any(self._y > 0):
            for l in (self.etk_tepe, self.etk_sol, self.etk_sag): l.hide()
            return
        self.etk_tepe.setText(f"tepe {B.sayi(max(1, round(float(self._y.max()))))}"); self.etk_tepe.adjustSize(); self.etk_tepe.show()
        self.etk_sol.hide(); self.etk_sag.hide()
        self._yerlestir()

    def _yerlestir(self):
        if "etk_sag" not in self.__dict__: return
        w, h = self.width(), self.height()
        self.bos.setGeometry(0, 0, w, h)
        self.etk_tepe.move(4, 0); self.etk_sol.move(2, h - self.etk_sol.height()); self.etk_sag.move(w - self.etk_sag.width() - 2, h - self.etk_sag.height())
    def resizeEvent(self, e):
        super().resizeEvent(e); self._yerlestir()
        if "_ust" in self.__dict__ and self.__dict__.get("mod") == "buyuk" and self.__dict__.get("_olaylar"): self._olay_yenile()

    # ------------------------------------------------------------ hover
    def _fare(self, ev):
        pos = ev[0]
        if len(self._x) < 2 or not self.pi.vb.sceneBoundingRect().contains(pos):
            self.dikey.hide(); self.imlec.setData([], []); 
            if not self.ipucu.underMouse(): pass
            return
        nokta = self.pi.vb.mapSceneToView(pos); i = int(np.clip(np.searchsorted(self._x, nokta.x()), 0, len(self._x) - 1))
        if i > 0 and abs(self._x[i - 1] - nokta.x()) < abs(self._x[i] - nokta.x()): i -= 1
        self.dikey.setValue(self._x[i]); self.dikey.show(); self.imlec.setData([self._x[i]], [self._y[i]])
        for o in self._olaylar:      # olay işaretçisi yakında mı: onun ipucu _olay_hover'da
            if o.get("zaman") and abs(self.pi.vb.mapViewToScene(QPointF(o["zaman"], 0)).x() - pos.x()) < 8: return
        self.ipucu.setText(f"{time.strftime('%H:%M:%S', time.localtime(self._x[i]))} · {B.sayi(self._y[i])} msj/dk"); self.ipucu.adjustSize()
        p = self.mapFromScene(pos); self.ipucu.move(int(min(p.x() + 14, self.width() - self.ipucu.width() - 4)), int(max(4, p.y() - 36))); self.ipucu.show()
    def leaveEvent(self, e):
        if self.mod in ("buyuk", "olay"): self.dikey.hide(); self.imlec.setData([], []); self.ipucu.hide()
        super().leaveEvent(e)
