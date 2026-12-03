"""İlk açılış sihirbazı (tasarım v3.5): en çok 880x640, sol adım listesi, sağ içerik, altta Geri/Atla/İleri.
Adımlar: Hoş geldin · Otomatik kurulum · Sabit adres · Kick dersi · YouTube (isteğe bağlı) · Bitti (kendiliğinden son deneme).
Dışa açık: ilk_acilis_gerekli() -> bool, sihirbazi_ac(parent, ilk=False, adim=None) -> SihirbazDiyalogu (engellemez; .open()).
Anahtarlar yalnız sistem.gizli_yaz ile anahtar deposuna gider; ekrana/loga yazılmaz. Taklit (depo.taklit): hiçbir gerçek çağrı yapılmaz."""
import sys
import time

import shiboken6
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

from . import depo_gecmis as DG
from .ortak import tema as T
from .ortak.bilesenler import Dugme, etiket
from .ortak.bilesenler2 import Anahtar, Onay
from .ortak.calisanlar import arka_plan, hata_metni
from .ortak.ikon import piksel
from .ortak.kick_dersi import KickDersi
from .ortak.kick_kartlari import AdimSatiri, KurulumDenetimi, TailscaleKarti, tarayici_ac
from .ortak.v3_bilesenler import SahteVeriBandi, SinirKutusu

ADIMLAR = ["Hoş geldin", "Otomatik kurulum", "Sabit adres", "Kick dersi", "YouTube", "Bitti"]
A_KUR, A_ADRES, A_KICK, A_YT, A_BITTI = 1, 2, 3, 4, 5
BAYRAK = "sihirbaz_tamam"
ADIM_DOSYASI = "sihirbaz_adim"
_acik = {}


# ------------------------------------------------------------------ bayraklar
def _bayrak_yolu(ad):
    return DG.sihirbaz_veri_klasoru() / ad


def ilk_acilis_gerekli():
    """Kick anahtarı yoksa ve <veri>/sihirbaz_tamam bayrağı yoksa True (ağsız, hızlı)."""
    try:
        if _bayrak_yolu(BAYRAK).exists(): return False
        return not DG.anahtar_var_mi()
    except Exception:
        return False


def _bayrak_yaz(tamam=True):
    try:
        if tamam: _bayrak_yolu(BAYRAK).write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
        _bayrak_yolu(ADIM_DOSYASI).unlink(missing_ok=True)
    except OSError: pass


def _adim_yaz(i):
    try: _bayrak_yolu(ADIM_DOSYASI).write_text(str(int(i)), encoding="utf-8")
    except OSError: pass


def _adim_oku():
    try: return max(0, min(len(ADIMLAR) - 1, int(_bayrak_yolu(ADIM_DOSYASI).read_text().strip())))
    except Exception: return 0


def sihirbazi_ac(parent, ilk=False, adim=None):
    """Sihirbazı açar (modal değil: .open()). Zaten açıksa öne getirir. ilk=True ve yarım kalmış kurulum varsa önce sorar."""
    d = _acik.get("d")
    if d is not None and shiboken6.isValid(d): d.raise_(); d.activateWindow(); return d
    taklit = bool(getattr(getattr(parent, "depo", None), "taklit", False))
    if adim is None and ilk and not taklit and _bayrak_yolu(ADIM_DOSYASI).exists() and _adim_oku() > 0:
        if not Onay.sor(parent, "Kurulumu tamamlamak ister misin?", "Daha önce başladığın kurulum yarım kaldı. Kaldığın adımdan devam edebilirsin.", "Sonra", "Devam"):
            _bayrak_yaz(True); return None
        adim = _adim_oku()
    d = SihirbazDiyalogu(parent, adim or 0, taklit); _acik["d"] = d; d.finished.connect(lambda *_: _acik.pop("d", None)); d.open(); return d


# ------------------------------------------------------------------ ortak parçalar
def _alan_etiketi(m): return etiket(m, "kucuk", T.YAZI2)


def _not(m, renk=T.YAZI2):
    t = QLabel(m); t.setWordWrap(True); t.setStyleSheet(f"{T.tip_qss('kucuk')} color:{renk}; background:transparent;"); return t


def _govde(m, renk=T.YAZI2):
    t = QLabel(m); t.setWordWrap(True); t.setStyleSheet(f"{T.tip_qss('govde')} color:{renk}; background:transparent;"); return t


def _baslik(m):
    t = QLabel(m); t.setStyleSheet(f"{T.tip_qss('baslik1')} color:{T.YAZI}; background:transparent;"); t.setWordWrap(True); return t


def _kaydir(ic):
    k = QScrollArea(); k.setWidgetResizable(True); k.setFrameShape(QFrame.NoFrame); k.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); k.setStyleSheet("QScrollArea{background:transparent;} QScrollArea>QWidget>QWidget{background:transparent;}"); k.setWidget(ic); return k


class _Sayfa(QWidget):
    def __init__(self, sih):
        super().__init__(); self.sih = sih; self.v = QVBoxLayout(self); self.v.setContentsMargins(0, 0, 0, 0); self.v.setSpacing(10)
    def girildi(self): pass
    def atla_metni(self): return "Atla"


class SihirbazDiyalogu(QDialog):
    def __init__(self, parent, adim=0, taklit=False):
        super().__init__(parent.window() if parent is not None else None)
        self.pencere = parent.window() if parent is not None else None; self.taklit = taklit; self.adim = 0; self.biten = set(); self._bitti = False
        self.durum = {"kick": False, "baglanti": None, "youtube": False, "kurulum": False, "webhook": ""}
        self.setWindowTitle("Olay Anı · İlk kurulum"); e_ = self.screen().availableGeometry() if self.screen() else None
        self.setFixedSize(min(880, e_.width() - 40) if e_ else 880, min(640, e_.height() - 60) if e_ else 640); self.setWindowModality(Qt.WindowModal)
        self.setStyleSheet(f"QDialog{{background:{T.ZEMIN};}}")
        kok = QHBoxLayout(self); kok.setContentsMargins(0, 0, 0, 0); kok.setSpacing(0)
        sol = QFrame(); sol.setObjectName("Yan"); sol.setFixedWidth(200); sol.setStyleSheet(f"QFrame#Yan{{background:{T.YAN}; border-right:1px solid {T.CIZGI};}}")
        sv = QVBoxLayout(sol); sv.setContentsMargins(0, 20, 0, 16); sv.setSpacing(2)
        lg = etiket("Kurulum", "mikro", T.YAZI3); lg.setContentsMargins(20, 0, 0, 8); sv.addWidget(lg); self.liste = []
        for i, ad in enumerate(ADIMLAR):
            e = QLabel(); e.setFixedHeight(36); e.setContentsMargins(20, 0, 8, 0); sv.addWidget(e); self.liste.append(e)
        sv.addStretch(1); kok.addWidget(sol)
        sag = QVBoxLayout(); sag.setContentsMargins(28, 24, 28, 16); sag.setSpacing(10); kok.addLayout(sag, 1)
        self.bant = SahteVeriBandi("Örnek kurulum: hiçbir şey kaydedilmez ya da indirilmez.") if taklit else None
        if self.bant: sag.addWidget(self.bant)
        self.yigin = QStackedWidget(); sag.addWidget(self.yigin, 1)
        self.sayfalar = [Hosgeldin(self), KurulumSayfasi(self), BaglantiSayfasi(self), KickSayfasi(self), YouTubeSayfasi(self), BittiSayfasi(self)]
        for s in self.sayfalar: self.yigin.addWidget(s)
        alt = QHBoxLayout(); alt.setSpacing(8); self.geri = Dugme("Geri", "ikincil", None, 40); self.atla = Dugme("Atla", "hayalet", None, 40); self.ileri = Dugme("İleri", "birincil", None, 40)
        self.geri.clicked.connect(lambda: self.git(self.adim - 1)); self.atla.clicked.connect(self._atla); self.ileri.clicked.connect(self._ileri)
        alt.addWidget(self.geri); alt.addStretch(1); alt.addWidget(self.atla); alt.addWidget(self.ileri); sag.addLayout(alt)
        self.git(adim)

    # ---- gezinme
    def git(self, i):
        i = max(0, min(len(ADIMLAR) - 1, i)); self.adim = i; self.yigin.setCurrentIndex(i); s = self.sayfalar[i]
        self.geri.setVisible(0 < i < len(ADIMLAR) - 1); son = i == len(ADIMLAR) - 1
        self.atla.setVisible(0 < i < len(ADIMLAR) - 1); self.ileri.setVisible(not son); self.ileri.metin_ata("Başla" if i == 0 else "İleri")
        self.atla.metin_ata(s.atla_metni()); self.ileri.setEnabled(True)
        if self.atla.property("tur") != "hayalet": self.atla.setProperty("tur", "hayalet"); self.atla.style().unpolish(self.atla); self.atla.style().polish(self.atla)
        for k, e in enumerate(self.liste):
            tik = k in self.biten; simdi = k == i
            e.setText(f"{'✓' if tik else ('●' if simdi else '○')}   {k + 1}  {ADIMLAR[k]}")
            e.setStyleSheet(f"{T.tip_qss('govde_k' if simdi else 'govde')} color:{T.YAZI if simdi else (T.CANLI if tik else T.YAZI2)}; background:{T.SECILI_RGBA if simdi else 'transparent'};"
                            + (f" border-left:3px solid {T.MARKA};" if simdi else " border-left:3px solid transparent;"))
        s.girildi(); _adim_yaz(i)

    def _ileri(self):
        if self.adim == 0: self.biten.add(0)
        s = self.sayfalar[self.adim]
        if hasattr(s, "ileri_once") and not s.ileri_once(): return
        self.biten.add(self.adim); self.git(self.adim + 1)

    def _atla(self):
        self.git(self.adim + 1)

    def bitir(self, dinle=False):
        self._bitti = True; _bayrak_yaz(True); self.accept()
        if dinle and self.pencere is not None and hasattr(self.pencere, "dinleme_degistir") and not self.taklit:
            d = self.pencere.depo.durum
            if not (d and d.calisiyor): self.pencere.dinleme_degistir()
        if self.pencere is not None and hasattr(self.pencere, "gezin"): self.pencere.gezin("ana")

    def done(self, r):
        if not self._bitti: _adim_yaz(self.adim)        # yarıda kapandı: kaldığı adım hatırlanır
        super().done(r)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and self.ileri.isVisible() and self.ileri.isEnabled() and not isinstance(self.focusWidget(), QLineEdit): self._ileri()
        else: super().keyPressEvent(e)

    def sv_al(self):
        from arayuz import depo_f2 as D
        d = getattr(getattr(self.pencere, "depo", None), "sv", None) if self.taklit else None
        return d or D.sv

    def toast(self, t, b, m=""):
        if self.pencere is not None and hasattr(self.pencere, "toast"): self.pencere.toast(t, b, m)


# ------------------------------------------------------------------ 1 Hoş geldin
class Hosgeldin(_Sayfa):
    def __init__(self, sih):
        super().__init__(sih); self.v.setSpacing(14)
        ik = QLabel(); ik.setPixmap(piksel("zap", 40, T.SARI)); ik.setFixedHeight(48); self.v.addWidget(ik)
        self.v.addWidget(_baslik("Olay Anı'na hoş geldin"))
        self.v.addWidget(_govde("Yayıncılarının chat'ini dinler, heyecanlı anları bulur ve kesitlerini hazırlar. Son seçimi her zaman sen yaparsın; hiçbir şey kendiliğinden yüklenmez."))
        self.v.addSpacing(6)
        for ik_, ad, m in (("eye", "Dinler", "Seçtiğin yayıncıların chat hızını canlı izler."), ("zap", "Bulur", "Chat birden hızlanınca bunu olay sayar ve puanlar."),
                           ("scissors", "Hazırlar", "Kesiti, raporu ve montaj malzemesini klasörüne koyar.")):
            r = QHBoxLayout(); r.setSpacing(12); i = QLabel(); i.setPixmap(piksel(ik_, 22, T.MARKA_YAZI)); i.setFixedSize(28, 28); r.addWidget(i)
            k = QVBoxLayout(); k.setSpacing(0); k.addWidget(etiket(ad, "govde_k")); k.addWidget(_not(m)); r.addLayout(k, 1); self.v.addLayout(r)
        self.v.addStretch(1); self.v.addWidget(_not("Gereken her şeyi program kendisi kurar. Senin yapacağın: bir kez giriş yapmak ve Kick'e bir adres yapıştırmak; ikisi de resim gibi adım adım anlatılır."))


# ------------------------------------------------------------------ 2 Otomatik kurulum
class _KurKopru(QObject):
    ilerle = Signal(str, int, str)


class KurulumSayfasi(_Sayfa):
    """Her parçayı denetler, eksik araçları sırayla KENDİLİĞİNDEN kurar; büyük modeller arka planda iner. Sayfadan çıkınca da sürer."""
    def __init__(self, sih):
        super().__init__(sih); self.k = _KurKopru(); self.k.ilerle.connect(self._ilerle); self.satir = {}; self.kuyruk = []; self.calisan = None; self._basladi = False; self.liste_ = []
        self.v.addWidget(_baslik("Otomatik kurulum")); self.v.addWidget(_govde("Eksik olan her şey kendiliğinden indirilip kuruluyor; bir şey yapmana gerek yok. İnternet koparsa kaldığı yerden sürer."))
        ic = QWidget(); self.iv = QVBoxLayout(ic); self.iv.setContentsMargins(0, 0, 8, 0); self.iv.setSpacing(0)
        kay = _kaydir(ic); self.v.addWidget(kay, 1)
        m = QHBoxLayout(); m.setSpacing(10); self.model = Anahtar(True); self.model.setAccessibleName("Yapay zekâ modelleri"); self.model.clicked.connect(self._model_degisti); m.addWidget(self.model)
        self.model_et = _not("Yapay zekâ modellerini de indir (~5 GB, arka planda). Kapatırsan puanlama yalnız ses ve chat ile yapılır."); m.addWidget(self.model_et, 1); self.v.addLayout(m)
        self.durum_et = _govde("Denetleniyor…", T.YAZI); self.v.addWidget(self.durum_et)

    def girildi(self):
        if not self._basladi:
            self._basladi = True; self._oku()

    def _oku(self):
        if self.sih.taklit: self._geldi([dict(kod=k, ad=a, aciklama=c, tamam=t, tur=u) for k, a, c, t, u in (("ffmpeg", "Video aracı (ffmpeg)", "Kesitleri hazırlar.", True, "arac"), ("tailscale", "Sabit adres programı (Tailscale)", "Sabit, sınırsız adres.", False, "arac"),
                                          ("sistem", "Canlı önizleme ve PDF kütüphaneleri", "Canlı görüntü ve rapor için.", False, "sistem"), ("whisper", "Konuşma tanıma modeli", "~1,6 GB", False, "model"))]); return
        from olayani import kurulum_oto as K
        arka_plan(K.durum, ok=self._geldi, hata=lambda e: shiboken6.isValid(self) and self.durum_et.setText("Denetlenemedi: " + hata_metni(e)))

    def _geldi(self, d):
        if not shiboken6.isValid(self): return
        self.liste_ = list(d)
        for x in self.liste_:
            if x["kod"] not in self.satir: r = AdimSatiri(); self.iv.addWidget(r); self.satir[x["kod"]] = r
        if self.iv.itemAt(self.iv.count() - 1).spacerItem() is None: self.iv.addStretch(1)
        self.kuyruk = [x["kod"] for x in self.liste_ if not x["tamam"] and x["tur"] == "arac"] + ([x["kod"] for x in self.liste_ if not x["tamam"] and x["tur"] == "model"] if self.model.isChecked() else [])
        for x in self.liste_: self._yaz(x)
        self._siradaki()

    def _yaz(self, x, yuzde=None, metin="", hata=""):
        r = self.satir[x["kod"]]
        if x["tamam"]: r.ayarla("tamam", x["ad"], "Hazır.")
        elif hata: r.ayarla("hata", x["ad"], hata, "", [("Tekrar dene", lambda k=x["kod"]: self.ekle(k), "ikincil", "refresh-cw")])
        elif yuzde is not None: r.ayarla("bekliyor", x["ad"], metin or "Kuruluyor…", "", yuzde=max(0, yuzde))
        elif x["tur"] == "sistem": r.ayarla("eksik", x["ad"], x["aciklama"] + " Bilgisayarının parolasını sorar (isteğe bağlı).", "", [("Kur", lambda k=x["kod"]: self.ekle(k), "birincil", "download")])
        elif x["kod"] in self.kuyruk: r.ayarla("eksik", x["ad"], "Sırada · " + x["aciklama"])
        else: r.ayarla("eksik", x["ad"], x["aciklama"], "", [("İndir", lambda k=x["kod"]: self.ekle(k), "ikincil", "download")])

    def _bul(self, kod): return next((x for x in self.liste_ if x["kod"] == kod), None)

    def ekle(self, kod):
        if kod != self.calisan and kod not in self.kuyruk: self.kuyruk.insert(0, kod)
        self._yaz(self._bul(kod)); self._siradaki()

    def _model_degisti(self):
        for x in self.liste_:
            if x["tur"] != "model" or x["tamam"] or x["kod"] == self.calisan: continue
            if self.model.isChecked() and x["kod"] not in self.kuyruk: self.kuyruk.append(x["kod"])
            elif not self.model.isChecked() and x["kod"] in self.kuyruk: self.kuyruk.remove(x["kod"])
            self._yaz(x)
        self._siradaki()

    def _siradaki(self):
        if self.calisan or not shiboken6.isValid(self): return
        if not self.kuyruk: self._bitti_mi(); return
        kod = self.calisan = self.kuyruk.pop(0); x = self._bul(kod); self._yaz(x, 1, "Başlıyor…"); self._bitti_mi()
        if self.sih.taklit: QTimer.singleShot(900, lambda: self._sonuc(kod, {"ok": True})); return
        from olayani import kurulum_oto as K
        arka_plan(lambda: K.kur(kod, lambda y, m: self.k.ilerle.emit(kod, y, m)), ok=lambda r: self._sonuc(kod, r), hata=lambda e: self._sonuc(kod, {"ok": False, "neden": hata_metni(e)}))

    def _ilerle(self, kod, y, m):
        if shiboken6.isValid(self) and kod == self.calisan: self._yaz(self._bul(kod), y, m)

    def _sonuc(self, kod, r):
        if not shiboken6.isValid(self): return
        self.calisan = None; x = self._bul(kod); x["tamam"] = bool((r or {}).get("ok")); self._yaz(x, hata="" if x["tamam"] else ((r or {}).get("neden") or "Kurulamadı.")); self._siradaki()

    def _bitti_mi(self):
        ar = [x for x in self.liste_ if x["tur"] == "arac"]; tamam = bool(ar) and all(x["tamam"] for x in ar); self.sih.durum["kurulum"] = tamam
        mo = [x for x in self.liste_ if x["tur"] == "model" and x["tamam"]]
        self.durum_et.setText("Her şey kurulu ✓" if tamam and len(mo) == len([x for x in self.liste_ if x["tur"] == "model"]) else "Gerekli parçalar hazır ✓ Devam edebilirsin; modeller arka planda iner." if tamam and (self.calisan or self.kuyruk)
                              else "Gerekli parçalar hazır ✓ Devam edebilirsin." if tamam else "Kuruluyor… İstersen sonraki adıma geç, kurulum sürer." if self.calisan else "Bazı parçalar kurulamadı; 'Tekrar dene'ye bas.")
        if tamam: self.sih.biten.add(A_KUR)


# ------------------------------------------------------------------ 3 Sabit adres (Ayarlar → Bağlantı ile aynı kart)
class BaglantiSayfasi(_Sayfa):
    def __init__(self, sih):
        super().__init__(sih); self._t = QTimer(self); self._t.setInterval(2500); self._t.timeout.connect(self._sor)
        self.v.addWidget(_baslik("Sabit adres")); self.v.addWidget(_govde("Kick chat mesajlarını bu adrese yollar. Bir kez kurulur, ücretsizdir, günlük sınırı yoktur ve bir daha değişmez."))
        ic = QWidget(); iv = QVBoxLayout(ic); iv.setContentsMargins(0, 0, 8, 0); iv.setSpacing(10)
        for i, m in enumerate(("'Giriş yap'a bas. Tarayıcıda Tailscale sayfası açılır: Google, Microsoft ya da GitHub hesabınla gir (ücretsiz).",
                               "Sayfada 'Connect' düğmesine bas ve bu ekrana dön; gerisini program görür.",
                               "'Funnel'ı aç'a bas. Açılan Tailscale sayfasında 'Enable' düğmesine bir kez bas.",
                               "Bu ekranda 3. satır yeşil olunca 'İleri'ye bas. Adres sıradaki derste hazır gelir."), 1):
            iv.addWidget(_govde(f"{i}.  {m}"))
        self.kart = TailscaleKarti(sih.sv_al, sih.toast); iv.addWidget(self.kart); iv.addStretch(1); self.v.addWidget(_kaydir(ic), 1)
        self.not_ = _not("Bu adımı atlarsan program geçici adres kullanır; o adres değişebilir.", T.UYARI); self.v.addWidget(self.not_)

    def atla_metni(self): return "Atla — geçici adres"
    def girildi(self): self._sor(); self._t.start(); self._ayarla()
    def hideEvent(self, e): super().hideEvent(e); self._t.stop()

    def _sor(self): self.kart.yenile(); self._bak(self.kart._d)

    def _bak(self, d):
        if d.get("webhook_url") and (d.get("funnel_acik") or d.get("secili")):
            self.sih.durum["webhook"] = d["webhook_url"]; self.sih.durum["baglanti"] = "Sabit adres"; self.sih.biten.add(A_ADRES)
        self._ayarla()

    def _ayarla(self):
        if self.sih.adim == A_ADRES: self.sih.ileri.setEnabled(self.sih.durum["baglanti"] is not None); self.not_.setVisible(self.sih.durum["baglanti"] is None)


# ------------------------------------------------------------------ 4 Kick dersi + anahtarlar
class KickSayfasi(_Sayfa):
    def __init__(self, sih):
        super().__init__(sih); self._ilk = True
        self.v.addWidget(_baslik("Kick dersi")); self.v.addWidget(_govde("Bunu yalnız bir kez yapacaksın. Sırayla git: her kutunun yanında ne yazacağın hazır, sen kopyalayıp yapıştırıyorsun."))
        ic = QWidget(); iv = QVBoxLayout(ic); iv.setContentsMargins(0, 0, 0, 0); iv.setSpacing(12)
        self.ders = KickDersi(tarayici_ac); iv.addWidget(self.ders)
        self.denetim = KurulumDenetimi(sih.sv_al, sih.toast); self.denetim.degisti = self._geldi; iv.addWidget(self.denetim); iv.addStretch(1)
        self.v.addWidget(_kaydir(ic), 1)
        self.atla_not = _not("Anahtarlar girilmeden dinleyici başlamaz; Ayarlar → Kick'ten sonra da yapabilirsin.", T.UYARI); self.v.addWidget(self.atla_not)

    def girildi(self):
        if self._ilk: self._ilk = False; self.denetim.denetle(disaridan=False)
        if self.sih.durum["webhook"]: self.ders.webhook_ata(self.sih.durum["webhook"])
        else:
            def is_():
                d = self.sih.sv_al().tailscale_durumu(False) or {}
                if d.get("funnel_acik") and d.get("webhook_url"): return d["webhook_url"]
                t = self.sih.sv_al().tunel_durum(); return (getattr(t, "webhook_url", "") or "") if getattr(t, "acik", False) else ""
            arka_plan(is_, ok=lambda u: shiboken6.isValid(self) and self.ders.webhook_ata(u), hata=lambda e: None)
        self._ileri_ayarla()

    def _geldi(self, adimlar):
        self.sih.durum["kick"] = bool(self.denetim.anahtar_tamam); self._ileri_ayarla()

    def _ileri_ayarla(self):
        if self.sih.adim == A_KICK: self.sih.ileri.setEnabled(bool(self.sih.durum["kick"]))
        self.atla_not.setVisible(not self.sih.durum["kick"])


# ------------------------------------------------------------------ 5 YouTube
class YouTubeSayfasi(_Sayfa):
    def __init__(self, sih):
        super().__init__(sih); self._t = QTimer(self); self._t.timeout.connect(self._isi); self._dosya = False
        self.v.addWidget(_baslik("YouTube (isteğe bağlı)")); self.v.addWidget(_govde("YouTube kanalına bağlanırsan kanal bilgilerini görür, hazırladığın videoları kendin seçerek yükleyebilirsin. Bağlamasan da program tam çalışır."))
        self.v.addSpacing(4)
        a = QHBoxLayout(); a.setSpacing(10); self.dosya = Dugme("1  Google dosyasını seç", "ikincil", "key-round", 40); self.dosya.clicked.connect(self._dosya_sec); a.addWidget(self.dosya)
        self.dosya_et = QLabel(""); a.addWidget(self.dosya_et, 1); self.v.addLayout(a)
        b = QHBoxLayout(); b.setSpacing(10); self.baglan = Dugme("2  YouTube'u bağla", "birincil", "youtube", 40); self.baglan.setEnabled(False); self.baglan.clicked.connect(self._baglan); b.addWidget(self.baglan)
        self.vazgec = Dugme("Vazgeç", "ikincil", None, 40); self.vazgec.clicked.connect(self._vazgec); self.vazgec.hide(); b.addWidget(self.vazgec); b.addStretch(1); self.v.addLayout(b)
        self.durum_et = QLabel(""); self.durum_et.setWordWrap(True); self.v.addWidget(self.durum_et)
        self.v.addWidget(SinirKutusu("Test modunda bağlantı 7 günde bir yenilenir.", None, "info", "bilgi", False))
        self.v.addStretch(1); self.v.addWidget(_not("Hiçbir şey kendiliğinden yüklenmez."))

    def atla_metni(self): return "Atla"
    def girildi(self):
        self.sih.atla.setProperty("tur", "birincil" if not self.sih.durum["youtube"] else "hayalet"); self.sih.atla.style().unpolish(self.sih.atla); self.sih.atla.style().polish(self.sih.atla)
        self.sih.ileri.setEnabled(self.sih.durum["youtube"])

    def _msg(self, m, renk=T.YAZI2): self.durum_et.setText(m); self.durum_et.setStyleSheet(f"{T.tip_qss('govde')} color:{renk};")

    def _dosya_sec(self):
        yol, _ = QFileDialog.getOpenFileName(self, "Google'dan indirdiğin anahtar dosyasını seç", "", "JSON dosyası (*.json)")
        if not yol: return
        if self.sih.taklit: self._dosya_tamam({"ok": True}); return
        arka_plan(DG.youtube_gizli_kaydet, yol, ok=self._dosya_tamam, hata=lambda e: self._msg("Dosya okunamadı: " + hata_metni(e), T.HATA_YAZI))

    def _dosya_tamam(self, r):
        if not shiboken6.isValid(self): return
        if isinstance(r, dict) and not r.get("ok", True): self._msg("Bu dosya geçerli görünmüyor: " + str(r.get("neden") or "Google'dan 'OAuth istemcisi' (masaüstü uygulaması) olarak indirdiğinden emin ol."), T.HATA_YAZI); return
        self._dosya = True; self.dosya_et.setText("Dosya kaydedildi ✓"); self.dosya_et.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.CANLI};"); self.baglan.setEnabled(True)

    def _baglan(self):
        self.baglan.setEnabled(False); self.vazgec.show(); self._msg("Tarayıcıda izin ver, sonra buraya dön…")
        if self.sih.taklit: QTimer.singleShot(1500, lambda: self._bitti({"calisiyor": False, "bitti": True, "hata": None})); return
        arka_plan(DG.youtube_baglan_baslat, ok=lambda _: self._t.start(1500), hata=lambda e: self._bitti({"bitti": False, "hata": hata_metni(e)}))

    def _isi(self): arka_plan(DG.youtube_baglan_isi, ok=self._bitti, hata=lambda e: None)

    def _bitti(self, r):
        if not shiboken6.isValid(self) or not isinstance(r, dict): return
        if r.get("calisiyor"): return
        self._t.stop(); self.vazgec.hide()
        if r.get("hata"): self.baglan.setEnabled(True); self._msg("Bağlanılamadı: " + str(r["hata"]) + " Tekrar deneyebilirsin.", T.HATA_YAZI); return
        self.sih.durum["youtube"] = True; self._msg("YouTube hesabın bağlandı ✓", T.CANLI); self.girildi(); self.sih.biten.add(A_YT)

    def _vazgec(self): self._t.stop(); self.vazgec.hide(); self.baglan.setEnabled(self._dosya); self._msg("")


# ------------------------------------------------------------------ 6 Bitti: son deneme kendiliğinden
class BittiSayfasi(_Sayfa):
    """Dinleyiciyi başlatır, adresi dışarıdan dener, geçerse kalıcı seçer, ilk mesajı bekler. Her satır kendiliğinden yeşile döner."""
    def __init__(self, sih):
        super().__init__(sih); self.v.setSpacing(10); self._mesgul = False; self._t0 = 0.0; self._secildi = False
        self.b1 = _baslik("Son deneme"); self.v.addWidget(self.b1); self.v.addWidget(_govde("Program kendini deniyor; bir şey yapmana gerek yok. Beklemeden bitirebilirsin, deneme arkada sürmez ama Ayarlar → Bağlantı'dan görürsün."))
        self.s = {k: AdimSatiri() for k in ("kick", "dinle", "adres", "mesaj")}
        for r in self.s.values(): self.v.addWidget(r)
        self.v.addStretch(1)
        b = QHBoxLayout(); b.setSpacing(8); self.ana = Dugme("Bitir, Ana Ekrana git", "birincil", "check", 40); self.ana.clicked.connect(lambda: sih.bitir(False)); b.addWidget(self.ana); b.addStretch(1); self.v.addLayout(b)
        self._t = QTimer(self); self._t.setInterval(5000); self._t.timeout.connect(self._tik)

    def hideEvent(self, e): super().hideEvent(e); self._t.stop()

    def girildi(self):
        d = self.sih.durum; self._t0 = time.time()
        self.s["kick"].ayarla("tamam" if d["kick"] else "eksik", "Kick anahtarları", "Kayıtlı." if d["kick"] else "Kick dersi adımında anahtarları girince çalışır.")
        self.s["dinle"].ayarla("bekliyor" if d["kick"] else "eksik", "Dinleyici", "Başlatılıyor…" if d["kick"] else "Önce Kick anahtarları gerekli.")
        self.s["adres"].ayarla("eksik", "Sabit adres", "Dinleyici açılınca denenir.")
        self.s["mesaj"].ayarla("eksik", "İlk chat mesajı", "Bir yayıncının chat'ine yazı düşünce burada ✓ olur.")
        if not d["kick"]: return
        p = self.sih.pencere
        if not self.sih.taklit and p is not None and hasattr(p, "dinleme_degistir"):
            x = p.depo.durum
            if not (x and x.calisiyor): p.dinleme_degistir()
        self._t.start(); QTimer.singleShot(0, self._tik)

    def _olc(self):
        """Arka iş: -> {'dinle','secili','saglik','sec','mesaj'}"""
        sv = self.sih.sv_al(); r = {"dinle": False, "secili": False, "saglik": None, "sec": None, "mesaj": False}
        x = self.sih.pencere.depo.durum if self.sih.pencere is not None else None
        r["dinle"] = bool(x and x.calisiyor and x.durum == "calisiyor")
        d = sv.tailscale_durumu(bool(r["dinle"]) and not self._secildi) or {}
        r["secili"], r["saglik"], r["funnel"] = bool(d.get("secili")), d.get("saglik"), bool(d.get("funnel_acik"))
        if r["saglik"] == "alici_var" and not r["secili"]:
            s = sv.tailscale_sec() or {}; r["secili"] = bool(s.get("ok")); r["sec"] = s.get("neden")
        if r["dinle"]:
            a = [z for z in sv.kick_kurulum_denetle(False) or [] if z.get("ad") == "Son webhook"]; r["mesaj"] = bool(a and a[0].get("durum") == "tamam")
        return r

    def _tik(self):
        if self._mesgul or not shiboken6.isValid(self): return
        self._mesgul = True; arka_plan(self._olc, ok=self._geldi, hata=lambda e: setattr(self, "_mesgul", False))

    def _geldi(self, r):
        self._mesgul = False
        if not shiboken6.isValid(self) or not isinstance(r, dict): return
        uzun = time.time() - self._t0 > 90
        self.s["dinle"].ayarla("tamam" if r["dinle"] else "bekliyor", "Dinleyici", "Çalışıyor." if r["dinle"] else ("Hâlâ açılmadı; üst çubuktaki dinleyici çipine bak." if uzun else "Başlatılıyor…"))
        if r["secili"]: self._secildi = True; self.s["adres"].ayarla("tamam", "Sabit adres", "Dışarıdan denendi, kalıcı olarak kullanılıyor.")
        elif not r.get("funnel"): self.s["adres"].ayarla("eksik", "Sabit adres", "Atlandı: geçici adres kullanılıyor. Ayarlar → Bağlantı'dan kurabilirsin.")
        elif r["dinle"]: self.s["adres"].ayarla("bekliyor", "Sabit adres", r.get("sec") or "Dışarıdan deneniyor; ilk açılışta 1-2 dakika sürebilir.")
        self.s["mesaj"].ayarla("tamam" if r["mesaj"] else ("bekliyor" if r["dinle"] else "eksik"), "İlk chat mesajı", "Geldi: her şey çalışıyor." if r["mesaj"] else "Bir yayıncının chat'ine yazı düşmesi bekleniyor. Yayın yoksa sonra gelir.")
        if r["mesaj"] and r["dinle"]: self.b1.setText("Her şey hazır ✓"); self._t.stop() if (r["secili"] or not r.get("funnel")) else None
