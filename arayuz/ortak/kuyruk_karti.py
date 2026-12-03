"""Ana Ekran: İndirme kuyruğu kartı (docs/tasarim.md §16.4, F1). Veri: kesit_depo.KesitDeposu (motor + kuyruk sinyalleri)."""
import time
import shiboken6

from . import sinirlar as SN
from .gorunur import Ertele
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QBoxLayout, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QProgressBar, QStackedWidget, QVBoxLayout, QWidget

from . import tema as T
from . import bicim as B
from .bilesenler import Ayirac, Dugme, Elide, Iskelet0, Kart, Rozet, etiket, ikon_etiketi
from .calisanlar import arka_plan, hata_metni
from .ikon import piksel
from .kesit import boyut_metni, saat_dk

_ROZET = {"calisiyor": ("Çalışıyor", "canli"), "iniyor": ("İniyor", "bilgi"), "duraklatildi": ("Duraklatıldı", "sessiz"),
          "bekliyor_engel": ("Engel", "sessiz"), "kapali": ("Kapalı", "cevrimdisi"), "hata": ("Hata", "hata")}


class _Tikla(QWidget):
    """Tıklanabilir hücre bölümü (olay detayına gider); tıklamayı yukarı (kart) bırakmaz."""
    def __init__(self, tikla):
        super().__init__(); self._t = tikla; self.setCursor(Qt.PointingHandCursor)
    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()): self._t(); e.accept()
        else: super().mouseReleaseEvent(e)


def _sutun(w, ust=14, alt=14, sag=16, sol=0):
    v = QVBoxLayout(w); v.setContentsMargins(sol, 0, sag, 0); v.setSpacing(0); return v


class KuyrukKarti(Ertele, Kart):
    """Sabit 120 px yüksek, tam genişlik. Tüm kart = Olaylar'a (iniyor/kuyrukta süzgeci); inen bölümü = o olayın detayı."""
    def __init__(self, depo, pencere):
        super().__init__(tiklanabilir=True)
        self.depo = depo; self.pencere = pencere; self.kd = pencere.kesit
        self.setFixedHeight(120); self._soluk = QGraphicsOpacityEffect(self); self.setGraphicsEffect(self._soluk)
        self.tiklandi.connect(lambda: pencere.gezin("olaylar", kesit="iniyor_kuyrukta"))
        kok = QVBoxLayout(self); kok.setContentsMargins(0, 0, 0, 0)
        self.sayfalar = QStackedWidget(); kok.addWidget(self.sayfalar)
        self.sayfalar.setStyleSheet("QStackedWidget{background:transparent;}")
        self.sayfalar.addWidget(self._icerik_kur()); self.sayfalar.addWidget(self._iskelet_kur())
        self.kd.motor_degisti.connect(self.guncelle); self.kd.kuyruk_degisti.connect(self.guncelle)
        self.t = QTimer(self); self.t.timeout.connect(self.guncelle); self.t.start(5000)   # geri sayım / ilk okuma
        self._sinif = "S"; self.guncelle()

    # ------------------------------------------------------------ kurulum
    def _iskelet_kur(self):
        w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(16, 16, 16, 16); h.setSpacing(24)
        for i in range(3):
            v = QVBoxLayout(); v.setSpacing(10); v.addWidget(Iskelet0(80, 10)); v.addWidget(Iskelet0(None, 18)); v.addWidget(Iskelet0(None, 6)); v.addWidget(Iskelet0(140, 12)); v.addStretch(1)
            h.addLayout(v, 1)
        return w

    def _icerik_kur(self):
        w = QWidget(); self.satir = QBoxLayout(QBoxLayout.LeftToRight, w); self.satir.setContentsMargins(16, 14, 16, 12); self.satir.setSpacing(0); self._ayiraclar = []; self._dar = False
        # --- hücre 1: şu an inen
        self.h1 = QWidget(); v1 = _sutun(self.h1, sag=16); v1.addWidget(etiket("ŞU AN İNEN", "mikro", T.YAZI3)); v1.addSpacing(4)
        self.s1 = QStackedWidget(); self.s1.setStyleSheet("QStackedWidget{background:transparent;}"); v1.addWidget(self.s1, 1)
        # sayfa 0: inen
        self.p_inen = _Tikla(self._inen_ac); pv = QVBoxLayout(self.p_inen); pv.setContentsMargins(0, 0, 0, 0); pv.setSpacing(4)
        r = QHBoxLayout(); r.setSpacing(8); r.setContentsMargins(0, 0, 0, 0)
        self.i_no = etiket("", "mono" if "mono" in T.TIP else "govde", T.YAZI2); r.addWidget(self.i_no)
        self.i_yayinci = Elide(""); self.i_yayinci.setStyleSheet(f"color:{T.YAZI}; {T.tip_qss('govde')} font-weight:600;"); r.addWidget(self.i_yayinci, 1)
        self.i_puan = etiket("", "govde", T.SARI); r.addWidget(self.i_puan)
        self.i_cip = etiket("", "kucuk", T.BILGI)
        self.i_cip.setStyleSheet(f"color:{T.BILGI}; background:{T.BILGI_SOLUK}; border-radius:11px; padding:2px 10px; font-size:12px; font-weight:600;")
        self.i_cip.setFixedHeight(22); r.addWidget(self.i_cip); pv.addLayout(r)
        self.i_bar = QProgressBar(); self.i_bar.setRange(0, 100); self.i_bar.setTextVisible(False); self.i_bar.setFixedHeight(6)
        self.i_bar.setStyleSheet(f"QProgressBar{{background:{T.CIZGI}; border:none; border-radius:3px;}} QProgressBar::chunk{{background:{T.BILGI}; border-radius:3px;}}")
        pv.addWidget(self.i_bar)
        ar = QHBoxLayout(); ar.setSpacing(6); ar.setContentsMargins(0, 0, 0, 0)
        self.i_ikon = ikon_etiketi("loader-2", 14, T.BILGI); ar.addWidget(self.i_ikon)
        self.i_alt = etiket("", "kucuk", T.YAZI2); ar.addWidget(self.i_alt); ar.addStretch(1); pv.addLayout(ar); pv.addStretch(1)
        self.s1.addWidget(self.p_inen)
        # sayfa 1: boş
        self.p_bos = QWidget(); bv = QVBoxLayout(self.p_bos); bv.setContentsMargins(0, 0, 0, 0); bv.setSpacing(2)
        self.b_ust = etiket("", "govde_k" if "govde_k" in T.TIP else "govde"); self.b_alt = etiket("", "kucuk", T.YAZI2); self.b_alt.setWordWrap(True)
        bv.addWidget(self.b_ust); bv.addWidget(self.b_alt); bv.addStretch(1); self.s1.addWidget(self.p_bos)
        # sayfa 2: ikonlu mesaj (+ düğme)
        self.p_msj = QWidget(); mv = QVBoxLayout(self.p_msj); mv.setContentsMargins(0, 0, 0, 0); mv.setSpacing(4)
        mr = QHBoxLayout(); mr.setSpacing(8); mr.setContentsMargins(0, 0, 0, 0)
        self.m_ikon = ikon_etiketi("pause", 18, T.UYARI); mr.addWidget(self.m_ikon, 0, Qt.AlignTop)
        self.m_ust = etiket("", "govde"); self.m_ust.setWordWrap(True); mr.addWidget(self.m_ust, 1); mv.addLayout(mr)
        ar2 = QHBoxLayout(); ar2.setSpacing(10); ar2.setContentsMargins(0, 0, 0, 0)
        self.m_alt = etiket("", "kucuk", T.YAZI2); self.m_alt.setWordWrap(True); ar2.addWidget(self.m_alt, 1, Qt.AlignTop)
        self.m_dugme = Dugme("", "birincil", None, 36); self.m_dugme.clicked.connect(lambda: self._eylem()); ar2.addWidget(self.m_dugme, 0, Qt.AlignTop)
        mv.addLayout(ar2); mv.addStretch(1)
        self.s1.addWidget(self.p_msj)
        # sayfa 3: motor hatası (bordo mini panel)
        self.p_hata = QFrame(); self.p_hata.setStyleSheet(f"QFrame#KHata{{background:{T.HATA_ZEMIN}; border:1px solid {T.HATA_CERCEVE}; border-radius:8px;}}"); self.p_hata.setObjectName("KHata")
        hv = QHBoxLayout(self.p_hata); hv.setContentsMargins(10, 6, 10, 6); hv.setSpacing(10)
        self.h_et = etiket("", "kucuk", T.HATA_YAZI); self.h_et.setWordWrap(True); hv.addWidget(self.h_et, 1)
        self.h_dugme = Dugme("Tekrar Dene", "ikincil", None, 36); self.h_dugme.clicked.connect(lambda: self._eylem("tekrar")); hv.addWidget(self.h_dugme)
        self.s1.addWidget(self.p_hata)
        self.satir.addWidget(self.h1, 34)
        # --- hücre 2: sırada
        a1 = Ayirac(True); self._ayiraclar.append(a1); self.satir.addWidget(a1)
        self.h2 = QWidget(); v2 = _sutun(self.h2, sol=16, sag=16)
        self.sira_bas = etiket("SIRADA", "mikro", T.YAZI3); v2.addWidget(self.sira_bas); v2.addSpacing(4)
        self.sira_kutu = QVBoxLayout(); self.sira_kutu.setSpacing(0); self.sira_kutu.setContentsMargins(0, 0, 0, 0); v2.addLayout(self.sira_kutu); v2.addStretch(1)
        self.sira_bos = etiket("Sırada kesit yok.", "govde", T.YAZI2); self.sira_kutu.addWidget(self.sira_bos); self._sira_w = []
        a2 = Ayirac(True); self._ayiraclar.append(a2); self.satir.addWidget(self.h2, 34); self.satir.addWidget(a2)
        # --- hücre 3: bugün
        self.h3 = QWidget(); v3 = _sutun(self.h3, sol=16, sag=0)
        ust = QHBoxLayout(); ust.setContentsMargins(0, 0, 0, 0); ust.addWidget(etiket("BUGÜN", "mikro", T.YAZI3)); ust.addStretch(1)
        self.rozet = Rozet("Çalışıyor", "canli"); ust.addWidget(self.rozet); v3.addLayout(ust)
        sr = QHBoxLayout(); sr.setSpacing(6); sr.setContentsMargins(0, 0, 0, 0)
        self.g_sayi = etiket("0", "sayi_l"); sr.addWidget(self.g_sayi); self.g_ad = etiket("kesit indi", "govde", T.YAZI2); sr.addWidget(self.g_ad, 0, Qt.AlignBottom); sr.addStretch(1); v3.addLayout(sr)
        self.g_alt = etiket("", "kucuk", T.YAZI2); v3.addWidget(self.g_alt); self.g_saat = etiket("", "kucuk", T.YAZI2); v3.addWidget(self.g_saat); v3.addStretch(1)
        self.satir.addWidget(self.h3, 32)
        return w

    # ------------------------------------------------------------ eylemler
    def _inen_ac(self):
        a = self.kd.kuyruk.aktif or {}
        if a.get("no"): self.pencere.olaya_git(a.get("tarih") or self.depo.sv.bugun(), int(a["no"]))

    def _eylem(self, tur=None):
        from .. import kesit_depo as KD
        m = self.kd.motor
        tur = tur or self._dugme_eylemi
        if tur == "ayar": self.pencere.gezin("ayarlar", bolum="kesit"); return
        fn, baslik = (KD.motor_devam, "Devam ettirilemedi") if tur == "devam" else (KD.kesit_motoru_baslat, "Başlatılamadı")
        d = self.m_dugme if tur != "tekrar" else self.h_dugme; d.yukleniyor(True)
        def bitti(_=None):
            if shiboken6.isValid(self): d.yukleniyor(False); self.kd.yenile()
        def hata(e):
            bitti(); self.pencere.toast("hata", baslik, hata_metni(e))
        arka_plan(fn, ok=bitti, hata=hata)

    # ------------------------------------------------------------ yazma
    def _sira_yaz(self, k):
        anahtar = (int(k.bekleyen_sayi or 0), tuple((x.get("tarih"), x.get("no"), x.get("sira"), x.get("puan"), x.get("yayinci")) for x in (k.siradakiler or [])))
        if anahtar == getattr(self, "_sira_anahtar", None): return       # aynı sıra: satırlar yeniden yaratılmaz (göz kırpma yok)
        self._sira_anahtar = anahtar
        for w in self._sira_w: w.setParent(None); w.deleteLater()
        self._sira_w = []; l = list(k.siradakiler or []); n = max(int(k.bekleyen_sayi or 0), len(l))
        self.sira_bas.setText(f"SIRADA ({B.kisa_sayi(n)})")
        self.sira_bos.setVisible(n == 0)
        goster = l if n <= 3 else l[:2]
        for i, x in enumerate(goster):
            w = _Tikla(lambda x=x: self.pencere.olaya_git(x.get("tarih") or self.depo.sv.bugun(), int(x.get("no", 0)))); h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8); w.setFixedHeight(22)
            sn = etiket(f"{x.get('sira') or i + 1}. sıra", "kucuk", T.YAZI3); h.addWidget(sn)
            h.addWidget(etiket(f"#{int(x.get('no', 0)):03d}", "kucuk", T.YAZI2))
            y = Elide(B.gosterim_adi(x.get("yayinci", ""))); y.setStyleSheet(f"color:{T.YAZI}; {T.tip_qss('kucuk')}"); h.addWidget(y, 1)
            h.addWidget(etiket(B.kat(x.get("puan", 1)), "kucuk", T.SARI)); self.sira_kutu.addWidget(w); self._sira_w.append(w)
        if n > 3:
            e = etiket(f"+{B.kisa_sayi(n - len(goster))} daha", "kucuk", T.YAZI2); e.setFixedHeight(22); self.sira_kutu.addWidget(e); self._sira_w.append(e)

    def _msj(self, ikon, renk, ust, alt="", dugme=None, eylem=None, ust_renk=T.YAZI):
        self.m_ikon.setPixmap(piksel(ikon, 18, renk)); self.m_ikon.setVisible(bool(ikon))
        self.m_ust.setText(ust); self.m_ust.setStyleSheet(f"color:{ust_renk}; {T.tip_qss('govde')} font-weight:600;")
        self.m_alt.setText(alt); self.m_alt.setVisible(bool(alt))
        self.m_dugme.setVisible(bool(dugme))
        if dugme:
            self.m_dugme.metin_ata(dugme); self.m_dugme.setToolTip(dugme); self.m_dugme._tur = "birincil" if eylem == "devam" else "ikincil"; self.m_dugme.setProperty("tur", self.m_dugme._tur)
            self.m_dugme.style().unpolish(self.m_dugme); self.m_dugme.style().polish(self.m_dugme)
            w = max(self.m_dugme.sizeHint().width(), self.m_dugme.minimumSizeHint().width(), self.m_dugme.fontMetrics().horizontalAdvance(dugme) + 44) + 8
            self.m_dugme.setMinimumWidth(w); self.m_dugme.setMaximumWidth(16777215)
        self._dugme_eylemi = eylem; self.s1.setCurrentWidget(self.p_msj)

    def yenile_ekran(self): self.guncelle()

    def guncelle(self, *_):
        if not shiboken6.isValid(self): return
        if self._ertele(): return
        if not self.kd.hazir_mi: self.sayfalar.setCurrentIndex(1); return
        self.sayfalar.setCurrentIndex(0)
        m = self.kd.motor; k = self.kd.kuyruk; a = k.aktif or {}
        ad, tur = _ROZET.get(m.durum, ("Çalışıyor", "canli")); self.rozet.ayarla(ad, tur)
        sinir_dolu = SN.acik() and k.saat_sinir and k.saat_kullanim >= k.saat_sinir
        cerceve = m.durum == "bekliyor_engel"
        self.setStyleSheet("QFrame#Kart{border:1px solid #FF9F4366;}" if cerceve else "")
        self._soluk.setOpacity(.7 if m.durum == "kapali" else 1.0)
        self._sira_yaz(k)
        # --- bugün
        self.g_sayi.setText(B.kisa_sayi(k.bugun_inen)); self.g_ad.setText("kesit indi")
        alt = boyut_metni(k.bugun_boyut_bayt) + (f" · {B.kisa_sayi(k.bugun_basarisiz)} başarısız" if k.bugun_basarisiz else "")
        self.g_alt.setText(alt)
        self.g_saat.setText(SN.saat_metni(k.saat_kullanim, k.saat_sinir, B.kisa_sayi))
        self.g_saat.setStyleSheet(f"color:{T.UYARI if sinir_dolu else T.YAZI2}; {T.tip_qss('kucuk')}")
        # --- şu an inen
        if m.durum == "hata":
            self.h_et.setText(f"Kesit motoru çalışmıyor: {m.neden_metni or 'bilinmeyen sorun'}."); self.s1.setCurrentWidget(self.p_hata)
        elif m.durum == "kapali":
            self._msj("", T.YAZI2, "Otomatik kesit kapalı", "Olaylar kaydedilir; kesiti elle ekleyebilirsin.", "Ayarlar'dan aç", "ayar")
        elif m.durum == "bekliyor_engel":
            dk = max(1, int((m.engel_bitis - time.time()) / 60 + .99)) if m.engel_bitis else 0
            self._msj("shield-alert", T.UYARI, f"Kick engelledi — {dk} dk bekleniyor" if dk else "Kick engelledi — bekleniyor",
                      f"{saat_dk(m.engel_bitis)}'de yeniden denenecek" if m.engel_bitis else "Kibar kalmak için bekleniyor.")
        elif m.durum == "duraklatildi":
            self._msj("pause", T.UYARI, "Otomatik kesit duraklatıldı", "" if m.neden == "kullanici" else (m.neden_metni or ""), "Devam Et", "devam")
        elif not m.internet_var:
            self._msj("wifi-off", T.YAZI2, "İnternet yok — gelince devam edecek", "Bekleyen kesitler kuyrukta durur.")
        elif a and (a.get("durum") in ("iniyor", "isleniyor") or a.get("no")):
            y = int(a.get("yuzde", 0) or 0); isl = a.get("durum") == "isleniyor" or a.get("asama") == "isleniyor"
            self.i_no.setText(f"#{int(a.get('no', 0)):03d}"); self.i_yayinci.metin_ata(B.gosterim_adi(a.get("yayinci", "")))
            self.i_puan.setText(B.kat(a.get("puan", 1))); self.i_cip.setText("İşleniyor" if isl else f"İniyor %{y}")
            self.i_bar.setVisible(not isl); self.i_bar.setValue(y); self.i_ikon.setVisible(isl)
            if isl: self.i_alt.setText("İşleniyor — Taslak hazırlanıyor…")
            else:
                hiz = float(a.get("hiz_bps", 0) or 0); kalan = int(a.get("kalan_sn", 0) or 0)
                self.i_alt.setText((f"{B.sayi(hiz / 1e6, 1)} MB/sn" if hiz else "Başlıyor") + (f" · ~{B.sure(kalan)} kaldı" if kalan else ""))
            self.s1.setCurrentWidget(self.p_inen)
        else:
            self.b_ust.setText("Şu an inen kesit yok"); self.b_alt.setText("Yeni olay yakalanınca otomatik başlar."); self.s1.setCurrentWidget(self.p_bos)

    def dar_ata(self, dar):
        """Dar alanda (<760 px) üç bölüm alt alta dizilir; kart yüksekliği içeriğe uyar."""
        if dar == self._dar: return
        self._dar = dar
        self.satir.setDirection(QBoxLayout.TopToBottom if dar else QBoxLayout.LeftToRight)
        for a in self._ayiraclar: a.setVisible(not dar)
        self.satir.setSpacing(14 if dar else 0)
        self.s1.setFixedHeight(92) if dar else (self.s1.setMinimumHeight(0), self.s1.setMaximumHeight(16777215))   # dar: metin satır sayısı kartı uzatıp kısaltmaz
        self.h2.setMinimumHeight(96 if dar else 0)
        if dar: self.setMinimumHeight(0); self.setMaximumHeight(16777215)
        else: self.setFixedHeight(120)
        self.sinif_ata(self._sinif)
        self.updateGeometry()

    def sinif_ata(self, s):
        """§2.4: S 40/32/28, L 34/34/32."""
        self._sinif = s; o = (40, 32, 28) if s != "L" else (34, 34, 32)
        if self._dar: o = (0, 0, 0)
        for i, w in enumerate((self.h1, self.h2, self.h3)): self.satir.setStretchFactor(w, o[i])
