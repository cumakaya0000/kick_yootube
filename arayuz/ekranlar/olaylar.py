"""Olaylar sayfası (tasarım §6): filtre çubuğu, tablo/kart görünümü, etiketleme, alt çubuk. pencere.py: OlaylarSayfasi(depo, pencere)."""
from __future__ import annotations

import time

import shiboken6
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                               QVBoxLayout, QWidget)

from arayuz import depo_f2 as D
from arayuz import kesit_depo as KD
from arayuz.ortak import kesit as K
from arayuz.ortak import bicim as B
from arayuz.ortak.ikon import piksel
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import (BosDurum, Cip, Dugme, HataPaneli, KisaEtiket, IskeletListe, SebepDiyalogu, dugme_kilitle, etiket)
from arayuz.ortak.olay_bilesenleri import (KESIT_ADLARI, FiltreCubugu, FiltreDurumu, MiniHiz, OlayKarti, OlayTablosu, TabloBasligi, filtrele,
                                           olay_no, tarih_gunleri)

YENILE_MS = 8000
KESIT_FILTRE = ('hazir', 'iniyor_kuyrukta', 'basarisiz', 'kapali')


def kart_verisi(olay):
    """Kart görünümü için (hız serisi, olay kovası, pencere, yorum yolları) — thread'de çağır."""
    sayilar, ok, pencere = [], None, None
    try:
        oc = D.sv.olay_chat(olay, once=60, sonra=60, kova_sn=2)
        sayilar = list(oc.hiz.sayilar)
        ok = oc.hiz.olay_kova
        if ok is not None:
            pencere = (max(0, ok - 12), min(len(sayilar) - 1, ok + 5))
    except Exception:       # noqa
        pass
    return sayilar, ok, pencere, D.yorum_yollari(olay)


class OlaylarSayfasi(QWidget):
    def __init__(self, depo=None, pencere=None):
        super().__init__()
        self.depo, self.pencere = depo, pencere
        self.tum: list = []                 # tarih filtresine giren bütün olaylar
        self.gorunen: list = []
        self.dosyalar: dict = {}
        self.degerler: dict = {}            # v3: olay_id -> video değeri (servis.olaylari_puana_gore)
        self.arama_kumesi: set | None = None
        self.mevcut_gunler: list[str] = []
        self.bugun = D.sv.bugun()
        self.toplam_boyut = 0
        self._boyut_t = 0.0
        self._yukleniyor = False
        self._ilk = True
        self._hata = None
        self._imza = None
        self._kartlar: dict = {}
        self._kart_veri: dict = {}
        self._kart_kuyruk: list = []
        self._ayar = QSettings("OlayAni", "arayuz")
        self._sec_olay_id = None
        self.setObjectName("OlaylarSayfasi")
        self.kd = KD.al(depo) if depo is not None else None
        self._kesit_imza = None

        kok = QVBoxLayout(self)
        kok.setContentsMargins(24, 24, 24, 24)
        kok.setSpacing(16)
        self.sekme_cubugu = self._sekme_cubugu()
        kok.addWidget(self.sekme_cubugu)
        self.filtre = FiltreCubugu()
        kok.addWidget(self.filtre)
        self.serit = QFrame()                  # motor kapalı / duraklı bilgi şeridi (§16.2)
        self.serit.setFixedHeight(40)
        sh = QHBoxLayout(self.serit)
        sh.setContentsMargins(12, 0, 1, 0)
        sh.setSpacing(8)
        self.serit_ik = QLabel()
        self.serit_ik.setFixedSize(18, 18)
        sh.addWidget(self.serit_ik)
        self.serit_et = KisaEtiket("")
        sh.addWidget(self.serit_et, 1)
        self.serit_d = Dugme("", "ikincil", None, 36)
        self.serit_d.clicked.connect(self._serit_eylem)
        sh.addWidget(self.serit_d)
        self.serit.hide()
        self._serit_yer.addWidget(self.serit)       # sekme satırındaki boş yerde durur: görünüp kaybolunca liste oynamaz
        self.yigin = QStackedWidget()
        kok.addWidget(self.yigin, 1)

        # 0 iskelet · 1 tablo kartı · 2 kart görünümü · 3 boş/hata
        self.iskelet = IskeletListe(6, 44)
        self.iskelet.tekrar.connect(self.yukle)
        self.yigin.addWidget(self.iskelet)
        self.yigin.addWidget(self._tablo_karti())
        self.yigin.addWidget(self._kart_alani())
        self.bos_yer = QWidget()
        self.bos_lay = QVBoxLayout(self.bos_yer)
        self.bos_lay.setContentsMargins(0, 0, 0, 0)
        self.yigin.addWidget(self.bos_yer)

        if self.kd is not None:
            self.kd.durumlar_degisti.connect(self._kesit_guncelle)
            self.kd.motor_degisti.connect(self._kesit_guncelle)
        self.filtre.degisti.connect(self._filtre_degisti)
        self.filtre.aramaDegisti.connect(self._arama_degisti)
        self.filtre.gorunumDegisti.connect(self._gorunum_degisti)
        self.filtre.gorunum_ata(self._ayar.value("olaylar/gorunum", "tablo") if self._ayar.value("olaylar/gorunum") in ("tablo", "kart") else "tablo", yay=False)
        self.gorunum = self._tercih = self.filtre.gorunum
        self._gor_t = QTimer(self); self._gor_t.setSingleShot(True); self._gor_t.setInterval(30); self._gor_t.timeout.connect(self._gorunum_kontrol)
        QShortcut(QKeySequence("Ctrl+F"), self, self.filtre.odak_arama, context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Esc"), self, self._esc, context=Qt.WidgetWithChildrenShortcut)

        self.yenile_t = QTimer(self)
        self.yenile_t.setInterval(YENILE_MS)
        self.yenile_t.timeout.connect(self._tik)
        self._yayincilari_ata()

    # ------------------------------------------------------------ sayfa kancaları
    def baslik(self):
        return "Olaylar"

    def yol(self):
        return []

    def ac(self, yayinci=None, etiket=None, kesit=None, **kw):
        if kesit:
            self.filtre.d.kesit = kesit if kesit in KESIT_FILTRE else None
            self.filtre.d.tarih = "7" if self.filtre.d.tarih == "bugun" else self.filtre.d.tarih
            self.filtre._yenile()
        if yayinci:
            self.filtre.d.yayincilar = {yayinci}
            self.filtre._yenile()
        if etiket:
            self.filtre.d.etiket = {"yok": "etiketsiz"}.get(etiket, etiket)
            self.filtre._yenile()
        if yayinci or etiket:
            self.filtre.d.tarih = "7" if self.filtre.d.tarih == "bugun" else self.filtre.d.tarih
            self.filtre._yenile()
        self.yukle()

    def _tik(self):
        """Pencere küçültülmüşken yenileme atlanır; görününce gorundu/gösterim zaten bir kez yeniler."""
        try:
            if self.window().isMinimized():
                self._atlandi = True
                return
        except RuntimeError:
            return
        self._atlandi = False
        self.yukle(sessiz=True)

    def gorundu(self):
        self.setFocusPolicy(Qt.StrongFocus)
        self.setFocus(Qt.OtherFocusReason)
        self.yenile_t.start()
        self.yukle(sessiz=True)
        if self.kd is not None and not getattr(self, "_hizli", False):
            self._hizli = True
            self.kd.hizli_ata(True)

    def gizlendi(self):
        self.yenile_t.stop()
        if self.kd is not None and getattr(self, "_hizli", False):
            self._hizli = False
            self.kd.hizli_ata(False)

    def _esc(self):
        if self.tablo.secim_say():
            self._secim_kaldir()
        elif self.filtre.ara.text():
            self.filtre.temizle_arama()
        else:
            self.tablo.clearFocus()

    # ------------------------------------------------------------ parçalar
    def _tablo_karti(self):
        k = QFrame()
        k.setObjectName("OlayTabloKarti")
        k.setStyleSheet(f"QFrame#OlayTabloKarti {{ background:{T.KART}; border:1px solid {T.CIZGI}; border-radius:{T.R_KART}px; }}")
        v = QVBoxLayout(k)
        v.setContentsMargins(1, 1, 1, 1)
        v.setSpacing(0)
        self.tablo = OlayTablosu()
        self.tablo.bugun = self.bugun
        self.baslik_w = TabloBasligi(self.tablo)
        self.baslik_w.siralamaIstegi.connect(self._sirala)
        self.tablo.siralamaDegisti.connect(self._sirala)
        v.addWidget(self.baslik_w)
        v.addWidget(self.tablo, 1)
        self.tablo.verticalScrollBar().rangeChanged.connect(self._sb_kontrol)
        self.tablo.verticalScrollBar().valueChanged.connect(self._yeni_chip_kontrol)
        # alt çubuk
        self.alt = QFrame()
        self.alt.setFixedHeight(44)
        self.alt.setStyleSheet(f"QFrame {{ border-top:1px solid {T.CIZGI}; background:transparent; }}")
        ah = QHBoxLayout(self.alt)
        ah.setContentsMargins(16, 0, 16, 0)
        ah.setSpacing(12)
        self.alt_ozet = QLabel("")
        self.alt_ozet.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; border:none; background:transparent;")
        self.alt_ozet.setMinimumWidth(0)
        ah.addWidget(self.alt_ozet, 1)
        self.kesit_cipleri = {}
        for ad, ton, ik, filtre in (("iniyor", "bilgi", "download", "iniyor_kuyrukta"), ("kuyrukta", "bilgi", "hourglass", "iniyor_kuyrukta"),
                                    ("basarisiz", "hata", "x-circle", "basarisiz")):
            c = Cip("", ton, ik, tiklanabilir=True)
            c.tiklandi.connect(lambda f=filtre: self.filtre.kesit_ata(f))
            c.hide()
            ah.addWidget(c)
            self.kesit_cipleri[ad] = c
        self.alt_tumu = QLabel("")
        self.alt_tumu.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI3}; border:none; background:transparent;")
        ah.addWidget(self.alt_tumu)
        v.addWidget(self.alt)
        self.secim_c = self._secim_cubugu()
        v.addWidget(self.secim_c)
        self.secim_c.hide()
        # tablo bağlantıları
        self.tablo.secimDegisti.connect(self._secim_degisti)
        self.tablo.kesitEylem.connect(self._kesit_eylem)
        self.tablo.kesitAlIstegi.connect(self._kesitleri_al)
        self.tablo.olayAcildi.connect(self._detay)
        self.tablo.etiketIstegi.connect(self._etiket_istegi)
        self.tablo.menuIstegi.connect(self._menu)
        self.tablo.kickIstegi.connect(self._kick)
        self.tablo.klasorIstegi.connect(self._klasor)
        # "yeni olay" çipi
        self.yeni_chip = Cip("1 yeni olay", "sari", "arrow-up-down", tiklanabilir=True)
        self.yeni_chip.setParent(self.tablo.viewport())
        self.yeni_chip.tiklandi.connect(self._yeni_chip_tikla)
        self.yeni_chip.hide()
        self._yeni_sayi = 0
        return k

    def _secim_cubugu(self):
        f = QFrame()
        f.setFixedHeight(56)
        f.setObjectName("SecimCubugu")
        f.setStyleSheet(f"QFrame#SecimCubugu {{ background:{T.YUKSELTILMIS}; border-top:1px solid {T.CIZGI_GUCLU}; border-bottom-left-radius:{T.R_KART}px;"
                        f" border-bottom-right-radius:{T.R_KART}px; }}")
        h = QHBoxLayout(f)
        h.setContentsMargins(16, 0, 16, 0)
        h.setSpacing(12)
        self.secim_et = QLabel("")
        self.secim_et.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; border:none; background:transparent;")
        h.addWidget(self.secim_et)
        self.secim_olmayan = Dugme("", "hayalet", None, 36)
        self.secim_olmayan.clicked.connect(self._kesitsizleri_sec)
        h.addWidget(self.secim_olmayan)
        h.addStretch(1)
        d = Dugme("Seçimi Kaldır", "ikincil", None, 40)
        d.clicked.connect(self._secim_kaldir)
        h.addWidget(dugme_kilitle(d))
        self.b_kesit_al = Dugme("Kesitleri Al", "birincil", "download", 40)
        self.b_kesit_al.clicked.connect(self._kesitleri_al)
        h.addWidget(self.b_kesit_al)
        return f

    def _kart_alani(self):
        self.kart_kaydir = QScrollArea()
        self.kart_kaydir.setWidgetResizable(True)
        self.kart_kaydir.setFrameShape(QFrame.NoFrame)
        self.kart_icerik = QWidget()
        self.kart_icerik.setStyleSheet("background:transparent;")
        self.kart_izgara = QGridLayout(self.kart_icerik)
        self.kart_izgara.setContentsMargins(0, 0, 8, 0)
        self.kart_izgara.setSpacing(16)
        self.kart_kaydir.setWidget(self.kart_icerik)
        return self.kart_kaydir

    # ------------------------------------------------------------ veri
    def _yayincilari_ata(self):
        try:
            yl = D.ayarlari_oku().yayincilar
        except Exception:       # noqa
            yl = []
        canli = {}
        try:
            canli = {a: b.canli for a, b in D.yayin_bilgisi().items()}
        except Exception:       # noqa
            pass
        self.filtre.set_yayincilar([(y, canli.get(y, False)) for y in yl])

    def yukle(self, sessiz=False):
        if self._yukleniyor:
            return
        self._yukleniyor = True
        if not sessiz and not self.tum:
            self.yigin.setCurrentWidget(self.iskelet)
        d = self.filtre.durum()

        def is_():
            gunler_hepsi = D.gun_listesi()
            gunler = tarih_gunleri(d, D.sv.bugun(), gunler_hepsi)
            olaylar = D.olaylari_yukle(gunler)
            degerler = D.degerleri_yukle(gunler)
            dosyalar, boyut = D.olay_ozet_dosyalar_toplu(olaylar)
            toplam = None
            if time.time() - self._boyut_t > 60:
                try:
                    toplam = D.sv.olay_toplam_boyut()
                except Exception:       # noqa
                    toplam = None
            return gunler_hepsi, olaylar, dosyalar, toplam, degerler

        D.arka(is_, ok=self._geldi, hata=self._hata_geldi)

    def _hata_geldi(self, e):
        self._yukleniyor = False
        if self.tum:
            return          # sessiz yenilemede eski liste kalsın
        self._hata = D.hata_metni(e)
        self._goster()

    def _geldi(self, sonuc):
        self._yukleniyor = False
        gunler, olaylar, dosyalar, toplam, degerler = sonuc
        self._hata = None
        self.mevcut_gunler = gunler
        self.bugun = D.sv.bugun()
        self.tablo.bugun = self.bugun
        if toplam is not None:
            self.toplam_boyut, self._boyut_t = toplam, time.time()
        eski_idler = {o.olay_id for o in self.tum}
        yeni = [o for o in olaylar if o.olay_id not in eski_idler] if not self._ilk else []
        self._ilk = False
        imza = (tuple((o.olay_id, o.puan, o.etiket, o.sebep, o.kesit_var) for o in olaylar),
                tuple(sorted((k, tuple(sorted(v.items()))) for k, v in dosyalar.items())), self.toplam_boyut,
                tuple(sorted(((k, v.get("video_puani"), v.get("gerekce")) for k, v in degerler.items()), key=lambda t: str(t[0]))))
        degisti = imza != self._imza
        self._imza = imza
        self.tum, self.dosyalar, self.degerler = olaylar, dosyalar, degerler
        if self.kd is not None:
            self.kd.izle(olaylar)
        if degisti:
            self._uygula(yeni)

    def _uygula(self, yeni=()):
        d = self.filtre.durum()
        self.gorunen = filtrele(self.tum, d, self.dosyalar, self.arama_kumesi, self._kesitler(), self.degerler)
        kay = self.tablo.verticalScrollBar().value()
        self.tablo.degerler = self.degerler
        self._sekme_yaz()
        self.tablo.ata(self.gorunen, self.dosyalar)
        self.tablo.kesitleri_ata(self._kesitler(), self.kd.motor if self.kd else None)
        self.tablo.siralama = d.siralama
        self.baslik_w.update()
        self.tablo.verticalScrollBar().setValue(kay)
        for o in yeni:
            if any(g.olay_id == o.olay_id for g in self.gorunen):
                self.tablo.vurgula(o.olay_id)
                if kay > 8 and d.siralama == "yeni":
                    self._yeni_sayi += 1
        self._yeni_chip_kontrol()
        self._alt_yaz()
        if self.gorunum == "kart":
            self._kartlari_kur()
        self._goster()

    def _goster(self):
        temiz = lambda: [w.setParent(None) for w in self.bos_yer.findChildren(QWidget, options=Qt.FindDirectChildrenOnly)]  # noqa
        for i in reversed(range(self.bos_lay.count())):
            w = self.bos_lay.takeAt(i).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        if self._hata:
            self.bos_lay.addWidget(HataPaneli("Olay listesi okunamadı.", self._hata, [("Tekrar dene", self.yukle)]))
            self.bos_lay.addStretch()
            self.yigin.setCurrentWidget(self.bos_yer)
            return
        if self.gorunen:
            self.yigin.setCurrentIndex(1 if self.gorunum == "tablo" else 2)
            return
        d = self.filtre.durum()
        if d.sekme == "videoluk" and self.tum and not d.arama and not self.filtre.aktif_filtre_var():
            gun = "Bugün" if d.tarih == "bugun" else "Bu aralıkta"
            n_p = sum(1 for o in self.tum if (self.degerler.get(o.olay_id) or {}).get("video_puani") is None)
            b = BosDurum("film", f"{gun} videoluk bir an çıkmadı.",
                         f"{len(self.tum)} olayın hiçbiri silinmedi; 'Tümü'nde hepsi duruyor." + (f" {n_p} olay henüz puanlanmadı." if n_p else ""),
                         ("Tümü'ne bak", lambda: self._sekme_sec("tumu")))
        elif d.arama and self.arama_kumesi is not None:
            b = BosDurum("search", f"'{d.arama}' geçen olay bulunamadı.", "Başka bir kelime dene ya da tarih aralığını genişlet.",
                         ("Aramayı temizle", self.filtre.temizle_arama))
        elif self.tum or self.filtre.aktif_filtre_var():
            b = BosDurum("filter", "Filtreye uyan olay yok.", "", ("Filtreleri temizle", self.filtre.temizle))
        else:
            b = BosDurum("list-checks", "Bu aralıkta olay yok.", "Dinleyici çalışırken yakalanan anlar burada görünür.",
                         ("Tarihi genişlet: Son 7 gün", lambda: self.filtre.tarih_ata("7")) if self.filtre.d.tarih == "bugun" else None)
        self.bos_lay.addStretch()
        self.bos_lay.addWidget(b)
        self.bos_lay.addStretch()
        self.yigin.setCurrentWidget(self.bos_yer)

    def _alt_yaz(self):
        g = self.gorunen
        n = len(g)
        gercek = sum(1 for o in g if o.etiket == "gercek")
        sahte = sum(1 for o in g if o.etiket == "sahte")
        etiketsiz = n - gercek - sahte
        kes = self._kesitler()
        say = {"iniyor": 0, "kuyrukta": 0, "basarisiz": 0}
        for o in self.tum:
            k = kes.get(o.olay_id)
            if k is not None and k.durum in ("iniyor", "isleniyor"):
                say["iniyor"] += 1
            elif k is not None and k.durum in ("kuyrukta", "vod_bekleniyor"):
                say["kuyrukta"] += 1
            elif k is not None and k.durum == "basarisiz":
                say["basarisiz"] += 1
        hazir = sum(1 for o in g for v in self.dosyalar.get(o.olay_id, {}).values() if v == "var")
        parca = [f"{B.sayi(n)} olay", f"{gercek} gerçek", f"{sahte} sahte", f"{etiketsiz} etiketsiz", f"{B.sayi(hazir)} dosya hazır"]
        filtreli = self.filtre.aktif_filtre_var() or self.filtre.d.tarih != "bugun"
        parca.append("Toplam " + D.toplam_boyut_metni(self.toplam_boyut))
        self.alt_ozet.setText(" · ".join(parca) + ("  (filtreli)" if self.filtre.aktif_filtre_var() else ""))
        for ad, metin in (("iniyor", "{} kesit iniyor"), ("kuyrukta", "{} kuyrukta"), ("basarisiz", "{} başarısız")):
            c = self.kesit_cipleri[ad]
            c.yazi.setText(metin.format(say[ad]))
            c.setVisible(say[ad] > 0)
        self.alt_tumu.setText(f"Tümü: {B.sayi(len(self.tum))} olay" if filtreli and len(self.tum) != n else "")

    # ------------------------------------------------------------ v3: Videoluk / Tümü sekmeleri + puanlama
    def _sekme_cubugu(self):
        f = QWidget()
        f.setMinimumHeight(44)
        h = QHBoxLayout(f)
        h.setContentsMargins(0, 2, 0, 2)
        h.setSpacing(8)
        self._sekme_d = {}
        for kod, ad in (("videoluk", "Videoluk"), ("tumu", "Tümü")):
            b = QPushButton(ad)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setFixedHeight(40)
            b.setToolTip("Videoluk: puanı en az 50 olanlar. Hiçbir olay silinmez; 'Tümü'nde hepsi durur.")
            b.setStyleSheet(f"QPushButton {{ border:1px solid {T.CIZGI}; border-radius:{T.R_DUGME}px; background:{T.KART}; color:{T.YAZI2}; font-weight:600; padding:0 18px; }}"
                            f"QPushButton:hover {{ background:{T.HOVER}; color:{T.YAZI}; }}"
                            f"QPushButton:checked {{ background:{T.SECILI_RGBA}; color:{T.YAZI}; border:1px solid {T.MARKA}; }}"
                            f"QPushButton:focus {{ border:2px solid {T.SARI}; }}")
            b.clicked.connect(lambda _=False, k=kod: self._sekme_sec(k))
            h.addWidget(b)
            self._sekme_d[kod] = b
        yer = QWidget()
        yer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self._serit_yer = QHBoxLayout(yer)
        self._serit_yer.setContentsMargins(8, 0, 8, 0)
        h.addWidget(yer, 1)
        self.puan_durum = QLabel("")
        self.puan_durum.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        self.puan_durum.hide()
        h.addWidget(self.puan_durum)
        self.b_puanla = Dugme("Hepsini puanla", "ikincil", "gauge", 40)
        self.b_puanla.setToolTip("Puanlanmamış olayların video değerini hesaplar (düşük öncelik, bilgisayarı yormaz).")
        self.b_puanla.clicked.connect(self._hepsini_puanla)
        h.addWidget(dugme_kilitle(self.b_puanla))
        self._puan_kuyruk: list[str] = []
        self._puan_t = QTimer(self)
        self._puan_t.setInterval(2000)
        self._puan_t.timeout.connect(self._puan_yokla)
        self._sekme_d["videoluk"].setChecked(True)
        return f

    def _sekme_sec(self, kod):
        self.filtre.d.sekme = kod
        for k, b in self._sekme_d.items():
            b.setChecked(k == kod)
        self.filtre._yenile()
        self.filtre.degisti.emit()

    def _sekme_yaz(self):
        vl = sum(1 for o in self.tum if (self.degerler.get(o.olay_id) or {}).get("videoluk"))
        self._sekme_d["videoluk"].setText(f"Videoluk ({vl})")
        self._sekme_d["tumu"].setText(f"Tümü ({len(self.tum)})")
        for k, b in self._sekme_d.items():
            b.setChecked(k == self.filtre.d.sekme)
        bos = sum(1 for o in self.tum if (self.degerler.get(o.olay_id) or {}).get("video_puani") is None)
        calisiyor = bool(self._puan_kuyruk) or self._puan_t.isActive()
        self.b_puanla.setVisible(bos > 0 or calisiyor)
        self.b_puanla.setEnabled(bos > 0 and not calisiyor)

    def _hepsini_puanla(self):
        gunler = sorted({o.tarih for o in self.tum if (self.degerler.get(o.olay_id) or {}).get("video_puani") is None})
        if not gunler:
            return
        self._puan_kuyruk = gunler
        self._puan_baslat_siradaki()

    def _puan_baslat_siradaki(self):
        if not self._puan_kuyruk:
            self._puan_t.stop()
            self.puan_durum.hide()
            self.yukle(sessiz=True)
            return
        gun = self._puan_kuyruk[0]
        self.puan_durum.setText("Puanlanıyor…")
        self.puan_durum.show()
        self.b_puanla.setEnabled(False)

        def hata(e):
            self._puan_kuyruk = []
            self._puan_t.stop()
            self.puan_durum.hide()
            self._toast("hata", "Puanlama başlatılamadı", D.hata_metni(e))
            self._sekme_yaz()
        D.arka(lambda: D.sv.video_degeri_hesapla(gun), ok=lambda _: self._puan_t.start(), hata=hata)

    def _puan_yokla(self):
        def ok(d):
            d = d or {}
            if d.get("durum") == "calisiyor":
                self.puan_durum.setText(f"Puanlanıyor… {d.get('islenen', 0)}/{d.get('toplam', '?')}")
                return
            self._puan_t.stop()
            if self._puan_kuyruk:
                self._puan_kuyruk.pop(0)
            if d.get("durum") == "hata" and d.get("hata"):
                self._toast("uyari", "Puanlama yarım kaldı", str(d["hata"]))
            self._puan_baslat_siradaki()
        D.arka(D.sv.video_degeri_durumu, ok=ok, hata=lambda e: None)

    # ------------------------------------------------------------ filtre / sıralama / arama
    def _filtre_degisti(self):
        d = self.filtre.durum()
        eski = getattr(self, "_son_tarih", None)
        anahtar = (d.tarih, d.ozel)
        self._son_tarih = anahtar
        if anahtar != eski:
            self.tum, self._imza = [], None
            self.yukle()
        else:
            self._uygula()
        if d.arama:
            self._arama_degisti(d.arama)

    def _arama_degisti(self, metin):
        if not metin:
            self.arama_kumesi = None
            self._uygula()
            return
        self.tablo.arama = metin
        tum = list(self.tum)
        D.arka(D.olay_ara, tum, metin, ok=lambda k, m=metin: self._arama_geldi(m, k))

    def _arama_geldi(self, metin, kume):
        if metin != self.filtre.durum().arama:
            return
        self.arama_kumesi = kume
        self._uygula()

    def _sirala(self, k):
        self.filtre.sirala(k)

    TABLO_MIN = 960      # tablo bundan dar alanda sığmaz: kart görünümüne geçilir (tercih ayarda korunur)

    def _gorunum_kontrol(self):
        """Dar pencerede tablo yerine kart görünümü (tablonun sütunları sığmaz); genişleyince tercih geri gelir."""
        if not shiboken6.isValid(self) or not self.isVisible():
            return
        dar = self.yigin.width() < self.TABLO_MIN
        gt = self.filtre.gor_tablo
        gt.setEnabled(not dar)
        gt.setToolTip("Tablo görünümü için pencereyi genişlet (en az ~1100 px)" if dar else "Tablo görünümü")
        eff = "kart" if (dar and self._tercih == "tablo") else self._tercih
        if eff != self.gorunum:
            self.gorunum = eff
            self.filtre.gorunum_ata(eff, yay=False)
            self._uygula()
        QTimer.singleShot(0, self._sutun_kontrol)

    def _sutun_kontrol(self):
        if not shiboken6.isValid(self) or self.gorunum != "kart" or not self._kartlar:
            return
        if getattr(self, "_kur_n", None) != self._sutun_say():
            self._kartlari_kur()

    def showEvent(self, e):
        super().showEvent(e)
        self._gor_t.start()

    def _gorunum_degisti(self, g):
        self.gorunum = self._tercih = g
        self._ayar.setValue("olaylar/gorunum", g)
        self._uygula()

    # ------------------------------------------------------------ "yeni olay" çipi
    def _sb_kontrol(self, *a):
        self.tablo._aralik()

    def _yeni_chip_kontrol(self, *a):
        if self._yeni_sayi and self.tablo.verticalScrollBar().value() > 8:
            self.yeni_chip.yazi.setText(f"{self._yeni_sayi} yeni olay ↑")
            self.yeni_chip.adjustSize()
            self.yeni_chip.move((self.tablo.viewport().width() - self.yeni_chip.width()) // 2, 8)
            self.yeni_chip.show()
            self.yeni_chip.raise_()
        else:
            self._yeni_sayi = 0
            self.yeni_chip.hide()

    def _yeni_chip_tikla(self):
        self._yeni_sayi = 0
        self.tablo.en_uste()

    # ------------------------------------------------------------ kart görünümü
    def _sutun_say(self):
        w = self.kart_kaydir.viewport().width()
        return 1 if w < 640 else (2 if w < 1000 else (3 if w < 1360 else 4))

    def _kartlari_kur(self):
        for i in reversed(range(self.kart_izgara.count())):
            w = self.kart_izgara.takeAt(i).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self._kartlar = {}
        n = self._kur_n = self._sutun_say()
        for i, o in enumerate(self.gorunen):
            k = OlayKarti(o)
            k.dosyalari_ata(self.dosyalar.get(o.olay_id, {}))
            k.deger_ata(self.degerler.get(o.olay_id))
            k.olayAcildi.connect(self._detay)
            k.etiketIstegi.connect(self._etiket_istegi)
            k.menuIstegi.connect(self._menu)
            k.kickIstegi.connect(self._kick)
            k.klasorIstegi.connect(self._klasor)
            k.secimIstegi.connect(self._kesit_secim_istegi)
            k.kesitEylem.connect(self._kesit_eylem)
            k.kesit_ata(self.kd.durum(o), self.kd.motor)
            k.secim_ata(o.olay_id in self.tablo.secimli, self.tablo.secim_say() > 0)
            self._kartlar[o.olay_id] = k
            self.kart_izgara.addWidget(k, i // n, i % n)
            v = self._kart_veri.get(o.olay_id)
            if v:
                self._kart_doldur(k, v)
        for c in range(n):
            self.kart_izgara.setColumnStretch(c, 1)
        for c in range(n, 6):
            self.kart_izgara.setColumnStretch(c, 0)
        self.kart_izgara.setRowStretch(len(self.gorunen) // n + 1, 1)
        self._kart_kuyruk = [o for o in self.gorunen[:40] if o.olay_id not in self._kart_veri]
        self._kart_sirada()

    def _kart_doldur(self, k, v):
        s, ok, pen, yol = v
        k.hiz_ata(s, ok, pen)
        k.yorum_ata(yol)

    def _kart_sirada(self):
        if not self._kart_kuyruk or self.gorunum != "kart":
            return
        o = self._kart_kuyruk.pop(0)

        def ok(v, o=o):
            self._kart_veri[o.olay_id] = v
            k = self._kartlar.get(o.olay_id)
            if k:
                self._kart_doldur(k, v)
            self._kart_sirada()
        D.arka(kart_verisi, o, ok=ok, hata=lambda e: self._kart_sirada())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._gor_t.start()
        if self.gorunum == "kart" and self._kartlar:
            if getattr(self, "_kur_n", None) != self._sutun_say():
                self._gor_t.start()
        self.baslik_w.sag_bosluk = 0

    # ------------------------------------------------------------ eylemler
    def _detay(self, o):
        if self.pencere is not None:
            self.pencere.gezin("olay_detay", olay=o)

    def _toast(self, tur, baslik, metin="", eylemler=None):
        if self.pencere is not None and hasattr(self.pencere, "toast"):
            self.pencere.toast(tur, baslik, metin, eylemler)

    def _etiket_istegi(self, o, ne):
        if ne == "gercek":
            self._etiketle(o, "gercek", "")
        else:
            sebep = SebepDiyalogu.sor(self, olay_no(o), D.onceki_sebepler())
            if sebep is not None:
                self._etiketle(o, "sahte", sebep)

    def _etiketle(self, o, etiket_, sebep):
        def ok(yeni):
            self._olay_degisti(yeni)
            ad = "Gerçek" if etiket_ == "gercek" else "Sahte"
            self._toast("basari", f"{olay_no(o)} {ad} olarak işaretlendi", "",
                        [("Geri al", lambda: self._geri_al(o))])

        def hata(e):
            self._toast("hata", "İşaretlenemedi", D.hata_metni(e))
        D.arka(D.etiketle, o, etiket_, sebep or "", ok=ok, hata=hata)

    def _geri_al(self, o):
        D.arka(D.etiketi_kaldir, o, ok=self._olay_degisti, hata=lambda e: self._toast("hata", "Geri alınamadı", D.hata_metni(e)))

    def _olay_degisti(self, yeni):
        self.tum = [yeni if x.olay_id == yeni.olay_id else x for x in self.tum]
        self._imza = None
        self._uygula()
        k = self._kartlar.get(yeni.olay_id)
        if k:
            k.olay = yeni
            k.etiket_guncelle()

    def _kick(self, o):
        try:
            b = D.kick_baglanti(o)
        except Exception as e:      # noqa
            return self._toast("hata", "Kick açılamadı", D.hata_metni(e))
        QDesktopServices.openUrl(QUrl(b.url))
        if o.vod_zamani and b.tur == "videolar":
            D.kopya_metin(o.vod_zamani)
            self._toast("bilgi", "Kick Videolar açıldı", f"Yayını aç ve VOD'da {o.vod_zamani} dakikasına git (zaman panoya kopyalandı).")

    def _klasor(self, o):
        def hata(e):
            self._toast("hata", "Klasör açılamadı", f"Klasör bulunamadı: {o.klasor_yolu}")
        D.arka(D.klasoru_ac, o, hata=hata)

    def _menu(self, o, pos: QPoint):
        m = QMenu(self)
        m.addAction("Detayı aç").triggered.connect(lambda: self._detay(o))
        m.addSeparator()
        if o.etiket != "gercek":
            m.addAction("Gerçek yap").triggered.connect(lambda: self._etiket_istegi(o, "gercek"))
        if o.etiket != "sahte":
            m.addAction("Sahte yap…").triggered.connect(lambda: self._etiket_istegi(o, "sahte"))
        if o.etiket:
            m.addAction("Etiketi kaldır").triggered.connect(lambda: self._geri_al(o))
        m.addSeparator()
        m.addAction("Kick'te aç").triggered.connect(lambda: self._kick(o))
        m.addAction("Klasörü aç").triggered.connect(lambda: self._klasor(o))
        m.addAction("Dosyaları yeniden üret").triggered.connect(lambda: self._yeniden_uret(o))
        m.exec(pos)

    def _yeniden_uret(self, o):
        D.arka(D.olayi_yeniden_uret, o, ok=lambda _: self._toast("bilgi", f"{olay_no(o)} yeniden hazırlanıyor"),
               hata=lambda e: self._toast("hata", "Başlatılamadı", D.hata_metni(e)))

    # ------------------------------------------------------------ kesit
    def _kesitler(self) -> dict:
        return self.kd.durumlar if self.kd is not None else {}

    def _kesit_guncelle(self):
        """Kesit durumları/motor değişti: filtre kesit'e bağlıysa yeniden süz; değilse yalnız çizimi yenile."""
        m = self.kd.motor
        imza = (m.durum, m.neden)
        if self.filtre.d.kesit and self.tum:
            self._uygula()
        else:
            self.tablo.kesitleri_ata(self._kesitler(), m)
            if self.gorunum == "kart":
                for o in self.gorunen:
                    k = self._kartlar.get(o.olay_id)
                    if k:
                        k.kesit_ata(self.kd.durum(o), m)
            self._alt_yaz()
        self._serit_yaz()
        self._secim_degisti()

    def _serit_yaz(self):
        m = self.kd.motor if self.kd else None
        if m is None or self.kd is None or not self.kd.hazir_mi:
            return self.serit.hide()
        if m.durum == "kapali" and m.neden == "ayar":
            ik, ton, metin, d = "info", T.BILGI_SOLUK, "Otomatik kesit kapalı. Olaylar yine kaydediliyor; kesiti elle ekleyebilir ya da Ayarlar'dan açabilirsin.", "Ayarlar'dan Aç"
            renk = T.BILGI
        elif m.durum == "duraklatildi":
            ik, ton, metin, d = "pause", T.UYARI_SOLUK, "Otomatik kesit duraklatıldı.", "Devam Et"
            renk = T.UYARI
        else:
            return self.serit.hide()
        self._serit_tur = "ayar" if d.startswith("Ayar") else "devam"
        self.serit.setStyleSheet(f"QFrame {{ background:{ton}; border:1px solid {T.CIZGI}; border-radius:{T.R_GIRIS}px; }}")
        self.serit_ik.setPixmap(piksel(ik, 18, renk))
        self.serit_ik.setStyleSheet("border:none; background:transparent;")
        self.serit_et.setStyleSheet(f"{T.tip_qss('govde')} color:{T.YAZI}; border:none; background:transparent;")
        self.serit_et.setTam(metin)
        self.serit_d.setText(d)
        self.serit_d.setMinimumWidth(self.serit_d.sizeHint().width() + 8)
        self.serit_d.setProperty("tur", "birincil" if self._serit_tur == "devam" else "ikincil")
        self.serit_d.style().unpolish(self.serit_d)
        self.serit_d.style().polish(self.serit_d)
        self.serit.show()

    def _serit_eylem(self):
        if getattr(self, "_serit_tur", "") == "ayar":
            if self.pencere is not None:
                self.pencere.gezin("ayarlar", bolum="kesit")
        else:
            D.arka(KD.motor_devam, ok=lambda _: self.kd.yenile(), hata=lambda e: self._toast("hata", "Devam edilemedi", D.hata_metni(e)))

    # seçim
    def _alinabilir(self, o) -> bool:
        return self.kd.durum(o).durum in ("yok", "kapali", "basarisiz", "vod_bekleniyor")

    def _secim_degisti(self, *a):
        n = self.tablo.secim_say()
        sec = self.tablo.secili_olaylar()
        if self.gorunum == "kart":
            kume = {o.olay_id for o in sec}
            for oid, k in self._kartlar.items():
                k.secim_ata(oid in kume, n > 0)
        if n == 0 or self.kd is None:
            self.secim_c.hide()
            self.alt.show()
            return
        alinabilir = [o for o in sec if self._alinabilir(o)]
        atlanan = n - len(alinabilir)
        self.secim_et.setText(f"{n} olay seçili")
        olmayan = [o for o in self.gorunen if self._alinabilir(o) and o.olay_id not in self.tablo.secimli]
        self.secim_olmayan.setText(f"Kesiti olmayanları seç ({len(olmayan)})")
        self.secim_olmayan.setMinimumWidth(self.secim_olmayan.sizeHint().width() + 4)
        self.secim_olmayan.setVisible(bool(olmayan))
        self.b_kesit_al.setText(f"Kesitleri Al ({len(alinabilir)})")
        self.b_kesit_al.setMinimumWidth(self.b_kesit_al.sizeHint().width() + 8)
        self.b_kesit_al.setEnabled(bool(alinabilir))
        self.b_kesit_al.setToolTip("Seçili olayların hepsinin kesiti hazır ya da sırada." if not alinabilir else
                                   (f"{atlanan} olayın kesiti zaten hazır ya da sırada, atlanır." if atlanan else ""))
        self.alt.hide()
        self.secim_c.show()

    def _secim_kaldir(self):
        self.tablo.secim_temizle()

    def _kesitsizleri_sec(self):
        ids = set(self.tablo.secimli) | {o.olay_id for o in self.gorunen if self._alinabilir(o)}
        self.tablo.secim_kume_ata(ids)

    def _kesit_secim_istegi(self, o, b):
        k = set(self.tablo.secimli)
        (k.add if b else k.discard)(o.olay_id)
        self.tablo.secim_kume_ata(k)

    def _kesitleri_al(self):
        liste = [o for o in self.tablo.secili_olaylar() if self._alinabilir(o)]
        if not liste:
            return
        self.b_kesit_al.yukleniyor(True)

        def ok(r):
            self.b_kesit_al.yukleniyor(False)
            n = r.get("eklenen", len(liste)) if isinstance(r, dict) else len(liste)
            if self.kd.motor.durum == "duraklatildi":
                self._toast("uyari", "Kuyruğa eklendi", "Otomatik kesit duraklatıldığı için başlamadı.", [("Devam et", self._serit_eylem_devam)])
            else:
                self._toast("bilgi", f"{n} olay kuyruğa eklendi", "Önce güç puanı yüksek olan iner.")
            self._secim_kaldir()
            self.kd.yenile()

        def hata(e):
            self.b_kesit_al.yukleniyor(False)
            self._toast("hata", "Kesitler kuyruğa eklenemedi", D.hata_metni(e))
        D.arka(KD.kesit_toplu_al, liste, ok=ok, hata=hata)

    def _serit_eylem_devam(self):
        D.arka(KD.motor_devam, ok=lambda _: self.kd.yenile(), hata=lambda e: self._toast("hata", "Devam edilemedi", D.hata_metni(e)))

    def _kesit_eylem(self, o, e):
        def ok(r):
            ned = r.get("reddedildi_nedeni", "")
            if ned == "engel":
                self._toast("uyari", f"{olay_no(o)} sıraya alındı", "Kick engelledi; süre dolunca denenecek.")
            elif ned == "duraklatildi":
                self._toast("uyari", f"{olay_no(o)} sıraya alındı", "Otomatik kesit duraklatıldı. Önce Devam et.", [("Devam et", self._serit_eylem_devam)])
            elif ned == "saatlik_sinir":
                self._toast("uyari", f"{olay_no(o)} sıraya alındı", "Saatlik indirme sınırı doldu; sırası gelince başlar.")
            else:
                self._toast("bilgi", f"{olay_no(o)} kuyruğa eklendi")
            self.kd.yenile()
        D.arka(KD.kesit_al, o, ok=ok, hata=lambda x: self._toast("hata", "Kesit istenemedi", D.hata_metni(x)))
