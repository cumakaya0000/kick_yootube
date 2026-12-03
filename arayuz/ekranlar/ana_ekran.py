"""Ana Ekran (docs/tasarim.md §4): genel durum şeridi, yayıncı kartları, son yakalanan anlar."""
import time
import shiboken6

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget)

from ..ortak import tema as T
from ..ortak import bicim as B
from ..ortak.bilesenler import Ayirac, Dugme, Elide, Kart, Rozet, SayacKutusu, etiket, ikon_etiketi
from ..ortak.bekci_bandi import BekciBandi, bekci_al
from ..ortak.kuyruk_karti import KuyrukKarti
from ..ortak.onizleme_kopru import kopru as _kopru
from ..ortak.kartlar import MiniOlayKarti, Sayfa, YayinciKarti, bolum_basligi


def sutun_sayisi(genislik, n, min_kart=320, bosluk=16):
    """tasarim §2.4: clamp(floor((w+16)/(min+16)),1,4); ≤4 yayıncıda yetim kart kalmayacak en büyük bölen."""
    c = max(1, min(4, int((genislik + bosluk) // (min_kart + bosluk))))
    if 0 < n <= 4:
        c = min(c, n)
        while c > 1 and n % c: c -= 1
    return max(1, c)


class _Hucre(QWidget):
    """Şerit hücresi; tıklanabilir olabilir."""
    def __init__(self, tikla=None):
        super().__init__(); self.tikla = tikla
        if tikla: self.setCursor(Qt.PointingHandCursor)
    def mouseReleaseEvent(self, e):
        if self.tikla and e.button() == Qt.LeftButton: self.tikla()
        super().mouseReleaseEvent(e)


class AnaEkran(Sayfa):
    BASLIK = "Ana Ekran"

    def __init__(self, depo, pencere):
        super().__init__(depo, pencere)
        self.kartlar = {}; self._gorulen_olaylar = None; self._sutun = 0
        self._serit_kur(); self._kuyruk_kur(); self._yayincilar_kur(); self._anlar_kur(); self.kok.addStretch(1)
        d = depo; self.kopru = _kopru(depo); self.kopru.pencere_izle(pencere)       # kart karesi: pencere gizli/küçükken servis 60 sn'ye düşer
        self.bekci = bekci_al(pencere, self.kopru)
        if self.bekci is None: self.bekci = BekciBandi(self.kopru); self.kok.insertWidget(0, self.bekci)      # bellek bekçisi bandı (§15)
        self.kopru.bekci_degisti.connect(lambda *_: self._yaz())
        self.kopru.aktif_degisti.connect(lambda a: a and self._kareleri_sor()); self.kopru.gorunur_degisti.connect(lambda g: g and self._kareleri_sor()); self.kopru.ayar_degisti.connect(lambda *_: self._yaz())
        d.durum_degisti.connect(self._yaz); d.istatistik_degisti.connect(self._yaz); d.yayin_degisti.connect(self._yaz)
        d.yayincilar_degisti.connect(self._kartlari_kur); d.olaylar_degisti.connect(self._anlari_yaz)
        self.sinif_degisti.connect(lambda s: (self._yerlestir(), self.kuyruk.sinif_ata(s)))
        self.t = QTimer(self); self.t.timeout.connect(self._yaz); self.t.start(2000)
        self._kartlari_kur(d.yayincilar); self._yaz(); self._anlari_yaz(d.olaylar)

    def yenile_ekran(self): self._yaz(); self._anlari_yaz(self.depo.olaylar)
    def showEvent(self, e):
        super().showEvent(e); self.t.start()
    def hideEvent(self, e):
        super().hideEvent(e); self.t.stop()          # görünmeyen sayfa saat tıklamaz
    def gorundu(self): self._kareleri_sor()     # detaydan dönünce ilk kare hemen gelsin (§17.2)
    def _kareleri_sor(self):
        if not self.kopru.aktif: return
        for ad in self.kartlar:
            if self.depo.canli_mi(ad): self.kopru.kare_sor(ad)

    # ------------------------------------------------------------ şerit
    def _serit_kur(self):
        self.serit = Kart(); v = QVBoxLayout(self.serit); v.setContentsMargins(20, 16, 20, 16); v.setSpacing(12)
        h = QGridLayout(); h.setSpacing(0); h.setContentsMargins(0, 0, 0, 0); v.addLayout(h); self.serit_g = h; self._serit_dar = None
        # hücre 1: dinleyici
        c1 = QWidget(); l1 = QVBoxLayout(c1); l1.setContentsMargins(0, 0, 16, 0); l1.setSpacing(4)
        r = QHBoxLayout(); r.setSpacing(8); self.nokta = QLabel(); self.nokta.setFixedSize(10, 10); r.addWidget(self.nokta)
        self.durum_et = etiket("", "mikro", T.YAZI); r.addWidget(self.durum_et); r.addStretch(1); l1.addLayout(r)
        self.sure_et = etiket("", "sayi_l"); l1.addWidget(self.sure_et)
        self.dugme = self.pencere.dugme_dinleme(36); l1.addWidget(self.dugme, 0, Qt.AlignLeft); l1.addStretch(1)
        c1.setMinimumWidth(220); self.c1 = c1
        self.k_mesaj = SayacKutusu("Mesaj bugün", "…", ipucu="Bugün kaydedilen toplam mesaj (diskten).")
        self.k_dk = SayacKutusu("Mesaj/dk", "…", ipucu="Son 1 dakikada tüm yayıncılardan gelen mesaj.")
        self.k_an = SayacKutusu("Bugün an", "…", ipucu="Bugün yakalanan olay sayısı.")
        self.k_tunel = SayacKutusu("Bağlantı", "…", ipucu="Kick'in mesaj gönderdiği internet adresi (sabit ya da değişken).")
        self.k_dinlenen = SayacKutusu("Dinlenen", "…")
        self.hucreler = []; self.ayiraclar = []
        for w, tikla in ((self.k_mesaj, None), (self.k_dk, None), (self.k_an, lambda: self.pencere.gezin("olaylar")), (self.k_tunel, lambda: self.pencere._panel_ac("tunel")), (self.k_dinlenen, None)):
            ay = Ayirac(True); c = _Hucre(tikla); lc = QVBoxLayout(c); lc.setContentsMargins(20, 0, 8, 0); lc.addWidget(w); self.hucreler.append(c); self.ayiraclar.append(ay)
        self.ayirac_son = self.ayiraclar[-1]; self.hucreler[-1].hide(); self.ayirac_son.hide()
        self._serit_yerlestir(False)
        # alt: açılış adımları / hata / kapalı notu
        self.alt_kutu = QFrame(); av = QVBoxLayout(self.alt_kutu); av.setContentsMargins(0, 0, 0, 0); av.setSpacing(6)
        self.alt_et = QLabel(""); self.alt_et.setWordWrap(True); av.addWidget(self.alt_et); self.alt_et.setAlignment(Qt.AlignLeft | Qt.AlignVCenter); v.addWidget(self.alt_kutu); self.alt_kutu.setFixedHeight(56)   # SABİT yükseklik: durum değişince içerik zıplamaz
        self.kok.addWidget(self.serit)

    def _serit_yerlestir(self, dar):
        """Geniş: tek satır (dinleyici + sayaçlar). Dar (<760 px): dinleyici üstte, sayaçlar 2 sütun, ayraçlar yok."""
        if dar == self._serit_dar: return
        self._serit_dar = dar; g = self.serit_g; g.setVerticalSpacing(14 if dar else 0)
        while g.count(): g.takeAt(0)
        for j in range(12): g.setColumnStretch(j, 0)
        genis = self.sinif == "L"
        if not dar:
            g.addWidget(self.c1, 0, 0); g.setColumnStretch(0, 3); col = 1
            for ay, c in zip(self.ayiraclar, self.hucreler):
                g.addWidget(ay, 0, col); g.addWidget(c, 0, col + 1); g.setColumnStretch(col + 1, 2); col += 2
            for ay in self.ayiraclar: ay.setVisible(ay is not self.ayirac_son or genis)
        else:
            g.addWidget(self.c1, 0, 0, 1, 2); g.setColumnStretch(0, 1); g.setColumnStretch(1, 1)
            for i, c in enumerate(self.hucreler): g.addWidget(c, 1 + i // 2, i % 2)
            for ay in self.ayiraclar: ay.hide()
            self.hucreler[-1].setVisible(False)

    def _dar_kontrol(self):
        dar = self.icerik_genislik() < 760
        self._serit_yerlestir(dar)
        if getattr(self, "kuyruk", None) is not None: self.kuyruk.dar_ata(dar)

    def _kuyruk_kur(self):
        self.kuyruk = KuyrukKarti(self.depo, self.pencere); self.kok.addWidget(self.kuyruk)

    # ------------------------------------------------------------ kartlar
    def _yayincilar_kur(self):
        self.baslik_w, self.sag_et = bolum_basligi("Yayıncılar", "")
        self.kok.addWidget(self.baslik_w)
        self.izgara_w = QWidget(); self.izgara = QGridLayout(self.izgara_w); self.izgara.setContentsMargins(0, 0, 0, 0); self.izgara.setSpacing(16)
        self.kok.addWidget(self.izgara_w)
        self.bos = QWidget(); bv = QVBoxLayout(self.bos); bv.setAlignment(Qt.AlignCenter); bv.setContentsMargins(0, 48, 0, 48)
        bv.addWidget(ikon_etiketi("users", 48, T.YAZI3), 0, Qt.AlignCenter)
        t = etiket("Henüz yayıncı eklemedin.", "baslik2"); t.setAlignment(Qt.AlignCenter); bv.addWidget(t)
        a = etiket("Takip etmek istediğin Kick yayıncılarını ekle.", "govde", T.YAZI2); a.setAlignment(Qt.AlignCenter); bv.addWidget(a)
        b = Dugme("Ayarlar'a git", "ikincil", "settings", 40); b.clicked.connect(lambda: self.pencere.gezin("ayarlar", bolum="yayincilar")); bv.addWidget(b, 0, Qt.AlignCenter)
        self.kok.addWidget(self.bos); self.bos.hide()

    def _kartlari_kur(self, l):
        for k in self.kartlar.values(): k.setParent(None); k.deleteLater()
        self.kartlar = {}
        for ad in l:
            k = YayinciKarti(ad, self.depo); k.ac.connect(lambda a: self.pencere.yayinciya_git(a))
            k.an_ac.connect(lambda t: self.pencere.olaya_git(t[0], t[1])); self.kartlar[ad] = k
        self.bos.setVisible(not l); self.baslik_w.setVisible(bool(l)); self.izgara_w.setVisible(bool(l)); self._sutun = 0; self._yerlestir(); self._kareleri_sor()

    def _yerlestir(self):
        n = len(self.kartlar); w = self.icerik_genislik(); c = sutun_sayisi(w, n)
        if c == self._sutun: return
        self._sutun = c
        while self.izgara.count(): self.izgara.takeAt(0)
        for i, k in enumerate(self.kartlar.values()): self.izgara.addWidget(k, i // c, i % c)
        for j in range(4): self.izgara.setColumnStretch(j, 1 if j < c else 0)
    def resizeEvent(self, e): super().resizeEvent(e); self._yerlestir(); self._dar_kontrol()

    # ------------------------------------------------------------ anlar şeridi
    def _anlar_kur(self):
        self.anlar_bas, _ = bolum_basligi("Son yakalanan anlar")
        tum = Dugme("Tümünü gör", "hayalet", "chevron-right", 36); tum.clicked.connect(lambda: self.pencere.gezin("olaylar"))
        self.anlar_bas.layout().addWidget(tum); self.kok.addWidget(self.anlar_bas)
        self.anlar_alan = QScrollArea(); self.anlar_alan.setWidgetResizable(True); self.anlar_alan.setFixedHeight(108 + 22)
        self.anlar_alan.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.anlar_alan.setFrameShape(QFrame.NoFrame)
        self.anlar_w = QWidget(); self.anlar_w.setStyleSheet("background:transparent;"); self.anlar_h = QHBoxLayout(self.anlar_w)
        self.anlar_h.setContentsMargins(0, 0, 0, 10); self.anlar_h.setSpacing(12); self.anlar_alan.setWidget(self.anlar_w); self.kok.addWidget(self.anlar_alan)
        self.anlar_bos = etiket("Bugün henüz an yakalanmadı. Dinleyici çalışırken yakalanan anlar burada görünür.", "govde", T.YAZI2); self.kok.addWidget(self.anlar_bos)

    def _anlari_yaz(self, l):
        if self._ertele(): return
        ilk = not self._gorulen_olaylar; anahtarlar = {(o.tarih, o.no) for o in l}
        yeni = set() if ilk else anahtarlar - self._gorulen_olaylar; self._gorulen_olaylar = anahtarlar if anahtarlar else None
        while self.anlar_h.count():
            it = self.anlar_h.takeAt(0)
            w_ = it.widget()
            if w_: w_.setParent(None); w_.deleteLater()
        bugun = self.depo.sv.bugun(); son_gun = None; gosterilen = l[:12]
        for o in gosterilen:
            if o.tarih != son_gun:
                son_gun = o.tarih
                et = etiket("BUGÜN" if o.tarih == bugun else ("DÜN" if o.tarih == self._dun(bugun) else o.tarih), "mikro", T.YAZI3)
                kol = QWidget(); kv = QVBoxLayout(kol); kv.setContentsMargins(0, 2, 8, 0); kv.addWidget(et); kv.addStretch(1); self.anlar_h.addWidget(kol)
            k = MiniOlayKarti(o, yeni=(o.tarih, o.no) in yeni); k.olay_ac.connect(self.pencere.olay_ac); self.anlar_h.addWidget(k)
        self.anlar_h.addStretch(1)
        self.anlar_alan.setVisible(bool(gosterilen))
        bos_m = "Bugün henüz an yakalanmadı. Dinleyici çalışırken yakalanan anlar burada görünür."
        self.anlar_bos.setVisible(not gosterilen); self.anlar_bos.setText(bos_m)
        if yeni:
            self.anlar_alan.horizontalScrollBar().setValue(0); QTimer.singleShot(3000, lambda: shiboken6.isValid(self) and self._anlari_yaz(self.depo.olaylar))

    @staticmethod
    def _dun(bugun):
        return time.strftime("%Y-%m-%d", time.localtime(time.mktime(time.strptime(bugun, "%Y-%m-%d")) - 86400))

    # ------------------------------------------------------------ yazma
    def _yaz(self, *_):
        if self._ertele(): return
        d = self.depo; du = d.durum; ist = d.ist
        if du is None:
            self.durum_et.setText("YÜKLENİYOR"); return
        ds = du.durum
        nok, ad = {"calisiyor": (T.CANLI, "DİNLİYOR"), "aciliyor": (T.BILGI, "AÇILIYOR"), "hata": (T.HATA_CERCEVE, "HATA"), "yanit_vermiyor": (T.UYARI, "YANIT VERMİYOR")}.get(ds, (T.KAPALI, "DİNLENMİYOR"))
        self.nokta.setStyleSheet(f"background:{nok}; border-radius:5px;"); self.durum_et.setText(ad)
        self.durum_et.setStyleSheet(f"color:{T.CANLI if ds == 'calisiyor' else T.YAZI}; {T.tip_qss('mikro')} letter-spacing:0.7px;")
        self.sure_et.setText(B.sure(time.time() - du.baslangic_zamani) if ds == "calisiyor" and du.baslangic_zamani else {"aciliyor": "Açılıyor…", "hata": "Başlatılamadı"}.get(ds, "Kapalı"))
        if ist:
            g = ist.genel
            self.k_mesaj.ayarla(B.kisa_sayi(g.mesaj_bugun_disk), f"Dün toplam {B.kisa_sayi(g.mesaj_dun)}" if g.mesaj_dun else "Bugün ilk gün")
            tum = len(d.yayincilar)
            if du.durum != "calisiyor": self.k_dk.ayarla("Ölçülmüyor", "Dinleyici açılınca hız görünür")
            else: self.k_dk.ayarla(B.sayi(g.dakika_toplam_mesaj), f"{tum} yayıncıda" if g.dakika_toplam_mesaj else "yayıncılar şu an sessiz")
            ol = d.bugun_olaylar(); ger = sum(1 for o in ol if o.etiket == "gercek"); sah = sum(1 for o in ol if o.etiket == "sahte"); et = len(ol) - ger - sah
            self.k_an.ayarla(B.sayi(max(g.bugun_an_sayisi, len(ol))), f"{ger} gerçek · {sah} sahte · {et} etiketsiz", "sari")
        tn, ad_ = du.tunel, du.adres; bg = getattr(self.pencere, "_bag", None) or {}
        sag = {"posta": "Sabit adres", "ngrok": "ngrok", "cloudflared": "Geçici adres"}.get(bg.get("saglayici") or (getattr(tn, "saglayici", None) if tn else None), "")
        sabit = bool(bg["sabit_mi"]) if "sabit_mi" in bg else sag in ("ngrok", "Sabit adres")
        if (ad_ and ad_.degisti and sag != "Sabit adres") or bg.get("panelde_guncelle"): self.k_tunel.ayarla("Adres değişti", "Kick panelinde güncelle", "uyari")
        elif tn and tn.durum == "calisiyor":
            sh = tn.son_saglik
            if sag: self.k_tunel.ayarla("Açık", f"{sag} · " + ("adres sabit" if sabit else "adres değişebilir"), "normal" if sabit else "uyari")
            else: self.k_tunel.ayarla("Açık", ("adres ✓ · " if ad_ and ad_.onaylandi_mi else "") + (f"son test {B.goreli(sh.zaman)}" + (" ok" if sh.basarili else " başarısız") if sh else "test bekleniyor"))
        elif tn and tn.durum in ("aciliyor", "yeniden_aciliyor"): self.k_tunel.ayarla("Açılıyor…", "adres hazırlanıyor")
        elif tn and tn.durum == "hata": self.k_tunel.ayarla("Hata", (tn.hata_mesaji or "Bağlantı açılamadı")[:40], "hata")
        else: self.k_tunel.ayarla("Kapalı", "Bağlantı kapalı", "uyari")
        canli = [y for y in du.yayincilar if y.canli]
        self.k_dinlenen.ayarla(f"{len(du.yayincilar)}/{len(d.yayincilar)}" if d.yayincilar else "0/0", "yayıncı dinleniyor" if ds == "calisiyor" else "Dinleyici kapalı")
        genis = self.sinif == "L" and not self._serit_dar; self.hucreler[-1].setVisible(genis); self.ayirac_son.setVisible(genis)
        # alt kutu
        self.alt_et.setText(""); self.alt_et.setStyleSheet(""); self.alt_et.setToolTip("")
        if ds == "kapali":
            self.alt_et.setText("Kapalıyken gelen mesajlar kaydedilmez."); self.alt_et.setStyleSheet(f"color:{T.YAZI2}; font-size:12px;")
        elif ds == "aciliyor":
            sira = ["tunel", "abonelik", "dinleme"]; a = sira.index(du.adim) if du.adim in sira else 0
            t = "   ".join(("✓ " if i < a else ("◔ " if i == a else "○ ")) + n for i, n in enumerate(("Tünel", "Kick aboneliği", "Dinleme")))
            self.alt_et.setText(t); self.alt_et.setStyleSheet(f"color:{T.BILGI}; font-size:13px; font-weight:600;")
        elif ds == "hata":
            m = (du.hata_mesaji or du.mesaj) + (f"  Kendiliğinden yeniden deneniyor ({du.yeniden_deneme_sn} sn sonra)." if du.yeniden_deneme_sn else "")
            self.alt_et.setText(m); self.alt_et.setStyleSheet(f"color:{T.HATA_YAZI}; background:{T.HATA_ZEMIN}; border:1px solid {T.HATA_CERCEVE}; border-radius:8px; padding:6px 12px; font-size:13px;"); self.alt_et.setToolTip(m)
        elif ds == "yanit_vermiyor":
            self.alt_et.setText(du.mesaj); self.alt_et.setStyleSheet(f"color:{T.UYARI}; font-size:12px;")
        self.sag_et.setText(f"{len(d.yayincilar)} yayıncı · {sum(1 for a in d.yayincilar if d.canli_mi(a))} canlı")
        for k in self.kartlar.values(): k.guncelle()
