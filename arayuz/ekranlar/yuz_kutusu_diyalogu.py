"""Yüz kamerası kutusu düzeltme diyaloğu (tasarım v3.1). Kesitten tek kare + sürüklenebilir/boyutlanabilir dikdörtgen.
YuzKutusuDiyalogu(parent, video_yolu, kutu=None).exec() -> Accepted ise `.sonuc`:
  {"yuz_kutusu": {"x","y","w","h"} (kaynak piksel) | "yok" | None (otomatiğe dön), "yuz_ara": bool}"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from arayuz import depo_f2 as D
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import DiyalogTaban, Dugme, dugme_kilitle, etiket

TUTAMAK = 12


def kare_cikar(video: str, sn: float, hedef: str) -> dict:
    """ffmpeg ile tek kare + ffprobe ile boyut. İş parçacığında çağrılır. -> {yol, genislik, yukseklik}"""
    from olayani import sistem
    from olayani.medya import kesit_bilgisi
    ffmpeg = sistem.arac_bul("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg bulunamadı. Kurulumu onarmak için kur.py --onar çalıştır.")
    b = kesit_bilgisi(video)
    v = b.get("video") or {}
    r = subprocess.run([ffmpeg, "-y", "-v", "error", "-ss", f"{max(0.0, sn):.2f}", "-i", video, "-frames:v", "1", "-q:v", "3", hedef],
                       capture_output=True, timeout=60, **({} if not hasattr(sistem, "alt_surec_bayraklari") else {"creationflags": sistem.alt_surec_bayraklari()}))
    if r.returncode != 0 or not Path(hedef).is_file():
        raise RuntimeError("Kesitten kare alınamadı. Kesit dosyası bozuk olabilir.")
    return {"yol": hedef, "genislik": int(v.get("genislik") or 1920), "yukseklik": int(v.get("yukseklik") or 1080)}


class _KutuTuvali(QWidget):
    """Kare + kutu. Kutu görüntü oranında (0-1) tutulur."""
    def __init__(self):
        super().__init__()
        self.setMinimumSize(560, 315)
        self.pm = QPixmap()
        self.kutu = QRectF(0.02, 0.02, 0.22, 0.22)
        self.var = True                 # False: "Kamera yok"
        self._m = None                  # sürükleme: (mod, başlangıç noktası, başlangıç kutusu)
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self.degisti = lambda: None
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Kare üzerinde yüz kamerası kutusu. Fareyle sürükle; ok tuşları 1 yüzde kaydırır.")

    def _alan(self) -> QRectF:
        if self.pm.isNull():
            return QRectF(self.rect())
        oran = self.pm.width() / self.pm.height()
        w, h = self.width(), self.width() / oran
        if h > self.height():
            h, w = self.height(), self.height() * oran
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def _px(self) -> QRectF:
        a = self._alan()
        return QRectF(a.x() + self.kutu.x() * a.width(), a.y() + self.kutu.y() * a.height(), self.kutu.width() * a.width(), self.kutu.height() * a.height())

    def _tutamaklar(self, r: QRectF):
        c = r.center()
        return {"nw": r.topLeft(), "n": QPointF(c.x(), r.top()), "ne": r.topRight(), "e": QPointF(r.right(), c.y()),
                "se": r.bottomRight(), "s": QPointF(c.x(), r.bottom()), "sw": r.bottomLeft(), "w": QPointF(r.left(), c.y())}

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        a = self._alan()
        p.fillRect(self.rect(), QColor(T.ZEMIN))
        if self.pm.isNull():
            p.setPen(QColor(T.YAZI2))
            p.drawText(self.rect(), Qt.AlignCenter, "Kare hazırlanıyor…")
            return
        p.drawPixmap(a.toRect(), self.pm)
        if not self.var:
            return
        r = self._px()
        perde = QColor(0, 0, 0, 150)
        for dikd in (QRectF(a.left(), a.top(), a.width(), r.top() - a.top()), QRectF(a.left(), r.bottom(), a.width(), a.bottom() - r.bottom()),
                     QRectF(a.left(), r.top(), r.left() - a.left(), r.height()), QRectF(r.right(), r.top(), a.right() - r.right(), r.height())):
            p.fillRect(dikd, perde)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(T.SARI), 2))
        p.drawRect(r)
        p.setBrush(QColor(T.SARI))
        p.setPen(Qt.NoPen)
        for n in self._tutamaklar(r).values():
            p.drawRect(QRectF(n.x() - TUTAMAK / 2, n.y() - TUTAMAK / 2, TUTAMAK, TUTAMAK))

    def _mod(self, pos: QPointF):
        r = self._px()
        for ad, n in self._tutamaklar(r).items():
            if abs(pos.x() - n.x()) <= TUTAMAK and abs(pos.y() - n.y()) <= TUTAMAK:
                return ad
        return "tasi" if r.contains(pos) else "yeni"

    def mousePressEvent(self, e):
        if self.pm.isNull() or e.button() != Qt.LeftButton:
            return
        if not self.var:
            self.var = True
            self.degisti()
        mod = self._mod(e.position())
        a = self._alan()
        n = QPointF((e.position().x() - a.x()) / a.width(), (e.position().y() - a.y()) / a.height())
        if mod == "yeni":
            self.kutu = QRectF(max(0, min(1, n.x())), max(0, min(1, n.y())), 0.0, 0.0)
            mod = "se"
        self._m = (mod, n, QRectF(self.kutu))
        self.update()

    def mouseMoveEvent(self, e):
        a = self._alan()
        if self._m is None:
            imlec = {"nw": Qt.SizeFDiagCursor, "se": Qt.SizeFDiagCursor, "ne": Qt.SizeBDiagCursor, "sw": Qt.SizeBDiagCursor,
                     "n": Qt.SizeVerCursor, "s": Qt.SizeVerCursor, "e": Qt.SizeHorCursor, "w": Qt.SizeHorCursor, "tasi": Qt.SizeAllCursor, "yeni": Qt.CrossCursor}
            self.setCursor(imlec[self._mod(e.position())] if self.var and not self.pm.isNull() else Qt.CrossCursor)
            return
        mod, n0, k0 = self._m
        n = QPointF((e.position().x() - a.x()) / a.width(), (e.position().y() - a.y()) / a.height())
        dx, dy = n.x() - n0.x(), n.y() - n0.y()
        sol, ust, sag, alt = k0.left(), k0.top(), k0.right(), k0.bottom()
        if mod == "tasi":
            w, h = k0.width(), k0.height()
            sol = max(0.0, min(1 - w, sol + dx)); ust = max(0.0, min(1 - h, ust + dy)); sag, alt = sol + w, ust + h
        else:
            if "w" in mod: sol += dx
            if "e" in mod: sag += dx
            if "n" in mod: ust += dy
            if "s" in mod: alt += dy
        sol, sag = sorted((max(0.0, min(1.0, sol)), max(0.0, min(1.0, sag))))
        ust, alt = sorted((max(0.0, min(1.0, ust)), max(0.0, min(1.0, alt))))
        self.kutu = QRectF(sol, ust, sag - sol, alt - ust)
        self.degisti()
        self.update()

    def mouseReleaseEvent(self, e):
        self._m = None

    def keyPressEvent(self, e):
        d = {Qt.Key_Left: (-0.01, 0), Qt.Key_Right: (0.01, 0), Qt.Key_Up: (0, -0.01), Qt.Key_Down: (0, 0.01)}.get(e.key())
        if not d or not self.var:
            return super().keyPressEvent(e)
        k = self.kutu
        self.kutu = QRectF(max(0.0, min(1 - k.width(), k.x() + d[0])), max(0.0, min(1 - k.height(), k.y() + d[1])), k.width(), k.height())
        self.degisti()
        self.update()


class _DikeyOnizleme(QWidget):
    """'Dikeyde böyle görünür': kamera üstte, oyun altta (küçük şema)."""
    def __init__(self, tuval: _KutuTuvali):
        super().__init__()
        self.t = tuval
        self.setFixedSize(126, 224)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.CIZGI_GUCLU), 1))
        p.setBrush(QColor(T.ZEMIN))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 8, 8)
        pm = self.t.pm
        if pm.isNull():
            return
        if self.t.var and self.t.kutu.width() > 0.02 and self.t.kutu.height() > 0.02:
            k = self.t.kutu
            kaynak = QRectF(k.x() * pm.width(), k.y() * pm.height(), k.width() * pm.width(), k.height() * pm.height())
            en = self.width() - 16
            yuk = min(en * kaynak.height() / kaynak.width(), 70)
            p.drawPixmap(QRectF(8, 14, en, yuk), pm, kaynak)
            ust = 14 + yuk + 8
        else:
            ust = 14
        oyun_h = self.height() - ust - 14
        p.drawPixmap(QRectF(8, ust, self.width() - 16, oyun_h), pm, QRectF(pm.width() * 0.25, 0, pm.width() * 0.5, pm.height()))


class YuzKutusuDiyalogu(DiyalogTaban):
    def __init__(self, parent, video_yolu: str, kutu: dict | None = None):
        super().__init__(parent, 720, "Yüz kamerası kutusunu düzelt")
        self.sonuc = None
        self.video = video_yolu
        self._kapali = False
        m = QLabel("Kamerayı çevreleyen kutuyu sürükle ya da köşelerinden boyutlandır. Dikey videoda kamera üstte, oyun altta görünür.")
        m.setWordWrap(True)
        m.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2}; background:transparent;")
        self.govde.addWidget(m)
        satir = QHBoxLayout()
        satir.setSpacing(16)
        self.tuval = _KutuTuvali()
        self.tuval.degisti = self._degisti
        satir.addWidget(self.tuval, 1)
        sag = QVBoxLayout()
        sag.addWidget(etiket("Dikeyde böyle görünür", "kucuk", T.YAZI2))
        self.onizleme = _DikeyOnizleme(self.tuval)
        sag.addWidget(self.onizleme)
        sag.addStretch(1)
        satir.addLayout(sag)
        self.govde.addLayout(satir)
        self.durum = QLabel("")
        self.durum.setWordWrap(True)
        self.durum.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        self.govde.addWidget(self.durum)
        bs = QHBoxLayout()
        bs.setSpacing(8)
        self.b_yok = dugme_kilitle(Dugme("Kamera yok", "ikincil", None, 40))
        self.b_yok.clicked.connect(lambda: self._bitir("yok"))
        self.b_oto = dugme_kilitle(Dugme("Otomatiğe dön", "ikincil", None, 40))
        self.b_oto.clicked.connect(lambda: self._bitir(None))
        self.b_vazgec = dugme_kilitle(Dugme("Vazgeç", "ikincil", None, 40))
        self.b_vazgec.clicked.connect(self.reject)
        self.b_kaydet = dugme_kilitle(Dugme("Kaydet ve yeniden üret", "birincil", None, 40))
        self.b_kaydet.clicked.connect(lambda: self._bitir("kutu"))
        self.b_kaydet.setEnabled(False)
        bs.addWidget(self.b_yok)
        bs.addWidget(self.b_oto)
        bs.addStretch(1)
        bs.addWidget(self.b_vazgec)
        bs.addWidget(self.b_kaydet)
        self.govde.addLayout(bs)
        self._kutu0 = kutu
        self._boyut = (1920, 1080)
        self.durum.setText("Kare hazırlanıyor…")
        self._gecici = tempfile.mkdtemp(prefix="oa_kare_")
        QTimer.singleShot(30, self._kare_iste)

    def _kare_iste(self):
        hedef = str(Path(self._gecici) / "kare.jpg")

        def ok(r):
            if self._kapali:
                return
            self._boyut = (r["genislik"], r["yukseklik"])
            self.tuval.pm = QPixmap(r["yol"])
            k = self._kutu0
            if isinstance(k, dict) and all(x in k for x in "xywh"):
                gw, gh = self._boyut
                oranli = max(k["x"], k["y"], k["w"], k["h"]) <= 1.0
                if oranli:
                    self.tuval.kutu = QRectF(k["x"], k["y"], k["w"], k["h"])
                else:
                    self.tuval.kutu = QRectF(k["x"] / gw, k["y"] / gh, k["w"] / gw, k["h"] / gh)
            self.durum.setText("")
            self.b_kaydet.setEnabled(True)
            self.tuval.update()
            self.onizleme.update()

        def hata(e):
            self.durum.setText(D.hata_metni(e) if hasattr(e, "mesaj") else str(e))
        D.arka(kare_cikar, self.video, 5.0, hedef, ok=ok, hata=hata)

    def _degisti(self):
        self.onizleme.update()

    def _bitir(self, tur):
        if tur == "yok":
            self.sonuc = {"yuz_kutusu": "yok", "yuz_ara": False}
        elif tur is None:
            self.sonuc = {"yuz_kutusu": None, "yuz_ara": True}
        else:
            k, (gw, gh) = self.tuval.kutu, self._boyut
            if k.width() * gw < 40 or k.height() * gh < 40:
                self.durum.setText("Kutu çok küçük. Kamerayı tam çerçeveleyecek şekilde büyüt.")
                return
            self.sonuc = {"yuz_kutusu": {"x": int(k.x() * gw), "y": int(k.y() * gh), "w": int(k.width() * gw), "h": int(k.height() * gh)}, "yuz_ara": False}
        self.accept()

    def done(self, r):
        self._kapali = True
        import shutil
        shutil.rmtree(self._gecici, ignore_errors=True)
        super().done(r)
