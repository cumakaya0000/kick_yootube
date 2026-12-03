"""Olay Detay 'Oto edit' bölümü (tasarım v3.1): katlanır; kesit.mp4'ten dikey, altyazılı oto_edit.mp4 üretir. Ham kesit HİÇ değişmez.
OtoEditBolumu: ata(olay_klasoru, kesit_var) · sinyaller: edit_degisti() (dosya oluştu/değişti), youtube_istegi()."""
from __future__ import annotations

import json
import os
from pathlib import Path

from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from arayuz import depo_edit as E
from arayuz import depo_f2 as D
from arayuz import depo_youtube as Y
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import AkisDuzeni, Anahtar, Cip, Dugme, dugme_kilitle, etiket
from arayuz.ortak.edit_bilesenler import Segment
from arayuz.ortak.ikon import ikon, piksel
from arayuz.ortak.v3_bilesenler import KuyrukSatiri, SinirKutusu, ZamanCubugu

_MM = {}


def _mm():
    """QtMultimedia + QtQuick ilk gerçekten video yüklenince içe aktarılır (açılış belleği); yoksa None."""
    if "m" not in _MM:
        try:
            from arayuz.ortak.mpv_once import once
            once()
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
            from arayuz.ortak.video_yuzey import VideoYuzey
            _MM["m"] = (QAudioOutput, QMediaPlayer, VideoYuzey)
        except Exception:       # noqa
            _MM["m"] = None
    return _MM["m"]

ADIMLAR = {"basliyor": "Başlıyor…", "ses_analiz": "Ses inceleniyor…", "transkript": "Altyazı hazırlanıyor…", "yuz_kamerasi": "Yüz kamerası aranıyor…",
           "plan": "Boşluklar kesiliyor, yerleşim planlanıyor…", "kodlama": "Dikey video kodlanıyor…", "bitti": "Bitti", "hata": "Hata"}
SECENEKLER = [("altyazi", "Altyazı"), ("zoom", "Yakınlaştırma"), ("bosluk", "Boşlukları kes")]
KANCA = {"1-2 sn": [1.0, 2.0], "1 sn": [1.0, 1.0], "2 sn": [2.0, 2.0]}


def varsayilanlar() -> dict:
    """Ayarlar → Oto edit'teki varsayılanlar (config oto_edit:)."""
    try:
        c = Y.config_oku("oto_edit")
    except Exception:       # noqa
        c = {}
    v = {k: bool(c.get(k, True)) for k, _ in SECENEKLER}
    try:
        from arayuz import depo_edit as E
        e = E.varsayilanlar()
        v["yorum"], v["son_alan"] = e["yorum"], e["son_alan"]
    except Exception:       # noqa
        v["yorum"], v["son_alan"] = "yagmur", 2.5
    v["kanca"] = c.get("kanca", "1-2 sn") if c.get("kanca") in KANCA else "1-2 sn"
    return v


def ayar_olustur(secenekler: dict, kanca="1-2 sn", yorum="yagmur", son_alan=2.5) -> dict:
    """Oto Edit ekranıyla aynı ayar sözlüğü (depo_edit.ayar_kur)."""
    from arayuz import depo_edit as E
    return E.ayar_kur({"altyazi": secenekler.get("altyazi", True), "zoom": secenekler.get("zoom", True), "bosluk": secenekler.get("bosluk", True),
                       "basta": kanca, "yorum": yorum, "son_alan": son_alan, "tak": True})


class _EditOynatici(QFrame):
    """oto_edit.mp4 için küçük 9:16 oynatıcı (ham oynatıcıdan ayrı kutu). Gizlenince dosya bırakılır."""
    def __init__(self):
        super().__init__()
        self.setObjectName("Kart")
        v = QVBoxLayout(self)
        v.setContentsMargins(12, 10, 12, 10)
        v.setSpacing(8)
        self.baslik = etiket("OTO EDİT · oto_edit.mp4", "mikro", T.SARI)
        v.addWidget(self.baslik)
        self.kutu = QFrame()
        self.kutu.setFixedSize(180, 320)
        self.kutu.setStyleSheet(f"background:{T.ZEMIN}; border-radius:{T.R_KUCUK}px;")
        kl = QVBoxLayout(self.kutu)
        kl.setContentsMargins(0, 0, 0, 0)
        self.oynat = None
        self.video = None
        self.ses = None
        self._yol = ""
        self._kl = kl
        self._yok_et = None
        v.addWidget(self.kutu, 0, Qt.AlignHCenter)
        k = QHBoxLayout()
        k.setSpacing(8)
        self.b = Dugme("", "ikincil", "play", 36, ipucu="Oynat / duraklat")
        self.b.clicked.connect(self._oynat)
        self.sure_et = QLabel("0:00 / 0:00")
        self.sure_et.setStyleSheet(f"{T.tip_qss('mono')} color:{T.YAZI2};")
        self.cubuk = ZamanCubugu(0)
        self.cubuk.saniye_degisti.connect(lambda sn: self.oynat and self.oynat.setPosition(int(sn * 1000)))
        k.addWidget(self.b)
        k.addWidget(self.sure_et)
        k.addWidget(self.cubuk, 1)
        v.addLayout(k)
        self.setFixedWidth(224)

    @staticmethod
    def _m(sn):
        sn = int(sn)
        return f"{sn // 60}:{sn % 60:02d}"

    def _yaz(self):
        if self.oynat is not None:
            self.sure_et.setText(f"{self._m(self.oynat.position() / 1000)} / {self._m(self.oynat.duration() / 1000)}")

    def _kur_oynatici(self):
        """Oynatıcı ilk gerekince kurulur, bırakılınca tamamen yok edilir (bellek)."""
        if self.oynat is not None:
            return True
        mm = _mm()
        if mm is None:
            if self._yok_et is None:
                self._yok_et = etiket("Bu bilgisayarda video önizlenemiyor. [Klasörü aç] ile dosyayı oynat.", "kucuk", T.YAZI2, kelime=True)
                self._kl.addWidget(self._yok_et)
            return False
        QAudioOutput, QMediaPlayer, VideoYuzey = mm
        try:
            self.video = VideoYuzey()
            self._kl.addWidget(self.video)
            self.oynat = QMediaPlayer(self)
            self.ses = QAudioOutput(self)
            self.oynat.setAudioOutput(self.ses)
            self.oynat.setVideoOutput(self.video.cikis)
            self.oynat.positionChanged.connect(lambda ms: (self.cubuk.konum_ata(ms / 1000), self._yaz()))
            self.oynat.durationChanged.connect(lambda ms: (self.cubuk.sure_ata(ms / 1000), self._yaz()))
            return True
        except Exception:       # noqa
            self._yok_et_goster()
            self.video = self.oynat = self.ses = None
            return False

    def _yok_et_goster(self):
        if self._yok_et is None:
            self._yok_et = etiket("Bu bilgisayarda video önizlenemiyor. [Klasörü aç] ile dosyayı oynat.", "kucuk", T.YAZI2, kelime=True)
            self._kl.addWidget(self._yok_et)

    def _oynat(self):
        if self.oynat is None:
            return
        if self.oynat.playbackState() == self._durum_sinifi().PlayingState:
            self.oynat.pause()
            self.b.setIcon(ikon("play", 18, T.YAZI))
        else:
            self.oynat.play()
            self.b.setIcon(ikon("pause", 18, T.YAZI))

    @staticmethod
    def _durum_sinifi():
        from PySide6.QtMultimedia import QMediaPlayer
        return QMediaPlayer.PlaybackState

    def yukle(self, yol: str):
        if not yol or yol == self._yol:
            return
        if not self._kur_oynatici():
            return
        self._yol = yol
        self.oynat.setSource(QUrl.fromLocalFile(yol))
        self.oynat.pause()

    def birak(self):
        """Oynatıcıyı ve video yüzeyini tamamen yok eder (kaynaklar serbest kalır); sonraki yukle() yeniden kurar."""
        if self.oynat is None:
            self._yol = ""
            return
        try:
            self.oynat.stop()
            self.oynat.setSource(QUrl())
            self.oynat.setVideoOutput(None)
        except Exception:       # noqa
            pass
        for n in (self.oynat, self.ses, self.video):
            try:
                n.deleteLater()
            except Exception:       # noqa
                pass
        self.oynat = self.ses = self.video = None
        self._yol = ""
        self.b.setIcon(ikon("play", 18, T.YAZI))
        self.sure_et.setText("0:00 / 0:00")


class OtoEditBolumu(QFrame):
    edit_degisti = Signal()
    youtube_istegi = Signal()
    oto_edit_istegi = Signal()
    _ilerleme_sig = Signal(str, int)

    def __init__(self):
        super().__init__()
        self.setObjectName("Kart")
        self.klasor: Path | None = None
        self.kesit_var = False
        self._uretiyor = False
        self._ayar_degisti = False
        self._json = {}
        self._oynatici = None
        self._ilerleme_sig.connect(self._ilerleme)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 10, 16, 12)
        v.setSpacing(10)
        # başlık satırı (katlanır)
        self.ust = QPushButton()
        self.ust.setCheckable(True)
        self.ust.setCursor(Qt.PointingHandCursor)
        self.ust.setFixedHeight(40)
        self.ust.setAccessibleName("Oto edit bölümünü aç ya da kapat")
        self.ust.setStyleSheet(f"QPushButton {{ border:none; background:transparent; text-align:left; color:{T.YAZI}; font-weight:700; padding:0 4px; }}"
                               f"QPushButton:hover {{ background:{T.HOVER}; border-radius:{T.R_GIRIS}px; }} QPushButton:focus {{ border:2px solid {T.SARI}; border-radius:{T.R_GIRIS}px; }}")
        uh = QHBoxLayout(self.ust)
        uh.setContentsMargins(6, 0, 6, 0)
        uh.setSpacing(10)
        self.ok = QLabel()
        self.ok.setPixmap(piksel("chevron-right", 16, T.YAZI2))
        self.ok.setAttribute(Qt.WA_TransparentForMouseEvents)
        ik = QLabel()
        ik.setPixmap(piksel("wand-2", 18, T.SARI))
        ik.setAttribute(Qt.WA_TransparentForMouseEvents)
        bs = QLabel("Oto edit — dikey, altyazılı sürüm")
        bs.setStyleSheet(f"{T.tip_qss('baslik2')} color:{T.YAZI}; background:transparent;")
        bs.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.durum_cip = Cip("edit yok", "gri")
        self.durum_cip.setAttribute(Qt.WA_TransparentForMouseEvents)
        for w in (self.ok, ik, bs):
            uh.addWidget(w)
        uh.addStretch(1)
        uh.addWidget(self.durum_cip)
        self.ust.toggled.connect(self._ac)
        v.addWidget(self.ust)
        # gövde
        self.govde = QWidget()
        ana = QHBoxLayout(self.govde)
        ana.setContentsMargins(0, 0, 0, 0)
        ana.setSpacing(16)
        sol = QWidget()
        sol.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        g = QVBoxLayout(sol)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(10)
        ana.addWidget(sol, 1)
        self.alt_et = etiket("Dikey 1080x1920 · altyazılı · ham kesit (kesit.mp4) değişmez; bu ayrı bir dosya: oto_edit.mp4", "kucuk", T.YAZI2, kelime=True)
        g.addWidget(self.alt_et)
        sw = QWidget()
        self.sec_lay = AkisDuzeni(sw, 16, 8)
        self.anahtarlar = {}
        v0 = varsayilanlar()
        for kod, ad in SECENEKLER:
            k = QWidget()
            h = QHBoxLayout(k)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(8)
            a = Anahtar(v0[kod])
            a.setAccessibleName(ad)
            a.toggled.connect(self._secenek_degisti)
            self.anahtarlar[kod] = a
            h.addWidget(a)
            h.addWidget(etiket(ad, "govde"))
            self.sec_lay.addWidget(k)
        g.addWidget(sw)
        g.addWidget(etiket("Sondaki alan", "govde_k"))
        self.s_son = Segment([(str(s_), a_) for a_, s_ in E.SON_ALAN], str(v0["son_alan"]), "Sondaki alan")
        self.s_son.secildi.connect(self._secenek_degisti)
        g.addWidget(self.s_son)
        g.addWidget(etiket("Yorumlar", "govde_k"))
        self.s_yorum = Segment(list(E.YORUM_MODLARI), v0["yorum"], "Yorumlar")
        self.s_yorum.secildi.connect(self._yorum_modu)
        g.addWidget(self.s_yorum)
        yk = QHBoxLayout()
        yk.setSpacing(10)
        self.yuz_et = etiket("", "kucuk", T.YAZI2)
        self.b_kutu = dugme_kilitle(Dugme("Kutuyu düzelt…", "ikincil", "crop", 36))
        self.b_kutu.clicked.connect(self._kutu_duzelt)
        yk.addWidget(etiket("Yüz kamerası:", "kucuk", T.YAZI))
        yk.addWidget(self.yuz_et, 1)
        yk.addWidget(self.b_kutu)
        g.addLayout(yk)
        self.ilerleme_yer = QVBoxLayout()
        g.addLayout(self.ilerleme_yer)
        self.mesaj = QLabel("")
        self.mesaj.setWordWrap(True)
        self.mesaj.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.UYARI}; background:transparent;")
        self.mesaj.hide()
        g.addWidget(self.mesaj)
        self.oyn_yer = QVBoxLayout()
        ana.addLayout(self.oyn_yer)
        bw = QWidget()
        self.btn_lay = AkisDuzeni(bw, 8, 8)
        self.b_uret = dugme_kilitle(Dugme("Hazırla", "birincil", "wand-2", 40))
        self.b_uret.clicked.connect(lambda: self._uret(False))
        self.b_yeniden = dugme_kilitle(Dugme("Yeniden üret", "ikincil", "rotate-cw", 40))
        self.b_yeniden.setToolTip("Aynı ayarla farklı çeşitlilik için yeni tohum")
        self.b_yeniden.clicked.connect(lambda: self._uret(True))
        self.b_klasor = dugme_kilitle(Dugme("Klasörü aç", "ikincil", "folder-open", 40))
        self.b_klasor.clicked.connect(lambda: self.klasor and D.dosya_ac(self.klasor))
        self.b_acik = dugme_kilitle(Dugme("Oto Edit'te aç", "ikincil", "wand-2", 40, ipucu="Başlık, açıklama ve toplu hazırlık için Oto Edit ekranı"))
        self.b_acik.clicked.connect(self.oto_edit_istegi.emit)
        for b in (self.b_uret, self.b_yeniden, self.b_klasor, self.b_acik):
            self.btn_lay.addWidget(b)
        g.addWidget(bw)
        g.addStretch(1)
        v.addWidget(self.govde)
        self.govde.hide()
        self._yaz()

    # ------------------------------------------------------------ dış API
    def ata(self, klasor, kesit_var: bool):
        yeni = Path(klasor) if klasor else None
        degisti = yeni != self.klasor
        self.klasor, self.kesit_var = yeni, bool(kesit_var)
        if degisti:
            self._ayar_degisti = False
            self.mesaj.hide()
            if self._oynatici is not None:
                self._oynatici.birak()
        self._oku()
        self._yaz()

    def birak(self):
        if self._oynatici is not None:
            self._oynatici.birak()

    def edit_var(self) -> bool:
        return bool(self.klasor and (self.klasor / "oto_edit.mp4").is_file())

    def secenekler(self) -> dict:
        return {k: a.isChecked() for k, a in self.anahtarlar.items()}

    def yorum_modu(self) -> str:
        return self.s_yorum.deger()

    def son_alan(self) -> float:
        return float(self.s_son.deger())

    def _yorum_modu(self, k):
        self._ayar_degisti = True
        self._yaz()
        if k == "secim" and self.klasor and self.kesit_var:
            from arayuz.ekranlar.yorum_secici import YorumSecici
            YorumSecici(self, str(self.klasor)).exec()

    # ------------------------------------------------------------ iç
    def _oku(self):
        try:
            self._json = json.loads((self.klasor / "oto_edit.json").read_text(encoding="utf-8")) if self.klasor else {}
        except Exception:       # noqa
            self._json = {}

    def _ac(self, a):
        self.govde.setVisible(a)
        self.ok.setPixmap(piksel("chevron-down" if a else "chevron-right", 16, T.YAZI2))
        if a:
            self._yaz()
        elif self._oynatici is not None:
            self._oynatici.birak()

    def _secenek_degisti(self, *_):
        self._ayar_degisti = True
        self._yaz()

    def _yuz_metni(self):
        yl = (self._json.get("yerlesim") or {}) if isinstance(self._json, dict) else {}
        kaynak, kutu = yl.get("yuz_kutusu_kaynak"), yl.get("yuz_kutusu")
        if not yl:
            return "Üretilince otomatik aranır."
        if kaynak == "elle" and kutu:
            return "Elle ayarlandı ✓"
        if kaynak == "elle":
            return "Kamerasız yerleşim seçildi"
        if kutu:
            return "Otomatik bulundu ✓"
        return "Bulunamadı; yatay oyun görüntüsü kullanıldı"

    def _yaz(self):
        var, kes, uretiyor = self.edit_var(), self.kesit_var, self._uretiyor
        self.durum_cip.yazi.setText("hazırlanıyor" if uretiyor else ("hazır" if var else "edit yok"))
        self.b_uret.setVisible(not var and not uretiyor)
        self.b_yeniden.setVisible(var and not uretiyor)
        self.b_yeniden.setEnabled(var and (self._ayar_degisti or True))
        self.b_klasor.setVisible(var)
        for w in (self.b_uret, self.b_yeniden, self.b_kutu):
            w.setEnabled(kes and not uretiyor)
        self.b_uret.setToolTip("" if kes else "Önce kesit inmeli.")
        self.b_kutu.setToolTip("" if kes else "Önce kesit inmeli.")
        self.yuz_et.setText(self._yuz_metni())
        for a in self.anahtarlar.values():
            a.setEnabled(not uretiyor)
        self.s_son.etkin_ata(not uretiyor)
        self.s_yorum.etkin_ata(not uretiyor)
        if self.govde.isVisible() and var:
            self._oyn_goster()
        elif self._oynatici is not None:
            self._oynatici.setVisible(False)

    def _oyn_goster(self):
        if self._oynatici is None:
            self._oynatici = _EditOynatici()
            self.oyn_yer.addWidget(self._oynatici, 0, Qt.AlignTop)
        self._oynatici.setVisible(True)
        self._oynatici.yukle(str(self.klasor / "oto_edit.mp4"))

    # ------------------------------------------------------------ üretim
    def _temizle_ilerleme(self):
        while self.ilerleme_yer.count():
            w = self.ilerleme_yer.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()

    def _ilerleme(self, adim, yuzde):
        if not self._uretiyor:
            return
        if self.ilerleme_yer.count() == 0:
            self.ilerleme_yer.addWidget(KuyrukSatiri("wand-2", "oto_edit.mp4", ("Üretiliyor", "sari"), yuzde, ADIMLAR.get(adim, adim), []))
            return
        s = self.ilerleme_yer.itemAt(0).widget()
        s.ayarla("wand-2", "oto_edit.mp4", ("Üretiliyor", "sari"), yuzde, f"{ADIMLAR.get(adim, adim)} %{yuzde}", [])

    def _ayarlar(self, zorla, ek=None):
        a = ayar_olustur(self.secenekler(), varsayilanlar().get("kanca", "1-2 sn"), self.yorum_modu(), self.son_alan())
        if zorla:
            a["zorla"] = True
            a["tohum"] = int.from_bytes(os.urandom(3), "big")      # aynı ayarla farklı çeşitlilik
        if ek:
            a.update(ek)
            a["zorla"] = True
        return a

    def _uret(self, zorla=False, ek=None):
        if self._uretiyor or not self.klasor or not self.kesit_var:
            return
        self._uretiyor = True
        self.mesaj.hide()
        self._temizle_ilerleme()
        if self._oynatici is not None:
            self._oynatici.birak()
        self._yaz()
        self._ilerleme("basliyor", 0)
        klasor, ayar = str(self.klasor), self._ayarlar(zorla, ek)
        imza = self.klasor

        def is_():
            from olayani import edit_kuyrugu, medya
            try:
                a = edit_kuyrugu.yorum_hazirla(klasor, ayar)
            except Exception:       # noqa
                a = ayar
            return medya.oto_edit_uret(klasor, a, lambda adim, y: self._ilerleme_sig.emit(adim, y))

        def bitti(r):
            if imza != self.klasor:
                return
            self._uretiyor = False
            self._temizle_ilerleme()
            self._oku()
            durum = (r or {}).get("durum")
            hatalar = (r or {}).get("hatalar") or []
            if durum == "hata" or not self.edit_var():
                self._mesaj(f"Edit hazırlanamadı: {hatalar[0] if hatalar else 'bilinmeyen sorun'}", hata=True)
            elif durum == "atlandi":
                self._mesaj("Bu ayarla zaten hazırlandı. Farklı bir sonuç için [Yeniden üret]'e bas.")
            else:
                self.mesaj.hide()
            if (r or {}).get("uyarilar"):
                self._mesaj(str(r["uyarilar"][0]))
            self._ayar_degisti = False
            self._yaz()
            self.edit_degisti.emit()

        def hata(e):
            if imza != self.klasor:
                return
            self._uretiyor = False
            self._temizle_ilerleme()
            self._mesaj(f"Edit hazırlanamadı: {D.hata_metni(e)}", hata=True)
            self._yaz()
        D.arka(is_, ok=bitti, hata=hata)

    def _mesaj(self, m, hata=False):
        self.mesaj.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.HATA_YAZI if hata else T.UYARI}; background:transparent;")
        self.mesaj.setText(m + (" [Tekrar dene] düğmesiyle yeniden deneyebilirsin." if hata else ""))
        self.mesaj.show()

    def _kutu_duzelt(self):
        if not self.klasor or not self.kesit_var:
            return
        from arayuz.ekranlar.yuz_kutusu_diyalogu import YuzKutusuDiyalogu
        kutu = ((self._json.get("yerlesim") or {}).get("yuz_kutusu")) if isinstance(self._json, dict) else None
        if isinstance(kutu, (list, tuple)) and len(kutu) == 4:
            kutu = dict(zip("xywh", kutu))
        d = YuzKutusuDiyalogu(self, str(self.klasor / "kesit.mp4"), kutu if isinstance(kutu, dict) else None)
        if d.exec() == d.DialogCode.Accepted and d.sonuc:
            self._uret(True, {"yuz_kutusu": d.sonuc["yuz_kutusu"], "yuz_ara": d.sonuc["yuz_ara"]})
