"""Olay Detay v3 parçaları (tasarım v3.1): DosyaSeridi (ham/edit ayrımı), NedenOlayKarti ("Neden olay?"), YouTubeHazirla.
Hepsi Qt widget'ıdır; veri okuma OlayDetaySayfasi'ndadır (D.sv.olay_nedeni, depo_f2 iş parçacıkları)."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import AkisDuzeni, BosDurum, Cip, Dugme, Iskelet, dugme_kilitle, etiket, panoya
from arayuz.ortak.ikon import piksel
from arayuz.ortak.v3_bilesenler import PuanRozeti, SinirKutusu, ZamanCubugu


def sn_metni(sn) -> str:
    sn = max(0, int(round(float(sn or 0))))
    return f"{sn // 60}:{sn % 60:02d}"


class _NoktaCip(QFrame):
    """[nokta] Ham: kesit.mp4 gibi iki parçalı dosya çipi."""
    def __init__(self, on, ad, renk, ipucu=""):
        super().__init__()
        self.setObjectName("DosyaCip")
        self.setFixedHeight(28)
        self.setStyleSheet(f"QFrame#DosyaCip {{ background:{T.YUKSELTILMIS}; border:1px solid {T.CIZGI}; border-radius:14px; }}")
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 0, 12, 0)
        h.setSpacing(8)
        self.nokta = QLabel()
        self.nokta.setFixedSize(8, 8)
        h.addWidget(self.nokta)
        self.on = etiket(on, "mikro", T.YAZI2)
        self.ad = etiket(ad, "mono", T.YAZI)
        self.ad.setStyleSheet(f"{T.tip_qss('mono')} font-size:12px; color:{T.YAZI}; background:transparent;")
        h.addWidget(self.on)
        h.addWidget(self.ad)
        self.ayarla(ad, renk, ipucu)

    def ayarla(self, ad, renk, ipucu=""):
        self.ad.setText(ad)
        self.nokta.setStyleSheet(f"background:{renk}; border-radius:4px;")
        self.setToolTip(ipucu)


class DosyaSeridi(QWidget):
    """Her zaman görünür: Ham (hiç değişmez) ve Edit (varsa) iki çip yan yana."""
    def __init__(self):
        super().__init__()
        self._l = AkisDuzeni(self, 8, 6)
        self._l.setContentsMargins(0, 0, 0, 0)
        self.ham = _NoktaCip("HAM", "kesit.mp4", T.CANLI, "Ham kesit: hiç değişmez.")
        self.edit = _NoktaCip("EDİT", "henüz yok", T.YAZI3, "Oto edit hazırlanınca burada oto_edit.mp4 görünür.")
        self._l.addWidget(self.ham)
        self._l.addWidget(self.edit)

    def ata(self, ham_var: bool, edit_var: bool):
        self.ham.ayarla("kesit.mp4" if ham_var else "kesit.mp4 (inmedi)", T.CANLI if ham_var else T.UYARI,
                        "Ham kesit: hiç değişmez." if ham_var else "Kesit henüz inmedi.")
        self.edit.ayarla("oto_edit.mp4" if edit_var else "henüz yok", T.CANLI if edit_var else T.YAZI3,
                         "Dikey, altyazılı sürüm. Ham kesitten ayrı bir dosyadır." if edit_var else "Oto edit hazırlanınca burada oto_edit.mp4 görünür.")


class NedenOlayKarti(QFrame):
    """Puan, gerekçe, tam saniye (zaman çubuğunda işaretli) + atla, kanca, chat yok notu."""
    atla = Signal(float)
    puanla = Signal(bool)           # yeniden mi
    ayar_ac = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("Kart")
        self._neden = None
        self._tam = False
        self._sure = 0.0
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(10)
        ust = QHBoxLayout()
        ust.setSpacing(10)
        ust.addWidget(etiket("NEDEN OLAY?", "mikro", T.YAZI2))
        ust.addStretch(1)
        v.addLayout(ust)
        self.yigin = QVBoxLayout()
        self.yigin.setSpacing(10)
        v.addLayout(self.yigin)
        # dolu görünüm
        self.dolu = QWidget()
        d = QVBoxLayout(self.dolu)
        d.setContentsMargins(0, 0, 0, 0)
        d.setSpacing(10)
        r = QHBoxLayout()
        r.setSpacing(12)
        self.rozet = PuanRozeti(None, 64)
        r.addWidget(self.rozet, 0, Qt.AlignTop)
        k = QVBoxLayout()
        k.setSpacing(4)
        et = QHBoxLayout()
        et.setSpacing(8)
        et.addWidget(etiket("Video değeri", "govde_k"))
        self.videoluk = Cip("Videoluk", "sari")
        et.addWidget(self.videoluk)
        et.addStretch(1)
        k.addLayout(et)
        self.puan_alt = etiket("", "kucuk", T.YAZI2)
        k.addWidget(self.puan_alt)
        r.addLayout(k, 1)
        d.addLayout(r)
        self.gerekce = QLabel("")
        self.gerekce.setWordWrap(True)
        self.gerekce.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI}; background:transparent;")
        self.gerekce.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        d.addWidget(self.gerekce)
        self.devam = QPushButton("Devamı")
        self.devam.setCursor(Qt.PointingHandCursor)
        self.devam.setStyleSheet(f"QPushButton {{ border:none; background:transparent; color:{T.BILGI}; font-size:12px; font-weight:600; text-align:left; padding:0; }}"
                                 f"QPushButton:hover {{ background:transparent; text-decoration:underline; }}")
        self.devam.clicked.connect(self._devam)
        d.addWidget(self.devam, 0, Qt.AlignLeft)
        self.cubuk = ZamanCubugu(0)
        self.cubuk.saniye_degisti.connect(self.atla.emit)
        d.addWidget(self.cubuk)
        sr = QHBoxLayout()
        sr.setSpacing(10)
        self.an_et = etiket("", "kucuk", T.YAZI2)
        self.b_atla = dugme_kilitle(Dugme("0:00 atla", "ikincil", "play", 36))
        self.b_atla.clicked.connect(lambda: self._neden and self._neden.get("saniye") is not None and self.atla.emit(float(self._neden["saniye"])))
        sr.addWidget(self.an_et, 1)
        sr.addWidget(self.b_atla)
        d.addLayout(sr)
        kr = QHBoxLayout()
        kr.setSpacing(10)
        self.kanca = etiket("", "baslik2", T.YAZI, kelime=True)
        self.kanca.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum)
        self.b_kop = dugme_kilitle(Dugme("Kopyala", "ikincil", "copy", 36))
        self.b_kop.clicked.connect(self._kopyala)
        kr.addWidget(self.kanca, 1)
        kr.addWidget(self.b_kop, 0, Qt.AlignTop)
        self.kanca_w = QWidget()
        self.kanca_w.setLayout(kr)
        d.addWidget(self.kanca_w)
        self.notlar = QVBoxLayout()
        self.notlar.setSpacing(8)
        d.addLayout(self.notlar)
        self.yigin.addWidget(self.dolu)
        # ara durumlar
        self.bos = BosDurum("circle-help", "Bu an henüz puanlanmadı.", "Puanlama chat, ses ve görüntüye bakar; düşük öncelikte çalışır.", ("Şimdi puanla", lambda: self.puanla.emit(False)))
        self.hesap = QWidget()
        hl = QVBoxLayout(self.hesap)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.addWidget(Iskelet(None, 56))
        hl.addWidget(etiket("Puanlanıyor… (bu iş düşük öncelikte, bilgisayarı yormaz)", "kucuk", T.YAZI2))
        for w in (self.bos, self.hesap):
            self.yigin.addWidget(w)
            w.hide()

    # ------------------------------------------------------------ durumlar
    def _goster(self, ne):
        self.dolu.setVisible(ne == "dolu")
        self.bos.setVisible(ne == "bos")
        self.hesap.setVisible(ne == "hesap")

    def bos_goster(self):
        self._neden = None
        self._goster("bos")

    def hesaplaniyor(self):
        self._goster("hesap")

    def ata(self, n: dict | None, sure_sn: float = 0.0, cubuk_acik=True):
        """n: servis.olay_nedeni sözlüğü."""
        if not n:
            self.bos_goster()
            return
        self._neden = n
        self._goster("dolu")
        puan = n.get("puan")
        gerekce = (n.get("gerekce") or n.get("sinyal_gerekcesi") or "").strip()
        self.rozet.ayarla(puan, gerekce)
        self.videoluk.setVisible(bool(n.get("videoluk")))
        sp, lp = n.get("sinyal_puani"), n.get("llm_puani")
        self.puan_alt.setText(f"Sinyal {int(sp)}" + (f" · Yapay zekâ {int(lp)}" if lp is not None else "") if sp is not None else "")
        self.puan_alt.setToolTip("Chat, ses ve görüntü sinyali / yerel model yorumu")
        self._tam = False
        self._gerekce_yaz(gerekce)
        sn = n.get("saniye")
        self._sure = float(sure_sn or n.get("sure") or 0)
        self.cubuk.sure_ata(self._sure or (float(sn) + 10 if sn is not None else 10))
        self.cubuk.isaret_ata(sn)
        self.cubuk.setVisible(sn is not None and cubuk_acik)
        if sn is not None:
            self.an_et.setText(f"Kesitte {sn_metni(sn)}")
            self.b_atla.setText(f"{sn_metni(sn)}'e atla")
            self.b_atla.setVisible(True)
            dugme_kilitle(self.b_atla)
        else:
            self.an_et.setText("Tam saniye belirlenemedi.")
            self.b_atla.setVisible(False)
        kanca = (n.get("kanca") or "").strip()
        self.kanca_w.setVisible(bool(kanca))
        self.kanca.setText(f"KANCA: “{kanca}”" if kanca else "")
        self._kanca = kanca
        while self.notlar.count():
            w = self.notlar.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        if n.get("chat_var") is False:
            self.notlar.addWidget(SinirKutusu("Chat kaydı yok; ses, görüntü ve transkriptle değerlendirildi.", katlanir=False))
        if n.get("llm_hata"):
            self.notlar.addWidget(self._hata_paneli())
        elif n.get("llm_kullanildi") is False:
            self.notlar.addWidget(SinirKutusu("Yapay zekâ yorumu kapalı (Ayarlar → Modeller).", katlanir=False))

    def _hata_paneli(self):
        f = QFrame()
        f.setObjectName("LlmHata")
        f.setStyleSheet(f"QFrame#LlmHata {{ background:{T.HATA_ZEMIN}; border:1px solid {T.HATA_CERCEVE}; border-radius:{T.R_GIRIS}px; }}")
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 8, 8, 8)
        t = QLabel("Yapay zekâ yorumu alınamadı. Puan yalnız ses ve chat sinyalinden.")
        t.setWordWrap(True)
        t.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.HATA_YAZI}; background:transparent; border:none;")
        t.setToolTip(str(self._neden.get("llm_hata")))
        h.addWidget(t, 1)
        b = Dugme("Tekrar dene", "ikincil", "refresh-cw", 36)
        b.clicked.connect(lambda: self.puanla.emit(True))
        h.addWidget(dugme_kilitle(b))
        return f

    def _gerekce_yaz(self, g):
        uzun = len(g) > 230
        self.gerekce.setText(g if (self._tam or not uzun) else g[:227].rstrip() + "…")
        self.gerekce.setToolTip(g)
        self.devam.setVisible(uzun)
        self.devam.setText("Daha az" if self._tam else "Devamı")

    def _devam(self):
        self._tam = not self._tam
        self._gerekce_yaz((self._neden.get("gerekce") or self._neden.get("sinyal_gerekcesi") or "").strip())

    def _kopyala(self):
        panoya(self._kanca)
        self.b_kop.setText("Kanca kopyalandı ✓")
        from PySide6.QtCore import QTimer
        QTimer.singleShot(2000, lambda: self.b_kop.setText("Kopyala"))

    def konum_ata(self, sn: float):
        self.cubuk.konum_ata(sn)

    def sure_ata(self, sn: float):
        if sn and abs(sn - self.cubuk.sure()) > 0.2:
            self.cubuk.sure_ata(sn)


class YouTubeHazirla(QFrame):
    """[YouTube'a hazırla] + açıklama. Hiçbir şey yüklemez."""
    istek = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("Kart")
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 14, 20, 14)
        v.setSpacing(8)
        h = QHBoxLayout()
        h.setSpacing(12)
        ik = QLabel()
        ik.setPixmap(piksel("youtube", 22, T.MARKA))
        h.addWidget(ik)
        h.addWidget(etiket("YouTube'a hazırla", "baslik2"), 1)
        self.b = dugme_kilitle(Dugme("YouTube'a hazırla", "birincil", "youtube", 40))
        self.b.clicked.connect(self.istek.emit)
        h.addWidget(self.b)
        v.addLayout(h)
        v.addWidget(etiket("Bu düğme yalnız taslak hazırlar. Yüklemek için YouTube sekmesinde 'Yükle'ye basmalısın.", "kucuk", T.YAZI2, kelime=True))

    def ata(self, dosya_var: bool):
        self.b.setEnabled(dosya_var)
        self.b.setToolTip("" if dosya_var else "Önce kesit inmeli.")
