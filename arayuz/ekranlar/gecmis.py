"""Geçmiş yayınlar (tasarım v3.4): VOD listesi, Tamamını indir / Aralık seç, indirme kuyruğu, Boşta tarama, canlı kayıt.
Servis çağrılarının hepsi arka planda (arka_plan); arayüz donmaz. Taklit: depo.taklit ya da OLAYANI_GECMIS_TAKLIT=1."""
import shiboken6
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .. import depo_gecmis as DG
from ..ortak import bicim as B
from ..ortak import tema as T
from ..ortak.bilesenler import Dugme, Kart, etiket
from ..ortak.bilesenler2 import Anahtar, BosDurum, Cip, HataPaneli, IskeletListe, Onay
from ..ortak.calisanlar import arka_plan, hata_metni
from ..ortak.ikon import piksel
from ..ortak.kartlar import Sayfa
from ..ortak.v3_bilesenler import KuyrukSatiri, SahteVeriBandi, SinirKutusu, _IlerlemeCubugu
from .gecmis_aralik import AralikDiyalogu

ILK_ADET = 12
KALITELER = [("En yüksek", "en_yuksek"), ("1080p", "1080"), ("720p", "720"), ("480p", "480"), ("360p", "360")]
KAYIT_DURUM = {"baslatiliyor": ("Başlıyor…", "bilgi"), "yeniden_baglaniyor": ("Yeniden bağlanıyor…", "uyari"), "bitti": ("Bitti", "gri"), "durduruldu": ("Durdu", "gri"),
               "disk_dolu": ("Disk dolmak üzere, durdu", "hata"), "kesildi": ("Kesildi", "uyari"), "kurtarildi": ("Kurtarıldı", "canli")}


def _nokta_ikon(renk):
    pm = QPixmap(10, 10); pm.fill(Qt.transparent); p = QPainter(pm); p.setRenderHint(QPainter.Antialiasing); p.setPen(Qt.NoPen); p.setBrush(QColor(renk)); p.drawEllipse(1, 1, 8, 8); p.end(); return QIcon(pm)


def _mb(x): return f"{int(round(float(x or 0))):,}".replace(",", ".")


def _sinir_metni(mb):
    mb = float(mb or 0)
    if mb <= 0: return "sınırsız"
    return f"{mb / 1000:g} GB".replace(".", ",") if mb >= 1000 else f"{_mb(mb)} MB"


# =============================================================== yayıncı seçici
class _YayinciSecici(QWidget):
    secildi = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent); self.h = QHBoxLayout(self); self.h.setContentsMargins(0, 0, 0, 0); self.h.setSpacing(0)
        self._d = {}; self._slug = None; self._kutu = None; self._combo = None; self._dizi = None

    def kur(self, slugs, canli_fn, secili=None):
        anahtar = (tuple(slugs), tuple(bool(canli_fn(s)) for s in slugs))
        if anahtar == self._dizi:
            if secili: self.sec(secili, yay=False)
            return
        self._dizi = anahtar
        while self.h.count():
            w = self.h.takeAt(0).widget()
            if w: w.setParent(None); w.deleteLater()
        self._d = {}; self._kutu = self._combo = None
        if secili not in slugs: secili = slugs[0] if slugs else None
        if len(slugs) > 6:
            self._combo = QComboBox(); self._combo.setMinimumWidth(200)
            for s in slugs: self._combo.addItem(_nokta_ikon(T.CANLI) if canli_fn(s) else QIcon(), B.gosterim_adi(s), s)
            self._combo.setCurrentIndex(slugs.index(secili) if secili in slugs else 0); self._combo.currentIndexChanged.connect(lambda i: self.sec(self._combo.itemData(i)))
            self._combo.setAccessibleName("Yayıncı"); self.h.addWidget(self._combo)
        else:
            self._kutu = QFrame(); self._kutu.setObjectName("SegKutu"); self._kutu.setStyleSheet(f"QFrame#SegKutu{{background:{T.YUKSELTILMIS}; border-radius:{T.R_DUGME}px;}}")
            kh = QHBoxLayout(self._kutu); kh.setContentsMargins(3, 3, 3, 3); kh.setSpacing(2)
            for s in slugs:
                b = QPushButton(B.gosterim_adi(s)); b.setCheckable(True); b.setCursor(Qt.PointingHandCursor); b.setFixedHeight(30); b.setFocusPolicy(Qt.TabFocus)
                if canli_fn(s): b.setIcon(_nokta_ikon(T.CANLI)); b.setToolTip("Şu an canlı yayında")
                b.setMinimumWidth(b.fontMetrics().horizontalAdvance(b.text()) + 34 + (14 if canli_fn(s) else 0))
                b.setStyleSheet(f"QPushButton{{border:none; border-radius:8px; padding:0 12px; color:{T.YAZI2}; font-weight:600; background:transparent; min-height:0;}}"
                                f"QPushButton:hover{{color:{T.YAZI};}} QPushButton:checked{{background:{T.HOVER}; color:{T.SARI};}} QPushButton:focus{{border:2px solid {T.SARI};}}")
                b.clicked.connect(lambda _=False, s=s: self.sec(s)); kh.addWidget(b); self._d[s] = b
            self.h.addWidget(self._kutu)
        self.sec(secili, yay=False)

    def sec(self, slug, yay=True):
        self._slug = slug
        for s, b in self._d.items():
            if shiboken6.isValid(b): b.setChecked(s == slug)
        if yay: self.secildi.emit(slug)

    def secili(self): return self._slug


# =============================================================== VOD satırı
class _VodSatiri(Kart):
    indir = Signal(dict)
    aralik = Signal(dict)
    olaylara_git = Signal(str)

    def __init__(self, vod, parent=None):
        super().__init__(False, parent); self.vod = vod; self.resim = None
        h = QHBoxLayout(self); h.setContentsMargins(12, 12, 14, 12); h.setSpacing(14)
        self.k = QLabel(); self.k.setFixedSize(160, 90); self.k.setAlignment(Qt.AlignCenter); self.k.setStyleSheet(f"background:{T.YUKSELTILMIS}; border-radius:8px;")
        self.k.setPixmap(piksel("video", 28, T.YAZI3)); h.addWidget(self.k, 0, Qt.AlignTop)
        v = QVBoxLayout(); v.setSpacing(4); v.setContentsMargins(0, 0, 0, 0); h.addLayout(v, 1)
        self.baslik = QLabel(vod.get("baslik") or "Başlıksız yayın"); self.baslik.setWordWrap(True); self.baslik.setToolTip(self.baslik.text())
        self.baslik.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI};"); self.baslik.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum); self.baslik.setMaximumHeight(44); v.addWidget(self.baslik)
        iz = vod.get("izlenme"); meta = f"{DG.vod_tarihi(vod.get('baslangic'))} · {DG.vod_suresi(vod.get('sure'))}" + (f" · {B.sayi(iz)} izlenme" if iz else "")
        m = QLabel(meta); m.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2};"); v.addWidget(m)
        self.cipler = QHBoxLayout(); self.cipler.setSpacing(6); self.cipler.setContentsMargins(0, 2, 0, 2); v.addLayout(self.cipler)
        self.alt = QHBoxLayout(); self.alt.setSpacing(8); self.alt.setContentsMargins(0, 4, 0, 0); v.addLayout(self.alt); v.addStretch(1)
        if vod.get("canli"):
            n = QLabel("Yayın sürüyor; bitince indirilebilir."); n.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2};"); n.setWordWrap(True); self.alt.addWidget(n, 1)
        else:
            self.b1 = Dugme("Tamamını indir", "ikincil", "download", 36); self.b1.clicked.connect(lambda: self.indir.emit(self.vod)); self.alt.addWidget(self.b1)
            self.b2 = Dugme("Aralık seç…", "ikincil", "scissors", 36); self.b2.clicked.connect(lambda: self.aralik.emit(self.vod)); self.alt.addWidget(self.b2)
            tb = DG.tahmini_bayt(vod.get("sure"))
            self.tahmin = QLabel(f"~{DG.boyut_metni(tb)}"); self.tahmin.setToolTip("Tahmini boyut (en yüksek kalite)")
            self.tahmin.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.UYARI if tb > 1e9 else T.YAZI2};"); self.alt.addWidget(self.tahmin); self.alt.addStretch(1)

    def resim_ata(self, pm):
        if pm is not None and not pm.isNull(): self.k.setPixmap(pm.scaled(160, 90, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))

    def durum_ata(self, taranan, taraniyor, indirildi):
        while self.cipler.count():
            w = self.cipler.takeAt(0).widget()
            if w: w.setParent(None); w.deleteLater()
        if self.vod.get("canli"): self.cipler.addWidget(Cip("Canlı", "canli"))
        elif taraniyor: self.cipler.addWidget(Cip("Taranıyor", "bilgi", "loader-2"))
        elif taranan is not None:
            c = Cip(f"Tarandı ✓ · {int(taranan.get('olay_sayisi', 0))} an", "canli", tiklanabilir=True); c.setToolTip("Bu yayıncının olaylarını göster"); c.tiklandi.connect(lambda: self.olaylara_git.emit(self.vod.get("yayinci", ""))); self.cipler.addWidget(c)
        else: self.cipler.addWidget(Cip("Taranmadı", "gri"))
        if indirildi: self.cipler.addWidget(Cip("İndirildi", "bilgi", "check"))
        self.cipler.addStretch(1)


# =============================================================== ana ekran
class GecmisEkrani(Sayfa):
    BASLIK = "Geçmiş yayınlar"

    def __init__(self, depo, pencere):
        super().__init__(depo, pencere)
        self.hz = DG.hizmet(depo); self.secili = None; self._liste = {}; self._resimler = {}; self._satirlar = {}; self._kuyruk = []; self._tarama = {}; self._taranan = {}
        self._kayit = {}; self._kayit_ayar = {"yayincilar": {}, "kalite": "en_yuksek"}; self._gosterilen = ILK_ADET; self._iki = None; self._yoklaniyor = False; self._yukleniyor = False
        self._kurtarildi_bildirildi = set(); self._kayit_acik = False; self._iptal_edilen = set()
        self._ust_kur(); self._bosta_kur(); self._vod_kur(); self._indir_kur(); self._kayit_kur(); self._yerlestir(True); self.kok.addStretch(1)
        self.t = QTimer(self); self.t.timeout.connect(self._yokla); depo.yayincilar_degisti.connect(self._yay_degisti_sinyal)
        depo.durum_degisti.connect(self._durum_degisti_sinyal); self._secici_kur()

    # ------------------------------------------------------------ sayfa kancaları
    def ac(self, yayinci=None, **kw):
        if yayinci and yayinci in self.depo.yayincilar: self.secici.sec(yayinci)
        self._sec(self.secici.secili())
    def _yay_degisti_sinyal(self, *_): self._secici_kur()      # bağlı yöntem: sayfa bırakılınca bağlantı kendiliğinden kopar
    def _durum_degisti_sinyal(self, *_): self._canli_degisti()
    def gorundu(self): self.t.start(2000); self._yokla()
    def gizlendi(self): self.t.stop()
    def showEvent(self, e): super().showEvent(e); self.t.start(2000)
    def hideEvent(self, e): super().hideEvent(e); self.t.stop()

    # ------------------------------------------------------------ iskelet
    def _ust_kur(self):
        r = QHBoxLayout(); r.setSpacing(12)
        e = etiket("Yayıncı", "kucuk", T.YAZI2); r.addWidget(e); self.secici = _YayinciSecici(); self.secici.secildi.connect(self._sec); r.addWidget(self.secici); r.addStretch(1)
        self.yenile = Dugme("Yenile", "ikincil", "refresh-cw", 36, "Listeyi Kick'ten yeniden al"); self.yenile.clicked.connect(lambda: self._liste_al(True)); r.addWidget(self.yenile)
        self.kok.addLayout(r)
        self.bant = None
        if getattr(self.depo, "taklit", False):
            self.bant = SahteVeriBandi("Örnek yayın listesi gösteriliyor; hiçbir şey gerçekten indirilmez."); self.kok.addWidget(self.bant)
        self.iki = QHBoxLayout(); self.iki.setSpacing(24); self.iki.setContentsMargins(0, 0, 0, 0)
        self.sol = QVBoxLayout(); self.sol.setSpacing(24); self.sag = QVBoxLayout(); self.sag.setSpacing(24)
        self.iki.addLayout(self.sol, 3); self.iki.addLayout(self.sag, 2); self.kok.addLayout(self.iki)

    def _bolum_basligi(self, metin, sag=None):
        w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8); e = etiket(metin, "baslik2"); h.addWidget(e); h.addStretch(1)
        s = None
        if sag is not None: s = etiket(sag, "kucuk", T.YAZI2); h.addWidget(s)
        return w, e, s

    # ---- Boşta tarama kartı
    def _bosta_kur(self):
        self.k_bosta = Kart(); v = QVBoxLayout(self.k_bosta); v.setContentsMargins(16, 14, 16, 14); v.setSpacing(10)
        ust = QHBoxLayout(); ust.setSpacing(10); ik = QLabel(); ik.setPixmap(piksel("calendar-clock", 20, T.YAZI2)); ik.setFixedSize(20, 20); ust.addWidget(ik)
        ust.addWidget(etiket("Boşta tarama", "baslik2")); self.bosta_chip = QLabel(""); ust.addWidget(self.bosta_chip); ust.addStretch(1)
        self.anahtar = Anahtar(False); self.anahtar.setAccessibleName("Boşta tarama aç/kapat"); self.anahtar.clicked.connect(self._bosta_degistir); ust.addWidget(self.anahtar); v.addLayout(ust)
        self.bosta_metin = QLabel(""); self.bosta_metin.setWordWrap(True); self.bosta_metin.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2};"); self.bosta_metin.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Minimum); v.addWidget(self.bosta_metin)
        self.bosta_ilerleme = _IlerlemeCubugu(); v.addWidget(self.bosta_ilerleme)
        self.bosta_eylem = QHBoxLayout(); self.bosta_eylem.setSpacing(8); v.addLayout(self.bosta_eylem)
        v.addWidget(self._cizgi())
        self.veri_et = QLabel(""); self.veri_et.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI};"); v.addWidget(self.veri_et)
        self.veri_cubuk = _IlerlemeCubugu(); v.addWidget(self.veri_cubuk)
        sat = QHBoxLayout(); sat.setSpacing(10); self.simdi = Dugme("Şimdi tara", "ikincil", "play", 36); self.simdi.clicked.connect(self._simdi_tara); sat.addWidget(self.simdi)
        self.simdi_not = QLabel(""); self.simdi_not.setWordWrap(True); self.simdi_not.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2};"); sat.addWidget(self.simdi_not, 1); v.addLayout(sat)
        self._bosta_yaz()

    def _cizgi(self):
        f = QFrame(); f.setObjectName("Ayirac"); f.setFixedHeight(1); return f

    # ---- VOD bölümü
    def _vod_kur(self):
        self.k_vod = QWidget(); v = QVBoxLayout(self.k_vod); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(12)
        b, self.vod_baslik, self.vod_sayi = self._bolum_basligi("Eski yayınlar", ""); v.addWidget(b)
        self.vod_not = QLabel(""); self.vod_not.setWordWrap(True); self.vod_not.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.UYARI};"); self.vod_not.hide(); v.addWidget(self.vod_not)
        self.vod_govde = QVBoxLayout(); self.vod_govde.setSpacing(12); v.addLayout(self.vod_govde)
        self.daha = Dugme("Daha eski yayınları göster", "ikincil", "chevron-down", 36); self.daha.clicked.connect(self._daha_goster); self.daha.hide(); v.addWidget(self.daha, 0, Qt.AlignLeft)

    # ---- indirme kuyruğu
    def _indir_kur(self):
        self.k_indir = QWidget(); v = QVBoxLayout(self.k_indir); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(10)
        b, _, self.indir_sayi = self._bolum_basligi("İndirmeler", "0"); v.addWidget(b)
        self.indir_govde = QVBoxLayout(); self.indir_govde.setSpacing(8); v.addLayout(self.indir_govde); self._indirmeleri_yaz()

    # ---- canlı kayıt
    def _kayit_kur(self):
        self.k_kayit = QWidget(); v = QVBoxLayout(self.k_kayit); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(10)
        self.kayit_baslik = QPushButton("▸  CANLI KAYIT (isteğe bağlı)"); self.kayit_baslik.setCursor(Qt.PointingHandCursor); self.kayit_baslik.setFocusPolicy(Qt.TabFocus)
        self.kayit_baslik.setStyleSheet(f"QPushButton{{border:none; background:transparent; color:{T.YAZI2}; font-size:11px; font-weight:700; letter-spacing:0.6px; text-align:left; padding:6px 0; min-height:24px;}}"
                                        f"QPushButton:hover{{color:{T.YAZI}; background:transparent;}} QPushButton:focus{{border:2px solid {T.SARI};}}")
        self.kayit_baslik.clicked.connect(self._kayit_ac_kapat); v.addWidget(self.kayit_baslik)
        self.kayit_govde = QWidget(); g = QVBoxLayout(self.kayit_govde); g.setContentsMargins(0, 0, 0, 0); g.setSpacing(10)
        g.addWidget(SinirKutusu("Canlı kayıt açıkken yayın baştan sona bilgisayara kaydedilir. Bu çok veri ve disk kullanır (1080p'de saatte yaklaşık 3-4 GB). Varsayılan kapalıdır.", None, "alert-triangle", "uyari", False))
        kal = QHBoxLayout(); kal.setSpacing(10); kal.addWidget(etiket("Kalite", "govde_k")); self.kalite = QComboBox(); self.kalite.setAccessibleName("Canlı kayıt kalitesi")
        for ad, kod in KALITELER: self.kalite.addItem(ad, kod)
        self.kalite.currentIndexChanged.connect(self._kalite_degisti); kal.addWidget(self.kalite); kal.addStretch(1); g.addLayout(kal)
        ipucu = etiket("İnternetin yavaşsa 720p öner.", "kucuk", T.YAZI2); g.addWidget(ipucu)
        self.disk_et = etiket("", "kucuk", T.YAZI2); g.addWidget(self.disk_et)
        self.kayit_satirlar = QVBoxLayout(); self.kayit_satirlar.setSpacing(8); g.addLayout(self.kayit_satirlar)
        self.kayit_govde.hide(); v.addWidget(self.kayit_govde)

    def _kayit_ac_kapat(self):
        self._kayit_acik = not self._kayit_acik; self.kayit_govde.setVisible(self._kayit_acik)
        self.kayit_baslik.setText(("▾" if self._kayit_acik else "▸") + "  CANLI KAYIT (isteğe bağlı)")
        if self._kayit_acik: self._kayit_satirlari_yaz()

    # ------------------------------------------------------------ yerleşim (XS/S tek sütun, L iki sütun)
    def _yerlestir(self, zorla=False):
        iki = self.icerik_genislik() >= 1000
        if iki == self._iki and not zorla: return
        self._iki = iki
        for l in (self.sol, self.sag):              # widget'lar yerinde kalır; eski boşluk/germe öğeleri de temizlenir
            while l.count(): l.takeAt(0)
        if iki:
            self.sol.addWidget(self.k_vod); self.sol.addStretch(1)
            for w in (self.k_bosta, self.k_indir, self.k_kayit): self.sag.addWidget(w)
            self.sag.addStretch(1); self.iki.setStretch(0, 3); self.iki.setStretch(1, 2)
        else:
            for w in (self.k_bosta, self.k_vod, self.k_indir, self.k_kayit): self.sol.addWidget(w)
            self.sol.addStretch(1); self.iki.setStretch(0, 1); self.iki.setStretch(1, 0)
        self._vod_yaz()

    def resizeEvent(self, e):
        super().resizeEvent(e); self.icerik.setMinimumWidth(min(self.viewport().width(), T.ICERIK_EN_COK)); self._yerlestir()
        dar = (self.k_indir.width() or 800) < 480
        if dar != getattr(self, "_kdar", None): self._kdar = dar; QTimer.singleShot(0, self._indirmeleri_yaz)

    # ------------------------------------------------------------ yayıncı seçimi + liste
    def _secici_kur(self):
        slugs = list(self.depo.yayincilar or [])
        self.secici.kur(slugs, self.depo.canli_mi, self.secili)
        if self.secili is None and slugs: self._sec(self.secici.secili())
        self._kayit_satirlari_yaz()

    def _canli_degisti(self):
        self._secici_kur()

    def _sec(self, slug):
        if not slug: return
        if slug != self.secili: self._gosterilen = ILK_ADET
        self.secili = slug; self._liste_al(False)

    def _liste_al(self, taze):
        slug = self.secili
        if not slug or self._yukleniyor: return
        self._yukleniyor = True; ilk = slug not in self._liste
        if ilk or taze: self._iskelet_goster()
        def ok(r):
            self._yukleniyor = False
            if not shiboken6.isValid(self): return
            if isinstance(r, dict): self._liste[slug] = r
            if slug == self.secili: self._vod_yaz()
            elif self.secili: self._liste_al(False)
        def hata(e):
            self._yukleniyor = False
            if shiboken6.isValid(self): self._liste[slug] = {"yayinci": slug, "kayitlar": [], "hata": hata_metni(e), "onbellekten": False}; self._vod_yaz()
        arka_plan(self.hz.liste, slug, taze, ok=ok, hata=hata)

    def _iskelet_goster(self):
        self._temizle(self.vod_govde); self.vod_not.hide(); self.daha.hide()
        t = etiket("Yayınlar Kick'ten alınıyor…", "kucuk", T.YAZI2); self.vod_govde.addWidget(t); self.vod_govde.addWidget(IskeletListe(4, 64))

    def _temizle(self, lay):
        while lay.count():
            it = lay.takeAt(0); w = it.widget()
            if w: w.setParent(None); w.deleteLater()
            elif it.layout(): self._temizle(it.layout())

    def _vod_yaz(self):
        if self._yukleniyor and self.secili not in self._liste: return
        self._temizle(self.vod_govde); self._satirlar = {}; self.vod_not.hide(); self.daha.hide()
        d = self._liste.get(self.secili)
        if d is None: return
        kayitlar = d.get("kayitlar") or []; ad = B.gosterim_adi(self.secili or "")
        self.vod_sayi.setText(f"{len(kayitlar)} yayın" if kayitlar else "")
        if d.get("hata") and not kayitlar:
            self.vod_govde.addWidget(HataPaneli("Yayın listesi alınamadı", "Kick'e ulaşılamadı. İnternet bağlantını ya da proxy ayarını kontrol edip tekrar dene.",
                                                [("Tekrar dene", lambda: self._liste_al(True))], str(d.get("hata")))); return
        if not kayitlar:
            self.vod_govde.addWidget(BosDurum("history", "Bu yayıncının Kick'te saklanan eski yayını yok.", f"{ad} yayın yaptıkça ve Kick kaydını sakladıkça burada listelenir.")); return
        if d.get("hata") or d.get("onbellekten"):
            gecen = B.goreli(d.get("zaman") or 0) if d.get("zaman") else "bir süre önce"
            self.vod_not.setText(f"Kick'e ulaşılamadı; son kaydedilen liste ({gecen}) gösteriliyor." if d.get("hata") else f"Son kaydedilen liste ({gecen}) gösteriliyor."); self.vod_not.show()
        sut = 2 if (self.icerik_genislik() >= 1500 and self._iki) else 1
        from PySide6.QtWidgets import QGridLayout
        gr = QGridLayout(); gr.setHorizontalSpacing(12); gr.setVerticalSpacing(12); self.vod_govde.addLayout(gr)
        for i, vod in enumerate(kayitlar[:self._gosterilen]):
            s = _VodSatiri(vod); s.indir.connect(self._tamam_indir); s.aralik.connect(self._aralik_sec); s.olaylara_git.connect(lambda y: self.pencere.gezin("olaylar", yayinci=y))
            gr.addWidget(s, i // sut, i % sut); self._satirlar[vod["uuid"]] = s; self._resim_iste(vod, s)
        for c in range(sut): gr.setColumnStretch(c, 1)
        if len(kayitlar) > self._gosterilen: self.daha.show()
        self._satir_durumlari()

    def _daha_goster(self): self._gosterilen += ILK_ADET; self._vod_yaz()

    def _resim_iste(self, vod, satir):
        url = vod.get("kucuk_resim") or ""
        if not url: return
        if url in self._resimler:
            satir.resim_ata(self._resimler[url]); return
        def ok(yol):
            if not yol or not shiboken6.isValid(satir): return
            pm = QPixmap(yol)
            if pm.isNull(): return
            self._resimler[url] = pm; satir.resim_ata(pm)
        arka_plan(DG.kucuk_resim_yolu, url, ok=ok)

    def _satir_durumlari(self):
        idler = {j.get("uuid") for j in self._kuyruk if j.get("durum") == "hazir" and j.get("bas_sn") is None and j.get("bit_sn") is None}
        tara_vod = self._tarama.get("vod") if self._tarama.get("durum") == "taraniyor" else None
        for uuid, s in self._satirlar.items():
            if shiboken6.isValid(s): s.durum_ata(self._taranan.get(uuid), uuid == tara_vod, uuid in idler)

    # ------------------------------------------------------------ indirme eylemleri
    def _tamam_indir(self, vod):
        tb = DG.tahmini_bayt(vod.get("sure"))
        if tb > 1e9 and not Onay.sor(self, "Tamamını indir?", f"Tahmini boyut ~{DG.boyut_metni(tb)}. İnternetin yavaş, bu uzun sürebilir. İndirme sırayla ve arka planda yapılır; devam edilsin mi?", "Vazgeç", "İndir"): return
        self._indir_ekle(vod, None, None)

    def _aralik_sec(self, vod):
        s = self._satirlar.get(vod.get("uuid")); d = AralikDiyalogu(self, vod, self._resimler.get(vod.get("kucuk_resim") or ""), self._kayit_ayar.get("kalite", "en_yuksek"))
        if d.exec() == d.DialogCode.Accepted and d.aralik: self._indir_ekle(vod, *d.aralik)

    def _indir_ekle(self, vod, bas, bit):
        slug = self.secili
        def ok(r):
            if not shiboken6.isValid(self): return
            if isinstance(r, dict) and r.get("hata"): self.pencere.toast("hata", "İndirme kuyruğa eklenemedi", self._hata_cevir(r["hata"]))
            else: self.pencere.toast("basari", "Kuyruğa eklendi", "İndirmeler bölümünden izleyebilirsin; yavaş internette biraz sürebilir."); self._yokla()
        arka_plan(self.hz.indir_ekle, slug, vod["uuid"], bas, bit, ok=ok, hata=lambda e: self.pencere.toast("hata", "İndirme kuyruğa eklenemedi", hata_metni(e)))

    @staticmethod
    def _hata_cevir(h):
        h = str(h or "")
        return "Seçtiğin aralık çok kısa; en az 5 saniye olmalı." if "5" in h and "sn" in h else (h or "Bilinmeyen bir sorun oluştu; biraz sonra tekrar dene.")

    # ------------------------------------------------------------ yoklama
    def _yokla(self):
        if self._yoklaniyor or not shiboken6.isValid(self): return
        self._yoklaniyor = True; hz = self.hz
        def is_():
            o = {}
            for ad, fn in (("kuyruk", hz.indir_liste), ("tarama", hz.tarama_durum), ("taranan", hz.taranan), ("kayit", hz.kayit_durum), ("kayit_ayar", hz.kayit_ayarlari)):
                try: o[ad] = fn()
                except Exception: pass
            return o
        def ok(o):
            self._yoklaniyor = False
            if not shiboken6.isValid(self): return
            if isinstance(o.get("kuyruk"), list): self._kuyruk = o["kuyruk"]
            if isinstance(o.get("tarama"), dict): self._tarama = o["tarama"]
            if isinstance(o.get("taranan"), dict): self._taranan = o["taranan"]
            if isinstance(o.get("kayit"), dict): self._kayit = o["kayit"]
            if isinstance(o.get("kayit_ayar"), dict): self._kayit_ayar = o["kayit_ayar"]
            self._bosta_yaz(); self._indirmeleri_yaz(); self._satir_durumlari(); self._kayit_satirlari_yaz()
        arka_plan(is_, ok=ok, hata=lambda e: setattr(self, "_yoklaniyor", False))

    # ------------------------------------------------------------ Boşta tarama
    def _canli_var(self): return any(self.depo.canli_mi(s) for s in (self.depo.yayincilar or []))

    def _bosta_yaz(self):
        d = self._tarama or {}; durum = d.get("durum") or "kapali"; acik = durum != "kapali"
        self.anahtar.blockSignals(True); self.anahtar.setChecked(acik); self.anahtar.blockSignals(False)
        while self.bosta_eylem.count():
            w = self.bosta_eylem.takeAt(0).widget()
            if w: w.setParent(None); w.deleteLater()
        def eylem(metin, cb):
            b = Dugme(metin, "hayalet", None, 36); b.clicked.connect(lambda: cb()); self.bosta_eylem.addWidget(b)
        v = d.get("veri") or {}
        metinler = {"kapali": "Kapalı. Açarsan hiçbir yayıncı canlı değilken eski yayınları kendiliğinden tarar.",
                    "bosta": "Açık · yayıncı yok, birazdan başlar.",
                    "taraniyor": f"Taranıyor: {B.gosterim_adi(d.get('yayinci') or '')} · {d.get('baslik') or 'yayın'} · parça {int(d.get('parca') or 0)}/{int(d.get('toplam_parca') or 0)} ({ {'ses': 'ses', 'degerlendirme': 'değerlendirme', 'kesit': 'kesit'}.get(d.get('asama') or '', 'ses') })",
                    "duraklatildi_canli": "Canlı yayın var, beklemede. Yayın bitince devam eder.",
                    "limit": "Günlük tarama sınırına ulaştı. Yarın devam eder.",
                    "bekliyor_engel": "Kick engeli nedeniyle bekliyor. Biraz sonra kendiliğinden devam eder.",
                    "duraklatildi": "Elle durduruldu."}
        self.bosta_metin.setText(metinler.get(durum, d.get("mesaj") or "Durum okunuyor…"))
        chip = {"kapali": ("Kapalı", T.YAZI2, T.rgba(T.YAZI3, .18)), "taraniyor": ("Taranıyor", T.BILGI, T.BILGI_SOLUK), "limit": ("Sınır doldu", T.UYARI, T.UYARI_SOLUK),
                "bekliyor_engel": ("Bekliyor", T.UYARI, T.UYARI_SOLUK), "duraklatildi": ("Durdu", T.UYARI, T.UYARI_SOLUK), "duraklatildi_canli": ("Beklemede", T.BILGI, T.BILGI_SOLUK)}.get(durum, ("Açık", T.CANLI, T.CANLI_SOLUK))
        self.bosta_chip.setText(chip[0]); self.bosta_chip.setStyleSheet(f"background:{chip[2]}; color:{chip[1]}; border-radius:11px; padding:2px 10px; font-size:12px; font-weight:600;")
        if durum == "limit": eylem("Sınırı değiştir", self._siniri_degistir)
        if durum == "duraklatildi": eylem("Devam", lambda: self._elle(False))
        elif durum == "taraniyor": eylem("Durdur", lambda: self._elle(True))
        k = d.get("kibar") or {}
        if int(k.get("ardisik_engel") or 0) >= 3: eylem("Devam ettir", self._engel_devam)
        tp = float(d.get("toplam_parca") or 0); self.bosta_ilerleme.setVisible(durum == "taraniyor" and tp > 0); self.bosta_ilerleme.ata(100 * float(d.get("parca") or 0) / tp if tp else 0, T.BILGI)
        mb = float(v.get("tarama_mb") or 0); sin = float(v.get("sinir_mb") or 0)
        self.veri_et.setText(f"Bugün tarama {_mb(mb)} MB / {_sinir_metni(sin)}"); self.veri_cubuk.setVisible(sin > 0)
        self.veri_cubuk.ata(100 * mb / sin if sin else 0, T.HATA_CERCEVE if sin and mb >= sin else (T.UYARI if sin and mb >= .8 * sin else T.MARKA))
        canli = self._canli_var(); self.simdi.setEnabled(not canli and durum not in ("taraniyor", "limit")); self.simdi.setToolTip("Canlı yayın varken taranmaz" if canli else "")
        self.simdi_not.setText("Canlı yayın varken taranmaz." if canli else ""); self.simdi_not.setVisible(canli)

    def _bosta_degistir(self):
        acik = self.anahtar.isChecked(); self.anahtar.setEnabled(False)
        def bitti(*_):
            if shiboken6.isValid(self): self.anahtar.setEnabled(True); self._yokla()
        def hata(e):
            if shiboken6.isValid(self): self.anahtar.setEnabled(True); self.anahtar.blockSignals(True); self.anahtar.setChecked(not acik); self.anahtar.blockSignals(False); self.pencere.toast("hata", "Boşta tarama değiştirilemedi", hata_metni(e))
        arka_plan(self.hz.bosta_ac, acik, ok=bitti, hata=hata)

    def _elle(self, dur):
        arka_plan(self.hz.bosta_ayar, elle_duraklat=bool(dur), ok=lambda _: self._yokla(), hata=lambda e: self.pencere.toast("hata", "İşlem yapılamadı", hata_metni(e)))

    def _engel_devam(self):
        arka_plan(self.hz.indir_surdur, ok=lambda _: self._yokla(), hata=lambda e: self.pencere.toast("hata", "İndirmeler devam ettirilemedi", hata_metni(e)))

    def _simdi_tara(self):
        def ok(r):
            if shiboken6.isValid(self): self.pencere.toast("basari" if r else "bilgi", "Tarama başlatıldı" if r else "Şu an taranamaz", "" if r else "Canlı yayın, kesit indirmesi ya da günlük sınır nedeniyle bekliyor olabilir."); self._yokla()
        arka_plan(self.hz.tarama_simdi, ok=ok, hata=lambda e: self.pencere.toast("hata", "Tarama başlatılamadı", hata_metni(e)))

    def _siniri_degistir(self):
        try: self.pencere.gezin("ayarlar", bolum="gecmis")  # Ayarlar v3 bölüm kimliği: "gecmis"
        except Exception: self.pencere.gezin("ayarlar")

    # ------------------------------------------------------------ indirme kuyruğu
    NEDEN = {"kesit_oncelik": "Önce kesitler iniyor, sıranı bekliyor", "engel_bekle": "Kick bir süre yavaşlamamızı istedi; 30 dk sonra denenecek",
             "saatlik": "Saatlik sınıra ulaşıldı", "engel3": "Üst üste engel geldi, indirmeler durdu."}

    def _is_basligi(self, j):
        ad = B.gosterim_adi(j.get("yayinci") or "")
        if j.get("bas_sn") is not None and j.get("bit_sn") is not None: return f"{ad} · {DG_saat(j['bas_sn'])}–{DG_saat(j['bit_sn'])}"
        return f"{ad} · tam yayın" + (f" · {j['baslik']}" if j.get("baslik") and j.get("baslik") != "Yayın kaydı" else "")

    def _indirmeleri_yaz(self):
        isler = [j for j in self._kuyruk if j.get("durum") != "iptal" and j.get("id") not in self._iptal_edilen]
        self.indir_sayi.setText(str(len(isler))); self._temizle(self.indir_govde)
        if not isler:
            self.indir_govde.addWidget(self._bos_satir("download", "Henüz indirme yok. Bir yayının yanındaki 'Tamamını indir' ya da 'Aralık seç…'e bas.")); return
        dar = (self.k_indir.width() or 800) < 480
        for j in isler[:20]:
            durum = j.get("durum"); ton = {"kuyrukta": "gri", "iniyor": "bilgi", "hazir": "canli", "hata": "hata"}.get(durum, "gri")
            ad = {"kuyrukta": "Kuyrukta", "iniyor": "İniyor", "hazir": "Hazır", "hata": "Hata"}.get(durum, durum)
            alt = self.NEDEN.get(j.get("neden") or "", "")
            if durum == "iniyor": alt = f"%{int(j.get('yuzde') or 0)} · {B.sayi((j.get('hiz_bps') or 0) / 1e6, 1)} MB/sn" + (f" · {j['kalite']}" if j.get("kalite") else "")
            elif durum == "hata": alt = "İndirilemedi: " + (str(j.get("hata") or "Kick yanıt vermedi; biraz sonra tekrar denenecek."))
            elif durum == "hazir": alt = "İndirildi" + (f" · {j['kalite']}" if j.get("kalite") else "")
            ey = []
            if durum in ("kuyrukta", "iniyor"): ey.append(("İptal et", lambda jid=j["id"]: self._iptal(jid), "ikincil"))
            if j.get("neden") == "engel3": ey.append(("Devam ettir", self._engel_devam, "birincil"))
            if durum == "hazir" and j.get("hedef"): ey.append(("Klasörü aç", lambda h=j["hedef"]: self._klasor_ac(h), "ikincil"))
            satir = KuyrukSatiri("download", self._is_basligi(j), (ad, ton), j.get("yuzde") if durum == "iniyor" else None, alt, ey); satir.dar_ata(dar); self.indir_govde.addWidget(satir)

    def _bos_satir(self, ik, metin):
        w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(4, 4, 4, 4); h.setSpacing(10); i = QLabel(); i.setPixmap(piksel(ik, 20, T.YAZI3)); i.setFixedSize(20, 20); h.addWidget(i, 0, Qt.AlignTop)
        t = QLabel(metin); t.setWordWrap(True); t.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2};"); h.addWidget(t, 1); return w

    def _iptal(self, jid):
        self._iptal_edilen.add(jid); self._indirmeleri_yaz()
        arka_plan(self.hz.indir_iptal, jid, ok=lambda _: self._yokla(), hata=lambda e: (self._iptal_edilen.discard(jid), self.pencere.toast("hata", "İptal edilemedi", hata_metni(e))))

    def _klasor_ac(self, hedef):
        try:
            from pathlib import Path
            from olayani import sistem
            sistem.klasoru_ac(Path(hedef).parent if Path(hedef).is_file() else hedef)
        except Exception as e: self.pencere.toast("hata", "Klasör açılamadı", hata_metni(e))

    # ------------------------------------------------------------ canlı kayıt
    def _kalite_degisti(self, i):
        kod = self.kalite.itemData(i)
        if kod == self._kayit_ayar.get("kalite") or self._kalite_kuruluyor: return
        arka_plan(self.hz.kayit_kalite_yaz, kod, ok=lambda _: self.pencere.toast("basari", "Kayıt kalitesi kaydedildi", self.kalite.currentText()),
                  hata=lambda e: self.pencere.toast("hata", "Kalite kaydedilemedi", hata_metni(e)))
    _kalite_kuruluyor = False

    def _kayit_satirlari_yaz(self):
        if not self._kayit_acik: return
        ay = self._kayit_ayar or {}; self._kalite_kuruluyor = True
        i = self.kalite.findData(ay.get("kalite") or "en_yuksek"); self.kalite.setCurrentIndex(max(0, i)); self._kalite_kuruluyor = False
        try: gb = self.hz.disk_bos_gb()
        except Exception: gb = None
        self.disk_et.setText(f"Diskte boş yer: {gb:.0f} GB (5 GB'ın altına inerse kayıt durur)." if gb else "Boş yer 5 GB'ın altına inerse kayıt kendiliğinden durur.")
        self._temizle(self.kayit_satirlar)
        for slug in (self.depo.yayincilar or []):
            d = self._kayit.get(slug) or {}; acik = bool((ay.get("yayincilar") or {}).get(slug))
            r = QFrame(); r.setObjectName("KayitSatir"); r.setStyleSheet(f"QFrame#KayitSatir{{background:{T.KART}; border:1px solid {T.CIZGI}; border-radius:{T.R_GIRIS}px;}}")
            h = QHBoxLayout(r); h.setContentsMargins(12, 8, 12, 8); h.setSpacing(10)
            n = etiket(B.gosterim_adi(slug), "govde_k"); n.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred); n.setMinimumWidth(60); h.addWidget(n, 1)
            durum = d.get("durum"); mt = None
            if durum == "kaydediyor": mt = (f"Kaydediyor {DG.vod_suresi(d.get('toplam_sure'))} · {DG.boyut_metni(d.get('toplam_bayt'))}", "canli")
            elif durum in KAYIT_DURUM: mt = KAYIT_DURUM[durum]
            if mt:
                from ..ortak.bilesenler2 import _TON
                zm, cr, yz = _TON.get(mt[1], _TON["gri"]); c = QLabel(mt[0]); c.setStyleSheet(f"background:{zm}; border:1px solid {cr}; color:{yz}; border-radius:12px; padding:2px 10px; font-size:12px; font-weight:600;"); h.addWidget(c)
            a = Anahtar(acik); a.setAccessibleName(f"{B.gosterim_adi(slug)} canlı kayıt"); a.clicked.connect(lambda _=False, s=slug, an=a: self._kayit_degistir(s, an)); h.addWidget(a)
            self.kayit_satirlar.addWidget(r)
            if durum == "kurtarildi":
                np_ = len(d.get("parcalar") or []); self.kayit_satirlar.addWidget(self._bos_satir("check-circle-2", f"Yarım kalan kayıt kurtarıldı ({np_} parça birleştirildi)."))
                if slug not in self._kurtarildi_bildirildi:
                    self._kurtarildi_bildirildi.add(slug); self.pencere.toast("basari", "Yarım kalan kayıt kurtarıldı", f"{B.gosterim_adi(slug)} kaydı {np_} parça halinde birleştirildi.")

    def _kayit_degistir(self, slug, anahtar):
        acik = anahtar.isChecked()
        if acik and not Onay.sor(self, "Canlı kayıt açılsın mı?", f"{B.gosterim_adi(slug)} yayına başlayınca kayıt kendiliğinden başlayacak. Bu çok veri ve disk kullanır. Açılsın mı?", "Vazgeç", "Aç"):
            anahtar.setChecked(False); return
        def ok(_):
            if shiboken6.isValid(self): self._yokla()
        def hata(e):
            if shiboken6.isValid(self): anahtar.setChecked(not acik); self.pencere.toast("hata", "Canlı kayıt değiştirilemedi", hata_metni(e))
        arka_plan(self.hz.kayit_ayar, slug, acik, ok=ok, hata=hata)


def DG_saat(sn):
    sn = int(sn or 0); return f"{sn // 3600}:{(sn % 3600) // 60:02d}:{sn % 60:02d}"
