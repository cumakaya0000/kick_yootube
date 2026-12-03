"""Bellek bekçisi bandı (servis_api §15): önizleme bellek eşiğini aşınca durdurulduğunda Ana Ekran / Yayıncı Detay'da gösterilir."""
from PySide6.QtWidgets import QFrame, QHBoxLayout

from . import tema as T
from .bilesenler import Dugme, etiket, ikon_etiketi

METIN = "Bellek 1 GB'ı aştı, önizleme durduruldu. Chat ve kesit çalışıyor."


class BekciBandi(QFrame):
    def __init__(self, kopru, parent=None):
        super().__init__(parent); self.kopru = kopru; self.setObjectName("BekciBandi")
        self.setStyleSheet(f"QFrame#BekciBandi{{background:{T.UYARI_SOLUK}; border:1px solid {T.UYARI_CERCEVE}; border-radius:{T.R_KUCUK}px;}}")
        h = QHBoxLayout(self); h.setContentsMargins(16, 10, 12, 10); h.setSpacing(12)
        h.addWidget(ikon_etiketi("alert-triangle", 18, T.UYARI))
        self.yazi = etiket(METIN, "govde", T.YAZI); self.yazi.setWordWrap(True); h.addWidget(self.yazi, 1)
        self.dugme = Dugme("Önizlemeyi aç", "ikincil", "play", 36); self.dugme.clicked.connect(self._ac); h.addWidget(self.dugme)
        kopru.bekci_degisti.connect(self._degisti)
        self._degisti(bool(kopru.bekci.get("durdu")), kopru.bekci)

    def _degisti(self, durdu, d):
        esik = (d or {}).get("esik_mb")
        try: gb = f"{float(esik) / 1024:.1f}".rstrip("0").rstrip(".").replace(".", ",") if esik else "1"
        except Exception: gb = "1"
        self.yazi.setText(f"Bellek {gb} GB'ı aştı, önizleme durduruldu. Chat ve kesit çalışıyor."); self.setVisible(bool(durdu))

    def _ac(self):
        self.dugme.setEnabled(False); self.kopru.bekci_yeniden_ac()
        from PySide6.QtCore import QTimer
        t = QTimer(self); t.setSingleShot(True); t.timeout.connect(lambda: self.dugme.setEnabled(True)); t.start(1500)


def bekci_al(pencere, kopru):
    """Pencerenin üst katmanında TEK ortak bekçi bandı (yerleşimi itmez); katman yoksa None (çağıran kendi yerleşimine koyar)."""
    k = getattr(pencere, "ust_katman", None)
    if k is None: return None
    if k._bekci is None:
        k._bekci = BekciBandi(kopru, k.kart); k.ekle(k._bekci)
    return k._bekci
