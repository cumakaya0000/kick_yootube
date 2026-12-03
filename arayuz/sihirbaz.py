"""İlk açılış sihirbazı (tasarım v3.5): 720x520, sol adım listesi, sağ içerik, altta Geri/Atla/İleri.
Adımlar: Hoş geldin · Kick anahtarları · Bağlantı · YouTube (isteğe bağlı) · Modeller · Bitti.
Dışa açık: ilk_acilis_gerekli() -> bool, sihirbazi_ac(parent, ilk=False, adim=None) -> SihirbazDiyalogu (engellemez; .open()).
Anahtarlar yalnız sistem.gizli_yaz ile anahtar deposuna gider; ekrana/loga yazılmaz. Taklit (depo.taklit): hiçbir gerçek çağrı yapılmaz."""
import sys
import time

import shiboken6
from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QStackedWidget, QVBoxLayout, QWidget)

from . import depo_gecmis as DG
from .ortak import tema as T
from .ortak.bilesenler import Dugme, etiket
from .ortak.bilesenler2 import Anahtar, KopyalaAlani, Onay
from .ortak.calisanlar import arka_plan, hata_metni
from .ortak.ikon import piksel
from .ortak.v3_bilesenler import SahteVeriBandi, SinirKutusu, _IlerlemeCubugu

ADIMLAR = ["Hoş geldin", "Kick anahtarları", "Bağlantı", "YouTube", "Modeller", "Bitti"]
KICK_PANEL = "https://kick.com/settings/developer"
from olayani.posta.kur import ANAHTAR_SAYFASI as CLOUDFLARE_PANEL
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


def _tunel_ac():
    """Tüneli yeniden açtırır. Servis çalışmıyorsa False (sade mesaj gösterilir)."""
    r = DG.tunel_yeniden_ac()
    return not (isinstance(r, dict) and r.get("ok") is False)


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


class _Kopru(QObject):
    log = Signal(str)


# ------------------------------------------------------------------ ortak parçalar
def _alan_etiketi(m): return etiket(m, "kucuk", T.YAZI2)


def _not(m, renk=T.YAZI2):
    t = QLabel(m); t.setWordWrap(True); t.setStyleSheet(f"{T.tip_qss('kucuk')} color:{renk}; background:transparent;"); return t


def _govde(m, renk=T.YAZI2):
    t = QLabel(m); t.setWordWrap(True); t.setStyleSheet(f"{T.tip_qss('govde')} color:{renk}; background:transparent;"); return t


def _baslik(m):
    t = QLabel(m); t.setStyleSheet(f"{T.tip_qss('baslik1')} color:{T.YAZI}; background:transparent;"); t.setWordWrap(True); return t


class _Sayfa(QWidget):
    def __init__(self, sih):
        super().__init__(); self.sih = sih; self.v = QVBoxLayout(self); self.v.setContentsMargins(0, 0, 0, 0); self.v.setSpacing(10)
    def girildi(self): pass
    def atla_metni(self): return "Atla"


class SihirbazDiyalogu(QDialog):
    def __init__(self, parent, adim=0, taklit=False):
        super().__init__(parent.window() if parent is not None else None)
        self.pencere = parent.window() if parent is not None else None; self.taklit = taklit; self.adim = 0; self.biten = set(); self._bitti = False
        self.durum = {"kick": False, "baglanti": None, "youtube": False, "modeller": "sonra"}
        self.setWindowTitle("Olay Anı · İlk kurulum"); self.setFixedSize(720, 520); self.setWindowModality(Qt.WindowModal)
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
        self.sayfalar = [Hosgeldin(self), KickSayfasi(self), BaglantiSayfasi(self), YouTubeSayfasi(self), ModellerSayfasi(self), BittiSayfasi(self)]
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

    def internet_yok(self, metin="İnternet bağlantısı yok. Bağlantıyı kontrol edip tekrar dene."): return metin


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
        self.v.addStretch(1); self.v.addWidget(_not("Kurulum 5 kısa adımdır; hepsi atlanabilir ve sonra Ayarlar'dan yapılabilir."))


# ------------------------------------------------------------------ 2 Kick kurulumu (Ayarlar → Kick ile aynı bileşen)
class KickSayfasi(_Sayfa):
    def __init__(self, sih):
        super().__init__(sih)
        from PySide6.QtWidgets import QScrollArea
        from arayuz import depo_f2 as D
        from .ortak.kick_kartlari import KurulumDenetimi
        self.v.addWidget(_baslik("Kick kurulumu"))
        self.v.addWidget(_govde("Chat mesajlarını alabilmek için Kick anahtarların gerekir. Anahtarları gir, sonra adımlar tek tek denetlenir; eksik olanın ne yapılacağı yanında yazar."))

        def sv_al():
            d = getattr(getattr(sih.pencere, "depo", None), "sv", None) if sih.taklit else None
            return d or D.sv
        self.denetim = KurulumDenetimi(sv_al, lambda t, b, m="": sih.pencere.toast(t, b, m) if getattr(sih, "pencere", None) is not None and hasattr(sih.pencere, "toast") else None)
        self.denetim.degisti = self._geldi
        kay = QScrollArea(); kay.setWidgetResizable(True); kay.setFrameShape(QFrame.NoFrame); kay.setStyleSheet("QScrollArea{background:transparent;} QScrollArea>QWidget>QWidget{background:transparent;}")
        kay.setWidget(self.denetim); self.v.addWidget(kay, 1)
        self.atla_not = _not("Bu adımı atlarsan dinleyici başlamaz; Ayarlar → Kick'ten sonra yapabilirsin.", T.UYARI); self.v.addWidget(self.atla_not)
        self._ilk = True

    def atla_metni(self): return "Atla"
    def girildi(self):
        if self._ilk:
            self._ilk = False; self.denetim.denetle(disaridan=not self.sih.taklit)
        self._ileri_ayarla()

    def _geldi(self, adimlar):
        self.sih.durum["kick"] = bool(self.denetim.anahtar_tamam); self._ileri_ayarla()

    def _ileri_ayarla(self):
        self.sih.ileri.setEnabled(bool(self.sih.durum["kick"])); self.atla_not.setVisible(not self.sih.durum["kick"])


# ------------------------------------------------------------------ 3 Bağlantı
class BaglantiSayfasi(_Sayfa):
    def __init__(self, sih):
        super().__init__(sih); self._saglayici = None; self._deneme = 0; self._t = QTimer(self); self._t.timeout.connect(self._sor)
        self.v.addWidget(_baslik("Bağlantı")); self.v.addWidget(_govde("Kick'in chat mesajlarını sana ulaştırması için internette bir adres gerekir."))
        self.kart1 = self._kart("Sabit adres  ·  önerilen", "Ücretsiz Cloudflare hesabında bir kez kurulur; adres hiç değişmez, bilgisayar kapalıyken chat kaybolmaz.")
        self.ng_alan = QLineEdit(); self.ng_alan.setPlaceholderText("Cloudflare anahtarını yapıştır"); self.ng_alan.setEchoMode(QLineEdit.Password); self.ng_alan.setAccessibleName("Cloudflare anahtarı")
        r = QHBoxLayout(); r.setSpacing(8); r.addWidget(self.ng_alan, 1); n = Dugme("Anahtar sayfasını aç", "hayalet", "external-link", 36); n.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromEncoded(CLOUDFLARE_PANEL.encode()))); r.addWidget(n)
        self.kart1.layout().addLayout(r)
        self.ng_dugme = Dugme("Kur ve bağlan", "birincil", None, 36); self.ng_dugme.clicked.connect(self._ngrok); self.kart1.layout().addWidget(self.ng_dugme, 0, Qt.AlignLeft)
        self.kart2 = self._kart("Geçici adres  ·  yedek", "Adres her açılışta değişebilir; değişirse panele yeniden girmen gerekir.")
        self.cf_dugme = Dugme("Geçici adresi kullan", "ikincil", None, 36); self.cf_dugme.clicked.connect(self._cloudflare); self.kart2.layout().addWidget(self.cf_dugme, 0, Qt.AlignLeft)
        self.v.addWidget(self.kart1); self.v.addWidget(self.kart2)
        self.sonuc = QWidget(); sv = QVBoxLayout(self.sonuc); sv.setContentsMargins(0, 0, 0, 0); sv.setSpacing(8); self.v.addWidget(self.sonuc)
        self.durum_et = QLabel(""); self.durum_et.setWordWrap(True); sv.addWidget(self.durum_et)
        self.adres = KopyalaAlani(""); sv.addWidget(self.adres)
        b = QHBoxLayout(); b.setSpacing(8); self.kick_ac = Dugme("Kick panelini aç", "hayalet", "external-link", 36); self.kick_ac.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(KICK_PANEL))); b.addWidget(self.kick_ac)
        self.yazdim = Dugme("Yazdım, devam et", "birincil", None, 36); self.yazdim.clicked.connect(self._yazdim); b.addWidget(self.yazdim)
        self.tekrar = Dugme("Tekrar dene", "ikincil", "refresh-cw", 36); self.tekrar.clicked.connect(self._tekrar); b.addWidget(self.tekrar)
        b.addStretch(1); sv.addLayout(b); self.sonuc.hide(); self.v.addStretch(1)

    def _kart(self, baslik, aciklama):
        k = QFrame(); k.setObjectName("SecKart"); k.setStyleSheet(f"QFrame#SecKart{{background:{T.KART}; border:1px solid {T.CIZGI}; border-radius:{T.R_KART}px;}}")
        v = QVBoxLayout(k); v.setContentsMargins(14, 10, 14, 12); v.setSpacing(6); v.addWidget(etiket(baslik, "govde_k")); v.addWidget(_not(aciklama)); return k

    def atla_metni(self): return "Atla — geçici adresi kullan"
    def girildi(self):
        self.sih.ileri.setEnabled(self.sih.durum["baglanti"] is not None and self.sih.durum.get("yazildi", False))

    def _goster(self, saglayici):
        self._saglayici = saglayici; self._deneme = 0; self.sonuc.show(); self.tekrar.hide(); self.yazdim.setEnabled(False); self.adres.hide(); self.kick_ac.hide(); self.yazdim.hide()
        self.durum_et.setText("Tünel açılıyor…"); self.durum_et.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI2};"); self.ng_dugme.setEnabled(False); self.cf_dugme.setEnabled(False)
        self._t.start(1500)

    def _ngrok(self):
        a = self.ng_alan.text().strip(); self._goster("posta")
        if self.sih.taklit: self._taklit_adres("posta"); return
        def is_():
            if a: return DG.sabit_adres_kur(a)
            return _tunel_ac()
        arka_plan(is_, ok=lambda r: self._tunel_sonuc(r), hata=lambda e: self._hata(str(e) if isinstance(e, ValueError) or type(e).__name__ == "PostaHatasi" else hata_metni(e)))
    def _cloudflare(self):
        self._goster("cloudflared")
        if self.sih.taklit: self._taklit_adres("cloudflared"); return
        arka_plan(_tunel_ac, ok=lambda r: self._tunel_sonuc(r), hata=lambda e: self._hata(hata_metni(e)))
    def _tunel_sonuc(self, r):
        if shiboken6.isValid(self) and r is False: self._hata("Bağlantı servisi çalışmıyor; uygulamayı yeniden başlatınca açılır.")
    def _tekrar(self): (self._ngrok if self._saglayici == "posta" else self._cloudflare)()

    def _taklit_adres(self, s): QTimer.singleShot(1400, lambda: self._adres_geldi({"adres": "https://olay-ani-posta.ornek.workers.dev/kick/webhook", "saglayici": s, "sabit_mi": s == "posta", "tunel_acik": True}))

    def _sor(self):
        if self.sih.taklit: return
        self._deneme += 1
        if self._deneme > 80: self._t.stop(); self._hata("Adres 2 dakikada açılamadı."); return
        arka_plan(DG.baglanti_durumu, ok=self._adres_geldi, hata=lambda e: None)

    def _adres_geldi(self, b):
        if not shiboken6.isValid(self) or not isinstance(b, dict): return
        if self._saglayici == "posta" and not b.get("sabit_mi"): return      # kurulum sürerken eski geçici adres gösterilmesin
        if b.get("adres") and b.get("tunel_acik"):
            self._t.stop(); self.sih.durum["baglanti"] = "Sabit adres" if b.get("sabit_mi") else "Geçici adres (değişken)"; self.durum_et.setText("Kick panelindeki Webhook adresine şunu yaz:")
            self.durum_et.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI};"); self.adres.setMetin(b["adres"]); self.adres.show(); self.kick_ac.show(); self.yazdim.show(); self.yazdim.setEnabled(True)
            self.ng_dugme.setEnabled(True); self.cf_dugme.setEnabled(True)
        elif b.get("uyari_turu") == "tunel_hata": self._t.stop(); self._hata(b.get("uyari") or "Tünel açılamadı.")

    def _hata(self, neden):
        if not shiboken6.isValid(self): return
        self._t.stop(); self.sonuc.show(); self.adres.hide(); self.kick_ac.hide(); self.yazdim.hide(); self.tekrar.show(); self.ng_dugme.setEnabled(True); self.cf_dugme.setEnabled(True)
        self.durum_et.setText(f"Adres açılamadı: {neden} Tekrar deneyebilir ya da geçici adresi kullanabilirsin."); self.durum_et.setStyleSheet(f"{T.tip_qss('govde')} color:{T.HATA_YAZI};")

    def _yazdim(self):
        self.sih.durum["yazildi"] = True; self.sih.biten.add(2); self.sih.git(3)

    def ileri_once(self): return True


# ------------------------------------------------------------------ 4 YouTube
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
        self.sih.durum["youtube"] = True; self._msg("YouTube hesabın bağlandı ✓", T.CANLI); self.girildi(); self.sih.biten.add(3)

    def _vazgec(self): self._t.stop(); self.vazgec.hide(); self.baglan.setEnabled(self._dosya); self._msg("")


# ------------------------------------------------------------------ 5 Modeller
class ModellerSayfasi(_Sayfa):
    SATIRLAR = [("whisper", "Konuşma tanıma (Whisper)", 1_618_000_000), ("gemma", "Yapay zekâ yorumcusu (Gemma)", 2_490_000_000), ("gemma_gorsel", "Görüntü anlama", 851_000_000)]

    def __init__(self, sih):
        super().__init__(sih); self.k = _Kopru(); self.k.log.connect(self._log); self._boyut = {a: b for a, _, b in self.SATIRLAR}; self._yuklu = {}
        self.v.addWidget(_baslik("Yerel modeller")); self.v.addWidget(_govde("Puanlama ve altyazı için bilgisayarında çalışan yapay zekâ modelleri. İnternetin yavaşsa gece indirmek isteyebilirsin."))
        self.sat = {}
        for kod, ad, b in self.SATIRLAR:
            r = QHBoxLayout(); r.setSpacing(12); a = Anahtar(True); a.setAccessibleName(ad); a.clicked.connect(self._topla); r.addWidget(a)
            k = QVBoxLayout(); k.setSpacing(0); n = etiket(ad, "govde_k"); k.addWidget(n); z = _not(""); k.addWidget(z); r.addLayout(k, 1); self.v.addLayout(r); self.sat[kod] = (a, z)
        self.toplam = _govde("", T.YAZI); self.v.addWidget(self.toplam)
        self.ilerleme = _IlerlemeCubugu(); self.ilerleme.hide(); self.v.addWidget(self.ilerleme); self.log_et = _not(""); self.v.addWidget(self.log_et)
        b = QHBoxLayout(); b.setSpacing(8); self.simdi = Dugme("Şimdi indir", "birincil", "download", 40); self.simdi.clicked.connect(self._simdi); b.addWidget(self.simdi)
        self.sonra = Dugme("Sonra indir", "ikincil", None, 40); self.sonra.clicked.connect(self._sonra); b.addWidget(self.sonra); b.addStretch(1); self.v.addLayout(b)
        self.not_ = _not("Modeller olmadan puanlama yalnız ses ve chat sinyaliyle yapılır."); self.v.addWidget(self.not_); self.v.addStretch(1); self._yuklendi = False
        self._topla()

    def atla_metni(self): return "Atla"
    def girildi(self):
        if not self._yuklendi:
            self._yuklendi = True
            if self.sih.taklit: self._geldi({"whisper": (False, 1_617_884_929), "gemma": (False, 2_489_758_112), "gemma_gorsel": (False, 851_251_104)})
            else: arka_plan(DG.modeller_durum, ok=self._geldi, hata=lambda e: None)
        self.sih.ileri.setEnabled(True)

    def _geldi(self, d):
        if not shiboken6.isValid(self) or not isinstance(d, dict): return
        for kod, (a, z) in self.sat.items():
            v = d.get(kod)
            if isinstance(v, tuple): self._yuklu[kod] = v[0]; self._boyut[kod] = v[1] or self._boyut[kod]
            if self._yuklu.get(kod): a.setChecked(False); a.setEnabled(False)
        self._topla()

    def _topla(self):
        top = 0
        for kod, (a, z) in self.sat.items():
            z.setText("Yüklü ✓" if self._yuklu.get(kod) else f"~{DG.boyut_metni(self._boyut[kod])}")
            if a.isChecked() and not self._yuklu.get(kod): top += self._boyut[kod]
        self.toplam.setText(f"Toplam ~{DG.boyut_metni(top)}." if top else "Hepsi yüklü ya da seçili değil; indirilecek bir şey yok."); self.simdi.setEnabled(top > 0)

    def _simdi(self):
        sec = [k for k, (a, _) in self.sat.items() if a.isChecked() and not self._yuklu.get(k)]
        if not sec: return
        self.sih.durum["modeller"] = "simdi"; self.simdi.setEnabled(False); self.ilerleme.show(); self.ilerleme.ata(8, T.BILGI); self.log_et.setText("İndirme başladı; bu birkaç dakika sürebilir. Arka planda sürer, sonraki adıma geçebilirsin.")
        if self.sih.taklit:
            self._adim = 0; t = QTimer(self); t.timeout.connect(lambda: self._taklit_adim(t)); t.start(400); return
        ogeler = [o for k in sec for o in {"whisper": ("whisper",), "gemma": ("llama_cpp", "gemma"), "gemma_gorsel": ("gemma_gorsel",)}[k]]
        def is_():
            from olayani.analiz import modeller as M
            return M.hepsini_kur(log=self.k.log.emit, pip="whisper" in sec, ogeler=tuple(ogeler))
        arka_plan(is_, ok=self._indi, hata=lambda e: self._indirme_hata(hata_metni(e)))

    def _taklit_adim(self, t):
        self._adim += 1; self.ilerleme.ata(8 + self._adim * 9, T.BILGI)
        if self._adim >= 10: t.stop(); self._indi(None)

    def _log(self, m):
        if shiboken6.isValid(self): self.log_et.setText(str(m)[:90]); self.ilerleme.ata(min(95, self.ilerleme._y + 2), T.BILGI)

    def _indi(self, _):
        if not shiboken6.isValid(self): return
        self.ilerleme.ata(100, T.CANLI); self.log_et.setText("Modeller indirildi ✓"); self.log_et.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.CANLI};"); self.sih.biten.add(4)
        for k, (a, _) in self.sat.items():
            if a.isChecked(): self._yuklu[k] = True
        self._topla()

    def _indirme_hata(self, m):
        if not shiboken6.isValid(self): return
        self.simdi.setEnabled(True); self.ilerleme.hide(); self.log_et.setText("İndirilemedi: " + m + " Tekrar deneyebilir ya da sonra indirebilirsin."); self.log_et.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.HATA_YAZI};")

    def _sonra(self): self.sih.durum["modeller"] = "sonra"; self.sih.biten.add(4); self.sih.git(5)


# ------------------------------------------------------------------ 6 Bitti
class BittiSayfasi(_Sayfa):
    def __init__(self, sih):
        super().__init__(sih); self.v.setSpacing(12)
        ik = QLabel(); ik.setPixmap(piksel("check-circle-2", 44, T.CANLI)); ik.setFixedHeight(52); self.v.addWidget(ik)
        self.v.addWidget(_baslik("Hazırsın")); self.v.addWidget(_govde("İstediğin zaman Ayarlar'dan her adımı yeniden açabilirsin."))
        self.ozet = QVBoxLayout(); self.ozet.setSpacing(6); self.v.addLayout(self.ozet); self.v.addStretch(1)
        b = QHBoxLayout(); b.setSpacing(8); self.dinle = Dugme("Dinlemeyi Başlat", "birincil", "play", 40); self.dinle.clicked.connect(lambda: sih.bitir(True)); b.addWidget(self.dinle)
        self.ana = Dugme("Ana Ekrana git", "ikincil", None, 40); self.ana.clicked.connect(lambda: sih.bitir(False)); b.addWidget(self.ana); b.addStretch(1); self.v.addLayout(b)

    def girildi(self):
        while self.ozet.count():
            w = self.ozet.takeAt(0).widget()
            if w: w.setParent(None); w.deleteLater()
        d = self.sih.durum
        for ad, ok, ek in (("Kick anahtarları", d["kick"], ""), ("Bağlantı", bool(d["baglanti"]), f" · {d['baglanti']}" if d["baglanti"] else " · sonra"),
                           ("YouTube", d["youtube"], "" if d["youtube"] else " · sonra"), ("Modeller", d["modeller"] == "simdi", " · indirildi" if d["modeller"] == "simdi" else " · sonra")):
            r = QHBoxLayout(); r.setSpacing(10); i = QLabel(); i.setPixmap(piksel("check" if ok else "circle", 16, T.CANLI if ok else T.YAZI3)); i.setFixedSize(18, 18); r.addWidget(i)
            t = QLabel(f"{ad}{ek}"); t.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI if ok else T.YAZI2};"); r.addWidget(t, 1)
            w = QWidget(); w.setLayout(r); self.ozet.addWidget(w)
        self.dinle.setEnabled(bool(d["kick"])); self.dinle.setToolTip("" if d["kick"] else "Önce Kick anahtarlarını girmelisin.")
