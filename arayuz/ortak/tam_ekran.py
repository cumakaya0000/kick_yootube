"""Tam ekran yardımcısı (iki oynatıcı için ortak: Yayıncı Detay CanliVideo + Olay Detay QtMultimedia oynatıcısı).

NEDEN VAR: video widget'ı yeniden ebeveynlenip kendi başına showFullScreen() yapılınca Wayland'de native video yüzeyi
(wl_subsurface) ikinci kez rol alır -> "xdg_surface: the surface already has a role assigned wl_subsurface" -> bağlantı ölümcül
hatayla kopar, uygulama kapanır (exit 255). Bu hata Python'dan yakalanamaz; bu yüzden TASARIMLA önlenir:

  * Video widget'ı ASLA yeniden ebeveynlenmez, ASLA kendi başına tam ekrana alınmaz.
  * Bunun yerine ANA PENCERE showFullScreen() olur; video'dan pencereye kadar olan her üst widget'ın video dışındaki kardeşleri
    gizlenir (yan menü, üst çubuk, chat, düğmeler, bantlar...), kenar boşlukları/aralıklar sıfırlanır, boyut sınırları kalkar;
    böylece ekranda yalnız video tam boy kalır. Çıkışta her şey (pencere durumu + geometri, görünürlük, boyut, boşluk) geri gelir.
  * Video aynı widget olarak kaldığı için kaldığı yerden sürer (yeniden oluşturma / yeniden yükleme yok).
  * Her adım try/except içindedir: hata olursa sessizce normal görünüme dönülür ve logs/arayuz_tam_ekran.log'a yazılır.

KULLANIM:
    self.tam = TamEkran(pencere, video_widget, gizlenecekler=lambda: [ekstra widget, ...])   # gizlenecekler isteğe bağlı
    self.tam.cift_tik_baglan()          # video üzerinde çift tık = gir/çık (Esc = çık, pencere._esc bunu çağırır)
    self.tam.ac() / self.tam.kapat() / self.tam.degistir() ; self.tam.aktif (bool) ; sinyal self.tam.degisti(bool)
Video widget'ına tam ekranda `tamEkran` dinamik özelliği (property) True konur; sayfa kodu kendi `setFixedSize`/yerleştirme/`show()`
çağrılarını bu özellik True iken atlamalıdır (örn. Yayıncı Detay `_duzen`, `_chat_yerlestir`).
"""
import logging
import os
import weakref
from pathlib import Path

import shiboken6
from PySide6.QtCore import QEvent, QObject, QTimer, Qt, Signal
from PySide6.QtWidgets import QBoxLayout, QScrollArea, QSizePolicy, QWidget

log = logging.getLogger("olayani.arayuz.tam_ekran")
_BUYUK = 16777215            # QWIDGETSIZE_MAX
_AKTIF = None                # şu an tam ekranda olan TamEkran (zayıf başvuru)


def _log_dosyasi():
    """Hatalar logs/'a da yazılır (bir kez, yalnız ilk hatada)."""
    if getattr(log, "_dosya_hazir", False): return
    log._dosya_hazir = True
    try:
        kok = Path(os.environ.get("OLAYANI_KOK") or Path(__file__).resolve().parents[2])
        (kok / "logs").mkdir(exist_ok=True)
        h = logging.FileHandler(kok / "logs" / "arayuz_tam_ekran.log", encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s")); log.addHandler(h); log.setLevel(logging.INFO)
    except Exception:
        pass


def aktif_olan():
    """Şu an tam ekranda olan TamEkran ya da None."""
    return _AKTIF() if _AKTIF is not None else None


def esc_isle():
    """Esc'e basıldı: tam ekrandaysa çıkar ve True döner (pencere._esc bunu en başta çağırır)."""
    t = aktif_olan()
    if t is not None and t.aktif:
        t.kapat(); return True
    return False


class TamEkran(QObject):
    degisti = Signal(bool)

    def __init__(self, pencere, video, gizlenecekler=None, parent=None):
        super().__init__(parent or video)
        self.pencere = pencere; self.video = video; self.gizlenecekler = gizlenecekler
        self.aktif = False; self._kayit = None; self._filtre = None
        self._cift_tik_t = QTimer(self); self._cift_tik_t.setSingleShot(True); self._cift_tik_t.timeout.connect(self._cift_tik_isle)

    # ------------------------------------------------------------ dış API
    def degistir(self):
        return self.kapat() if self.aktif else self.ac()

    def cift_tik_baglan(self, widget=None):
        """Video (ya da verilen widget) üzerinde çift tık = gir/çık."""
        w = widget or self.video
        self._filtre = w; w.installEventFilter(self)

    def eventFilter(self, o, e):
        # Filtre video widget'ından önce yok edilirken Qt kısa süre eski wrapper'ı
        # iletebilir. C++ nesnesi geçersizse hiçbir metoda dokunma.
        if not shiboken6.isValid(self) or not shiboken6.isValid(o): return False
        if o is self._filtre:
            try:
                if e.type() == QEvent.MouseButtonDblClick and e.button() == Qt.LeftButton:
                    self._cift_tik_t.start(0)      # olay işlenirken düzeni değiştirme; timer QObject ömrüne bağlı
                    return True
            except RuntimeError:
                return False
        return super().eventFilter(o, e)

    def _cift_tik_isle(self):
        if shiboken6.isValid(self) and shiboken6.isValid(self.video):
            self.degistir()

    def ac(self):
        global _AKTIF
        if self.aktif: return True
        try:
            if not (shiboken6.isValid(self.video) and shiboken6.isValid(self.pencere)): return False
            k = self._kayit = {"durum": self.pencere.windowState(), "geo": self.pencere.geometry(), "gizlenen": [], "boyut": [], "yerlesim": [],
                               "kaydirma": [], "esnek": [], "hiza": []}
            self._zinciri_ac(k)
            self.video.setProperty("tamEkran", True); self.aktif = True; _AKTIF = weakref.ref(self)
            self.pencere.showFullScreen()
            self.video.setFocus()
            self.degisti.emit(True)
            return True
        except Exception as ex:      # noqa — sessizce normal görünüme dön
            _log_dosyasi(); log.exception("tam ekrana girilemedi: %s", ex)
            self._geri_al()
            return False

    def kapat(self):
        if not self.aktif and self._kayit is None: return True
        try:
            self._geri_al()
            return True
        except Exception as ex:      # noqa
            _log_dosyasi(); log.exception("tam ekrandan çıkılamadı: %s", ex)
            try: self.pencere.showNormal()
            except Exception: pass
            return False

    # ------------------------------------------------------------ iç
    def _zinciri_ac(self, k):
        """video -> ... -> pencere: her seviyede video yolunda olmayan çocukları gizle, boşlukları sıfırla, sınırları kaldır."""
        zincir = []; w = self.video
        while w is not None and w is not self.pencere:
            zincir.append(w); w = w.parentWidget()
        zincir_kume = set(map(id, zincir)); zincir_kume.add(id(self.pencere))
        ek = []
        try: ek = [x for x in (self.gizlenecekler() if self.gizlenecekler else []) if x is not None and shiboken6.isValid(x)]
        except Exception: ek = []
        for i, a in enumerate(zincir):
            k["boyut"].append((a, a.minimumSize(), a.maximumSize(), a.sizePolicy()))
            if a is not self.video: a.setMaximumSize(_BUYUK, _BUYUK)
            else: a.setMinimumSize(0, 0); a.setMaximumSize(_BUYUK, _BUYUK)
            a.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
            if isinstance(a, QScrollArea): k["kaydirma"].append((a, a.verticalScrollBar().value())); a.verticalScrollBar().setValue(0)
        # pencere + zincirdeki her ata: video yolunda olmayan çocuk widget'ları gizle
        for a in [self.pencere] + zincir[1:]:
            for c in a.children():
                if isinstance(c, QWidget) and id(c) not in zincir_kume and not c.isWindow() and not c.isHidden():
                    k["gizlenen"].append(c); c.hide()
        for x in ek:
            if not x.isHidden(): k["gizlenen"].append(x); x.hide()
        # yerleşimler (iç içe olanlar dahil): kenar boşluğu/aralık sıfır, zincirdeki çocuk baskın
        gor = set()
        def sifirla(ly):
            if ly is None or id(ly) in gor: return
            gor.add(id(ly))
            k["yerlesim"].append((ly, ly.contentsMargins(), ly.spacing()))
            ly.setContentsMargins(0, 0, 0, 0); ly.setSpacing(0)
            if isinstance(ly, QBoxLayout):
                for c in zincir:
                    if ly.indexOf(c) >= 0:
                        k["esnek"].append((ly, c, ly.stretch(ly.indexOf(c)))); ly.setStretchFactor(c, 100000)
            for j in range(ly.count()):
                it = ly.itemAt(j)
                if it is None: continue
                # AlignHCenter/AlignTop gibi hizalı çocuk yerleşimde genişlemez, sizeHint kadar kalır (Sayfa.icerik ~540 px dar sütun
                # kök sebebi): zincirdeki çocuğun hizasını kaldır, çıkışta geri ver
                wd = it.widget()
                if wd is not None and any(wd is c for c in zincir) and int(it.alignment().value) != 0:
                    k["hiza"].append((ly, wd, it.alignment())); it.setAlignment(Qt.Alignment())
                if it.layout() is not None: sifirla(it.layout())
        for a in [self.pencere] + zincir[1:]:
            sifirla(a.layout())

    def _geri_al(self):
        global _AKTIF
        k = self._kayit; self._kayit = None
        was = self.aktif; self.aktif = False
        if _AKTIF is not None and _AKTIF() is self: _AKTIF = None
        if shiboken6.isValid(self.video): self.video.setProperty("tamEkran", False)
        if k is not None:
            for ly, m, s in reversed(k["yerlesim"]):
                try: ly.setContentsMargins(m); ly.setSpacing(s)
                except Exception: pass
            for ly, wd, h in reversed(k["hiza"]):
                try: ly.setAlignment(wd, h)
                except Exception: pass
            for ly, c, st in reversed(k["esnek"]):
                try: ly.setStretchFactor(c, st)
                except Exception: pass
            for a, mn, mx, pol in reversed(k["boyut"]):
                try:
                    if shiboken6.isValid(a): a.setMinimumSize(mn); a.setMaximumSize(mx); a.setSizePolicy(pol)
                except Exception: pass
            for c in k["gizlenen"]:
                try:
                    if shiboken6.isValid(c): c.show()
                except Exception: pass
            for a, v in k["kaydirma"]:
                try: a.verticalScrollBar().setValue(v)
                except Exception: pass
            try:
                dur = k["durum"] & ~Qt.WindowFullScreen
                self.pencere.setWindowState(dur)
                if self.pencere.isFullScreen(): self.pencere.showNormal() if not (dur & Qt.WindowMaximized) else self.pencere.showMaximized()
                if not (dur & Qt.WindowMaximized):
                    g = k["geo"]; QTimer.singleShot(0, lambda: shiboken6.isValid(self.pencere) and not self.pencere.isFullScreen() and self.pencere.resize(g.size()))
            except Exception as ex:      # noqa
                _log_dosyasi(); log.exception("pencere durumu geri alınamadı: %s", ex)
        if was:
            try: self.degisti.emit(False)
            except Exception: pass
