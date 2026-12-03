"""Aralık seçme diyaloğu (tasarım v3.4): VOD küçük resmi + ZamanCubugu(2 tutamaç) + iki saat girişi. 720 px."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

from ..ortak import tema as T
from ..ortak.bilesenler2 import DiyalogTaban
from ..ortak.ikon import piksel
from ..ortak.v3_bilesenler import ZamanCubugu
from .. import depo_gecmis as DG

MIN_SN = 5


def saat_yaz(sn):
    sn = int(max(0, sn)); return f"{sn // 3600}:{(sn % 3600) // 60:02d}:{sn % 60:02d}"


def saat_oku(metin):
    """'H:MM:SS' | 'MM:SS' | 'SS' -> sn; geçersizse None."""
    try:
        p = [int(x) for x in metin.strip().split(":")]
        if not 1 <= len(p) <= 3 or any(x < 0 for x in p): return None
        if len(p) > 1 and (p[-1] > 59 or (len(p) == 3 and p[1] > 59)): return None
        sn = 0
        for x in p: sn = sn * 60 + x
        return sn
    except (ValueError, AttributeError):
        return None


class AralikDiyalogu(DiyalogTaban):
    """AralikDiyalogu(parent, vod, kucuk_resim=None, kalite='en_yuksek'); exec() == Accepted ise .aralik = (bas_sn, bit_sn)."""
    def __init__(self, parent, vod, kucuk_resim=None, kalite="en_yuksek"):
        super().__init__(parent, 720, "Aralık seç")
        self.vod = vod; self.sure = max(MIN_SN, int(vod.get("sure") or 0)); self.kalite = kalite; self.aralik = None
        ust = QHBoxLayout(); ust.setSpacing(16)
        k = QLabel(); k.setFixedSize(160, 90); k.setAlignment(Qt.AlignCenter); k.setStyleSheet(f"background:{T.KART}; border-radius:8px;")
        if isinstance(kucuk_resim, QPixmap) and not kucuk_resim.isNull(): k.setPixmap(kucuk_resim.scaled(160, 90, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
        else: k.setPixmap(piksel("video", 28, T.YAZI3))
        ust.addWidget(k)
        b = QVBoxLayout(); b.setSpacing(4); b.setAlignment(Qt.AlignVCenter)
        t = QLabel(vod.get("baslik") or ""); t.setWordWrap(True); t.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; background:transparent;"); b.addWidget(t)
        m = QLabel(f"{DG.vod_tarihi(vod.get('baslangic'))} · toplam {DG.vod_suresi(self.sure)}"); m.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;"); b.addWidget(m)
        ust.addLayout(b, 1); self.govde.addLayout(ust)
        bas0 = min(max(0, self.sure // 2 - 15), max(0, self.sure - 30)); self.cubuk = ZamanCubugu(self.sure, None, 2); self.cubuk.min_aralik = MIN_SN
        self.cubuk.aralik_ata(bas0, min(self.sure, bas0 + 30)); self.govde.addSpacing(4); self.govde.addWidget(self.cubuk)
        satir = QHBoxLayout(); satir.setSpacing(12)
        self.bas_g = QLineEdit(saat_yaz(bas0)); self.bit_g = QLineEdit(saat_yaz(min(self.sure, bas0 + 30)))
        for ad, g in (("Başlangıç", self.bas_g), ("Bitiş", self.bit_g)):
            e = QLabel(ad); e.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;"); satir.addWidget(e)
            g.setFixedWidth(110); g.setAlignment(Qt.AlignCenter); g.setFont(T.font(14, 500, mono=True)); g.setAccessibleName(ad + " saati (S:DD:SS)"); satir.addWidget(g)
        satir.addStretch(1); self.govde.addLayout(satir)
        self.ozet = QLabel(); self.ozet.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2}; background:transparent;"); self.govde.addWidget(self.ozet)
        self.hata = QLabel(); self.hata.setWordWrap(True); self.hata.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.HATA_YAZI}; background:transparent;"); self.govde.addWidget(self.hata)
        self.sol, self.sag = self.butonlar("Vazgeç", "Kuyruğa ekle")
        self.sag.clicked.disconnect(); self.sag.clicked.connect(self._tamam)
        self.cubuk.aralik_degisti.connect(self._cubuktan); self.bas_g.editingFinished.connect(self._giristen); self.bit_g.editingFinished.connect(self._giristen)
        self._yaz()

    def _cubuktan(self, bas, bit):
        self.bas_g.setText(saat_yaz(bas)); self.bit_g.setText(saat_yaz(bit)); self._yaz()

    def _giristen(self):
        b, e = saat_oku(self.bas_g.text()), saat_oku(self.bit_g.text())
        if b is not None and e is not None and 0 <= b < e <= self.sure: self.cubuk.aralik_ata(b, e)
        self._yaz()

    def _gecerli(self):
        b, e = saat_oku(self.bas_g.text()), saat_oku(self.bit_g.text())
        if b is None or e is None: return None, "Saati 0:49:15 biçiminde yaz (saat:dakika:saniye)."
        if e > self.sure: return None, f"Bitiş, yayın süresinden ({saat_yaz(self.sure)}) uzun olamaz."
        if e - b < MIN_SN: return None, f"En az {MIN_SN} saniye seçmelisin."
        return (b, e), ""

    def _yaz(self):
        a, h = self._gecerli(); self.hata.setText(h); self.hata.setVisible(bool(h)); self.sag.setEnabled(a is not None)
        if a:
            sn = a[1] - a[0]; self.ozet.setText(f"Seçilen: {sn} sn · tahmini {DG.boyut_metni(DG.tahmini_bayt(sn, self.kalite))}")
        else: self.ozet.setText("Geçerli bir aralık seç.")

    def _tamam(self):
        a, _ = self._gecerli()
        if a: self.aralik = a; self.accept()
