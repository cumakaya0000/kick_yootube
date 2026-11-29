"""Yayıncı Detay (docs/tasarim.md §5): hız grafiği, yayın bilgileri, anlar, canlı chat."""
import time
import shiboken6

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QBoxLayout, QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..ortak import tema as T
from ..ortak import bicim as B
from ..ortak.bilesenler import (Ayirac, ChatAkisi, Cip, Dugme, Elide, Kart, Rozet, Segment, etiket, ikon_etiketi)
from ..ortak.grafik import HizGrafigi
from ..ortak.kartlar import Sayfa, dosya_durumlari
from ..ortak.canli_video import CanliVideo, EslemeSeridi
from ..ortak.onizleme_kopru import kopru as _kopru
from ..ortak.bekci_bandi import BekciBandi
from ..ortak.tam_ekran import TamEkran
from .. import kesit_depo as KD
from .. import depo_f2 as D


class AnSatiri(QPushButton):
    """Bu yayıncının anları — kompakt satır (F2 OlaySatiri gelene kadar)."""
    def __init__(self, o, ac):
        super().__init__(); self.setCursor(Qt.PointingHandCursor); self.setFixedHeight(44); self.setFocusPolicy(Qt.TabFocus); self.olay = o
        self.setStyleSheet(f"QPushButton{{border:none; border-radius:8px; background:transparent; text-align:left;}} QPushButton:hover{{background:{T.HOVER};}}"
                           f"QPushButton[secili=\"true\"]{{background:{T.SECILI_RGBA};}} QPushButton:focus{{border:2px solid {T.SARI};}}")
        h = QHBoxLayout(self); h.setContentsMargins(12, 0, 12, 0); h.setSpacing(12)
        for w, k in ((etiket(f"#{o.no:03d}", "mono", T.YAZI2), 0), (etiket(o.saat[:5], "mono", T.YAZI2), 0)):
            w.setAttribute(Qt.WA_TransparentForMouseEvents); h.addWidget(w)
        p = etiket(B.kat(o.puan), "govde_k", T.SARI if o.puan >= 3 else T.YAZI); p.setMinimumWidth(56); p.setAttribute(Qt.WA_TransparentForMouseEvents); h.addWidget(p)
        if o.puan >= 10: f = ikon_etiketi("flame", 16, T.SARI); f.setAttribute(Qt.WA_TransparentForMouseEvents); h.addWidget(f)
        if o.en_cok_yazilanlar:
            e = o.en_cok_yazilanlar[0]; c = Elide(f"{B.emote_temizle(e.metin)} ×{B.sayi(e.adet)}"); c.setStyleSheet(f"color:{T.YAZI2}; font-size:12px;"); c.setAttribute(Qt.WA_TransparentForMouseEvents); h.addWidget(c, 1)
        else: h.addStretch(1)
        pdf, yor, kes = dosya_durumlari(o)
        for ad, var, tip in (("file-text", pdf, "PDF"), ("images", yor, "Yorumlar"), ("clapperboard" if kes else "hourglass", kes, "Kesit")):
            l = ikon_etiketi(ad, 16, T.CANLI if var else T.YAZI3); l.setToolTip(f"{tip}: {'hazır' if var else 'bekleniyor'}"); l.setAttribute(Qt.WA_TransparentForMouseEvents); h.addWidget(l)
        if o.etiket:
            r = Rozet("Gerçek" if o.etiket == "gercek" else "Sahte", o.etiket); r.setAttribute(Qt.WA_TransparentForMouseEvents); h.addWidget(r)
        self.clicked.connect(lambda: ac(o))
    def sec(self, a): self.setProperty("secili", a); self.style().unpolish(self); self.style().polish(self)


class YayinciDetay(Sayfa):
    BASLIK = "Yayıncı"

    def __init__(self, depo, pencere):
        super().__init__(depo, pencere); self.ad = None; self.aralik = "2sa"; self._bekleyen_toplam = 0
        # sayfa içi iki sütun
        govde = QHBoxLayout(); govde.setSpacing(16); govde.setContentsMargins(0, 0, 0, 0)
        sol = QVBoxLayout(); sol.setSpacing(16); sag = QVBoxLayout(); sag.setSpacing(0)
        # §17.1: sağ sütun (chat) sayfa kaydırılsa da yerinde durur -> yer tutucu burada, chat kartı viewport'un çocuğu
        self.govde = govde; self._dar = False
        govde.addLayout(sol, 1); self.sag_yer = QWidget(); self.sag_yer.setFixedSize(404, 1); govde.addWidget(self.sag_yer, 0, Qt.AlignTop)
        self.sag_w = QWidget(self.viewport()); self.sag_w.setLayout(sag); self.sag_w.setAttribute(Qt.WA_StyledBackground, False)
        self.sag_yer.installEventFilter(self); self.verticalScrollBar().valueChanged.connect(self._chat_yerlestir)
        self.kopru = _kopru(depo)
        self.kok.addLayout(govde, 1)
        # üst bilgi satırı (sayfanın en üstünde, başlıkla birlikte)
        ust = QHBoxLayout(); ust.setSpacing(12); self.rozet = Rozet("Çevrimdışı", "cevrimdisi"); ust.addWidget(self.rozet)
        self.ust_bilgi = Elide(""); self.ust_bilgi.setStyleSheet(f"color:{T.YAZI2};"); ust.addWidget(self.ust_bilgi, 1)
        self.kick = Dugme("Kick'te aç", "ikincil", "external-link", 40); self.kick.clicked.connect(self._kick_ac); ust.addWidget(self.kick)
        self.kok.insertLayout(0, ust)
        self.bekci = BekciBandi(self.kopru); self.kok.insertWidget(0, self.bekci)      # bellek bekçisi bandı (§15)
        # canlı video kartı (§17.1) + eşitleme şeridi; önizleme servisi yoksa gizli
        self.video_kutu = QWidget(); vv = QVBoxLayout(self.video_kutu); vv.setContentsMargins(0, 0, 0, 0); vv.setSpacing(6)
        vk = Kart(); vkl = QVBoxLayout(vk); vkl.setContentsMargins(0, 0, 0, 0); vkl.setSpacing(0)
        self.video_yeri = QWidget(); self.video_yeri.setMinimumSize(280, 158); vkl.addWidget(self.video_yeri); vv.addWidget(vk)
        self.video = pencere.mini_oynatici_kur(depo, self.kopru, self, self.video_yeri); self.mini_oynatici = pencere._mini_oynatici
        # Oynatıcı ana pencere üzerinde ayrı bir katman olduğundan, QScrollArea
        # sayfayı kaydırırken yer tutucuyla birlikte kendiliğinden hareket etmez.
        # Her kaydırmada yeniden hizala ki video sayfanın üstünde sabit kalmasın.
        self.verticalScrollBar().valueChanged.connect(lambda *_: self.mini_oynatici.detay_yerles())
        self.esleme = EslemeSeridi(); vv.addWidget(self.esleme); sol.addWidget(self.video_kutu); self.video_kutu.setVisible(self.kopru.var_mi)
        self.tam = TamEkran(pencere, self.video); self.tam.cift_tik_baglan(); self.tam.degisti.connect(self.mini_oynatici.tam_ekran_degisti); self.video.tam_ekran_istendi.connect(self.tam.degistir)   # ortak/tam_ekran.py
        self.video.durum_degisti.connect(self._video_durum); self.video.geride_degisti.connect(self.esleme.geride_ata)
        self.video.kayma_degisti.connect(self.esleme.kayma_ata); self.video.ayarlara_git.connect(lambda: self.pencere.gezin("ayarlar", bolum="onizleme"))
        self.kopru.durum_degisti.connect(self._oz_durum); self.kopru.chat_geldi.connect(self._oz_chat); self.kopru.aktif_degisti.connect(self._oz_aktif)
        # grafik kartı
        gk = Kart(); gv = QVBoxLayout(gk); gv.setContentsMargins(16, 14, 16, 12); gv.setSpacing(8)
        gh = QHBoxLayout(); gh.addWidget(etiket("Mesaj hızı", "baslik2")); gh.addStretch(1)
        self.seg = Segment(["30 dk", "2 sa", "Bugün", "Son yayın"], 1); self.seg.secildi.connect(self._aralik); gh.addWidget(self.seg); gv.addLayout(gh)
        self.graf = HizGrafigi("buyuk"); self.graf.setFixedHeight(240); self.graf.olay_tiklandi.connect(self._olay_tik); gv.addWidget(self.graf)
        self.bos_satir = QWidget(); bh = QHBoxLayout(self.bos_satir); bh.setContentsMargins(0, 0, 0, 0); bh.setSpacing(12)
        bh.addWidget(ikon_etiketi("info", 16, T.YAZI2)); self.bos_yaz = QLabel(""); self.bos_yaz.setWordWrap(True); self.bos_yaz.setStyleSheet(f"color:{T.YAZI2};"); bh.addWidget(self.bos_yaz, 1)
        self.bos_git = Dugme("Son yayına geç", "ikincil", None, 36); self.bos_git.clicked.connect(lambda: self.seg.sec(3)); bh.addWidget(self.bos_git)
        self.bos_satir.hide(); gv.addWidget(self.bos_satir)
        sol.addWidget(gk)
        # yayın bilgileri
        bk = Kart(); bv = QVBoxLayout(bk); bv.setContentsMargins(16, 14, 16, 14); bv.setSpacing(8); bv.addWidget(etiket("Yayın bilgileri", "baslik2"))
        self.b_baslik = QLabel(""); self.b_baslik.setWordWrap(True); self.b_baslik.setStyleSheet(f"{T.tip_qss('govde_k')}"); self.b_baslik.setMaximumHeight(66); bv.addWidget(self.b_baslik)
        self.b_satirlar = {}
        for k in ("kategori", "izleyici", "sure", "dinleme", "bugun"):
            r = QHBoxLayout(); a = etiket("", "kucuk", T.YAZI2); a.setFixedWidth(120); b = Elide(""); r.addWidget(a); r.addWidget(b, 1); bv.addLayout(r); self.b_satirlar[k] = (a, b)
        sol.addWidget(bk)
        # anlar
        ak = Kart(); self.an_v = QVBoxLayout(ak); self.an_v.setContentsMargins(12, 14, 12, 12); self.an_v.setSpacing(2)
        bas = QHBoxLayout(); bas.setContentsMargins(4, 0, 4, 6); bas.addWidget(etiket("Bu yayıncının anları", "baslik2")); bas.addStretch(1); self.an_sayi = etiket("", "kucuk", T.YAZI2); bas.addWidget(self.an_sayi); self.an_v.addLayout(bas)
        self.an_liste = QVBoxLayout(); self.an_liste.setSpacing(2); self.an_v.addLayout(self.an_liste)
        self.an_bos = etiket("Bu yayıncıdan henüz an yakalanmadı.", "govde", T.YAZI2); self.an_bos.setContentsMargins(4, 4, 4, 8); self.an_v.addWidget(self.an_bos)
        sol.addWidget(ak); sol.addStretch(1)
        # chat paneli
        ck = Kart(); ck.setMinimumHeight(420); cv = QVBoxLayout(ck); cv.setContentsMargins(0, 0, 0, 0); cv.setSpacing(0)
        ch = QHBoxLayout(); ch.setContentsMargins(16, 12, 12, 10); self.chat_baslik = etiket("Canlı chat", "baslik2"); ch.addWidget(self.chat_baslik); ch.addStretch(1)
        self.dur = Dugme("Durdur", "hayalet", "pause", 36); self.dur.clicked.connect(self._durdur_devam); ch.addWidget(self.dur); cv.addLayout(ch)
        try: ka = KD.kesit_ayarlari()
        except Exception: ka = {"acik": True, "kalite": "en_yuksek"}
        self._kesit_acik = bool(ka.get("acik", True)); self._kesit_kaydediliyor = False
        kh = QHBoxLayout(); kh.setContentsMargins(12, 0, 12, 8); kh.setSpacing(8)
        kh.addStretch(1)
        kh.addWidget(etiket("Kalite", "kucuk", T.YAZI2))
        self.kesit_kalite = QComboBox()
        for kod, ad_k in (("en_yuksek", "En yüksek"), ("1080", "1080p"), ("720", "720p"), ("480", "480p")):
            self.kesit_kalite.addItem(ad_k, kod)
        self.kesit_kalite.setFixedSize(94, 32); self.kesit_kalite.setToolTip("Yeni otomatik kesitlerin indirme kalitesi")
        self.kesit_kalite.setStyleSheet(f"QComboBox{{background:{T.KART};color:{T.YAZI};border:1px solid {T.CIZGI};border-radius:7px;padding:3px 6px;}} QComboBox QAbstractItemView{{background:{T.KART};color:{T.YAZI};selection-background-color:{T.SARI};}}")
        qi = self.kesit_kalite.findData(str(ka.get("kalite", "1080")))
        self.kesit_kalite.setCurrentIndex(qi if qi >= 0 else 0)
        self.kesit_kalite.currentIndexChanged.connect(self._kesit_kalite_degisti); kh.addWidget(self.kesit_kalite)
        self.kesit_dugme = Dugme("Kesit almaya başla", "birincil", "download", 36)
        self.kesit_dugme.clicked.connect(self._kesit_ac_kapat); kh.addWidget(self.kesit_dugme)
        cv.addLayout(kh); cv.addWidget(Ayirac()); self._kesit_dugme_yenile()
        self.uyari_cubugu = etiket("", "kucuk", T.YAZI2); self.uyari_cubugu.setContentsMargins(16, 6, 16, 6); self.uyari_cubugu.setMinimumHeight(36); self.uyari_cubugu.setWordWrap(True); self.uyari_cubugu.setTextFormat(Qt.RichText); self.uyari_cubugu.setTextInteractionFlags(Qt.LinksAccessibleByMouse); self.uyari_cubugu.linkActivated.connect(lambda _url: self.pencere.gezin("ayarlar", bolum="tunel")); self.uyari_cubugu.hide(); cv.addWidget(self.uyari_cubugu)
        self.chat = ChatAkisi(500); self.chat.durum.connect(self._chat_durum); self.chat.devam_istendi.connect(self._devam_geldi); cv.addWidget(self.chat, 1)
        self.video.chat_zamani_kaynagi = self.chat.en_yeni_zaman
        cv.addWidget(Ayirac()); self.chat_alt = etiket("", "kucuk", T.YAZI2); self.chat_alt.setContentsMargins(16, 8, 16, 8); cv.addWidget(self.chat_alt)
        self.chat_kart = ck; sag.addWidget(ck, 1); self.chat_dur = False
        self.seg.setEnabled(True)
        d = depo; d.istatistik_degisti.connect(self._yaz); d.durum_degisti.connect(self._yaz); d.olaylar_degisti.connect(lambda l: self._anlar_yaz())
        d.durum_degisti.connect(self._kesit_dugme_yenile)
        d.yayin_degisti.connect(self._yaz); d.chat_ilk.connect(self._chat_ilk); d.chat_yeni.connect(self._chat_yeni)
        self.pencere.kesit.motor_degisti.connect(self._kesit_dugme_yenile)
        self.sinif_degisti.connect(self._duzen)
        self.t = QTimer(self); self.t.timeout.connect(self._yaz); self.t.start(2000)

    # ------------------------------------------------------------ yaşam
    def baslik(self): return "Ana Ekran"
    def yol(self): return [B.gosterim_adi(self.ad or "")]

    def ac(self, ad=None, an_no=None, **_):
        if ad and ad != self.ad:
            self.ad = ad; self.chat.hizali_ata(False); self.chat.ilk_yukle([]); self.chat.bos_metin("Mesajlar yükleniyor…"); self._chat_sayac = 0
            try:
                ka = KD.kesit_ayarlari(); self._kesit_ayarlar = ka
                self._kesit_acik = bool(ka.get("acik", True) and ka.get("yayincilar", {}).get(ad, True))
                self.kesit_kalite.blockSignals(True)
                qi = self.kesit_kalite.findData(str(ka.get("kalite", "en_yuksek")))
                if qi >= 0: self.kesit_kalite.setCurrentIndex(qi)
                self.kesit_kalite.blockSignals(False); self._kesit_dugme_yenile()
            except Exception:
                self.kesit_kalite.blockSignals(False)
            self.depo.chat_izle(ad)
        elif ad: self.depo.chat_izle(ad)
        self.chat.duraklat(False); self.chat_dur = False; self.dur.metin_ata("Durdur"); self.dur.ikon_ata("pause")
        self.aralik_oto = True
        i = 3 if not self.depo.canli_mi(self.ad) else 1
        self.aralik = ("30dk", "2sa", "bugun", "son")[i]; self.seg.sec(i, yay=False)
        self._yaz(); self._anlar_yaz(); self._duzen(); self._oz_ac()
        self.an_no = an_no
        if an_no: QTimer.singleShot(0, lambda: shiboken6.isValid(self) and self._an_sec(an_no))

    def gizlendi(self):
        self.tam.kapat()                       # tam ekranda sayfa değişirse normal görünüme dön
        self.depo.chat_birak()
        if self.mini_oynatici.gizlenebilir_mi():
            self.mini_oynatici.mini_ac()
            self.chat.hizali_ata(False); self.esleme.video_durumu("yok")
        else: self._oz_kapat()
    def gorundu(self):
        self.mini_oynatici.detay_gorunuyor()

    # ------------------------------------------------------------ canlı önizleme (§17)
    def _oz_ac(self):
        k = self.kopru; self.video_kutu.setVisible(k.var_mi)
        if not self.ad: return
        if not k.aktif: self.video.ac(self.ad); return            # pasif köprü: yalnız "çevrimdışı"/"kapalı" paneli, ağ yok
        self.kopru.detay_ac(self.ad); self.video.ac(self.ad)
    def _oz_kapat(self):
        self.video.kapat(); self.mini_oynatici.hide(); self.chat.hizali_ata(False); self.esleme.video_durumu("yok")
        if self.kopru.aktif: self.kopru.detay_ac("")
    def _oz_aktif(self, a):
        if a and self.ad and self.isVisible(): self._oz_ac()
    def _video_durum(self, d):
        self.esleme.video_durumu(d)
        self.video.chat_zamani_kaynagi = self.chat.en_yeni_zaman; self.video.hizali_chat = (d == "oynuyor")
        if d == "oynuyor": self.chat.hizali_ata(True, self.video.pdt_simdi)
        else: self.chat.hizali_ata(False)
    def _oz_durum(self, kanal, d):
        if kanal == self.ad: self.esleme.kesit_ata(d.get("kesit_iniyor"))
    def _oz_chat(self, kanal, l):
        if kanal == self.ad: self.chat.canli_ekle(l); self._bos_metni()

    def _kesit_dugme_yenile(self, *_):
        m = getattr(getattr(self.pencere, "kesit", None), "motor", None)
        devam = self._kesit_acik and m and m.durum == "duraklatildi" and m.neden == "kullanici"
        dinleyici_hazir = self.depo.dinleyici_calisiyor()
        acik = self._kesit_acik and dinleyici_hazir and not devam
        self.kesit_dugme.metin_ata("Kesite devam et" if devam else ("Kesiti durdur" if acik else "Kesit almaya başla"))
        self.kesit_dugme.ikon_ata("play" if not acik else "square")
        self.kesit_dugme.setToolTip("Bu yayıncıda algılanan olaylar için otomatik kesit indirir; sürekli yayın kaydı değildir. Başlatınca dinleyici, tünel ve webhook hazırlanır. Durdurmak chat dinlemesini kapatmaz.")
        tur = "ikincil" if acik else "birincil"
        self.kesit_dugme._tur = tur; self.kesit_dugme.setProperty("tur", tur)
        self.kesit_dugme.style().unpolish(self.kesit_dugme); self.kesit_dugme.style().polish(self.kesit_dugme)

    def _kesit_kalite_degisti(self, *_):
        if self._kesit_kaydediliyor: return
        kalite = str(self.kesit_kalite.currentData() or "1080")
        self._kesit_ayar_yaz({"kalite": kalite}, lambda: None)

    def _kesit_ayar_yaz(self, alanlar, tamam):
        self._kesit_kaydediliyor = True
        self.kesit_kalite.setEnabled(False); self.kesit_dugme.setEnabled(False)
        def ok(_):
            if not shiboken6.isValid(self): return
            self._kesit_kaydediliyor = False; self.kesit_kalite.setEnabled(True); self.kesit_dugme.setEnabled(True)
            tamam()
        def hata(e):
            if not shiboken6.isValid(self): return
            self._kesit_kaydediliyor = False; self.kesit_kalite.setEnabled(True); self.kesit_dugme.setEnabled(True)
            self.pencere.toast("hata", "Kesit ayarı kaydedilemedi", D.hata_metni(e))
        D.arka(KD.kesit_ayarlari_kaydet, dict(alanlar), ok=ok, hata=hata)

    def _kesit_ac_kapat(self):
        m = getattr(getattr(self.pencere, "kesit", None), "motor", None)
        devam = self._kesit_acik and m and m.durum == "duraklatildi" and m.neden == "kullanici"
        yeni = not self._kesit_acik or not self.depo.dinleyici_calisiyor() or bool(devam)
        if not self.ad: return
        kanal = self.ad; kalite = str(self.kesit_kalite.currentData() or "en_yuksek")
        self._kesit_kaydediliyor = True
        self.kesit_kalite.setEnabled(False); self.kesit_dugme.setEnabled(False)
        def kaydet():
            a = KD.kesit_ayarlari(); kanallar = dict(a.get("yayincilar") or {}); kanallar[kanal] = yeni
            alanlar = {"yayincilar": kanallar, "kalite": kalite}
            if yeni: alanlar["acik"] = True
            KD.kesit_ayarlari_kaydet(alanlar)
            return a
        def bitti(_):
            if not shiboken6.isValid(self): return
            self._kesit_kaydediliyor = False; self.kesit_kalite.setEnabled(True); self.kesit_dugme.setEnabled(True)
            self._kesit_acik = yeni; self._kesit_dugme_yenile(); self._kesit_ayar_bitti(yeni)
        def hata(e):
            if not shiboken6.isValid(self): return
            self._kesit_kaydediliyor = False; self.kesit_kalite.setEnabled(True); self.kesit_dugme.setEnabled(True)
            self.pencere.toast("hata", "Kesit ayarı kaydedilemedi", D.hata_metni(e))
        D.arka(kaydet, ok=bitti, hata=hata)

    def _kesit_ayar_bitti(self, acik):
        self._kesit_acik = bool(acik); self._kesit_dugme_yenile()
        if not acik:
            self.pencere.toast("bilgi", "Bu yayıncı için kesit durduruldu", "Chat ve webhook dinlemesi açık kalıyor.")
            return
        d = self.depo.durum
        if not self.depo.dinleyici_calisiyor() and not (d and d.durum == "aciliyor"):
            if d and (d.durum == "hata" or (d.durum == "yanit_vermiyor" and d.calisiyor)):
                self.depo.tekrar_dene()
            elif not d or not d.calisiyor:
                self.depo.dinlemeyi_baslat()
        def motoru_hazirla():
            m = KD.motor_durumu()
            if m.durum == "kapali": KD.kesit_motoru_baslat()
            elif m.durum == "duraklatildi" and m.neden == "kullanici": KD.kesit_motoru_devam()
            return KD.motor_durumu()
        D.arka(motoru_hazirla, ok=lambda *_: self.pencere.kesit.yenile(),
               hata=lambda e: self.pencere.toast("hata", "Kesit motoru açılamadı", D.hata_metni(e)))
        self.pencere.toast("bilgi", "Kesit alma başlatıldı", "Dinleyici, tünel ve webhook durumu da hazırlanıyor.")

    def eventFilter(self, o, e):
        if o is getattr(self, "sag_yer", None) and e.type() in (QEvent.Move, QEvent.Resize, QEvent.Show): self._chat_yerlestir()
        return super().eventFilter(o, e)
    def resizeEvent(self, e):
        super().resizeEvent(e); self._duzen()
    def showEvent(self, e):
        super().showEvent(e); self.t.start(); self._duzen()
    def hideEvent(self, e):
        super().hideEvent(e); self.t.stop()          # görünmeyen sayfa saat tıklamaz
    def yenile_ekran(self): self._yaz(); self._anlar_yaz()
    def _chat_yerlestir(self, *_):
        if not shiboken6.isValid(self.sag_w) or self.video.property("tamEkran"): return     # tam ekranda chat gizli kalır
        vp = self.viewport(); p = self.sag_yer.mapTo(vp, QPoint(0, 0)); y = max(p.y(), 16); h = max(420, vp.height() - y - 16)
        g = (p.x(), y, self.sag_yer.width(), h)
        if self._dar: g = (p.x(), p.y(), self.sag_yer.width(), self.sag_yer.height())        # dar mod: chat videonun altında, sayfayla birlikte kayar
        if g != tuple(self.sag_w.geometry().getRect()): self.sag_w.setGeometry(*g)
        self.sag_w.show(); self.sag_w.raise_()

    def _duzen(self, *_):
        if not hasattr(self, "esleme") or self.video.property("tamEkran"): return          # tam ekranda video boyutu serbest
        s = self.sinif; m = self.kok.contentsMargins(); sb = self.verticalScrollBar().width() if self.verticalScrollBar().isVisible() else 0
        sag = max(8, m.left() - sb)                    # kaydırma çubuğu payı sağ kenardan alınır: tasarım ölçüsü (580/1000) korunur
        if m.right() != sag: self.kok.setContentsMargins(m.left(), m.top(), sag, m.bottom())
        w = min(self.viewport().width(), T.ICERIK_EN_COK) - m.left() - sag
        chat = 404 if s == "S" else (608 if s == "L" else max(404, w - 16 - round(w * .58))); sol = max(320, w - 16 - chat)
        dar = w < 760                                  # dar mod: chat sağdan alta iner (tek sütun)
        if dar != self._dar:
            self._dar = dar
            self.govde.setDirection(QBoxLayout.TopToBottom if dar else QBoxLayout.LeftToRight)
            if dar: self.sag_yer.setMinimumWidth(0); self.sag_yer.setMaximumWidth(16777215); self.sag_yer.setFixedHeight(480)
            else: self.sag_yer.setFixedHeight(1)
        if dar: sol = max(280, w)
        elif self.sag_yer.width() != chat: self.sag_yer.setFixedWidth(chat)
        vh = round(sol * 9 / 16)
        if dar: vh = max(180, min(vh, int(self.viewport().height() * .45)))      # dar pencerede video sayfanın en çok %45'i
        if self.video_yeri.width() != sol or self.video_yeri.height() != vh: self.video_yeri.setFixedSize(sol, vh)
        self.graf.setFixedHeight(280 if s == "L" else 240)
        self._chat_yerlestir()
        if hasattr(self, "mini_oynatici"): QTimer.singleShot(0, self.mini_oynatici.detay_yerles)

    # ------------------------------------------------------------ chat
    def _chat_ilk(self, ad, l):
        if ad != self.ad: return
        self._chat_hazirla(l)
    def _chat_hazirla(self, l):
        self.chat.ilk_yukle(l); self._chat_say = len(l); self._bos_metni()
    def _chat_yeni(self, ad, l):
        if ad == self.ad: self.chat.canli_ekle(l); self._bos_metni()
    def _bos_metni(self):
        d = self.depo; ad = B.gosterim_adi(self.ad or "")
        if self.chat.mesaj_sayisi() or self.chat._tampon or self.chat._bekle: self.chat.bos_metin(""); return
        self.chat.bos_metin("Henüz mesaj yok. Yayın başlayınca burada akar.")
    def _devam_geldi(self):
        self.chat_dur = False; self.dur.metin_ata("Durdur"); self.dur.ikon_ata("pause")
    def _durdur_devam(self):
        self.chat_dur = not self.chat_dur; self.chat.duraklat(self.chat_dur)
        self.dur.metin_ata("Devam" if self.chat_dur else "Durdur"); self.dur.ikon_ata("play" if self.chat_dur else "pause")
    def _chat_durum(self, bekleyen, durakli, oto):
        hiz = self.depo.mesaj_dk(self.ad) if self.ad else 0
        n = self.chat.mesaj_sayisi(); canli = bool(self.ad and self.depo.canli_mi(self.ad) and self.depo.dinleyici_calisiyor())
        t = (f"{B.sayi(hiz)} msj/dk · " if canli and hiz else "") + (f"{B.sayi(n)} mesaj gösteriliyor" if n else "")
        if durakli: t += f" · duraklatıldı, {B.sayi(bekleyen)} yeni mesaj bekliyor"
        self.chat_alt.setText(t)

    # ------------------------------------------------------------ yazma
    def _yaz(self, *_):
        if not self.ad or self._ertele(): return
        d = self.depo; ad = self.ad; gad = B.gosterim_adi(ad); yi = d.yi(ad); yd = d.yd(ad); yb = d.yb(ad)
        canli = d.canli_mi(ad); dinliyor = d.dinleyici_calisiyor()
        if canli and yd and yd.sessiz and (yd.sessiz_dk or 0) >= 5: self.rozet.ayarla("Sessiz", "sessiz")
        elif canli and not dinliyor: self.rozet.ayarla("Dinlenmiyor", "kapali")
        elif canli: self.rozet.ayarla("Canlı", "canli")
        else: self.rozet.ayarla("Çevrimdışı", "cevrimdisi")
        kat = (yi.kategori if yi and yi.kategori else (yb.kategori if yb else ""))
        izl = (yi.izleyici if yi and yi.izleyici else (yb.izleyici if yb else 0))
        sure = (yi.yayin_sn if yi and yi.yayin_sn else 0)
        if canli: self.ust_bilgi.metin_ata(" · ".join(x for x in (kat, f"{B.kisa_sayi(izl)} izleyici" if izl else "", B.vod(sure) if sure else "") if x))
        else:
            self.ust_bilgi.metin_ata((f"Son yayın {B.goreli(yi.son_yayin_bitis)}" if yi and yi.son_yayin_bitis else "Şu an yayında değil")); self.ust_bilgi.setToolTip(f"{gad} çevrimdışı")
        self.kick.setToolTip("Kanalı Kick'te aç" if canli else "Kick'te yayın kayıtlarını (Videolar) aç")
        # grafik
        z, v, nrm = d.hiz_serisi(ad, self.aralik)
        kova = {'30dk': 30, '2sa': 120, 'bugun': 600, 'son': 600}[self.aralik]; bos = (sum(v) * kova / 60.0) < 10
        if bos and canli and self.aralik_oto and self.aralik in ("30dk", "2sa"):   # dinleyici yeni açıldı: diskteki son kayda kay
            z2, v2, n2 = d.hiz_serisi(ad, "son")
            if (sum(v2) * 600 / 60.0) >= 10:
                self.aralik = "son"; self.seg.sec(3, yay=False); z, v, nrm = z2, v2, n2; kova = 600; bos = False
        self.graf.veri_ata(z, v, nrm, bos_metin="")
        self.graf.yayin_yok_ata([] if bos else self._yok_araliklari(z))
        ad_ar = {"30dk": "son 30 dakikada", "2sa": "son 2 saatte", "bugun": "bugün", "son": "son yayın aralığında"}[self.aralik]
        son = f" — son yayın {B.goreli(yi.son_yayin_bitis)}" if (yi and yi.son_yayin_bitis and not canli) else ""
        self.bos_satir.setVisible(bos); self.bos_yaz.setText(f"{gad} {ad_ar} " + ("yalnızca birkaç mesaj yazıldı" if self.aralik in ("bugun", "son") and yi and yi.bugun_mesaj else "mesaj yok") + f"{son}.")
        self.bos_git.setVisible(bos and self.aralik in ("30dk", "2sa") and bool(yi and yi.bugun_mesaj))
        self.graf.olaylari_ata([{"no": o.no, "tarih": o.tarih, "zaman": o.an, "puan": o.puan, "etiket": o.etiket, "saat": o.saat,
                                 "metin": f"{B.emote_temizle(o.en_cok_yazilanlar[0].metin)} ×{o.en_cok_yazilanlar[0].adet}" if o.en_cok_yazilanlar else ""} for o in d.olaylar_of(ad)])
        # bilgi
        bs = (yi.baslik if yi and yi.baslik else (yb.baslik if yb else "")) if canli else ""
        self.b_baslik.setText(bs or (f"{gad} şu an yayında değil." if not canli else f"{gad} yayında")); self.b_baslik.setToolTip(bs)
        S = self.b_satirlar
        def yaz(k, a, b): S[k][0].setText(a); S[k][1].metin_ata(b)
        if canli:
            yaz("kategori", "Kategori", kat or "—"); yaz("izleyici", "İzleyici", f"{B.kisa_sayi(izl)} (tepe {B.kisa_sayi(yi.izleyici_tepe)})" if yi and yi.izleyici_tepe else B.kisa_sayi(izl))
            yaz("sure", "Yayın süresi", (B.sure(sure) + (f" · {B.saat(yi.yayin_baslangic, False)}'de başladı" if yi and yi.yayin_baslangic else "")) if sure else "Yeni başladı")
        else:
            yaz("kategori", "Son kategori", kat or "Bilinmiyor"); yaz("izleyici", "Son yayın", f"{B.goreli(yi.son_yayin_bitis)}" if yi and yi.son_yayin_bitis else "Henüz yayın görülmedi")
            yaz("sure", "Süresi", B.sure(yi.son_yayin_sure_sn) if yi and yi.son_yayin_sure_sn else "Bilinmiyor")
        bz = d.durum.baslangic_zamani if d.durum else None
        dsn = (yd.dinlenen_sn if yd and yd.dinlenen_sn else (time.time() - bz if (bz and dinliyor) else 0))
        dinlenen = B.sure(dsn) if dsn else ("Dinleyici kapalı" if not dinliyor else "Az önce başladı")
        yaz("dinleme", "Dinlenen", dinlenen); yaz("bugun", "Bu yayıncı bugün", f"{B.kisa_sayi(yi.bugun_mesaj if yi else 0)} mesaj · {B.sayi(yi.bugun_an_sayisi if yi else 0)} an")
        # chat durum
        self.chat_baslik.setText("Canlı chat" if canli else "Son yayının sohbeti"); self.dur.setVisible(bool(canli and dinliyor))
        adres_degisik = bool(d.durum and d.durum.webhook_adresi_degisti)
        if adres_degisik:
            self.uyari_cubugu.setStyleSheet(f"color:{T.HATA_YAZI};")
            self.uyari_cubugu.setText("Kick webhook adresi değişmiş; yeni adresi Kick uygulamana ekle. <a href='ayarlar'>Webhook ayarlarını aç</a>")
            self.uyari_cubugu.show(); self.chat.soluk(False)
        elif not canli and self.chat.mesaj_sayisi():
            self.uyari_cubugu.setStyleSheet(f"color:{T.YAZI2};")
            self.uyari_cubugu.setText(f"{gad} çevrimdışı — son yayının son mesajları"); self.uyari_cubugu.show(); self.chat.soluk(True)
        elif not dinliyor and d.ilk_durum:
            self.uyari_cubugu.setStyleSheet(f"color:{T.YAZI2};")
            self.uyari_cubugu.setText("Dinleyici kapalı. Canlı akış için dinlemeyi başlat."); self.uyari_cubugu.show(); self.chat.soluk(False)
        else: self.uyari_cubugu.hide(); self.chat.soluk(False)
        self._chat_durum(0, self.chat_dur, True)

    def _yok_araliklari(self, z):
        if not z: return []
        a = self.depo.yayin_araliklari(self.ad)
        if not a: return []
        x0, x1 = z[0], z[-1]; yok = []; t = x0
        for b, e in sorted(a):
            if b > t and b - t > 600: yok.append((t, min(b, x1)))
            t = max(t, e)
            if t >= x1: break
        if t < x1 and x1 - t > 600 and not self.depo.canli_mi(self.ad): yok.append((t, x1))
        return [(a, b) for a, b in yok if b > a and a < x1]

    def _aralik(self, i): self.aralik_oto = False; self.aralik = ("30dk", "2sa", "bugun", "son")[i]; self._yaz(); self.graf.hemen_uygula()
    def _anlar_yaz(self):
        if not self.ad or self._ertele(): return
        while self.an_liste.count():
            it = self.an_liste.takeAt(0)
            w_ = it.widget()
            if w_: w_.setParent(None); w_.deleteLater()
        l = self.depo.olaylar_of(self.ad); bugun = self.depo.sv.bugun(); self.satirlar = {}; son_gun = None
        for o in l[:20]:
            if o.tarih != son_gun:
                son_gun = o.tarih; e = etiket("BUGÜN" if o.tarih == bugun else ("DÜN" if o.tarih == self._dun(bugun) else o.tarih), "mikro", T.YAZI3); e.setContentsMargins(12, 8, 0, 2); self.an_liste.addWidget(e)
            s = AnSatiri(o, self.pencere.olay_ac); self.an_liste.addWidget(s); self.satirlar[o.no] = s
        self.an_bos.setVisible(not l); self.an_sayi.setText(f"{len(l)} an" if l else "")
    @staticmethod
    def _dun(bugun): return time.strftime("%Y-%m-%d", time.localtime(time.mktime(time.strptime(bugun, "%Y-%m-%d")) - 86400))
    def _olay_tik(self, o):
        self._an_sec(o["no"]); ol = self.depo.olay_bul(o["tarih"], o["no"])
        if ol: self.pencere.olay_ac(ol)
    def _an_sec(self, no):
        for k, s in getattr(self, "satirlar", {}).items(): s.sec(k == no)
        s = getattr(self, "satirlar", {}).get(no)
        if s: self.ensureWidgetVisible(s)
    def _kick_ac(self): QDesktopServices.openUrl(QUrl(self.depo.kick_url(self.ad)))
