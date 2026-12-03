"""Canlı önizleme köprüsü (docs/tasarim.md §17, docs/servis_api.md §14).
Arayüzdeki bütün önizleme parçaları (kart karesi, canlı video, hizalı chat) servise BURADAN konuşur. Servis çağrıları
arka plan işçisinde yapılır; sonuçlar Qt sinyaliyle gelir. Kök kural: önizleme hata verirse sessizce durur (yalnız log),
chat dinlemeyi / kesiti / uyarı bandını asla etkilemez.

GÜVENLİK: köprü `baslat()` çağrılmadıkça PASİFTİR (aktif=False): ağ yok, detay_acik yok, video yok. Uygulama girişi
(giris.py) bir kez baslat() der; testler çağırmaz (ağsız kalır)."""
import logging
import os
import shiboken6

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication

from .calisanlar import arka_plan

log = logging.getLogger("olayani.arayuz.onizleme")
try:
    from olayani.onizleme import metni_temizle as _tem       # adres/jeton log'a sızmasın
except Exception:      # noqa
    def _tem(s): return type(s).__name__


class OnizlemeKopru(QObject):
    kare_hazir = Signal(str, str, float)      # (kanal, jpg yolu, zaman)
    adres_degisti = Signal(str)               # kanal: adres tazelendi
    canliya_atlandi = Signal(str)
    durum_degisti = Signal(str, dict)         # (kanal, onizleme_durumu sonucu)
    ayar_degisti = Signal(dict)
    kullanim_degisti = Signal(dict)
    sinir_doldu = Signal()
    gorunur_degisti = Signal(bool)
    chat_geldi = Signal(str, list)            # (kanal, list[ChatMesaj]) — servisin tek tek akan canlı chat'i
    aktif_degisti = Signal(bool)
    bekci_degisti = Signal(bool, dict)        # bellek bekçisi önizlemeyi durdurdu (True) / yeniden açıldı (False); dict: {rss_mb, esik_mb}
    _ham = Signal(object)                     # servis iş parçacığından gelen ham olay

    def __init__(self, depo):
        super().__init__(depo)
        self.depo = depo; self.sv = depo.sv; self.aktif = False; self.detay = ""; self.gorunur = True
        self.ayar = {"kart_sikligi_sn": 6, "detay_video": True, "kapali": False, "gunluk_sinir_mb": None}
        self.kullanim = {}; self.sinir_dolu = False
        self.bekci = {"durdu": False}
        self.durumlar = {}; self.kareler = {}            # kanal -> {...}; kanal -> (yol, zaman)
        self._bayrak = set(); self._pencere = None
        self._ham.connect(self._olay)
        self.t_durum = QTimer(self); self.t_durum.setInterval(2000); self.t_durum.timeout.connect(self._durum_yokla)
        self.t_chat = QTimer(self); self.t_chat.setInterval(500); self.t_chat.timeout.connect(self._chat_yokla)
        self.t_gorunur = QTimer(self); self.t_gorunur.setInterval(1000); self.t_gorunur.timeout.connect(self._gorunur_yokla)

    # ------------------------------------------------------------ yaşam
    @property
    def var_mi(self):
        return all(hasattr(self.sv, a) for a in ("onizleme_adresi", "onizleme_konum", "onizleme_detay_acik", "kart_kare"))

    def baslat(self, sahte=None):
        """Önizleme servisini (yoksa) başlatır ve olayları dinler. Birden çok çağrı zararsız."""
        if self.aktif or not self.var_mi: return
        if not sahte and not self.gercek_izinli(): return       # gerçek ağ önizlemesi yalnız gerçek açılışta (test/offscreen/ajan denemesi koruması)
        if self._etiket("baslat"): return
        def yap():
            f = self.sv.onizleme_baslat
            f() if sahte is None else f(sahte=sahte)
            self.sv.onizleme_dinle(lambda o: self._ham.emit(o))
            return self.sv.onizleme_ayar_oku()
        def ok(a):
            if not shiboken6.isValid(self): return
            self.aktif = True
            if isinstance(a, dict): self.ayar.update(a)
            self.t_gorunur.start(); self.aktif_degisti.emit(True); self.bekci_sor()
            if self.detay: self.detay_ac(self.detay)
        arka_plan(yap, ok=ok, hata=lambda e: log.warning("önizleme başlatılamadı: %s", _tem(e)))

    @staticmethod
    def gercek_izinli():
        """Gerçek (sahte olmayan) önizleme YALNIZ uygulama.py'nin kurduğu OLAYANI_GERCEK_ACILIS=1 iken; offscreen/pytest'te asla."""
        return (os.environ.get("OLAYANI_GERCEK_ACILIS") == "1" and os.environ.get("QT_QPA_PLATFORM") != "offscreen"
                and not os.environ.get("PYTEST_CURRENT_TEST"))

    def _etiket(self, ad):
        if ad in self._bayrak: return True
        self._bayrak.add(ad); return False

    def pencere_izle(self, pencere):
        """Pencere küçültüldüğünde/gizlendiğinde/başka masaüstündeyken servise 'görünür değil' denir (kart 60 sn'ye düşer)."""
        self._pencere = pencere

    def _gorunur_yokla(self):
        p = self._pencere
        if p is None or not shiboken6.isValid(p): return
        try:
            wh = p.windowHandle()
            g = bool(p.isVisible() and not p.isMinimized() and (wh is None or wh.isExposed() or QGuiApplication.platformName() == "offscreen"))
        except RuntimeError:
            return
        if g != self.gorunur:
            self.gorunur = g
            arka_plan(lambda: self.sv.onizleme_gorunur(g), hata=lambda e: log.info("görünürlük bildirilemedi: %s", _tem(e)))
            self.gorunur_degisti.emit(g)

    # ------------------------------------------------------------ ayar / durum
    def ayar_yenile(self):
        if not self.aktif: return
        def ok(a):
            if shiboken6.isValid(self) and isinstance(a, dict): self.ayar.update(a); self.ayar_degisti.emit(dict(self.ayar))
        arka_plan(self.sv.onizleme_ayar_oku, ok=ok, hata=lambda e: None)

    # ------------------------------------------------------------ bellek bekçisi (servis_api §15)
    def bekci_sor(self):
        f = getattr(self.sv, "onizleme_bekci_durumu", None)
        if f is None or not self.aktif: return
        arka_plan(f, ok=lambda d: shiboken6.isValid(self) and isinstance(d, dict) and self._bekci_ata(bool(d.get("durdu")), d), hata=lambda e: None)

    def bekci_yeniden_ac(self):
        """[Önizlemeyi aç]: bekçi bayrağını kaldırır (RSS hâlâ yüksekse en geç 10 sn'de yine durur)."""
        f = getattr(self.sv, "onizleme_bekci_yeniden_ac", None)
        if f is None: return
        arka_plan(f, ok=lambda d: shiboken6.isValid(self) and self._bekci_ata(bool((d or {}).get("durdu")), d or {}), hata=lambda e: log.info("bekçi açılamadı: %s", _tem(e)))

    def _bekci_ata(self, durdu, d=None):
        d = dict(d or {}); onceki = bool(self.bekci.get("durdu"))
        self.bekci = {**d, "durdu": bool(durdu)}
        if durdu:
            self.kareler.clear()                       # kart kareleri bırakılır (bellek)
            try:
                from . import kartlar; kartlar._pm_onbellek.clear()
            except Exception: pass
        if durdu != onceki: self.bekci_degisti.emit(bool(durdu), self.bekci)

    def kapali_mi(self): return bool(self.ayar.get("kapali"))

    def _durum_yokla(self):
        k = self.detay
        if not k or "durum" in self._bayrak: return
        self._bayrak.add("durum")
        def ok(d):
            self._bayrak.discard("durum")
            if shiboken6.isValid(self) and isinstance(d, dict):
                self.durumlar[k] = d
                if d.get("durum") == "bekci_durdu" and not self.bekci.get("durdu"): self._bekci_ata(True, d.get("bekci") or {})
                self.durum_degisti.emit(k, d)
        def hata(e): self._bayrak.discard("durum")
        arka_plan(lambda: self.sv.onizleme_durumu(k), ok=ok, hata=hata)

    def durum(self, kanal): return self.durumlar.get(kanal) or {}

    # ------------------------------------------------------------ detay (Yayıncı Detay)
    def detay_ac(self, kanal):
        """Yayıncı Detay açıldı (kanal) / kapandı (''). Servis: açıkken o kanalın kartı durur, chat akışı başlar."""
        self.detay = kanal or ""
        if not self.aktif: return
        k = self.detay
        arka_plan(lambda: self.sv.onizleme_detay_acik(k), hata=lambda e: log.info("detay_acik hatası: %s", _tem(e)))
        if k: self.t_chat.start(); self.t_durum.start(); self._durum_yokla()
        else: self.t_chat.stop(); self.t_durum.stop()         # detay yokken durum sorgusu uyanmaz

    def _chat_yokla(self):
        k = self.detay
        if not k or "chat" in self._bayrak: return
        self._bayrak.add("chat")
        def ok(l):
            self._bayrak.discard("chat")
            if shiboken6.isValid(self) and l and self.detay == k: self.chat_geldi.emit(k, list(l))
        def hata(e): self._bayrak.discard("chat")
        arka_plan(lambda: self.sv.onizleme_chat_al(k, 500), ok=ok, hata=hata)

    # ------------------------------------------------------------ kart karesi
    def kare_sor(self, kanal):
        """Servisin elindeki son kare (varsa) `kare_hazir` ile gelir; açılışta ve detaydan dönünce çağrılır."""
        if not self.aktif or self.bekci.get("durdu") or not self.gorunur: return      # pencere gizli/küçük: kart yenilemesi TAM durur
        def ok(r):
            if shiboken6.isValid(self) and isinstance(r, dict) and r.get("yol"):
                self.kareler[kanal] = (r["yol"], float(r.get("zaman") or 0)); self.kare_hazir.emit(kanal, r["yol"], float(r.get("zaman") or 0))
        arka_plan(lambda: self.sv.kart_kare(kanal), ok=ok, hata=lambda e: None)

    def kare(self, kanal): return self.kareler.get(kanal)

    # ------------------------------------------------------------ servis olayları
    def _olay(self, o):
        if not shiboken6.isValid(self) or not isinstance(o, dict): return
        t = o.get("tur"); k = o.get("kanal", "")
        if t == "kart_kare_hazir":
            if self.bekci.get("durdu"): return
            self.kareler[k] = (o.get("yol", ""), float(o.get("zaman") or 0)); self.kare_hazir.emit(k, o.get("yol", ""), float(o.get("zaman") or 0))
        elif t == "bekci_durdurdu": self._bekci_ata(True, {"rss_mb": o.get("rss_mb"), "esik_mb": o.get("esik_mb")})
        elif t == "bekci_acildi": self._bekci_ata(False, {"rss_mb": o.get("rss_mb"), "esik_mb": o.get("esik_mb")})
        elif t == "adres_degisti": self.adres_degisti.emit(k)
        elif t == "canliya_atlandi": self.canliya_atlandi.emit(k)
        elif t == "durum_degisti": self._durum_yokla()
        elif t == "ayar_degisti": self.ayar_yenile()
        elif t == "sinir_doldu": self.sinir_dolu = True; self.sinir_doldu.emit(); self._durum_yokla()
        elif t == "kullanim_degisti":
            self.kullanim = {a: b for a, b in o.items() if a not in ("no", "tur")}
            self.sinir_dolu = bool(self.kullanim.get("doldu") or self.kullanim.get("durdu")); self.kullanim_degisti.emit(self.kullanim)


def kopru(depo):
    """Depo başına tek köprü."""
    k = getattr(depo, "_onizleme_kopru", None)
    if k is None or not shiboken6.isValid(k):
        k = OnizlemeKopru(depo); depo._onizleme_kopru = k
    return k
