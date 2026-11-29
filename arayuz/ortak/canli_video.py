"""Canlı video: libmpv render API + QOpenGLWidget (Wayland/X11), Win32'te native HWND.
CanliVideo   : 360p30 canlı akış kutusu; ses varsayılan KAPALI; hata/durumlar sessiz ve küçük.
EslemeSeridi : "Görüntü canlıdan 6 sn geride · chat eşitlendi" şeridi.
Kurallar: mpv yalnız detay açık + pencere görünürken VAR; gizlenince/çıkınca/küçülünce TAMAMEN serbest bırakılır (bellek, veri).
Ağ (adres alma) arka plan işçisinde; UI iş parçacığında yalnız yerel hesap (onizleme_konum) çalışır."""
import ctypes
import logging
import os
import time
from pathlib import Path
import shiboken6

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QOpenGLContext, QPainter, QPixmap
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSlider, QVBoxLayout, QWidget, QPushButton, QComboBox

from . import tema as T
from . import bicim as B
from .bilesenler import Dugme, Rozet, etiket
from .calisanlar import arka_plan, hata_metni
from .ikon import ikon, piksel
from .avatar_gorsel import avatar_oku, avatar_sahne

log = logging.getLogger("olayani.arayuz.canli_video")

# Bu modül tek başına içe aktarılsa da paketlenmiş Windows libmpv'si bulunabilsin.
_MPV_DLL_DIR = None
if os.name == "nt":
    _mpv_dll = Path(__file__).resolve().parents[2] / "paket" / "mpv-dev"
    if (_mpv_dll / "libmpv-2.dll").is_file():
        os.environ["PATH"] = str(_mpv_dll) + os.pathsep + os.environ.get("PATH", "")
        _MPV_DLL_DIR = os.add_dll_directory(str(_mpv_dll))

try:                                   # ÖNEMLİ: libmpv (sistem libav) Qt Multimedia'nın FFmpeg'inden ÖNCE yüklenmeli; yoksa libavutil
    import mpv as _mpv_onyukle         # sembolleri çakışır ve mpv "undefined symbol: av_gain_map_params_validate" ile açılmaz.
except Exception:                      # noqa — python-mpv/libmpv yok: video "kapalı" davranır
    _mpv_onyukle = None

try:
    from olayani.onizleme import metni_temizle as _tem_, url_izinli as _url_izinli
except Exception:                      # noqa — servis sürümü eskiyse: kendi katı kuralımız
    import re as _re
    def _tem_(s, en_fazla=140):
        s = _re.sub(r"(?i)(token|jwt|sig|signature|key)=[^&\s]+|eyJ[A-Za-z0-9_-]{8,}(\.[A-Za-z0-9_-]+)*|\b[A-Za-z0-9_-]{40,}\b", "<gizli>", _re.sub(r"[A-Za-z][A-Za-z0-9+.-]*://\S+", "<url>", str(s)))
        return " ".join(s.split())[:en_fazla]
    def _url_izinli(url): return str(url).startswith("https://")

_PROJE = Path(__file__).resolve().parents[2]
ONAR_KOMUTU = (f'"{_PROJE / ".venv/Scripts/python.exe"}" "{_PROJE / "kur.py"}" --onar'
               if os.name == "nt" else ".venv/bin/python kur.py --onar")
def _tem(s): return _tem_(s)

ATLAMA_ARALIK_SN = 60          # iki canlıya-atlama arası en az
GERIDE_ATLA_SN = 60            # tasarım: bu kadar geride kalırsa atla (servis 'atla' demese bile)
TEKRAR_SN = (10, 20, 40, 60)   # bağlantı hatasında yeniden deneme aralıkları
UZUN_SURDU_SN = 10
VAZGEC_SN = 30                 # ilk kare bu sürede gelmezse bağlantı hatası

_SES = {"acik": False, "kanal": None, "ses": 70}     # oturum boyunca kalır; yayıncı değişince kapanır


# ============================================================================ GL ekranı
class _Ekran(QOpenGLWidget):
    """mpv'nin çizim yüzeyi. mpv/render bağlamı yalnız burada yaratılır ve burada serbest bırakılır."""
    _guncelle_s = Signal()
    ilk_kare = Signal()
    ctx_hazir = Signal()         # render bağlamı kuruldu: artık loadfile edilebilir (mpv bağlamsız oynatmaz)
    ctx_hata = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.mpv = None; self.ctx = None; self._cizildi = False; self._gl_hata = False
        self._get_proc = None
        self._guncelle_s.connect(self.update)       # mpv iş parçacığından gelir -> kuyruklu

    def mpv_ata(self, m):
        self.mpv = m; self._cizildi = False; self.update()

    def initializeGL(self):
        pass

    def _ctx_kur(self):
        import mpv as _mpv
        def proc(_, ad):
            c = QOpenGLContext.currentContext()
            if c is None: return 0
            a = c.getProcAddress(ad.decode() if isinstance(ad, bytes) else ad)
            return ctypes.cast(int(a), ctypes.c_void_p).value if a else 0
        self._get_proc = _mpv.MpvGlGetProcAddressFn(proc)       # yaşasın diye saklanır
        self.ctx = _mpv.MpvRenderContext(self.mpv, "opengl", opengl_init_params={"get_proc_address": self._get_proc})
        self.ctx.update_cb = lambda: self._guncelle_s.emit()

    def paintGL(self):
        if self.mpv is not None and self.ctx is None and not self._gl_hata:
            try: self._ctx_kur(); self.ctx_hazir.emit()
            except Exception as e:      # noqa — GL yok: sessizce hata durumuna geçer
                self._gl_hata = True; log.warning("libmpv render bağlamı kurulamadı: %s", _tem(e)); self.ctx_hata.emit(_tem(e))
        if self.ctx is None:
            f = self.context().functions(); f.glClearColor(0, 0, 0, 1); f.glClear(0x4000); return
        try:
            self.ctx.update()
            r = self.devicePixelRatioF()
            self.ctx.render(opengl_fbo={"w": int(self.width() * r), "h": int(self.height() * r), "fbo": self.defaultFramebufferObject()}, flip_y=True)
            if not self._cizildi: self._cizildi = True; self.ilk_kare.emit()
        except Exception as e:      # noqa
            log.info("render hatası: %s", _tem(e))

    def birak(self):
        """Render bağlamını ve mpv'yi TAMAMEN serbest bırakır (RSS geri döner)."""
        m, c = self.mpv, self.ctx; self.mpv = None; self.ctx = None; self._cizildi = False; self._get_proc = None
        if c is not None:
            try:
                c.update_cb = None
                if shiboken6.isValid(self) and self.context() is not None:
                    self.makeCurrent()
                    try: c.free()
                    finally: self.doneCurrent()
                else: c.free()
            except Exception as e:      # noqa
                log.info("render bağlamı kapatılamadı: %s", _tem(e))
        if m is not None:
            try: m.terminate()
            except Exception as e:      # noqa
                log.info("mpv kapatılamadı: %s", _tem(e))
        if shiboken6.isValid(self): self.update()


class _WindowsEkran(QWidget):
    """Win32'te mpv'yi kendi HWND'sine D3D11 ile gömer; QOpenGLWidget/Qt D3D11 karışımını kullanmaz."""
    ilk_kare = Signal()
    ctx_hazir = Signal()
    ctx_hata = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DontCreateNativeAncestors, True)
        self.setAttribute(Qt.WA_NativeWindow, True)
        self.mpv = None

    def mpv_ata(self, m):
        self.mpv = m
        QTimer.singleShot(0, self.ctx_hazir.emit)

    def birak(self):
        m, self.mpv = self.mpv, None
        if m is not None:
            try: m.terminate()
            except Exception as e: log.info("mpv kapatılamadı: %s", _tem(e))


# ============================================================================ kaplama (durum paneli)
class _Panel(QWidget):
    """Video kutusunun ortasında sessiz durum metni (+ isteğe bağlı düğme). Çevrimdışıda soluk kapak arkada."""
    dugme_basildi = Signal()
    dugme2_basildi = Signal()

    def __init__(self, parent=None):
        super().__init__(parent); self._kapak = None; self._eylem = None; self._av = None
        v = QVBoxLayout(self); v.setAlignment(Qt.AlignCenter); v.setSpacing(8); v.setContentsMargins(24, 12, 24, 12)
        self.ik = QLabel(); self.ik.setAlignment(Qt.AlignCenter); self.ik.setStyleSheet("background:transparent;"); v.addWidget(self.ik)
        self.yaz = QLabel(); self.yaz.setAlignment(Qt.AlignCenter); self.yaz.setWordWrap(True); self.yaz.setMinimumWidth(220)
        self.yaz.setStyleSheet(f"color:{T.YAZI2}; background:transparent; {T.tip_qss('kucuk')}"); v.addWidget(self.yaz)
        self.dugme = Dugme("", "ikincil", None, 36); self.dugme.clicked.connect(self.dugme_basildi); v.addWidget(self.dugme, 0, Qt.AlignCenter); self.dugme.hide()
        self.dugme2 = Dugme("", "hayalet", None, 36); self.dugme2.clicked.connect(self.dugme2_basildi); v.addWidget(self.dugme2, 0, Qt.AlignCenter); self.dugme2.hide()
        self.hide()

    def goster(self, ikon_adi, metin, dugme=None, boyut=20, yukleniyor=False, dugme2=None):
        self.ik.setVisible(bool(ikon_adi))
        if ikon_adi: self.ik.setPixmap(piksel(ikon_adi, boyut, T.YAZI2))
        self.yaz.setText(metin); self.dugme.setVisible(bool(dugme))
        if dugme: self.dugme.metin_ata(dugme)
        self.dugme2.setVisible(bool(dugme2))
        if dugme2: self.dugme2.metin_ata(dugme2)
        self._yukleniyor = yukleniyor; self.show(); self.raise_(); self.update()

    def kapak_ata(self, pm): self._kapak = pm; self._av = None; self.update()
    def avatar_ata(self, av): self._av = av; self._kapak = None; self.update()

    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor(T.KART))
        if self._av is not None:
            sh = avatar_sahne(self._av, self.width(), self.height(), 0.36)
            if sh is not None: p.drawPixmap(0, 0, sh)
        elif self._kapak is not None and not self._kapak.isNull():
            s = self._kapak.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            p.setOpacity(.5); p.drawPixmap((self.width() - s.width()) // 2, (self.height() - s.height()) // 2, s); p.setOpacity(1)
            p.fillRect(self.rect(), QColor(11, 14, 17, 110))
        p.end()


# ============================================================================ CanliVideo
class CanliVideo(QWidget):
    durum_degisti = Signal(str)          # yok | baglaniyor | oynuyor | hata | kapali | cevrimdisi | durdu
    geride_degisti = Signal(object)      # float sn | None (geçersiz: gösterme)
    kayma_degisti = Signal(float)        # chat kayması (sn)
    atladi = Signal()
    ayarlara_git = Signal()
    tam_ekran_istendi = Signal()         # tam ekran düğmesi (TamEkran sayfada kurulur: ortak/tam_ekran.py)

    def __init__(self, depo, kopru, parent=None):
        super().__init__(parent)
        self.depo = depo; self.sv = depo.sv; self.kopru = kopru
        self.kanal = ""; self._istek = False; self._tok = 0; self._adres = None; self._alinan = False
        self._baglan_t = 0.0; self._son_tp = None; self._son_tp_t = 0.0; self._pdt = None; self._pdt_t = 0.0
        self._hata_n = 0; self._son_atlama = 0.0; self._atlaniyor = False; self._yok_gor = False
        self._gecici_acik = False; self.chat_zamani_kaynagi = None; self.hizali_chat = False
        self.kalite = 720; self.duraklatildi = False
        self.setStyleSheet(f"background:{T.KART};")
        self.ekran = None            # QOpenGLWidget yalnız video gerçekten açılırken yaratılır (bellek; GL'siz ortamda uyarı yok)
        self.panel = _Panel(self); self.panel.dugme_basildi.connect(self._panel_dugme); self.panel.dugme2_basildi.connect(self.ayarlara_git)
        self.rozet = Rozet("Canlı", "canli", self); self.rozet.hide()
        self.oynat_d = QPushButton(self); self.oynat_d.setFixedSize(36, 36); self.oynat_d.setCursor(Qt.PointingHandCursor)
        self.oynat_d.setStyleSheet(f"QPushButton{{background:{T.PERDE_RGBA};border:none;border-radius:18px;}} QPushButton:hover{{background:rgba(0,0,0,210);}}")
        self.oynat_d.setToolTip("Duraklat"); self.oynat_d.setAccessibleName("Videoyu duraklat"); self.oynat_d.setIcon(ikon("pause", 18, T.YAZI)); self.oynat_d.clicked.connect(self._duraklat_degistir); self.oynat_d.hide()
        self.kalite_k = QComboBox(self); self.kalite_k.addItem("1080p", 1080); self.kalite_k.addItem("720p", 720)
        self.kalite_k.setFixedSize(76, 32); self.kalite_k.setStyleSheet(f"QComboBox{{background:{T.PERDE_RGBA};color:{T.YAZI};border:0;border-radius:8px;padding:4px;}} QComboBox QAbstractItemView{{background:{T.KART};color:{T.YAZI};selection-background-color:{T.SARI};}}")
        self.kalite_k.setToolTip("Video kalitesi"); self.kalite_k.currentIndexChanged.connect(self._kalite_degisti); self.kalite_k.hide()
        self.ses_d = QPushButton(self); self.ses_d.setFixedSize(36, 36); self.ses_d.setCursor(Qt.PointingHandCursor); self.ses_d.setFocusPolicy(Qt.TabFocus)
        self.ses_d.setStyleSheet(f"QPushButton{{background:{T.PERDE_RGBA}; border:none; border-radius:18px;}} QPushButton:hover{{background:rgba(0,0,0,210);}}"
                                 f"QPushButton:focus{{border:2px solid {T.SARI};}}")
        self.ses_d.clicked.connect(self._ses_degistir)
        self.tam_d = QPushButton(self); self.tam_d.setFixedSize(36, 36); self.tam_d.setCursor(Qt.PointingHandCursor); self.tam_d.setFocusPolicy(Qt.TabFocus)
        self.tam_d.setStyleSheet(self.ses_d.styleSheet()); self.tam_d.setIcon(ikon("maximize-2", 20, T.YAZI)); self.tam_d.setIconSize(QSize(20, 20))
        self.tam_d.setToolTip("Tam ekran (çift tık)"); self.tam_d.setAccessibleName("Tam ekran"); self.tam_d.hide()
        self.tam_d.clicked.connect(lambda: self.tam_ekran_istendi.emit())
        self.ses_k = QSlider(Qt.Horizontal, self); self.ses_k.setRange(0, 100); self.ses_k.setFixedSize(72, 20); self.ses_k.setValue(_SES["ses"])
        self.ses_k.valueChanged.connect(self._ses_duzey); self.ses_k.hide()
        self.ipucu = QLabel("", self); self.ipucu.setAlignment(Qt.AlignCenter); self.ipucu.hide()
        self.ipucu.setStyleSheet(f"background:{T.PERDE_RGBA}; color:{T.YAZI}; border-radius:14px; padding:0 14px; {T.tip_qss('kucuk')} font-weight:600;")
        self.ipucu.setFixedHeight(28)
        self._ipucu_t = QTimer(self); self._ipucu_t.setSingleShot(True); self._ipucu_t.timeout.connect(self.ipucu.hide)
        self.t = QTimer(self); self.t.setInterval(1000); self.t.timeout.connect(self._tik)
        self._tekrar_t = QTimer(self); self._tekrar_t.setSingleShot(True); self._tekrar_t.timeout.connect(self._dene)
        self._ses_yaz()
        if os.name == "nt":
            # Native mpv HWND'sinin üstünde denetimlerin z-sırasını koru.
            for w in (self.panel, self.rozet, self.oynat_d, self.kalite_k, self.ses_d,
                      self.tam_d, self.ses_k, self.ipucu):
                w.setAttribute(Qt.WA_NativeWindow, True)
        kopru.gorunur_degisti.connect(self._gorunur)
        kopru.adres_degisti.connect(self._adres_tazelendi)
        kopru.durum_degisti.connect(self._servis_durum)
        kopru.ayar_degisti.connect(lambda *_: self._dene())
        kopru.sinir_doldu.connect(lambda: self._dene())
        kopru.bekci_degisti.connect(self._bekci_degisti)

    # ------------------------------------------------------------ yerleşim
    def resizeEvent(self, e):
        super().resizeEvent(e); r = self.rect()
        if self.ekran is not None: self.ekran.setGeometry(r)
        self.panel.setGeometry(r)
        self.rozet.move(12, 12); self.ses_d.move(self.width() - 48, 12); self.tam_d.move(self.width() - 48 - 8 - 36, 12)
        self.kalite_k.move(self.width() - 48 - 8 - 36 - 8 - 76, 14); self.oynat_d.move(12, self.height() - 48)
        self.ses_k.move(self.width() - 48 - 8 - 36 - 8 - 72, 20)
        self.ipucu.adjustSize(); self.ipucu.move((self.width() - self.ipucu.width()) // 2, self.height() - 28 - 16)
        for w in (self.panel, self.rozet, self.ses_d, self.tam_d, self.ses_k, self.ipucu, self.oynat_d, self.kalite_k): w.raise_()

    def hideEvent(self, e):
        super().hideEvent(e)
        if self._istek: self._durdur()              # görünmezken bağlantı tutulmaz
    def showEvent(self, e):
        super().showEvent(e)
        if self._istek: QTimer.singleShot(0, self._dene)

    # ------------------------------------------------------------ dış API
    def ac(self, kanal):
        """Yayıncı Detay açıldı: video başlar (izin/durum uygunsa). Yayıncı değişince ses yine kapalı başlar."""
        if kanal != self.kanal:
            m = self._m()
            if m is None:
                self._durdur()
            else:
                # Yayıncılar arasında geçerken native MPV/ HWND'yi kapatıp hemen
                # yeniden yaratmak hızlı gezinmede libmpv'nin kapanış iş parçacığıyla
                # çakışabiliyor. Aynı oynatıcıyı tutup yeni URL gelince loadfile yap.
                self._tok += 1; self._tekrar_t.stop(); self._aliniyor = False
                self._atlaniyor = False; self._alinan = False
                self._pdt = None; self._son_tp = None
                self.oynat_d.hide(); self.kalite_k.hide()
                try: m.pause = True
                except Exception: pass
            self.kanal = kanal; self._hata_n = 0; self._gecici_acik = False
            if _SES["kanal"] != kanal: _SES.update(acik=False, kanal=kanal)
            self._ses_yaz()
            self._istek = True
            if m is not None:
                ay = self.kopru.ayar
                durum = self._durum_metni()
                yeniden_kullan = (self._izinli() and self.depo.canli_mi(kanal)
                                  and not ay.get("kapali") and ay.get("detay_video", True)
                                  and durum not in ("kapali", "detay_kapali", "sinir_doldu", "cevrimdisi"))
                if not yeniden_kullan:
                    self._durdur(); self._dene(); return
                self._baglaniyor(); self._kanal_adresi_iste(kanal)
                return
        self._istek = True; self._dene()

    def kapat(self):
        """Detaydan çıkıldı: video TAMAMEN durur ve serbest kalır."""
        self._istek = False; self._gecici_acik = False; self._tekrar_t.stop(); self._durdur(); self.panel.hide(); self.rozet.hide()
        self._ip_gizle()

    def gecici_ac(self):
        """[Videoyu aç] (yalnız bu sayfa gösterimi için)."""
        self._gecici_acik = True; self._dene()

    def oynuyor_mu(self): return self._m() is not None and self._alinan

    def pdt_simdi(self):
        """Videonun şu an oynattığı Kick zamanı (unix sn) ya da None (eşleme geçersiz/video yok). 100 ms hassasiyetle ilerler."""
        if self._pdt is None or time.monotonic() - self._pdt_t > 4.0: return None
        return self._pdt + (time.monotonic() - self._pdt_t)

    def video_var_mi(self): return self._m() is not None

    # ------------------------------------------------------------ başlatma
    def _m(self): return self.ekran.mpv if self.ekran is not None else None
    def _durum_metni(self): return self.kopru.durum(self.kanal).get("durum", "")

    def _izinli(self):
        return self._istek and self.kopru.aktif and self.kopru.var_mi and self.kopru.gorunur and self.isVisible() and bool(self.kanal)

    def _bekci_degisti(self, durdu, d=None):
        if not self._istek: return
        self._dene()

    def _bekci_goster(self):
        """Bellek bekçisi önizlemeyi durdurdu: mpv + GL kaynağı TAMAMEN bırakılır, yeniden bağlanma denemesi yok."""
        self._tekrar_t.stop(); self._durdur(); self.panel.kapak_ata(None)
        self.panel.goster("gauge", "Bellek sınırı aşıldı, önizleme durduruldu", None, 32); self._eylem = None
        self.rozet.hide(); self.ses_d.hide(); self.tam_d.hide(); self.ses_k.hide(); self.durum_degisti.emit("kapali")

    def _dene(self):
        if not self._istek or not self.kanal: return
        if self.kopru.bekci.get("durdu"): self._bekci_goster(); return
        if _mpv_onyukle is None: self._mpv_eksik(); return
        if not self.kopru.aktif or not self.kopru.var_mi:
            if not self.depo.canli_mi(self.kanal): self._cevrimdisi_goster(); return        # önizleme pasif olsa da çevrimdışıyken avatar paneli görünür
            self.panel.goster("eye-off", "Önizleme bu çalıştırmada kapalı.", None, 24); self.durum_degisti.emit("kapali"); return
        d = self._durum_metni(); ay = self.kopru.ayar
        canli = self.depo.canli_mi(self.kanal)
        if ay.get("kapali") or d == "kapali":
            self._durdur(); self.panel.kapak_ata(None); self.panel.goster("eye", "Önizleme kapalı", "Ayarlar'dan aç", 48); self._eylem = "ayar"; self.durum_degisti.emit("kapali"); return
        if d == "sinir_doldu":
            self._durdur(); self.panel.kapak_ata(None); self.panel.goster("gauge", "Bugünkü önizleme sınırı doldu.", "Ayarlar'dan değiştir", 32); self._eylem = "ayar"; self.durum_degisti.emit("kapali"); return
        if (not ay.get("detay_video", True) or d == "detay_kapali") and not self._gecici_acik:
            self._durdur(); self.panel.kapak_ata(None); self.panel.goster("eye", "Detay videosu kapalı", "Videoyu aç", 48, dugme2="Ayarlar'dan aç"); self._eylem = "gecici"; self.durum_degisti.emit("kapali"); return
        if (d == "cevrimdisi" or (d == "" and not canli)) and not self.oynuyor_mu():
            self._durdur(); self._cevrimdisi_goster(); return
        if self._m() is not None or getattr(self, "_aliniyor", False) or not self._izinli(): return
        self._baglaniyor()
        tok = self._tok = self._tok + 1; self._aliniyor = True; k = self.kanal
        def ok(a):
            self._aliniyor = False
            if shiboken6.isValid(self) and tok == self._tok and self._istek: self._adres_geldi(a)
        def hata(e):
            self._aliniyor = False
            if shiboken6.isValid(self) and tok == self._tok and self._istek: self._hata(hata_metni(e), _tem(e))
        arka_plan(lambda: self._adres_iste(k), ok=ok, hata=hata)

    def _kanal_adresi_iste(self, kanal):
        """Mevcut MPV oturumunu koruyarak kanalın yeni akış adresini al."""
        tok = self._tok = self._tok + 1; self._aliniyor = True
        def ok(a):
            if shiboken6.isValid(self) and tok == self._tok and self._istek:
                self._aliniyor = False; self._adres_geldi(a)
        def hata(e):
            if shiboken6.isValid(self) and tok == self._tok and self._istek:
                self._aliniyor = False; self._hata(hata_metni(e), _tem(e))
        arka_plan(lambda: self._adres_iste(kanal), ok=ok, hata=hata)

    def _adres_iste(self, k, kalite=None):
        """İş parçacığında. [Videoyu aç] tek seferlik izni varsa zorla=True (servis eskiyse zarifçe düşer)."""
        if self._gecici_acik:
            try: return self.sv.onizleme_adresi(k, zorla=True, kalite=kalite or self.kalite)
            except TypeError: pass
        try: return self.sv.onizleme_adresi(k, kalite=kalite or self.kalite)
        except TypeError: return self.sv.onizleme_adresi(k)

    def _duraklat_degistir(self):
        m = self._m()
        if m is None: return
        self.duraklatildi = not self.duraklatildi
        try: m.pause = self.duraklatildi
        except Exception: return
        self.oynat_d.setIcon(ikon("play" if self.duraklatildi else "pause", 18, T.YAZI))
        self.oynat_d.setToolTip("Devam et" if self.duraklatildi else "Duraklat")
        self.oynat_d.setAccessibleName("Videoyu devam ettir" if self.duraklatildi else "Videoyu duraklat")

    def _kalite_degisti(self, _index):
        yeni = self.kalite_k.currentData()
        if not yeni or yeni == self.kalite: return
        self.kalite = int(yeni)
        if self._m() is None: return
        kanal = self.kanal; tok = self._tok
        self._ip_goster(f"Kalite: {self.kalite}p")
        def ok(a):
            if not (shiboken6.isValid(self) and tok == self._tok and self._m() is not None): return
            if not self._url_ok(a): return
            try:
                self._adres = a; self._m().loadfile(a["url"])
                self._pdt = None; self._son_tp = None; self._son_tp_t = time.monotonic()
                self._m().pause = self.duraklatildi
            except Exception as e: log.info("kalite değişimi başarısız: %s", _tem(e))
        arka_plan(lambda: self._adres_iste(kanal, self.kalite), ok=ok, hata=lambda e: log.info("kalite adresi alınamadı: %s", _tem(e)))

    def _cevrimdisi_goster(self, bitti=False):
        pm = None
        try:
            yi, yb = self.depo.yi(self.kanal), self.depo.yb(self.kanal)
            av = avatar_oku(getattr(yi, "avatar_yol", "") if yi else "")
            yol = (yi.kucuk_resim if yi and yi.kucuk_resim else (yb.thumbnail_yol if yb else None))
            if yol and av is None:
                p = QPixmap(yol); pm = p if not p.isNull() else None
            bitis = yi.son_yayin_bitis if yi and yi.son_yayin_bitis else 0
        except Exception: bitis = 0; av = None
        if av is not None: self.panel.avatar_ata(av)
        else: self.panel.kapak_ata(pm)
        self.panel.goster("radio", "Yayın bitti" if bitti else ("Çevrimdışı · son yayın " + B.goreli(bitis) if bitis else "Çevrimdışı"), None, 20)
        self.rozet.hide(); self.ses_d.hide(); self.tam_d.hide(); self.ses_k.hide(); self.durum_degisti.emit("cevrimdisi"); self.geride_degisti.emit(None)

    def _baglaniyor(self):
        self._baglan_t = time.monotonic(); self._alinan = False; self.panel.kapak_ata(None); self._eylem = None
        self.panel.goster("loader-2", "Bağlanıyor…", None, 20); self.rozet.hide(); self.ses_d.hide(); self.tam_d.hide(); self.ses_k.hide(); self.durum_degisti.emit("baglaniyor")
        if not self.t.isActive(): self.t.start()

    def _adres_geldi(self, a):
        self._adres = a
        self._kalite_secimlerini_ata(a)
        m = self._m()
        if m is not None:
            if not self._url_ok(a):
                self._hata("Görüntü alınamadı.", "izin dışı adres"); return
            try:
                m.loadfile(a["url"]); m.pause = self.duraklatildi
                self._son_tp = None; self._son_tp_t = time.monotonic(); self._baglan_t = time.monotonic()
                return
            except Exception as e:
                self._hata("Görüntü alınamadı. Kendiliğinden yeniden denenecek.", _tem(e)); return
        try: self._mpv_ac(a)
        except Exception as e:      # noqa
            log.warning("mpv açılamadı: %s", _tem(e))
            if isinstance(e, (ImportError, OSError)): self._mpv_eksik()
            else: self._hata("Görüntü alınamadı. Kendiliğinden yeniden denenecek.", _tem(e))

    def _kalite_secimlerini_ata(self, a):
        secenekler = a.get("kaliteler") or [1080, 720]
        self.kalite_k.blockSignals(True)
        try:
            while self.kalite_k.count(): self.kalite_k.removeItem(0)
            for q in secenekler: self.kalite_k.addItem(f"{int(q)}p", int(q))
            i = self.kalite_k.findData(self.kalite)
            if i < 0: i = 0; self.kalite = int(self.kalite_k.itemData(i) or 720)
            self.kalite_k.setCurrentIndex(i)
        finally: self.kalite_k.blockSignals(False)

    def _mpv_ac(self, a):
        import mpv
        sec = dict(a.get("mpv") or {})
        for k in ("audio", "mute"): sec.pop(k, None)
        # Ses kanalını her tıklamada aid=no/auto ile söküp yeniden seçmek Windows'ta
        # libmpv'nin decoder iş parçacığında native çökmeye yol açabiliyor. Kanalı
        # baştan hazır tut; kullanıcı kontrolü yalnız mute özelliğini değiştirsin.
        sec["aid"] = "auto"; sec["mute"] = "yes"; sec.setdefault("hwdec", "no"); sec["osc"] = "no"
        windows = os.name == "nt"
        e = _WindowsEkran(self) if windows else _Ekran(self)
        e.ilk_kare.connect(self._ilk_kare); e.setGeometry(self.rect()); e.show(); e.lower(); self.ekran = e
        if windows:
            # Qt 6, bu Windows kurulumunda D3D11 kompozisyonu kullanıyor ve
            # libmpv'nin QOpenGLWidget render callback'i native access violation üretiyor.
            sec["vo"] = "gpu"; sec["gpu_api"] = "d3d11"; sec["wid"] = str(int(e.winId()))
        else:
            sec["vo"] = "libmpv"
        ayik = os.environ.get("OLAYANI_MPV_LOG")          # hata ayıklama: OLAYANI_MPV_LOG=info
        m = mpv.MPV(log_handler=(lambda l, c, t: log.info("mpv[%s] %s", c, _tem(t))) if ayik else None, loglevel=ayik or "fatal", **{k: str(v) for k, v in sec.items() if str(v) != ""})
        url = a["url"]; tok = self._tok
        if not self._url_ok(a): raise RuntimeError("Adres izinli değil")
        e.ctx_hazir.connect(lambda: self._yukle(tok, url)); e.ctx_hata.connect(lambda t: tok == self._tok and self._hata("Görüntü alınamadı. Kendiliğinden yeniden denenecek.", t))
        e.mpv_ata(m)
        self._son_tp = None; self._son_tp_t = time.monotonic(); self._baglan_t = time.monotonic()
        if _SES["acik"] and _SES["kanal"] == self.kanal: QTimer.singleShot(1500, self._ses_uygula)

    @staticmethod
    def _url_ok(a):
        """loadfile öncesi: yalnız https + izinli alan; sahte modda av://lavfi istisnası."""
        u = str(a.get("url", ""))
        return bool(_url_izinli(u) or (a.get("sahte") and u.startswith("av://lavfi:")))
    def _mpv_eksik(self):
        self._durdur(); self.panel.kapak_ata(None); self._eylem = "kopyala"
        self.panel.goster("alert-triangle", "Canlı video için gereken program eksik. Onarmak için terminalde: " + ONAR_KOMUTU, "Komutu kopyala", 20)
        self.rozet.hide(); self.ses_d.hide(); self.tam_d.hide(); self.ses_k.hide(); self.durum_degisti.emit("hata")
    def _yukle(self, tok, url):
        m = self._m()
        if tok != self._tok or m is None: return
        try:
            m.loadfile(url)
            m.pause = self.duraklatildi
            self.oynat_d.setIcon(ikon("play" if self.duraklatildi else "pause", 18, T.YAZI))
            self.oynat_d.setToolTip("Devam et" if self.duraklatildi else "Duraklat")
        except Exception as ex: self._hata("Görüntü alınamadı. Kendiliğinden yeniden denenecek.", _tem(ex))
        self._son_tp = None; self._son_tp_t = time.monotonic(); self._baglan_t = time.monotonic()
    def _ilk_kare(self): pass       # render bağlamı yaratılınca ilk çizim video değil siyah karedir; gerçek başlangıcı _tik belirler
    def _oynuyor_basla(self):
        if self._m() is None: return
        self._alinan = True; self._hata_n = 0; self.panel.hide(); self.rozet.show(); self.ses_d.show(); self.tam_d.show(); self.ses_k.setVisible(_SES["acik"]); self.oynat_d.show(); self.kalite_k.show()
        # Windows'taki native mpv HWND'si üzerinde tıklanabilir denetimleri öne al.
        for w in (self.rozet, self.oynat_d, self.kalite_k, self.ses_d, self.tam_d, self.ses_k, self.ipucu): w.raise_()
        self._ses_yaz(); self.durum_degisti.emit("oynuyor"); self._hwdec_bildir()

    def _hwdec_bildir(self):
        """Oynatma başlayınca mpv'nin seçtiği donanım çözmeyi servise (log) bir kez bildirir."""
        m = self._m(); f = getattr(self.sv, "onizleme_hwdec_bildir", None)
        if m is None or f is None or getattr(self, "_hw_bildirildi", None) == id(m): return
        self._hw_bildirildi = id(m)
        try: hw = str(m.hwdec_current or "no")
        except Exception: return
        arka_plan(lambda: f(hw), hata=lambda e: None)

    # ------------------------------------------------------------ durdurma / hata
    def _durdur(self):
        self._tok += 1; self._aliniyor = False; self._atlaniyor = False
        self._alinan = False; self._pdt = None; self._son_tp = None
        self.oynat_d.hide(); self.kalite_k.hide()
        if self.ekran is not None:
            e, self.ekran = self.ekran, None
            e.birak(); e.hide(); e.setParent(None); e.deleteLater()
        if not self._istek: self.t.stop()
        self.geride_degisti.emit(None)

    def _hata(self, metin, ayrinti=""):
        log.info("canlı video hatası (%s): %s", self.kanal, ayrinti or metin)
        self._durdur(); self._hata_n += 1
        d = self._durum_metni()
        if d == "cevrimdisi" or (not self.depo.canli_mi(self.kanal) and d != "calisiyor"):
            self._cevrimdisi_goster(); return
        self.panel.kapak_ata(None); self.panel.goster("wifi-off", "Görüntü alınamadı. Kendiliğinden yeniden denenecek.", None, 20)
        self.rozet.hide(); self.ses_d.hide(); self.tam_d.hide(); self.ses_k.hide(); self._eylem = None; self.durum_degisti.emit("hata")
        self._tekrar_t.start(TEKRAR_SN[min(self._hata_n - 1, len(TEKRAR_SN) - 1)] * 1000)

    def _gorunur(self, g):
        if not g: self._durdur(); self.rozet.hide()
        elif self._istek: QTimer.singleShot(0, self._dene)

    def _servis_durum(self, kanal, d):
        if kanal != self.kanal or not self._istek: return
        if d.get("durum") == "cevrimdisi" and self._m() is not None and not self.depo.canli_mi(self.kanal):
            self._durdur(); self._cevrimdisi_goster(bitti=True)
        elif self._m() is None and not self._tekrar_t.isActive(): self._dene()

    def _panel_dugme(self):
        if self._eylem == "ayar": self.ayarlara_git.emit()
        elif self._eylem == "gecici": self.gecici_ac()
        elif self._eylem == "kopyala":
            from PySide6.QtGui import QGuiApplication
            QGuiApplication.clipboard().setText(ONAR_KOMUTU); self.panel.dugme.metin_ata("Kopyalandı")
            QTimer.singleShot(2000, lambda: shiboken6.isValid(self) and self.panel.dugme.metin_ata("Komutu kopyala"))

    # ------------------------------------------------------------ 1 sn'lik döngü: konum, gecikme, atlama
    def _tik(self):
        m = self._m()
        if m is None or self._aliniyor: return
        simdi = time.monotonic()
        try:
            tp = m.time_pos; idle = bool(m.idle_active)
        except Exception:       # noqa — mpv kapanıyor olabilir
            return
        if not self._alinan and tp is not None and not idle: self._oynuyor_basla()
        if not self._alinan:
            gecen = simdi - self._baglan_t
            if gecen > VAZGEC_SN: self._hata("Görüntü alınamadı.", "ilk kare gelmedi"); return
            if gecen > UZUN_SURDU_SN: self.panel.yaz.setText("Biraz uzun sürüyor…")
        if idle and self._alinan:                       # akış bitti (yayın bitti ya da adres süresi doldu): yeniden dene
            log.info("akış bitti (%s): yeniden bağlanılıyor", self.kanal); self._durdur(); self._baglaniyor(); self._tekrar_t.start(1500); return
        if tp is None:
            self._pdt = None; self.geride_degisti.emit(None); return
        if self.duraklatildi:
            self._pdt = None; self.geride_degisti.emit(None); return
        if self._son_tp is None or tp != self._son_tp: self._son_tp, self._son_tp_t = tp, simdi
        elif self._alinan and simdi - self._son_tp_t > 20: self._hata("Görüntü takıldı.", "time-pos ilerlemiyor"); return
        try:
            cz = self.chat_zamani_kaynagi() if self.chat_zamani_kaynagi else None
            r = self.sv.onizleme_konum(self.kanal, float(tp), cz) if (cz and self.hizali_chat) else self.sv.onizleme_konum(self.kanal, float(tp))   # yerel hesap (ağ yok)
        except Exception as e:      # noqa
            log.info("konum hatası: %s", _tem(e)); return
        if not r.get("gecerli"):
            self._pdt = None; self.geride_degisti.emit(None); return    # yanlış sayı gösterme
        self._pdt, self._pdt_t = float(r["oynatilan_pdt"]), simdi
        self.geride_degisti.emit(float(r.get("canli_geride_sn", 0.0))); self.kayma_degisti.emit(float(r.get("chat_kaymasi_sn", 0.0)))
        geride = float(r.get("canli_geride_sn", 0.0))
        if (r.get("atla") or geride > GERIDE_ATLA_SN) and simdi - self._son_atlama > ATLAMA_ARALIK_SN and not self._atlaniyor:
            self._canliya_atla()

    def _canliya_atla(self):
        self._atlaniyor = True; self._son_atlama = time.monotonic(); tok = self._tok; k = self.kanal
        def ok(a):
            self._atlaniyor = False
            if not (shiboken6.isValid(self) and tok == self._tok and self._m() is not None): return
            try:
                if not self._url_ok(a): self._hata("Görüntü alınamadı.", "izin dışı adres"); return
                self._adres = a; self._m().loadfile(a["url"])
                arka_plan(lambda: self.sv.onizleme_canliya_atlandi(k), hata=lambda e: None)
                self._pdt = None; self._son_tp = None; self._son_tp_t = time.monotonic(); self._ip_goster("Canlıya atlandı"); self.atladi.emit()
            except Exception as e: log.info("atlama hatası: %s", _tem(e))      # noqa
        def hata(e):
            self._atlaniyor = False; log.info("atlama adresi alınamadı: %s", _tem(e))
        arka_plan(lambda: self._adres_iste(k), ok=ok, hata=hata)

    def _adres_tazelendi(self, kanal):
        """Adres ~8 dk'da tazelenir. Oynatma sürüyorsa dokunma (kesintisiz); düştüyse yeni adresle devam."""
        if kanal != self.kanal or not self._istek or self._m() is None: return
        tok = self._tok
        def ok(a):
            if not (shiboken6.isValid(self) and tok == self._tok): return
            if not self._url_ok(a): return
            self._adres = a
            m = self._m()
            if m is not None and self._son_tp is not None and time.monotonic() - self._son_tp_t > 4:
                try: m.loadfile(a["url"])
                except Exception: pass      # noqa
        arka_plan(lambda: self._adres_iste(kanal), ok=ok, hata=lambda e: None)

    # ------------------------------------------------------------ ses
    def _ses_degistir(self):
        _SES["acik"] = not _SES["acik"]; _SES["kanal"] = self.kanal; self._ses_uygula(); self._ses_yaz()

    def _ses_duzey(self, v):
        _SES["ses"] = int(v)
        m = self._m()
        if m is not None and _SES["acik"]:
            try: m.volume = int(v)
            except Exception: pass      # noqa

    def _ses_uygula(self):
        m = self._m()
        if m is None: return
        try:
            m.mute = not (_SES["acik"] and _SES["kanal"] == self.kanal)
            if _SES["acik"] and _SES["kanal"] == self.kanal:
                m.volume = _SES["ses"]
        except Exception as e: log.info("ses ayarlanamadı: %s", _tem(e))      # noqa

    def _ses_yaz(self):
        a = _SES["acik"] and _SES["kanal"] == self.kanal
        self.ses_d.setIcon(ikon("volume-2" if a else "volume-off", 20, T.YAZI)); self.ses_d.setIconSize(QSize(20, 20))
        self.ses_d.setToolTip("Sesi kapat" if a else "Sesi aç"); self.ses_d.setAccessibleName("Sesi kapat" if a else "Sesi aç")
        self.ses_k.setVisible(a and self.ses_d.isVisibleTo(self))

    # ------------------------------------------------------------ ipucu
    def _ip_goster(self, m):
        self.ipucu.setText(m); self.ipucu.adjustSize(); self.ipucu.move((self.width() - self.ipucu.width()) // 2, self.height() - 28 - 16)
        self.ipucu.show(); self.ipucu.raise_(); self._ipucu_t.start(2000)
    def _ip_gizle(self): self._ipucu_t.stop(); self.ipucu.hide()


# ============================================================================ eşitleme şeridi
class EslemeSeridi(QWidget):
    """28 px: solda nokta + metin, sağda 'Kesit indiriliyor' notu. Gecikme sayısı yalnız >=2 sn değişince yazılır."""
    def __init__(self, parent=None):
        super().__init__(parent); self.setFixedHeight(28); self._g = None; self._yazilan = None; self._kayma = 0.0; self._kes = False; self._durum = "yok"
        h = QHBoxLayout(self); h.setContentsMargins(12, 0, 12, 0); h.setSpacing(8)
        self.nokta = QLabel(); self.nokta.setFixedSize(6, 6); h.addWidget(self.nokta)
        self.yazi = etiket("", "kucuk", T.YAZI2); h.addWidget(self.yazi, 1)
        self.not_ = etiket("", "kucuk", T.YAZI3); h.addWidget(self.not_)
        self.hide()

    def video_durumu(self, d):
        self._durum = d; self._yaz()
    def geride_ata(self, g):
        if g is None: self._g = None; self._yazilan = None
        else:
            self._g = g
            if self._yazilan is None or abs(g - self._yazilan) >= 2.0: self._yazilan = g
        self._yaz()
    def kayma_ata(self, k): self._kayma = k or 0.0; self._yaz()
    def kesit_ata(self, a): self._kes = bool(a); self._yaz()

    def _yaz(self):
        goster = self._durum == "oynuyor" and (self._yazilan is not None or self._kayma > 3.0 or self._kes)   # konum geçersizse gizli; "Bağlanıyor…" yalnız panelde
        self.setVisible(goster)
        if not goster: self.yazi.setText(""); self.not_.setText(""); return
        uyari = self._durum == "oynuyor" and self._kayma > 3.0
        if uyari: t = "Chat eşitleniyor…"
        elif self._yazilan is not None: t = f"Görüntü canlıdan {int(round(self._yazilan))} sn geride · chat eşitlendi"
        else: t = "Canlı görüntü"
        self.yazi.setText(t); self.yazi.setStyleSheet(f"color:{T.UYARI if uyari else T.YAZI2}; {T.tip_qss('kucuk')}")
        self.nokta.setStyleSheet(f"background:{T.UYARI if uyari else (T.CANLI if self._durum == 'oynuyor' else T.YAZI3)}; border-radius:3px;")
        self.not_.setText("Kesit indiriliyor — önizleme düşük öncelikte" if self._kes else "")
