"""Oto Edit ekranı (docs/oto_edit_v2.md §3). pencere.py: OtoEditEkrani(depo, pencere). Parametre: ac(olay=(tarih,no)|Olay|klasör, sekme="duzenle"|"hazir").
Sekme 1 Düzenle: kesitli olaylar (çoklu seçim) + ayarlar + başlık/açıklama; [Seçilenleri hazırla] tek tıkla bitmiş video.
Sekme 2 Atılmaya hazır: biten videolar (oynat, metni düzenle, klasör, YouTube'a gönder, yüklendi işareti, kaldır).
Ağır işler iş parçacığında; ekran gizlenince oynatıcılar dosyayı bırakır; çizim/yoklama yalnız ekran görünürken."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QFontMetrics, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QGridLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy,
                               QVBoxLayout, QWidget)

from arayuz import depo_edit as E
from arayuz import depo_f2 as D
from arayuz import depo_youtube as Y
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import AkisDuzeni, BosDurum, Cip, DiyalogTaban, Dugme, Onay, dugme_kilitle, etiket, panoya
from arayuz.ortak.edit_bilesenler import Segment, Tik, anahtar_satiri
from arayuz.ortak.kartlar import Sayfa
from arayuz.ortak.v3_bilesenler import KuyrukSatiri, SahteVeriBandi

BASLIK_EN_COK = 60
YOKLA_MS = 1500
ADIM = {"": "Sırada", "yorum": "Yorumlar hazırlanıyor…", "yorum_gorselleri": "Yorumlar hazırlanıyor…", "oto_edit": "Video kodlanıyor…",
        "metin": "Başlık ve açıklama yazılıyor…", "hazir": "Hazır klasörüne konuyor…"}


def _alan_qss():
    return (f"QLineEdit, QPlainTextEdit {{ background:{T.ZEMIN}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_GIRIS}px; "
            f"color:{T.YAZI}; padding:8px 12px; selection-background-color:{T.MARKA}; }}"
            f"QLineEdit:focus, QPlainTextEdit:focus {{ border:2px solid {T.SARI}; }} QLineEdit:disabled, QPlainTextEdit:disabled {{ color:{T.YAZI3}; }}")


class _Kart(QFrame):
    def __init__(self, baslik="", sag: QWidget | None = None, ic=16):
        super().__init__()
        self.setObjectName("Kart")
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(ic, 14, ic, ic)
        self.v.setSpacing(10)
        if baslik or sag:
            h = QHBoxLayout()
            h.setSpacing(8)
            self.baslik = etiket(baslik.upper(), "mikro", T.YAZI2)
            h.addWidget(self.baslik)
            h.addStretch(1)
            if sag is not None:
                h.addWidget(sag)
            self.v.addLayout(h)


def _sure(sn):
    sn = int(round(float(sn or 0)))
    return f"{sn // 60}:{sn % 60:02d}"


def _boyut(b):
    b = float(b or 0)
    return f"{b / 1e6:.0f} MB" if b >= 1e6 else f"{b / 1e3:.0f} KB"


def _kapak_pm(yol, w, h):
    """Kapak küçültülerek çözülür (tam boy açılmaz), küçük LRU önbellek."""
    from arayuz.ortak import kucuk_resim as KR
    return KR.pixmap(yol, w, h) if yol else None


# ============================================================== olay satırı
class _OlaySatiri(QFrame):
    tiklandi = Signal(str)          # satıra basıldı → bu olay "şu anki"
    secim = Signal(str, bool)

    def __init__(self, o):
        super().__init__()
        self.o = o
        self.k = o["klasor"]
        self.setObjectName("OlaySatiri")
        self.setFixedHeight(64)
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 0, 10, 0)
        h.setSpacing(10)
        self.tik = Tik(False, f"Seç: #{o.get('no', 0):03d} {o.get('yayinci', '')}")
        self.tik.toggled.connect(lambda a: self.secim.emit(self.k, a))
        h.addWidget(self.tik)
        self.kapak = QLabel()
        self.kapak.setFixedSize(30, 53)
        self.kapak.setAlignment(Qt.AlignCenter)
        self.kapak.setStyleSheet(f"background:{T.YUKSELTILMIS}; border-radius:5px;")
        h.addWidget(self.kapak)
        m = QVBoxLayout()
        m.setSpacing(1)
        m.setAlignment(Qt.AlignVCenter)
        self.b = QLabel()
        self.b.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; background:transparent;")
        self.a = QLabel()
        self.a.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        for w in (self.b, self.a):
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            w.setMinimumWidth(0)
            m.addWidget(w)
        h.addLayout(m, 1)
        self.cip = Cip("", "gri")
        h.addWidget(self.cip)
        self.secili_mi = False
        self.guncelle(o, None)

    def guncelle(self, o, is_):
        self.o = o
        self.kapak.setPixmap(piksel_k())
        if o.get("kapak"):
            from arayuz.ortak import kucuk_resim as KR
            KR.iste(o.get("kapak"), 30, 53, lambda pm: self.kapak.setPixmap(pm) if pm is not None else None, self.kapak)
        self._b = f"#{int(o.get('no') or 0):03d} · {o.get('yayinci', '')} · {str(o.get('saat', ''))[:5]}"
        self._a = f"Puan {int(o.get('puan') or 0)} · video değeri {int(o.get('videoluk') or 0)}" + (f" · {_sure(o['sure_sn'])}" if o.get("sure_sn") else "")
        durum = (is_ or {}).get("durum")
        if durum == "calisiyor":
            t, ton = f"Hazırlanıyor %{int(is_.get('yuzde') or 0)}", "sari"
        elif durum == "bekliyor":
            t, ton = "Sırada", "bilgi"
        elif durum == "hata":
            t, ton = "Hata", "hata"
        elif o.get("hazir"):
            t, ton = "Hazır", "canli"
        elif o.get("edit"):
            t, ton = "Edit var", "gri"
        else:
            t, ton = "Henüz yok", "gri"
        self.cip.yazi.setText(t)
        self.cip.setToolTip((is_ or {}).get("hata") or "")
        self._yaz()

    def secili_yap(self, a):
        self.secili_mi = a
        self.setStyleSheet(f"QFrame#OlaySatiri {{ background:{T.SECILI_RGBA if a else T.KART}; border:1px solid {T.MARKA if a else T.CIZGI}; border-radius:{T.R_GIRIS}px; }}")

    def _yaz(self):
        w = max(40, self.b.width() or 200)
        self.b.setText(QFontMetrics(self.b.font()).elidedText(self._b, Qt.ElideRight, w))
        self.a.setText(QFontMetrics(self.a.font()).elidedText(self._a, Qt.ElideRight, w))
        self.b.setToolTip(self._b)
        self.a.setToolTip(self._a)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._yaz()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.tiklandi.emit(self.k)
        super().mousePressEvent(e)


def piksel_k():
    from arayuz.ortak.ikon import piksel
    return piksel("video", 18, T.YAZI3)


# ============================================================== Hesap düzenle diyaloğu
class _HesapDiyalogu(DiyalogTaban):
    def __init__(self, parent, liste):
        super().__init__(parent, 520, "Yayıncının hesapları")
        self.liste = [dict(h) for h in liste]
        self.sonuc = None
        self.govde.addWidget(etiket("Bağlantıyı yaz ya da boş bırak. Yalnız tikli hesaplar açıklamaya girer.", "kucuk", T.YAZI2, kelime=True))
        self.alanlar = []
        for h in self.liste:
            sat = QHBoxLayout()
            sat.setSpacing(8)
            t = Tik(bool(h.get("acik")), f"{h['tur']} açıklamada olsun")
            e = QLineEdit(h.get("url") or "")
            e.setPlaceholderText("https://…")
            e.setMinimumHeight(38)
            e.setStyleSheet(_alan_qss())
            e.setAccessibleName(f"{h['tur']} bağlantısı")
            ad = etiket(h["tur"], "govde")
            ad.setFixedWidth(84)
            sat.addWidget(t)
            sat.addWidget(ad)
            sat.addWidget(e, 1)
            self.govde.addLayout(sat)
            self.alanlar.append((t, e))
        self.hata = etiket("", "kucuk", T.HATA_YAZI, kelime=True)
        self.hata.hide()
        self.govde.addWidget(self.hata)
        sol, sag = self.butonlar("Vazgeç", "Kaydet")
        sag.clicked.disconnect()
        sag.clicked.connect(self._kaydet)

    def _kaydet(self):
        for h, (t, e) in zip(self.liste, self.alanlar):
            url = e.text().strip()
            if url and not url.lower().startswith("https://"):
                self.hata.setText(f"{h['tur']} bağlantısı https:// ile başlamalı.")
                self.hata.show()
                return
            h["url"], h["acik"], h["kaynak"] = url, bool(t.isChecked() and url), "elle" if url != (h.get("url") or "") else h.get("kaynak")
        self.sonuc = self.liste
        self.accept()


# ============================================================== Düzenle sekmesi
class DuzenleSekmesi(QWidget):
    def __init__(self, ekran):
        super().__init__()
        self.ekran = ekran
        self.olaylar: list[dict] = []
        self.satirlar: dict[str, _OlaySatiri] = {}
        self.sec: set[str] = set()
        self.simdiki: str | None = None
        self.isler: dict[str, dict] = {}
        self._yerlesim = None
        self._metin_klasor: str | None = None
        self._hesaplar: list[dict] = []
        self._yazma_t = QTimer(self)
        self._yazma_t.setSingleShot(True)
        self._yazma_t.setInterval(800)
        self._yazma_t.timeout.connect(self._metni_kaydet)
        self._yz = False
        self._onceki_is = None
        self.sec_ayar = E.varsayilanlar()
        self.gl = QGridLayout(self)
        self.gl.setContentsMargins(0, 0, 0, 0)
        self.gl.setSpacing(16)
        self._kur_liste()
        self._kur_ayar()
        self._kur_onizleme()
        self._kur_metin()
        self._yerlestir(True)
        self._ayar_yaz()
        self._metin_ac(None)

    # ------------------------------------------------------------ kartlar
    def _kur_liste(self):
        self.liste_k = _Kart("Kesiti olan olaylar")
        ust = QHBoxLayout()
        ust.setSpacing(8)
        self.sayi_et = etiket("", "kucuk", T.YAZI2)
        self.b_hepsi = Dugme("Hepsini seç", "ikincil", None, 36)
        self.b_hepsi.clicked.connect(self._hepsini_sec)
        self.b_temiz = Dugme("Seçimi temizle", "ikincil", None, 36)
        self.b_temiz.clicked.connect(self._secimi_temizle)
        ust.addWidget(self.sayi_et, 1)
        ust.addWidget(self.b_hepsi)
        ust.addWidget(self.b_temiz)
        self.liste_k.v.addLayout(ust)
        self.alan = QScrollArea()
        self.alan.setWidgetResizable(True)
        self.alan.setFrameShape(QFrame.NoFrame)
        self.alan.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.alan.setMinimumHeight(260)
        self.iw = QWidget()
        self.iw.setStyleSheet("background:transparent;")
        self.il = QVBoxLayout(self.iw)
        self.il.setContentsMargins(0, 0, 4, 0)
        self.il.setSpacing(6)
        self.bos = BosDurum("clapperboard", "Kesiti inmiş olay yok", "Olay olunca kesit kendiliğinden iner. Birazdan tekrar bak ya da Olaylar ekranını aç.")
        self.il.addWidget(self.bos)
        self.il.addStretch(1)
        self.alan.setWidget(self.iw)
        self.liste_k.v.addWidget(self.alan, 1)
        self.ilerleme_yer = QVBoxLayout()
        self.ilerleme_yer.setSpacing(6)
        self.liste_k.v.addLayout(self.ilerleme_yer)
        self.mesaj = etiket("", "kucuk", T.HATA_YAZI, kelime=True)
        self.mesaj.hide()
        self.liste_k.v.addWidget(self.mesaj)
        alt = QHBoxLayout()
        alt.setSpacing(8)
        self.b_hazirla = dugme_kilitle(Dugme("Seçilenleri hazırla (0)", "birincil", "wand-2", 48))
        self.b_hazirla.clicked.connect(self._hazirla)
        self.b_hazirla.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.b_durdur = dugme_kilitle(Dugme("Durdur", "ikincil", "square", 48, ipucu="Bekleyen ve süren bütün hazırlıkları durdurur"))
        self.b_durdur.clicked.connect(self._durdur)
        alt.addWidget(self.b_hazirla, 1)
        alt.addWidget(self.b_durdur)
        self.liste_k.v.addLayout(alt)
        self.alt_not = etiket("Her seçili olay için bitmiş dikey video, kapak, başlık ve açıklama \"Atılmaya hazır\" sekmesine konur. Ham kesit değişmez.", "kucuk", T.YAZI3, kelime=True)
        self.liste_k.v.addWidget(self.alt_not)

    def _kur_ayar(self):
        self.ayar_k = _Kart("Video ayarları")
        v = self.ayar_k.v
        v.addWidget(etiket("Başta tepki anı", "govde_k"))
        self.s_basta = Segment([(a, a) for a, _ in E.BASTA], self.sec_ayar["basta"], "Başta tepki anı")
        self.s_basta.secildi.connect(lambda k: self._ayar_degisti("basta", k))
        v.addWidget(self.s_basta)
        v.addWidget(etiket("Sondaki alan", "govde_k"))
        self.s_son = Segment([(str(s), a) for a, s in E.SON_ALAN], str(self.sec_ayar["son_alan"]), "Sondaki alan")
        self.s_son.secildi.connect(lambda k: self._ayar_degisti("son_alan", float(k)))
        v.addWidget(self.s_son)
        self.son_not = etiket("Tepki anı tekrar eder; yorumlar bu alanda ekrana düşer.", "kucuk", T.YAZI2, kelime=True)
        v.addWidget(self.son_not)
        v.addWidget(etiket("Yorumlar", "govde_k"))
        self.s_yorum = Segment(list(E.YORUM_MODLARI), self.sec_ayar["yorum"], "Yorumlar")
        self.s_yorum.secildi.connect(self._yorum_modu)
        v.addWidget(self.s_yorum)
        self.yorum_not = etiket("", "kucuk", T.YAZI2, kelime=True)
        v.addWidget(self.yorum_not)
        satir = QHBoxLayout()
        satir.setSpacing(8)
        self.b_sec = dugme_kilitle(Dugme("Yorumları seç…", "ikincil", "message-square", 40))
        self.b_sec.clicked.connect(self._yorum_sec)
        self.sec_et = etiket("", "kucuk", T.YAZI2)
        satir.addWidget(self.b_sec)
        satir.addWidget(self.sec_et, 1)
        self.sec_satir = QWidget()
        self.sec_satir.setLayout(satir)
        satir.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.sec_satir)
        self.anh = {}
        w = QWidget()
        lay = AkisDuzeni(w, 20, 8)
        for kod, ad, ip in (("altyazi", "Altyazı", ""), ("zoom", "Yakınlaştırma", ""), ("bosluk", "Boşlukları kes", "Sessiz boşlukları keser"),
                            ("tak", "\"Tak\" sesi", "Yorum düşerken hafif ses")):
            kw, a = anahtar_satiri(ad, bool(self.sec_ayar.get(kod, True)), ip)
            a.toggled.connect(lambda x, k=kod: self._ayar_degisti(k, bool(x)))
            self.anh[kod] = a
            lay.addWidget(kw)
        v.addSpacing(2)
        v.addWidget(w)

    def _kur_onizleme(self):
        from arayuz.ekranlar.oto_edit_bolumu import _EditOynatici
        self.onizleme_k = _Kart("Önizleme")
        self.oyn = _EditOynatici()
        self.oyn.setObjectName("OynBox")
        self.oyn.setStyleSheet("QFrame#OynBox{border:none; background:transparent;}")
        self.oyn.baslik.setText("HAZIR VİDEO")
        self.oyn.setFixedWidth(250)
        self.oyn.sure_et.setMinimumWidth(86)
        self.onizleme_k.v.addWidget(self.oyn, 0, Qt.AlignHCenter)
        self.kapak_et = QLabel()
        self.kapak_et.setFixedSize(144, 256)
        self.kapak_et.setAlignment(Qt.AlignCenter)
        self.kapak_et.setStyleSheet(f"background:{T.ZEMIN}; border-radius:{T.R_KUCUK}px; color:{T.YAZI3};")
        self.kapak_et.hide()
        self.onizleme_k.v.addWidget(self.kapak_et, 0, Qt.AlignHCenter)
        self.oyn_not = etiket("", "kucuk", T.YAZI2, kelime=True)
        self.onizleme_k.v.addWidget(self.oyn_not)

    def _kur_metin(self):
        self.metin_k = _Kart("Başlık ve açıklama")
        v = self.metin_k.v
        self.metin_ust = etiket("", "kucuk", T.YAZI2, kelime=True)
        v.addWidget(self.metin_ust)
        bh = QHBoxLayout()
        bh.addWidget(etiket("Başlık", "govde_k"))
        bh.addStretch(1)
        self.baslik_say = etiket("0/60", "kucuk", T.YAZI3)
        bh.addWidget(self.baslik_say)
        v.addLayout(bh)
        self.baslik = QLineEdit()
        self.baslik.setMaxLength(BASLIK_EN_COK)
        self.baslik.setMinimumHeight(42)
        self.baslik.setPlaceholderText("Videonun başlığı")
        self.baslik.setStyleSheet(_alan_qss())
        self.baslik.setAccessibleName("Başlık")
        self.baslik.textChanged.connect(self._yazildi)
        v.addWidget(self.baslik)
        v.addWidget(etiket("Açıklama (senin yazdığın metin)", "govde_k"))
        self.aciklama = QPlainTextEdit()
        self.aciklama.setMinimumHeight(110)
        self.aciklama.setPlaceholderText("Açıklamayı kendin yaz; ya da aşağıdan yapay zekâ yazsın.")
        self.aciklama.setStyleSheet(_alan_qss())
        self.aciklama.setAccessibleName("Açıklama")
        self.aciklama.textChanged.connect(self._yazildi)
        v.addWidget(self.aciklama)
        # yapay zekâ
        self.not_ = QLineEdit()
        self.not_.setMinimumHeight(40)
        self.not_.setPlaceholderText("İstersen yapay zekâya kısa bir not yaz (ör. \"yayıncı oyundan attı\")")
        self.not_.setStyleSheet(_alan_qss())
        self.not_.setAccessibleName("Yapay zekâya not")
        v.addWidget(self.not_)
        yh = QHBoxLayout()
        yh.setSpacing(8)
        self.b_yz = dugme_kilitle(Dugme("Yapay zekâ yazsın", "ikincil", "sparkles", 40))
        self.b_yz.clicked.connect(self._yz_yaz)
        self.yz_et = etiket("", "kucuk", T.YAZI2, kelime=True)
        yh.addWidget(self.b_yz)
        yh.addWidget(self.yz_et, 1)
        v.addLayout(yh)
        # teşekkür
        th = QHBoxLayout()
        th.setSpacing(8)
        th.addWidget(etiket("Teşekkürler (yayıncının hesapları)", "govde_k"), 1)
        self.b_hes_duz = dugme_kilitle(Dugme("Düzenle", "ikincil", None, 34))
        self.b_hes_duz.clicked.connect(self._hesap_duzenle)
        self.b_hes_kick = dugme_kilitle(Dugme("Kick'ten getir", "ikincil", "refresh-cw", 34, ipucu="Yayıncının Kick sayfasındaki herkese açık hesapları"))
        self.b_hes_kick.clicked.connect(self._hesap_kick)
        th.addWidget(self.b_hes_duz)
        th.addWidget(self.b_hes_kick)
        v.addLayout(th)
        self.hes_w = QWidget()
        self.hes_l = AkisDuzeni(self.hes_w, 12, 8)
        v.addWidget(self.hes_w)
        self.hes_not = etiket("", "kucuk", T.YAZI3, kelime=True)
        v.addWidget(self.hes_not)
        ph = QHBoxLayout()
        ph.addWidget(etiket("Videoya girecek tam açıklama", "govde_k"), 1)
        self.b_kop = dugme_kilitle(Dugme("Kopyala", "ikincil", "copy", 34))
        self.b_kop.clicked.connect(self._kopyala)
        ph.addWidget(self.b_kop)
        v.addLayout(ph)
        self.tam = QPlainTextEdit()
        self.tam.setReadOnly(True)
        self.tam.setMinimumHeight(110)
        self.tam.setStyleSheet(_alan_qss())
        self.tam.setAccessibleName("Tam açıklama önizlemesi")
        v.addWidget(self.tam)
        self.kayit_et = etiket("", "kucuk", T.YAZI3)
        v.addWidget(self.kayit_et)

    # ------------------------------------------------------------ yerleşim
    def _yerlestir(self, zorla=False):
        genis = self.ekran.icerik_genislik() >= 940
        if genis == self._yerlesim and not zorla:
            return
        self._yerlesim = genis
        for w in (self.liste_k, self.ayar_k, self.onizleme_k, self.metin_k):
            w.setParent(None)
        while self.gl.count():
            self.gl.takeAt(0)
        for c in range(2):
            self.gl.setColumnStretch(c, 0)
        if genis:
            self.gl.setColumnStretch(0, 5)
            self.gl.setColumnStretch(1, 6)
            self.alan.setMinimumHeight(380)
            sol, sag = QVBoxLayout(), QVBoxLayout()
            for w in (self.liste_k, self.onizleme_k):
                sol.addWidget(w)
            for w in (self.ayar_k, self.metin_k):
                sag.addWidget(w)
            sol.addStretch(1)
            sag.addStretch(1)
            for c, l in ((0, sol), (1, sag)):
                k = QWidget()
                l.setContentsMargins(0, 0, 0, 0)
                l.setSpacing(16)
                k.setLayout(l)
                self.gl.addWidget(k, 0, c, Qt.AlignTop)
        else:
            self.gl.setColumnStretch(0, 1)
            self.alan.setMinimumHeight(280)
            for r, w in enumerate((self.liste_k, self.ayar_k, self.onizleme_k, self.metin_k)):
                self.gl.addWidget(w, r, 0)

    # ------------------------------------------------------------ veri
    def veri_geldi(self, olaylar, isler):
        self.olaylar = list(olaylar or [])
        self.isler = {i["klasor"]: i for i in (isler or [])}
        var = {o["klasor"] for o in self.olaylar}
        for k in list(self.satirlar):
            if k not in var:
                s = self.satirlar.pop(k)
                s.setParent(None)
                s.deleteLater()
        self.sec &= var
        for i, o in enumerate(self.olaylar):
            s = self.satirlar.get(o["klasor"])
            if s is None:
                s = _OlaySatiri(o)
                s.tiklandi.connect(self._simdiki_yap)
                s.secim.connect(self._secim)
                self.satirlar[o["klasor"]] = s
            self.il.insertWidget(i, s)
            s.tik.blockSignals(True)
            s.tik.setChecked(o["klasor"] in self.sec)
            s.tik.blockSignals(False)
            s.tik._ikon(o["klasor"] in self.sec)
            s.secili_yap(o["klasor"] == self.simdiki)
            s.guncelle(o, self.isler.get(o["klasor"]))
        self.bos.setVisible(not self.olaylar)
        j = (self.isler.get(self.simdiki) or {}).get("durum")
        if j == "tamam" and self._onceki_is == "calisiyor" and not self.baslik.text().strip() and not self._yazma_t.isActive():
            self._metin_ac(self.simdiki)            # hazırlık bitti: yazılan başlık/açıklama kutuya gelsin
        self._onceki_is = j
        if self.simdiki not in var:
            self.simdiki = self.olaylar[0]["klasor"] if self.olaylar else None
            for k, s in self.satirlar.items():
                s.secili_yap(k == self.simdiki)
            self._simdiki_degisti()
        self._ilerleme_yaz()
        self._sayi_yaz()
        self._onizleme_yaz()

    def _sayi_yaz(self):
        n = len(self.sec)
        self.sayi_et.setText(f"{len(self.olaylar)} olay · {n} seçili")
        self.b_hazirla.setText(f"Seçilenleri hazırla ({n})")
        mesgul = any(i.get("durum") in ("bekliyor", "calisiyor") for i in self.isler.values())
        self.b_hazirla.setEnabled(n > 0)
        self.b_hazirla.setToolTip("" if n else "Soldaki listeden en az bir olayı tikle.")
        self.b_durdur.setVisible(mesgul)
        self.b_hepsi.setEnabled(bool(self.olaylar))
        self.b_temiz.setEnabled(bool(self.sec))

    def _ilerleme_yaz(self):
        aktif = [i for i in self.isler.values() if i.get("durum") in ("bekliyor", "calisiyor")]
        calis = next((i for i in aktif if i["durum"] == "calisiyor"), None)
        hata = [i for i in self.isler.values() if i.get("durum") == "hata"]
        if not aktif:
            while self.ilerleme_yer.count():
                w = self.ilerleme_yer.takeAt(0).widget()
                if w:
                    w.setParent(None)
                    w.deleteLater()
        else:
            o = next((o for o in self.olaylar if calis and o["klasor"] == calis["klasor"]), None)
            ad = f"#{o['no']:03d} · {o['yayinci']}" if o else "Video"
            durum = ("Hazırlanıyor", "sari") if calis else ("Sırada", "bilgi")
            yz = int((calis or {}).get("yuzde") or 0) if calis else 0
            alt = ADIM.get((calis or {}).get("adim", ""), "Hazırlanıyor…") + (f" · {len(aktif) - 1} tane daha sırada" if len(aktif) > 1 else "")
            ey = [("İptal", lambda k=(calis or aktif[0])["klasor"]: self._iptal(k), "ikincil")]
            if self.ilerleme_yer.count() == 0:
                self.ilerleme_yer.addWidget(KuyrukSatiri("wand-2", ad, durum, yz, alt, ey))
            else:
                self.ilerleme_yer.itemAt(0).widget().ayarla("wand-2", ad, durum, yz, alt, ey)
        if hata:
            self.mesaj.setText(f"{len(hata)} video hazırlanamadı: {hata[0].get('hata') or 'bilinmeyen sorun'}. Seçip yeniden [Seçilenleri hazırla]'ya basabilirsin.")
            self.mesaj.show()
        elif self.mesaj.property("hatalik"):
            self.mesaj.setProperty("hatalik", False)
            self.mesaj.hide()

    # ------------------------------------------------------------ seçim
    def _secim(self, k, a):
        (self.sec.add if a else self.sec.discard)(k)
        self._sayi_yaz()

    def _hepsini_sec(self):
        self.sec = {o["klasor"] for o in self.olaylar}
        self._tikleri_esle()

    def _secimi_temizle(self):
        self.sec = set()
        self._tikleri_esle()

    def _tikleri_esle(self):
        for k, s in self.satirlar.items():
            s.tik.blockSignals(True)
            s.tik.setChecked(k in self.sec)
            s.tik.blockSignals(False)
            s.tik._ikon(k in self.sec)
        self._sayi_yaz()

    def sec_olay(self, klasor):
        if klasor in self.satirlar:
            self.sec.add(klasor)
            self._tikleri_esle()
            self._simdiki_yap(klasor)

    def _simdiki_yap(self, k):
        if k == self.simdiki:
            return
        self.simdiki = k
        for kk, s in self.satirlar.items():
            s.secili_yap(kk == k)
        self._simdiki_degisti()

    def _o(self):
        return next((o for o in self.olaylar if o["klasor"] == self.simdiki), None)

    def _simdiki_degisti(self):
        self._onizleme_yaz()
        self._metin_ac(self.simdiki)
        self._ayar_yaz()

    # ------------------------------------------------------------ ayarlar
    def _ayar_degisti(self, k, v):
        self.sec_ayar[k] = v
        self._ayar_yaz()

    def _yorum_modu(self, k):
        self.sec_ayar["yorum"] = k
        self._ayar_yaz()
        if k == "secim" and self._o():
            self._yorum_sec()

    def _ayar_yaz(self):
        m = self.sec_ayar["yorum"]
        self.yorum_not.setText(E.YORUM_ACIKLAMA.get(m, ""))
        self.sec_satir.setVisible(m == "secim")
        self.b_sec.setEnabled(self._o() is not None)
        self.b_sec.setToolTip("" if self._o() else "Önce soldan bir olay seç.")
        self.s_son.etkin_ata(True)
        self.anh["tak"].setEnabled(m != "yok")
        sn = self.sec_ayar["son_alan"]
        self.son_not.setText("Son alan yok: video olay anında biter." if sn == 0 else "Tepki anı tekrar eder; yorumlar bu alanda ekrana düşer.")
        if m == "secim" and self._o():
            k = self._o()["klasor"]
            D.arka(E.secim_oku, k, ok=lambda s, k=k: self._secim_say(k, s), hata=lambda e: None)
        else:
            self.sec_et.setText("")

    def _secim_say(self, k, s):
        if k == self.simdiki and (s or {}).get("mod") == "secim" and s.get("idler"):
            self.sec_et.setText(f"{len(s['idler'])} yorum seçili")
        elif k == self.simdiki:
            self.sec_et.setText("Henüz seçmedin; seçmezsen otomatik seçilir.")

    def _yorum_sec(self):
        o = self._o()
        if not o:
            return
        from arayuz.ekranlar.yorum_secici import YorumSecici
        d = YorumSecici(self.ekran, o["klasor"])
        if d.exec() == d.DialogCode.Accepted and d.sonuc:
            self.sec_et.setText(f"{len(d.sonuc['idler'])} yorum seçili")
            self.ekran.toast("basari", "Yorumlar seçildi", "Seçtiğin yorumlar videoya girecek.")
            self.sec.add(o["klasor"])
            self._tikleri_esle()

    # ------------------------------------------------------------ önizleme
    def _onizleme_yaz(self):
        o = self._o()
        if not o:
            self.oyn.birak()
            self.oyn.setVisible(False)
            self.kapak_et.setVisible(True)
            self.kapak_et.setPixmap(QPixmap())
            self.kapak_et.setText("Olay seçilmedi")
            self.oyn_not.setText("Soldan bir olay seçince hazır videosu burada oynar.")
            return
        yol = Path(o["klasor"]) / "oto_edit.mp4"
        if o.get("edit") and yol.is_file():
            self.oyn_not.setText(f"#{o['no']:03d} · {o['yayinci']} — oto_edit.mp4")
            self.kapak_et.setVisible(False)
            self.oyn.setVisible(True)
            self.oyn.yukle(str(yol))
        else:
            self.oyn.birak()
            pm = _kapak_pm(o.get("kapak"), 144, 256)
            self.oyn.setVisible(False)
            self.kapak_et.setVisible(True)
            self.kapak_et.setPixmap(pm) if pm is not None else (self.kapak_et.setPixmap(QPixmap()), self.kapak_et.setText("Henüz hazırlanmadı"))
            self.oyn_not.setText(f"#{o['no']:03d} · {o['yayinci']} — henüz hazırlanmadı. Tikleyip [Seçilenleri hazırla]'ya bas." if not o.get("edit")
                                 else "Video dosyası bulunamadı. Yeniden hazırla.")

    def birak(self):
        self.oyn.birak()

    # ------------------------------------------------------------ hazırla / durdur
    def _hazirla(self):
        if not self.sec:
            return
        kl = [o["klasor"] for o in self.olaylar if o["klasor"] in self.sec]
        sec = dict(self.sec_ayar)
        self.b_hazirla.setEnabled(False)
        self.mesaj.hide()

        def ok(_):
            self.ekran.toast("basari", f"{len(kl)} video sıraya alındı", "Hazır olunca \"Atılmaya hazır\" sekmesine düşer. Bu ekranı kapatsan da devam eder.")
            self.sec = set()
            self._tikleri_esle()
            self.ekran.yokla()

        def hata(e):
            self.b_hazirla.setEnabled(True)
            self.mesaj.setProperty("hatalik", True)
            self.mesaj.setText("Hazırlık başlamadı: " + E.hata_metni(e))
            self.mesaj.show()
        D.arka(E.ekle, kl, sec, True, ok=ok, hata=hata)

    def _iptal(self, klasor):
        D.arka(E.iptal, klasor, ok=lambda _: self.ekran.yokla(), hata=lambda e: self.ekran.toast("hata", "İptal edilemedi", E.hata_metni(e)))

    def _durdur(self):
        if Onay.sor(self.ekran, "Hazırlıklar durdurulsun mu?", "Sıradaki ve süren bütün videolar durur. Biten videolar silinmez.", "Vazgeç", "Durdur", tehlikeli=True):
            D.arka(E.iptal_hepsi, ok=lambda _: self.ekran.yokla(), hata=lambda e: self.ekran.toast("hata", "Durdurulamadı", E.hata_metni(e)))

    # ------------------------------------------------------------ metin
    def _metin_ac(self, klasor):
        """Seçili olayın başlık/açıklama/hesaplarını okur (iş parçacığı)."""
        if self._yazma_t.isActive():            # yarım kalan yazıyı eski olaya kaydet
            self._yazma_t.stop()
            self._metni_kaydet()
        self._metin_klasor = None
        var = klasor is not None
        for w in (self.baslik, self.aciklama, self.not_, self.b_yz, self.b_hes_duz, self.b_hes_kick, self.b_kop):
            w.setEnabled(var)
        self.metin_ust.setText("" if var else "Soldan bir olay seç; başlığı ve açıklamayı burada yazarsın.")
        if not var:
            self._doldur({}, [], "")
            return
        o = self._o()
        slug = o["yayinci"]

        def is_():
            return E.metin_oku(klasor), E.hesaplar_al(slug)

        def ok(r):
            if klasor != self.simdiki:
                return
            self._metin_klasor = klasor
            self._hesaplar = r[1]
            self._doldur(r[0], r[1], slug)
        D.arka(is_, ok=ok, hata=lambda e: self._metin_hata(e))

    def _metin_hata(self, e):
        self.metin_ust.setText("Metin okunamadı: " + E.hata_metni(e))

    def _doldur(self, m, hesaplar, slug):
        self._yz = True
        self.baslik.setText(m.get("baslik", "") or "")
        self.aciklama.setPlainText(m.get("aciklama", "") or "")
        self._yz = False
        self._hesaplar = [dict(h) for h in hesaplar]
        self._hesap_yaz()
        self._tam_yaz()
        self._say_yaz()
        kay = {"llm": "Yapay zekâ yazdı", "sablon": "Hazır şablon", "elle": "Sen yazdın"}.get(m.get("kaynak"), "")
        self.kayit_et.setText(f"Kaynak: {kay}" if kay else "")

    def _hesap_yaz(self):
        while self.hes_l.count():
            w = self.hes_l.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        for h in self._hesaplar:
            w = QWidget()
            hh = QHBoxLayout(w)
            hh.setContentsMargins(0, 0, 0, 0)
            hh.setSpacing(6)
            t = Tik(bool(h.get("acik")), f"{h['tur']} açıklamada olsun")
            t.setEnabled(bool(h.get("url")))
            t.setToolTip(h.get("url") or "Bağlantı yok; [Düzenle] ile ekle.")
            t.toggled.connect(lambda a, hh_=h: self._hesap_tik(hh_, a))
            hh.addWidget(t)
            hh.addWidget(etiket(h["tur"], "govde"))
            self.hes_l.addWidget(w)
        self.hes_not.setText("Tikli hesaplar açıklamanın en altına eklenir." if any(h.get("url") for h in self._hesaplar) else "Bu yayıncı için hesap bağlantısı yok. [Düzenle] ya da [Kick'ten getir].")

    def _hesap_tik(self, h, a):
        h["acik"] = bool(a)
        slug = (self._o() or {}).get("yayinci")
        if slug:
            D.arka(E.hesaplar_kaydet, slug, [dict(x) for x in self._hesaplar], hata=lambda e: None)
        self._tam_yaz()
        self._yazildi()

    def _tesekkur(self):
        slug = (self._o() or {}).get("yayinci", "")
        return E.tesekkur_olustur(slug, self._hesaplar) if slug else ""

    def _tam_yaz(self):
        a = self.aciklama.toPlainText().strip()
        t = self._tesekkur()
        self.tam.setPlainText((a + ("\n\n" if a and t else "") + t).strip())

    def _say_yaz(self):
        self.baslik_say.setText(f"{len(self.baslik.text())}/{BASLIK_EN_COK}")

    def _yazildi(self, *_):
        if self._yz or self._metin_klasor is None:
            return
        self._say_yaz()
        self._tam_yaz()
        self.kayit_et.setText("Yazılıyor…")
        self._yazma_t.start()

    def _metni_kaydet(self):
        k = self._metin_klasor
        if not k:
            return
        self._yaz_gonder(k, self.baslik.text().strip(), self.aciklama.toPlainText().strip(), self._tesekkur())

    def _yaz_gonder(self, k, baslik, aciklama, tesekkur):
        D.arka(lambda: E.metin_yaz(k, baslik=baslik, aciklama=aciklama, tesekkur=tesekkur, kaynak="elle", elle_duzenlendi=True),
               ok=lambda _: self.kayit_et.setText("Kaydedildi ✓") if k == self._metin_klasor else None,
               hata=lambda e: self.kayit_et.setText("Kaydedilemedi: " + E.hata_metni(e)))

    def _yz_yaz(self):
        o = self._o()
        if not o or self._metin_klasor != o["klasor"]:
            return
        if (self.baslik.text().strip() or self.aciklama.toPlainText().strip()):
            if not Onay.sor(self.ekran, "Yazdıkların değişsin mi?", "Yapay zekâ yeni bir başlık ve açıklama yazacak; şu an yazdıkların silinir.", "Vazgeç", "Evet, yeniden yazsın"):
                return
        k, notu = o["klasor"], self.not_.text().strip()
        self.b_yz.setEnabled(False)
        self.yz_et.setText("Yapay zekâ yazıyor… (videoyu inceleyip yazar, biraz sürebilir)")

        def ok(m):
            self.b_yz.setEnabled(True)
            if k != self.simdiki:
                return
            self.yz_et.setText("Hazır. İstediğin gibi değiştirebilirsin.")
            self._yz = True
            self.baslik.setText((m or {}).get("baslik", "") or "")
            self.aciklama.setPlainText((m or {}).get("aciklama", "") or "")
            self._yz = False
            self._tam_yaz()
            self._say_yaz()
            self.kayit_et.setText("Kaynak: Yapay zekâ yazdı")

        def hata(e):
            self.b_yz.setEnabled(True)
            self.yz_et.setText("Yazılamadı: " + E.hata_metni(e) + " Kendin yazabilirsin.")
        D.arka(E.metin_uret, k, notu, True, ok=ok, hata=hata)

    def _hesap_duzenle(self):
        o = self._o()
        if not o:
            return
        d = _HesapDiyalogu(self.ekran, self._hesaplar)
        if d.exec() == d.DialogCode.Accepted and d.sonuc:
            self._hesaplar = d.sonuc
            self._hesap_yaz()
            self._tam_yaz()
            self._yazildi()
            D.arka(E.hesaplar_kaydet, o["yayinci"], [dict(x) for x in self._hesaplar], hata=lambda e: self.ekran.toast("hata", "Hesaplar kaydedilemedi", E.hata_metni(e)))

    def _hesap_kick(self):
        o = self._o()
        if not o:
            return
        slug = o["yayinci"]
        self.b_hes_kick.setEnabled(False)

        def ok(l):
            self.b_hes_kick.setEnabled(True)
            if slug == (self._o() or {}).get("yayinci"):
                self._hesaplar = [dict(x) for x in l]
                self._hesap_yaz()
                self._tam_yaz()
                self.ekran.toast("basari", "Hesaplar getirildi", "Kick sayfasındaki herkese açık hesaplar eklendi.")

        def hata(e):
            self.b_hes_kick.setEnabled(True)
            self.ekran.toast("hata", "Kick'ten getirilemedi", E.hata_metni(e) + " Birazdan tekrar dene ya da [Düzenle] ile kendin yaz.")
        D.arka(E.hesaplar_tara, slug, ok=ok, hata=hata)

    def _kopyala(self):
        panoya(self.tam.toPlainText())
        self.ekran.toast("basari", "Kopyalandı", "Tam açıklama panoda.")


# ============================================================== Hazır sekmesi
class _OynatDialog(DiyalogTaban):
    def __init__(self, parent, yol, baslik):
        super().__init__(parent, 300, baslik or "Önizleme")
        from arayuz.ekranlar.oto_edit_bolumu import _EditOynatici
        self.oyn = _EditOynatici()
        self.oyn.baslik.setText("HAZIR VİDEO")
        self.oyn.setStyleSheet("QFrame#Kart{border:none; background:transparent;}")
        self.govde.addWidget(self.oyn, 0, Qt.AlignHCenter)
        self.butonlar("Kapat", "Tamam")
        self.oyn.yukle(str(yol))

    def done(self, r):
        self.oyn.birak()
        super().done(r)


class _MetinDialog(DiyalogTaban):
    def __init__(self, parent, h):
        super().__init__(parent, 540, "Başlık ve açıklamayı düzenle")
        self.sonuc = None
        self.govde.addWidget(etiket("Başlık", "govde_k"))
        self.b = QLineEdit(h.get("baslik") or "")
        self.b.setMaxLength(BASLIK_EN_COK)
        self.b.setMinimumHeight(42)
        self.b.setStyleSheet(_alan_qss())
        self.b.setAccessibleName("Başlık")
        self.govde.addWidget(self.b)
        self.govde.addWidget(etiket("Açıklama", "govde_k"))
        self.a = QPlainTextEdit(h.get("aciklama") or "")
        self.a.setMinimumHeight(160)
        self.a.setStyleSheet(_alan_qss())
        self.a.setAccessibleName("Açıklama")
        self.govde.addWidget(self.a)
        sol, sag = self.butonlar("Vazgeç", "Kaydet")
        sag.clicked.disconnect()
        sag.clicked.connect(self._k)

    def _k(self):
        self.sonuc = (self.b.text().strip(), self.a.toPlainText().strip())
        self.accept()


class _HazirKarti(QFrame):
    eylem = Signal(str, str)        # ne, ad

    def __init__(self, h):
        super().__init__()
        self.h = h
        self.setObjectName("Kart")
        v = QVBoxLayout(self)
        v.setContentsMargins(14, 12, 14, 12)
        v.setSpacing(10)
        ust = QHBoxLayout()
        ust.setSpacing(12)
        self.kapak = QLabel()
        self.kapak.setFixedSize(54, 96)
        self.kapak.setAlignment(Qt.AlignCenter)
        self.kapak.setStyleSheet(f"background:{T.YUKSELTILMIS}; border-radius:6px;")
        pm = _kapak_pm(h.get("kapak"), 54, 96)
        self.kapak.setPixmap(pm if pm is not None else piksel_k())
        ust.addWidget(self.kapak)
        m = QVBoxLayout()
        m.setSpacing(3)
        self.b = QLabel()
        self.b.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; background:transparent;")
        self.b.setWordWrap(True)
        self.b.setText(h.get("baslik") or "(başlık yok)")
        self.b.setToolTip(h.get("baslik") or "")
        self.a = etiket(f"{h.get('yayinci', '')} · {_sure(h.get('sure_sn'))} · {_boyut(h.get('boyut'))}", "kucuk", T.YAZI2, kelime=True)
        m.addWidget(self.b)
        m.addWidget(self.a)
        ch = QHBoxLayout()
        ch.setSpacing(6)
        if h.get("yuklendi"):
            ch.addWidget(Cip("Yüklendi", "canli", "check"))
        elif h.get("guncel") is False:
            ch.addWidget(Cip("Olay yeniden hazırlandı", "uyari"))
        else:
            ch.addWidget(Cip("Atılmaya hazır", "sari"))
        ch.addStretch(1)
        m.addLayout(ch)
        ust.addLayout(m, 1)
        v.addLayout(ust)
        bw = QWidget()
        lay = AkisDuzeni(bw, 8, 8)
        ad = h["ad"]
        for metin, ik, ne, tur in (("Oynat", "play", "oynat", "ikincil"), ("Metni düzenle", "file-text", "metin", "ikincil"),
                                   ("Klasörü aç", "folder-open", "klasor", "ikincil"), ("YouTube'a gönder", "upload", "yt", "birincil"),
                                   ("Yüklendi işaretini kaldır" if h.get("yuklendi") else "Yüklendi olarak işaretle", "check-circle-2", "yuklendi", "ikincil"),
                                   ("Kaldır", "trash-2", "kaldir", "ikincil")):
            b = dugme_kilitle(Dugme(metin, tur, ik, 40))
            b.clicked.connect(lambda _=False, n=ne: self.eylem.emit(n, ad))
            if ne == "oynat" and not h.get("video"):
                b.setEnabled(False)
                b.setToolTip("Video dosyası bulunamadı.")
            if ne == "yt" and not h.get("video"):
                b.setEnabled(False)
            lay.addWidget(b)
        v.addWidget(bw)


class HazirSekmesi(QWidget):
    sayi_degisti = Signal(int)

    def __init__(self, ekran):
        super().__init__()
        self.ekran = ekran
        self.liste: list[dict] = []
        self._imza = None
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(12)
        self.bos = BosDurum("film", "Henüz hazır video yok", "Düzenle sekmesinden olayları seçip [Seçilenleri hazırla]'ya bas; biten videolar burada toplanır.",
                            ("Düzenle sekmesine git", lambda: self.ekran._sekme_sec("duzenle", True)))
        self.kartlar = QVBoxLayout()
        self.kartlar.setSpacing(12)
        self.v.addWidget(self.bos)
        self.v.addLayout(self.kartlar)
        self.v.addStretch(1)

    def yukle(self, liste):
        liste = list(liste or [])
        imza = [(h["ad"], h.get("baslik"), h.get("aciklama"), h.get("yuklendi"), h.get("video"), h.get("guncel")) for h in liste]
        self.sayi_degisti.emit(len(liste))
        if imza == self._imza:
            return
        self._imza = imza
        self.liste = liste
        while self.kartlar.count():
            w = self.kartlar.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self.bos.setVisible(not liste)
        for h in liste:
            k = _HazirKarti(h)
            k.eylem.connect(self._eylem)
            self.kartlar.addWidget(k)

    def _h(self, ad):
        return next((h for h in self.liste if h["ad"] == ad), None)

    def _eylem(self, ne, ad):
        h = self._h(ad)
        if not h:
            return
        e = self.ekran
        if ne == "oynat":
            if not Path(str(h.get("video") or "")).is_file():
                e.toast("hata", "Video açılamadı", "Dosya bulunamadı. Olayı yeniden hazırla.")
                return
            _OynatDialog(e, h["video"], h.get("baslik")).exec()
        elif ne == "metin":
            d = _MetinDialog(e, h)
            if d.exec() == d.DialogCode.Accepted and d.sonuc:
                b, a = d.sonuc
                D.arka(E.hazir_metin_guncelle, ad, b, a, ok=lambda _: e.yokla(), hata=lambda x: e.toast("hata", "Kaydedilemedi", E.hata_metni(x)))
        elif ne == "klasor":
            D.dosya_ac(h.get("yol") or h.get("olay_klasoru"))
        elif ne == "yuklendi":
            D.arka(E.hazir_yuklendi, ad, not h.get("yuklendi"), ok=lambda _: e.yokla(), hata=lambda x: e.toast("hata", "İşaretlenemedi", E.hata_metni(x)))
        elif ne == "kaldir":
            if Onay.sor(e, "Hazır listesinden kaldırılsın mı?", "Yalnız hazır klasöründeki kopya silinir. Olay klasöründeki kesit ve video durur; istersen yeniden hazırlarsın.", "Vazgeç", "Kaldır", tehlikeli=True):
                D.arka(E.hazir_kaldir, ad, ok=lambda _: e.yokla(), hata=lambda x: e.toast("hata", "Kaldırılamadı", E.hata_metni(x)))
        elif ne == "yt":
            self._youtube(h)

    def _youtube(self, h):
        """YouTube bağlı değilse bağlama ekranına götürür; bağlıysa mevcut yükleme düzenleyicisi (gizlilik varsayılanı Gizli) açılır. Hiçbir şey kendiliğinden yüklenmez."""
        e = self.ekran

        def is_():
            if not Y.durum().get("bagli"):
                return None
            return Y.is_ekle(h["video"], h.get("baslik") or "", h.get("aciklama") or "", [], h.get("kapak") or None, "private", False, None)

        def ok(is_):
            if is_ is None:
                e.toast("uyari", "YouTube bağlı değil", "Önce YouTube hesabını bağla; birazdan oraya götürüyorum.")
                if e.pencere is not None:
                    e.pencere.gezin("youtube")
                return
            from arayuz.ekranlar.youtube_duzenleyici import YuklemeDuzenleyici
            d = YuklemeDuzenleyici(e, is_=is_, olay_klasoru=h.get("olay_klasoru"))
            if d.exec() == d.DialogCode.Accepted and d.sonuc:
                e.toast("basari", d.sonuc["mesaj"], "YouTube ekranından yükleyebilirsin.")
        D.arka(is_, ok=ok, hata=lambda x: e.toast("hata", "YouTube'a gönderilemedi", D.hata_metni(x) if not isinstance(x, E.EditHatasi) else x.mesaj))


# ============================================================== Ekran
class OtoEditEkrani(Sayfa):
    def __init__(self, depo=None, pencere=None):
        super().__init__(depo, pencere)
        self.setObjectName("OtoEditEkrani")
        self._okuyor = False
        self._son_isler = ""
        self._son_tam = 0.0
        self._istek = None
        self._gorunur = False
        self.kok.setSpacing(14)
        self.sahte = SahteVeriBandi("Oto Edit deneme verisiyle çalışıyor; gerçek olaylara dokunulmaz.")
        self.sahte.setVisible(E.taklit_mi())
        self.kok.addWidget(self.sahte)
        ust = QHBoxLayout()
        ust.setSpacing(12)
        self.sekme = Segment([("duzenle", "Düzenle"), ("hazir", "Atılmaya hazır")], "duzenle", "Sekme")
        self.sekme.secildi.connect(self._sekme_sec)
        ust.addWidget(self.sekme, 1)
        self.kok.addLayout(ust)
        self.duzenle = DuzenleSekmesi(self)
        self.hazir = HazirSekmesi(self)
        self.hazir.sayi_degisti.connect(self._hazir_sayi)
        self.hazir.hide()
        self.kok.addWidget(self.duzenle)
        self.kok.addWidget(self.hazir)
        self.kok.addStretch(1)
        self._t = QTimer(self)
        self._t.setInterval(YOKLA_MS)
        self._t.timeout.connect(self.yokla)
        self.sinif_degisti.connect(lambda s: self.duzenle._yerlestir())

    # ------------------------------------------------------------ sayfa kancaları
    def baslik(self):
        return "Oto Edit"

    def yol(self):
        return []

    def ac(self, olay=None, sekme=None, **kw):
        if olay is not None:
            self._istek = olay
        if sekme in ("duzenle", "hazir"):
            self._sekme_sec(sekme, True)
        self.yokla(tam=True)

    def gorundu(self):
        self._gorunur = True
        self.setFocus(Qt.OtherFocusReason)          # ilk sekme düğmesi sarı odak halkasıyla açılmasın
        self._t.start()
        self.yokla(tam=True)

    def gizlendi(self):
        self._gorunur = False
        self._t.stop()
        self.duzenle.birak()

    def toast(self, tur, baslik, metin="", eylemler=None):
        if self.pencere is not None and hasattr(self.pencere, "toast"):
            self.pencere.toast(tur, baslik, metin, eylemler)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.icerik.setMinimumWidth(min(self.viewport().width(), T.ICERIK_EN_COK))
        QTimer.singleShot(0, self.duzenle._yerlestir)

    # ------------------------------------------------------------ sekme
    def _sekme_sec(self, k, ata=False):
        if ata:
            self.sekme.ata(k)
        self.duzenle.setVisible(k == "duzenle")
        self.hazir.setVisible(k == "hazir")
        if k != "duzenle":
            self.duzenle.birak()
        else:
            self.duzenle._onizleme_yaz()
        self.yokla(tam=True)

    def _hazir_sayi(self, n):
        self.sekme._d["hazir"].setText(f"Atılmaya hazır ({n})" if n else "Atılmaya hazır")

    # ------------------------------------------------------------ yoklama (iş parçacığı)
    def yokla(self, tam=False):
        if self._okuyor:
            return
        try:
            if self.window().isMinimized():
                return
        except RuntimeError:
            return
        import time
        simdi = time.time()
        tam = tam or simdi - self._son_tam > 15
        self._okuyor = True

        def is_():
            d = E.kuyruk_durum()
            isler = d.get("isler") or []
            imza = repr([(i["klasor"], i["durum"], i.get("yuzde"), i.get("adim")) for i in isler])
            bitti = imza != self._son_isler
            r = {"isler": isler, "imza": imza}
            if tam or bitti:
                r["olaylar"] = E.olaylar(3)
                r["hazir"] = E.hazir_liste()
            return r

        def ok(r):
            self._okuyor = False
            if r.get("olaylar") is not None:
                self._son_tam = simdi
                self.duzenle.veri_geldi(r["olaylar"], r["isler"])
                self.hazir.yukle(r["hazir"])
                self._istek_isle()
            elif r["imza"] != self._son_isler:
                self.duzenle.veri_geldi(self.duzenle.olaylar, r["isler"])
            self._son_isler = r["imza"]

        def hata(e):
            self._okuyor = False
            self.duzenle.mesaj.setProperty("hatalik", True)
            self.duzenle.mesaj.setText("Olaylar okunamadı: " + E.hata_metni(e))
            self.duzenle.mesaj.show()
        D.arka(is_, ok=ok, hata=hata)

    def _istek_isle(self):
        o, self._istek = self._istek, None
        if o is None:
            return
        try:
            if isinstance(o, (tuple, list)):
                tarih, no = o
                eslesen = next((x for x in self.duzenle.olaylar if x.get("tarih") == tarih and int(x.get("no") or 0) == int(no)), None)
                kl = eslesen["klasor"] if eslesen else None
            elif hasattr(o, "klasor_yolu"):
                kl = str(o.klasor_yolu)
            else:
                kl = str(o)
        except Exception:       # noqa
            kl = None
        if kl and kl in self.duzenle.satirlar:
            self.duzenle.sec_olay(kl)
        elif kl:
            self.toast("uyari", "Bu olayın kesiti yok", "Oto Edit yalnız kesiti inmiş olaylarla çalışır. Kesit inince tekrar dene.")
