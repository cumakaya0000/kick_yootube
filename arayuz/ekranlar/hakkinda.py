"""Hakkında ekranı (tasarım v3.7). pencere.py: HakkindaEkrani(depo, pencere). Tek sütun, en çok 640 px, ortalı.
Düğmeler dosyayı varsayılan uygulamayla açar; dosya yoksa toast: "... bulunamadı. Programı yeniden kurmayı dene." """
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from arayuz import depo_f2 as D
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import Dugme, dugme_kilitle, etiket
from arayuz.ortak.ikon import piksel
from arayuz.ortak.kartlar import Sayfa

KICK_PROJE = "https://github.com/cumakaya0000/kick"
KOK = Path(__file__).resolve().parents[2]


def _surum() -> str:
    try:
        from olayani import sistem
        return sistem.surum() or "0.2.0"
    except Exception:       # noqa
        return "0.2.0"


def dosya_bul(ad: str) -> Path | None:
    """Lisans/bildirim dosyası: proje (ya da kurulum) klasöründe, sonra paket/ altında aranır."""
    adaylar = [KOK / ad, KOK / "paket" / ad]
    try:
        from olayani import sistem
        adaylar += [sistem.KOD / ad, sistem.kurulum_koku() / ad]
    except Exception:       # noqa
        pass
    return next((p for p in adaylar if p.is_file()), None)


class _Kart(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("Kart")
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(20, 14, 20, 14)
        self.v.setSpacing(8)


class HakkindaEkrani(Sayfa):
    def __init__(self, depo=None, pencere=None):
        super().__init__(depo, pencere)
        self.setObjectName("HakkindaEkrani")
        self.kok.setSpacing(10)
        self.kok.setContentsMargins(24, 16, 24, 16)
        self.icerik.setMaximumWidth(640 + 2 * 24)
        self._kur()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.icerik.setMinimumWidth(min(self.viewport().width(), 640 + 48))

    def baslik(self):
        return "Hakkında"

    def yol(self):
        return []

    def _toast(self, tur, baslik, metin=""):
        if self.pencere is not None and hasattr(self.pencere, "toast"):
            self.pencere.toast(tur, baslik, metin)

    def _kur(self):
        # kimlik
        k = _Kart()
        ust = QHBoxLayout()
        ust.setSpacing(16)
        simge = QLabel()
        simge.setFixedSize(64, 64)
        pm = QPixmap()
        for y in (KOK / "paket/simge/olay-ani-256.png",):
            if y.is_file():
                pm = QPixmap(str(y)).scaled(64, 64, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        simge.setPixmap(pm if not pm.isNull() else piksel("zap", 48, T.MARKA))
        simge.setAlignment(Qt.AlignCenter)
        ust.addWidget(simge)
        ad = etiket("Olay Anı", "baslik1")
        ust.addWidget(ad, 1)
        ust.addWidget(etiket(f"v{_surum()}", "mono", T.YAZI2))
        k.v.addLayout(ust)
        k.v.addWidget(etiket("Yayıncıların en heyecanlı anlarını bulur, kesit ve rapor hazırlar. Son seçim her zaman senin.", "govde", T.YAZI2, kelime=True))
        lis = QHBoxLayout()
        lis.setSpacing(12)
        lis.addWidget(etiket("Lisans: MIT", "govde_k"), 1)
        b = Dugme("Lisans metnini aç", "ikincil", "file-text", 36)
        b.clicked.connect(lambda: self._ac("LICENSE", "Lisans dosyası"))
        lis.addWidget(dugme_kilitle(b))
        k.v.addLayout(lis)
        self.kok.addWidget(k)
        # teşekkür
        t = _Kart()
        bh = QHBoxLayout()
        bh.setSpacing(8)
        ik = QLabel()
        ik.setPixmap(piksel("heart", 18, T.MARKA))
        bh.addWidget(ik)
        bh.addWidget(etiket("TEŞEKKÜRLER", "mikro", T.YAZI2))
        bh.addStretch(1)
        t.v.addLayout(bh)
        t.v.addWidget(etiket("cumakaya0000 — “kick” projesi (Apache-2.0) kayıt motoru ve YouTube yükleyici mantığına ilham verdi.", "govde", T.YAZI, kelime=True))
        t.v.addWidget(etiket("Bu program, Apache-2.0 lisanslı cumakaya0000/kick projesinden uyarlanan mantık içerir.", "kucuk", T.YAZI2, kelime=True))
        g = Dugme("github.com/cumakaya0000/kick'i aç", "ikincil", "external-link", 36)
        g.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(KICK_PROJE)))
        t.v.addWidget(dugme_kilitle(g), 0, Qt.AlignLeft)
        self.kok.addWidget(t)
        # üçüncü taraf
        u = _Kart()
        uh = QHBoxLayout()
        uh.setSpacing(12)
        uh.addWidget(etiket("ÜÇÜNCÜ TARAF LİSANSLAR", "mikro", T.YAZI2), 1)
        ub = Dugme("THIRD_PARTY_NOTICES.md'yi aç", "ikincil", "file-text", 36)
        ub.clicked.connect(lambda: self._ac("THIRD_PARTY_NOTICES.md", "Lisans bildirimi dosyası"))
        uh.addWidget(dugme_kilitle(ub))
        u.v.addLayout(uh)
        # sorun bildirme (aynı kart)
        s = u
        sh = QHBoxLayout()
        sh.setSpacing(12)
        sh.addWidget(etiket("Sorun bildirmek için:", "govde"), 1)
        sb = Dugme("Kayıt dosyalarını klasörde aç", "ikincil", "folder-open", 36)
        sb.clicked.connect(self._loglar)
        sh.addWidget(dugme_kilitle(sb))
        s.v.addLayout(sh)
        self.kok.addWidget(u)
        self.kok.addStretch(1)

    def _ac(self, ad, tur):
        y = dosya_bul(ad)
        if y is None or not D.dosya_ac(y):
            self._toast("hata", f"{tur} bulunamadı", "Programı yeniden kurmayı dene.")

    def _loglar(self):
        try:
            from olayani import sistem
            y = sistem.log_klasoru()
        except Exception:       # noqa
            y = KOK / "logs"
        if not Path(y).exists() or not D.dosya_ac(y):
            self._toast("hata", "Kayıt klasörü bulunamadı", "Program henüz kayıt yazmamış olabilir. Bir süre kullandıktan sonra tekrar dene.")
