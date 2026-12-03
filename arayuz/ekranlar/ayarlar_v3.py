"""Ayarlar v3 bölümleri (tasarım v3.6): Bağlantı · YouTube · Geçmiş · Kayıt · Oto edit · Hakkında. `AyarlarSayfasi` bu mixin'i kalıtır.
Bu bölümlerde Kaydet çubuğu yoktur: değişiklik anında kaydedilir ve "Kaydedildi ✓" toast'ı çıkar; hatalı değer satır altında bordo cümleyle gösterilir."""
from __future__ import annotations

import re

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)

from arayuz import depo_f2 as D
from arayuz import depo_youtube as Y
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler import Rozet, Segment
from arayuz.ortak.bilesenler2 import (Anahtar, AyarBolumu, BosDurum, Dugme, KopyalaAlani, Onay, dugme_kilitle, etiket)
from arayuz.ortak.v3_bilesenler import SinirKutusu
from olayani.posta.kur import ANAHTAR_SAYFASI as CLOUDFLARE_PANEL

KALITELER = [("en_yuksek", "En yüksek"), ("1080", "1080p"), ("720", "720p"), ("480", "480p"), ("360", "360p")]
OTO_SECENEKLER = [("altyazi", "Altyazı"), ("zoom", "Yakınlaştırma"), ("bosluk", "Boşlukları kes"), ("yorum", "Chat yorumları")]
KANCALAR = ["1-2 sn", "1 sn", "2 sn"]
NEDEN_ADLARI = {"tunel_kopma": "tünel koptu", "tunel_gecis": "tünel değişti", "gunluk_sinir": "günlük sınır doldu"}
KICK_PANEL = "https://kick.com/settings/developer"


def _girdi_qss():
    return (f"QLineEdit, QPlainTextEdit, QSpinBox {{ background:{T.ZEMIN}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_GIRIS}px; color:{T.YAZI}; padding:6px 10px; }}"
            f"QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus {{ border:2px solid {T.SARI}; }}")


def _hata_et():
    l = QLabel("")
    l.setWordWrap(True)
    l.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.HATA_YAZI}; background:transparent;")
    l.hide()
    return l


class AyarV3Mixin:
    # ------------------------------------------------------------ ortak yardımcılar
    def _v3_kaydedildi(self):
        self._toast("basari", "Kaydedildi ✓", "")

    def _v3_yaz(self, bolum, **alan):
        """config.yaml'a yazar (iş parçacığı); başarıda toast."""
        D.arka(lambda: Y.config_yaz(bolum, **alan), ok=lambda _: self._v3_kaydedildi(),
               hata=lambda e: self._toast("hata", "Kaydedilemedi", D.hata_metni(e)))

    def _v3_git(self, slug):
        """git(slug) sonunda çağrılır: bölüme özel yenileme ve zamanlayıcılar."""
        self._v3_bag_t.stop()
        if slug == "baglanti" and self.isVisible():
            self._v3_bag_yokla()
            self._v3_bag_t.start()
            self._v3_bosluk_yukle()
        elif slug == "youtube":
            self._v3_yt_yukle()
        elif slug == "gecmis":
            self._v3_gecmis_yukle()
        elif slug == "kayit":
            self._v3_kayit_yukle()
        elif slug == "oto_edit":
            self._v3_oto_yukle()

    def _v3_durdur(self):
        self._v3_bag_t.stop()

    def _v3_kur(self):
        self._v3_bag_t = QTimer(self)
        self._v3_bag_t.setInterval(3000)
        self._v3_bag_t.timeout.connect(self._v3_bag_yokla)
        self._v3_baglanti_kur()
        self._v3_youtube_kur()
        self._v3_gecmis_kur()
        self._v3_kayit_kur()
        self._v3_oto_kur()
        self._v3_hakkinda_kur()

    # ============================================================ BAĞLANTI
    def _v3_baglanti_kur(self):
        gl = self.sayfa["baglanti"]
        k = AyarBolumu("Bağlantı", "Kick'in chat mesajlarını sana ulaştırma yolu. Çoğu zaman dokunman gerekmez.")
        self.bg_saglayici = etiket("", "govde_k")
        k.satir("Sağlayıcı", "Adresi internete açan tünel.", self.bg_saglayici)
        self.bg_adres = KopyalaAlani("")
        self.bg_adres.setMinimumWidth(260)
        k.satir("Webhook adresi", "Kick geliştirici panelindeki 'Webhook URL' alanına bu adres girilir.", self.bg_adres, altta=True)
        b = Dugme("Kick panelini aç", "ikincil", "external-link", 36)
        b.clicked.connect(lambda: D.dosya_ac(KICK_PANEL))
        self.bg_panel_btn = dugme_kilitle(b)
        k.ekle(self._v3_sar(self.bg_panel_btn))
        self.bg_sabit = Rozet("Hesaplanıyor", "bilgi")
        k.satir("Adres durumu", "Sabit adres yeniden açılışta değişmez.", self.bg_sabit)
        pw = QWidget()
        ph = QHBoxLayout(pw)
        ph.setContentsMargins(0, 0, 0, 0)
        ph.setSpacing(8)
        self.bg_proxy = etiket("", "kucuk", T.YAZI2)
        self.bg_proxy_btn = dugme_kilitle(Dugme("Yeniden algıla", "ikincil", "refresh-cw", 36))
        self.bg_proxy_btn.clicked.connect(self._v3_proxy_algila)
        ph.addWidget(self.bg_proxy)
        ph.addWidget(self.bg_proxy_btn)
        k.satir("Proxy", "Ağ geçidi otomatik seçilir; internetin değişince kendiliğinden güncellenir.", pw)
        self.bg_abonelik = etiket("", "kucuk", T.YAZI2)
        k.satir("Kick aboneliği", "Kick'in her yayıncı için chat mesajı göndermesi.", self.bg_abonelik)
        # sabit adres (Cloudflare posta kutusu)
        nw = QWidget()
        nl = QVBoxLayout(nw)
        nl.setContentsMargins(0, 0, 0, 0)
        nl.setSpacing(8)
        self.bg_ngrok_durum = etiket("", "kucuk", T.YAZI2)
        self.bg_ngrok_btn = dugme_kilitle(Dugme("Kur", "ikincil", "key-round", 36))
        nl.addWidget(self.bg_ngrok_durum, 0, Qt.AlignRight)
        nl.addWidget(self.bg_ngrok_btn, 0, Qt.AlignRight)
        k.satir("Sabit adres", "Ücretsiz Cloudflare hesabınla bir kez kurulur; adres bir daha değişmez ve bilgisayar kapalıyken gelen chat kaybolmaz.", nw)
        self.bg_ngrok_alan = QWidget()
        al = QHBoxLayout(self.bg_ngrok_alan)
        al.setContentsMargins(0, 0, 0, 8)
        al.setSpacing(8)
        self.bg_ngrok_giris = QLineEdit()
        self.bg_ngrok_giris.setEchoMode(QLineEdit.Password)
        self.bg_ngrok_giris.setPlaceholderText("Cloudflare anahtarını yapıştır")
        self.bg_ngrok_giris.setStyleSheet(_girdi_qss())
        self.bg_ngrok_giris.setFixedHeight(40)
        self.bg_ngrok_giris.setAccessibleName("Cloudflare anahtarı")
        kay = dugme_kilitle(Dugme("Kur", "birincil", "check", 40))
        kay.clicked.connect(self._v3_ngrok_kaydet)
        nereden = dugme_kilitle(Dugme("Anahtar sayfasını aç", "hayalet", "external-link", 40))
        nereden.clicked.connect(lambda: D.dosya_ac(CLOUDFLARE_PANEL))
        self.bg_ngrok_kay = kay
        al.addWidget(self.bg_ngrok_giris, 1)
        al.addWidget(nereden)
        al.addWidget(kay)
        self.bg_ngrok_hata = _hata_et()
        k.ekle(self.bg_ngrok_alan, False)
        k.ekle(self.bg_ngrok_hata, False)
        self.bg_ngrok_alan.hide()
        self.bg_ngrok_btn.clicked.connect(self._v3_kur_ac)
        self._v3_pano_t = QTimer(self)
        self._v3_pano_t.setInterval(1000)
        self._v3_pano_t.timeout.connect(self._v3_pano_bak)
        self._v3_gec_t = QTimer(self)
        self._v3_gec_t.setInterval(60_000)
        self._v3_gec_t.timeout.connect(self._v3_gec_dene)
        # test
        tw = QWidget()
        th = QHBoxLayout(tw)
        th.setContentsMargins(0, 0, 0, 0)
        th.setSpacing(8)
        self.bg_test_et = etiket("", "kucuk", T.YAZI2)
        self.bg_test_btn = dugme_kilitle(Dugme("Bağlantıyı test et", "ikincil", "refresh-cw", 36))
        self.bg_test_btn.clicked.connect(self._v3_bag_test)
        th.addWidget(self.bg_test_et)
        th.addWidget(self.bg_test_btn)
        k.satir("Bağlantı testi", "Adresin dışarıdan açıldığını ve Kick'in mesaj gönderdiğini denetler.", tw)
        gl.addWidget(k)
        # chat boşlukları
        k2 = AyarBolumu("Chat boşlukları", "Bağlantı kesildiğinde o aralıkta gelen mesajlar kaydedilemeyebilir. Bu aralıklar olay bulmada dikkate alınır.")
        self.bg_bosluk_yer = QVBoxLayout()
        self.bg_bosluk_yer.setSpacing(0)
        w = QWidget()
        w.setLayout(self.bg_bosluk_yer)
        k2.ekle(w, False)
        self.bg_daha = Dugme("Daha fazlası ▾", "hayalet", None, 36)
        self.bg_daha.clicked.connect(self._v3_bosluk_hepsi)
        self.bg_daha.hide()
        k2.ekle(dugme_kilitle(self.bg_daha), False)
        gl.addWidget(k2)
        self._v3_bosluklar = []
        self._v3_bosluk_tum = False
        self._v3_bag = None

    @staticmethod
    def _v3_sar(w):
        k = QWidget()
        h = QHBoxLayout(k)
        h.setContentsMargins(0, 0, 0, 12)
        h.addWidget(w)
        h.addStretch(1)
        return k

    def _v3_bag_yokla(self):
        if not self.isVisible() or getattr(self, "_v3_bag_okuyor", False):
            return
        self._v3_bag_okuyor = True

        def ok(d):
            self._v3_bag_okuyor = False
            self._v3_bag = d
            self._v3_bag_yaz(d)
        D.arka(D.baglanti_durumu, ok=ok, hata=lambda e: setattr(self, "_v3_bag_okuyor", False))

    def _v3_bag_yaz(self, d):
        sag = d.get("saglayici")
        self.bg_saglayici.setText({"posta": "Sabit adres (Cloudflare)", "ngrok": "ngrok (sabit adres)", "cloudflared": "Geçici adres (değişebilir)"}.get(sag, "Tünel kapalı"))
        adres = d.get("adres") or ""
        self.bg_adres.setMetin(adres or "Tünel açılınca burada görünür", adres or "")
        self.bg_adres.dugme.setEnabled(bool(adres))
        self.bg_sabit.ayarla("Sabit, değişmez" if d.get("sabit_mi") else ("Her açılışta değişebilir" if adres else "Tünel kapalı"),
                             "gercek" if d.get("sabit_mi") else ("uyari" if adres else "kapali"))
        pr = d.get("proxy") or {}
        self.bg_proxy.setText(f"Otomatik: proxy {pr.get('adres')} algılandı" if pr.get("var") else "Otomatik: doğrudan bağlantı")
        ab = d.get("abonelik") or {}
        ok = d.get("abonelik_ok")
        if ok is True:
            n = len(self._v3_yayincilar())
            self.bg_abonelik.setText(f"Aktif · {n} yayıncı" if n else "Aktif")
        elif ok is False:
            e = ab.get("eksik") or []
            self.bg_abonelik.setText(f"Eksik: {len(e)} yayıncı, yenileniyor" if e else "Sorun var; yenileniyor")
        else:
            self.bg_abonelik.setText("Henüz kontrol edilmedi")
        var = sag == "posta"
        self.bg_ngrok_durum.setText("Kurulu ✓" if var else "Kurulmadı")
        self.bg_ngrok_btn.setText("Yeniden kur" if var else "Kur")

    def _v3_yayincilar(self):
        return list(getattr(self, "_yay_slug", None) or [])

    def _v3_proxy_algila(self):
        self.bg_proxy_btn.yukleniyor(True)
        D.arka(D.ag_gecidi_algila, ok=lambda _: (self.bg_proxy_btn.yukleniyor(False), self._v3_bag_yokla()),
               hata=lambda e: (self.bg_proxy_btn.yukleniyor(False), self.bg_proxy.setText(D.hata_metni(e))))

    def _v3_kur_ac(self):
        """Kur: alanı açar, yetkileri hazır dolu anahtar sayfasını tarayıcıda açar, kopyalanan anahtarı alana koyar."""
        if not self.bg_ngrok_alan.isHidden():
            self.bg_ngrok_alan.hide()
            self._v3_pano_t.stop()
            return
        self.bg_ngrok_hata.hide()
        self.bg_ngrok_alan.show()
        self.bg_ngrok_giris.setFocus()
        self._v3_pano_ilk = QApplication.clipboard().text().strip()       # önceden panoda duran metin anahtar sanılmasın
        self._v3_pano_kalan = 600
        self._v3_pano_t.start()
        self.bg_ngrok_durum.setText("Açılan sayfada oluştur, anahtarı kopyala, buraya dön")
        D.dosya_ac(CLOUDFLARE_PANEL)

    def _v3_pano_bak(self):
        self._v3_pano_kalan -= 1
        if self._v3_pano_kalan <= 0 or self.bg_ngrok_alan.isHidden():
            self._v3_pano_t.stop()
            return
        m = QApplication.clipboard().text().strip()
        if m == self._v3_pano_ilk or self.bg_ngrok_giris.text() or not re.fullmatch(r"[A-Za-z0-9_\-]{40,120}", m):
            return
        self._v3_pano_t.stop()
        self.bg_ngrok_giris.setText(m)
        self.bg_ngrok_durum.setText("Anahtar alındı, sarı Kur düğmesine bas")      # gönderme kararı kullanıcının

    def _v3_gec_dene(self):
        """Yayın sürdüğü için ertelenen sabit adrese geçişi dakikada bir dener."""
        if getattr(self, "_v3_gec_suruyor", False):
            return
        self._v3_gec_suruyor = True

        def ok(r):
            self._v3_gec_suruyor = False
            if (r or {}).get("neden") not in ("canli", "durmadi"):
                self._v3_gec_t.stop()
                self._v3_bag_yokla()
        D.arka(D.sv.sabit_adrese_gec, ok=ok, hata=lambda e: setattr(self, "_v3_gec_suruyor", False))

    def _v3_ngrok_kaydet(self):
        t = self.bg_ngrok_giris.text().strip()
        if not t:
            self.bg_ngrok_hata.setText("Anahtarı yapıştırmadın. Cloudflare'de oluşturduğun anahtarı kopyala.")
            self.bg_ngrok_hata.show()
            return
        self._v3_pano_t.stop()
        self.bg_ngrok_hata.hide()
        self.bg_ngrok_kay.yukleniyor(True)
        self.bg_ngrok_durum.setText("Kuruluyor…")

        def ok(r):
            r = r if isinstance(r, dict) else {}
            self.bg_ngrok_kay.yukleniyor(False)
            self.bg_ngrok_giris.clear()
            self.bg_ngrok_alan.hide()
            self._v3_kaydedildi()
            if r.get("webhook_url"):
                QApplication.clipboard().setText(r["webhook_url"])
                D.dosya_ac(KICK_PANEL)
            ertelendi = (r.get("gecis") or {}).get("tamam") is False
            if ertelendi:
                self._v3_gec_t.start()
            self._toast("bilgi", "Sabit adres hazır", "Adres kopyalandı. Açılan Kick sayfasında Webhook URL alanına son bir kez yapıştır (Ctrl+V)."
                        + (" Yayın sürdüğü için yeni adrese birazdan geçilecek; gelen chat bekletilir." if ertelendi else ""))
            self._v3_bag_yokla()

        def hata(e):
            self.bg_ngrok_kay.yukleniyor(False)
            self.bg_ngrok_durum.setText("Kurulmadı")
            self.bg_ngrok_hata.setText(str(e) if type(e).__name__ == "PostaHatasi" else D.hata_metni(e))
            self.bg_ngrok_hata.show()
        D.arka(lambda: D.sv.sabit_adres_kur(t), ok=ok, hata=hata)

    def _v3_bag_test(self):
        self.bg_test_btn.yukleniyor(True)
        self.bg_test_et.setText("Deneniyor…")

        def ok(t):
            self.bg_test_btn.yukleniyor(False)
            self.bg_test_et.setText((f"Adres dışarıdan açılıyor ✓ ({t.ms} ms). Mesajlar geliyorsa Kick tarafı da tamam." if t.tamam
                                     else "Adres dışarıdan açılmıyor. Tünelin açık olduğundan emin ol."))
        D.arka(D.adres_testi, ok=ok, hata=lambda e: (self.bg_test_btn.yukleniyor(False), self.bg_test_et.setText(D.hata_metni(e))))

    def _v3_bosluk_yukle(self):
        D.arka(lambda: D.sv.chat_bosluklari(None), ok=self._v3_bosluk_yaz, hata=lambda e: None)

    def _v3_bosluk_hepsi(self):
        self._v3_bosluk_tum = True
        self._v3_bosluk_yaz(self._v3_bosluklar)

    def _v3_bosluk_yaz(self, liste):
        self._v3_bosluklar = list(liste or [])
        while self.bg_bosluk_yer.count():
            w = self.bg_bosluk_yer.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        if not self._v3_bosluklar:
            self.bg_bosluk_yer.addWidget(BosDurum("check-circle-2", "Hiç chat boşluğu yok.", "Bağlantı kesilirse burada görürsün."))
            self.bg_daha.hide()
            return
        goster = self._v3_bosluklar if self._v3_bosluk_tum else self._v3_bosluklar[:20]
        for b in goster:
            try:
                bitis = (b.get("baslangic_saat") or "")
                from datetime import datetime, timedelta
                bas = datetime.fromtimestamp(b["baslangic"]).strftime("%H:%M")
                bit = datetime.fromtimestamp(b["bitis"]).strftime("%H:%M")
            except Exception:       # noqa
                bas, bit = b.get("baslangic_saat", ""), ""
            dk = max(1, round((b.get("sure_sn") or 0) / 60))
            m = f"{B_gosterim(b.get('yayinci'))} · {bas}–{bit} · {NEDEN_ADLARI.get(b.get('neden'), 'bağlantı kesildi')} · ~{dk} dk"
            l = etiket(m, "govde", T.YAZI)
            l.setContentsMargins(0, 6, 0, 6)
            self.bg_bosluk_yer.addWidget(l)
        self.bg_daha.setVisible(len(self._v3_bosluklar) > 20 and not self._v3_bosluk_tum)

    # ============================================================ YOUTUBE
    def _v3_youtube_kur(self):
        gl = self.sayfa["youtube"]
        k = AyarBolumu("YouTube", "Yükleme güvenliği, açıklama metinleri ve yayıncı bağlantıları.")
        self.yt_gizli = Anahtar(True)
        self.yt_gizli.setEnabled(False)
        self.yt_gizli.setToolTip("Güvenlik için değiştirilemez; her videoda tek tek seçebilirsin.")
        k.satir("Yeni yüklemeler Gizli başlasın", "Güvenlik için değiştirilemez; her videoda tek tek seçebilirsin.", self.yt_gizli)
        self.yt_durum = etiket("", "kucuk", T.YAZI2)
        self.yt_kes = dugme_kilitle(Dugme("Bağlantıyı kes", "ikincil", "x", 36))
        self.yt_kes.clicked.connect(self._v3_yt_kes)
        dw = QWidget()
        dh = QHBoxLayout(dw)
        dh.setContentsMargins(0, 0, 0, 0)
        dh.setSpacing(8)
        dh.addWidget(self.yt_durum)
        dh.addWidget(self.yt_kes)
        k.satir("Hesap bağlantısı", "Bağlantıyı kesmek yalnız bu bilgisayardan kaldırır; YouTube'daki videoların etkilenmez.", dw)
        gl.addWidget(k)
        # teşekkür şablonları
        k2 = AyarBolumu("Teşekkür şablonları", "Program her videoda farklı olanı seçer; yapay zekâ kapalıysa bu şablonlar kullanılır. 'Resmi', 'onaylı', 'iş birliği' gibi ifadeler engellenir. {ad} yayıncının adı olur.")
        self.yt_sablon_yer = QVBoxLayout()
        self.yt_sablon_yer.setSpacing(6)
        w = QWidget()
        w.setLayout(self.yt_sablon_yer)
        k2.ekle(w, False)
        self.yt_sablon_hata = _hata_et()
        k2.ekle(self.yt_sablon_hata, False)
        ekle = dugme_kilitle(Dugme("Ekle", "ikincil", "plus", 36))
        ekle.clicked.connect(lambda: self._v3_sablon_satiri(""))
        k2.ekle(self._v3_sar(ekle), False)
        gl.addWidget(k2)
        self._v3_sablonlar = []
        self._v3_sablon_t = QTimer(self)
        self._v3_sablon_t.setSingleShot(True)
        self._v3_sablon_t.setInterval(700)
        self._v3_sablon_t.timeout.connect(self._v3_sablon_kaydet)
        # açıklama sonu
        k3 = AyarBolumu("Açıklama sonu metni", "Kanalın hayran/kesit kanalı olduğunu söyleyen cümle. Düzenleyebilirsin; boş bırakırsan yüklemede uyarı çıkar.")
        self.yt_son = QPlainTextEdit()
        self.yt_son.setStyleSheet(_girdi_qss())
        self.yt_son.setFixedHeight(70)
        self.yt_son.setAccessibleName("Açıklama sonu metni")
        self.yt_son_t = QTimer(self)
        self.yt_son_t.setSingleShot(True)
        self.yt_son_t.setInterval(900)
        self.yt_son_t.timeout.connect(lambda: self._v3_yaz("youtube", aciklama_sonu=self.yt_son.toPlainText().strip()))
        self.yt_son.textChanged.connect(lambda: (self.yt_son_t.start() if not self._v3_yukleniyor else None))
        k3.ekle(self.yt_son, False)
        self.yt_son_uyari = etiket("Boş bırakılırsa yüklemede 'Bu kanal bir kesit/hayran kanalıdır' uyarısı çıkar.", "kucuk", T.UYARI, kelime=True)
        self.yt_son_uyari.hide()
        k3.ekle(self.yt_son_uyari, False)
        self.yt_son.textChanged.connect(lambda: self.yt_son_uyari.setVisible(not self.yt_son.toPlainText().strip()))
        gl.addWidget(k3)
        # yayıncı linkleri
        k4 = AyarBolumu("Yayıncı bağlantıları", "Yalnız yayıncının KENDİ hesapları. Kick bağlantısı otomatiktir; açıklamaya eklenir.")
        self.yt_link_yer = QVBoxLayout()
        self.yt_link_yer.setSpacing(10)
        w = QWidget()
        w.setLayout(self.yt_link_yer)
        k4.ekle(w, False)
        self.yt_link_hata = _hata_et()
        k4.ekle(self.yt_link_hata, False)
        kay = dugme_kilitle(Dugme("Kaydet", "birincil", "check", 40))
        kay.clicked.connect(self._v3_link_kaydet)
        k4.ekle(self._v3_sar(kay), False)
        gl.addWidget(k4)
        self._v3_link_alanlari = {}
        self._v3_yukleniyor = False

    def _v3_yt_yukle(self):
        def is_():
            c = Y.config_oku("youtube")
            try:
                d = Y.durum()
            except Exception:       # noqa
                d = {}
            try:
                from olayani.youtube import oneri
                varsayilan = list(oneri.OVGU_KALIPLARI)
                disc = oneri.DISCLAIMER
            except Exception:       # noqa
                varsayilan, disc = [], ""
            return c, d, varsayilan, disc

        def ok(r):
            c, d, varsayilan, disc = r
            self._v3_yukleniyor = True
            self.yt_durum.setText(("Bağlı: " + (d.get("kanal_adi") or "kanal")) if d.get("bagli") and not d.get("taklit") else ("Deneme verisi (taklit)" if d.get("taklit") else "Bağlı değil"))
            self.yt_kes.setVisible(bool(d.get("bagli")) and not d.get("taklit"))
            self.yt_son.setPlainText(c.get("aciklama_sonu") or disc)
            self._v3_yukleniyor = False
            sablon = c.get("ovgu_sablonlari") or varsayilan
            self._v3_sablonlari_yaz(list(sablon))
            self._v3_linkleri_yaz(c.get("linkler") or {})
        D.arka(is_, ok=ok, hata=lambda e: self._toast("hata", "YouTube ayarları okunamadı", D.hata_metni(e)))

    def _v3_yt_kes(self):
        if not Onay.sor(self, "Bağlantıyı kesmek istiyor musun?", "Bağlantı yalnız bu bilgisayardan kaldırılır. YouTube'daki videoların etkilenmez.", "Vazgeç", "Bağlantıyı kes", tehlikeli=True):
            return
        D.arka(Y.baglantiyi_kes, ok=lambda _: (self._toast("bilgi", "Bağlantı kesildi", ""), self._v3_yt_yukle()), hata=lambda e: self._toast("hata", "Bağlantı kesilemedi", D.hata_metni(e)))

    def _v3_sablonlari_yaz(self, liste):
        while self.yt_sablon_yer.count():
            w = self.yt_sablon_yer.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self._v3_sablonlar = []
        for m in liste:
            self._v3_sablon_satiri(m, yeni=False)

    def _v3_sablon_satiri(self, metin, yeni=True):
        w = QWidget()
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(8)
        e = QLineEdit(metin)
        e.setStyleSheet(_girdi_qss())
        e.setFixedHeight(40)
        e.setPlaceholderText("Örn. {ad} yayınlarını izlemek keyifli.")
        e.setAccessibleName("Teşekkür şablonu")
        e.textEdited.connect(lambda _: self._v3_sablon_t.start())
        sil = dugme_kilitle(Dugme("", "hayalet", "trash-2", 36, ipucu="Şablonu sil"))
        sil.clicked.connect(lambda: self._v3_sablon_sil(w, e))
        h.addWidget(e, 1)
        h.addWidget(sil)
        self.yt_sablon_yer.addWidget(w)
        self._v3_sablonlar.append(e)
        if yeni:
            e.setFocus()

    def _v3_sablon_sil(self, w, e):
        if e in self._v3_sablonlar:
            self._v3_sablonlar.remove(e)
        w.setParent(None)
        w.deleteLater()
        self._v3_sablon_t.start(50)

    def _v3_sablon_kaydet(self):
        liste = [e.text().strip() for e in self._v3_sablonlar if e.text().strip()]
        try:
            from olayani.youtube import oneri
            sorun = next((f"'{m}': yasak ifade ({s[0]})" for m in liste for s in [oneri.denetle("ovgu", m)] if s), None)
        except Exception:       # noqa
            sorun = None
        if sorun:
            self.yt_sablon_hata.setText(f"Bu şablon kaydedilmedi. {sorun}. 'Resmi', 'onaylı' ya da 'iş birliği' gibi ifadeleri çıkar.")
            self.yt_sablon_hata.show()
            return
        self.yt_sablon_hata.hide()
        self._v3_yaz("youtube", ovgu_sablonlari=liste)

    _LINK_TURLERI = [("Instagram", "instagram.com"), ("X", "x.com"), ("YouTube", "youtube.com")]

    def _v3_linkleri_yaz(self, linkler: dict):
        while self.yt_link_yer.count():
            w = self.yt_link_yer.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self._v3_link_alanlari = {}
        for slug in self._v3_yayincilar():
            kutu = QWidget()
            v = QVBoxLayout(kutu)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(6)
            v.addWidget(etiket(f"{B_gosterim(slug)}  ·  Kick (otomatik): kick.com/{slug}", "govde_k"))
            h = QHBoxLayout()
            h.setSpacing(8)
            mevcut = {}
            for x in linkler.get(slug) or []:
                ad, url = (x.get("ad"), x.get("url")) if isinstance(x, dict) else (None, str(x))
                for tur, dom in self._LINK_TURLERI:
                    if (ad or "").lower() == tur.lower() or dom in (url or ""):
                        mevcut[tur] = url
            for tur, _ in self._LINK_TURLERI:
                e = QLineEdit(mevcut.get(tur, ""))
                e.setPlaceholderText(f"{tur} bağlantısı")
                e.setStyleSheet(_girdi_qss())
                e.setFixedHeight(40)
                e.setAccessibleName(f"{B_gosterim(slug)} {tur} bağlantısı")
                self._v3_link_alanlari[(slug, tur)] = e
                h.addWidget(e, 1)
            v.addLayout(h)
            self.yt_link_yer.addWidget(kutu)
        if not self._v3_yayincilar():
            self.yt_link_yer.addWidget(BosDurum("users", "Henüz yayıncı yok.", "Yayıncılar bölümünden yayıncı eklediğinde buraya bağlantılarını yazabilirsin."))

    def _v3_link_kaydet(self):
        veri = {}
        for (slug, tur), e in self._v3_link_alanlari.items():
            u = e.text().strip()
            if not u:
                continue
            if not re.match(r"^https://[^\s/]+\.[^\s]+$", u):
                self.yt_link_hata.setText(f"{B_gosterim(slug)} {tur} bağlantısı 'https://' ile başlamalı. Örn. https://instagram.com/hesapadi")
                self.yt_link_hata.show()
                return
            veri.setdefault(slug, []).append({"ad": tur, "url": u})
        self.yt_link_hata.hide()
        self._v3_yaz("youtube", linkler=veri)

    # ============================================================ GEÇMİŞ
    def _v3_gecmis_kur(self):
        gl = self.sayfa["gecmis"]
        k = AyarBolumu("Geçmiş yayınlar", "Eski yayınların taranması ve indirilmesi. Değişiklikler anında kaydedilir.")
        self.gc_acik = Anahtar(True)
        self.gc_acik.toggled.connect(lambda a: not self._v3_yukleniyor_g and self._v3_gecmis_yaz(bosta_acik=bool(a)))
        k.satir("Boşta tarama", "Hiçbir yayıncı canlı değilken eski yayınları kendiliğinden tarar; canlı başlayınca hemen durur.", self.gc_acik)
        self.gc_mb = QSpinBox()
        self.gc_mb.setRange(0, 200000)
        self.gc_mb.setSingleStep(500)
        self.gc_mb.setSuffix(" MB")
        self.gc_mb.setSpecialValueText("Sınırsız")
        self.gc_mb.setStyleSheet(_girdi_qss())
        self.gc_mb.setFixedHeight(40)
        self.gc_mb.setMinimumWidth(130)
        self.gc_mb.setAccessibleName("Günlük tarama sınırı (MB)")
        from arayuz.ekranlar.ayarlar_kick import sinirli_alan
        mb_w, self.gc_mb_sinirsiz = sinirli_alan(self.gc_mb)
        k.satir("Günlük tarama sınırı", "Aşılırsa tarama o gün durur (yalnız Ayarlar → Sınırlar açıkken). 0 = sınırsız. Varsayılan 3000 MB (3 GB).", mb_w)
        self.gc_gun = QSpinBox(); self.gc_gun.setRange(1, 30); self.gc_gun.setSuffix(" gün")
        self.gc_kisi = QSpinBox(); self.gc_kisi.setRange(0, 60); self.gc_kisi.setSpecialValueText("Sınırsız")
        self.gc_an = QSpinBox(); self.gc_an.setRange(1, 20)
        for w, ad in ((self.gc_gun, "Taranacak gün sayısı"), (self.gc_kisi, "Saatte en çok indirme"), (self.gc_an, "Her yayıncıda en iyi an sayısı")):
            w.setStyleSheet(_girdi_qss()); w.setFixedHeight(40); w.setMinimumWidth(110); w.setAccessibleName(ad)
        k.satir("Taranacak gün sayısı", "Son kaç günün yayınlarına bakılsın (varsayılan 3).", self.gc_gun)
        kisi_w, self.gc_kisi_sinirsiz = sinirli_alan(self.gc_kisi)
        k.satir("Saatte en çok indirme", "Kick'i yormamak için saatte en çok kaç indirme başlasın (yalnız Ayarlar → Sınırlar açıkken; 0 = sınırsız).", kisi_w)
        k.satir("Her yayıncıda en iyi an", "Tarama sonunda yayıncı başına kaç an kesit olarak indirilsin (5-10 önerilir).", self.gc_an)
        self._v3_yukleniyor_g = True
        self._v3_gt = QTimer(self)
        self._v3_gt.setSingleShot(True)
        self._v3_gt.setInterval(700)
        self._v3_gt.timeout.connect(lambda: self._v3_gecmis_yaz(gunluk_mb=self.gc_mb.value(), tarama_gun=self.gc_gun.value(),
                                                                saatlik_indirme=self.gc_kisi.value(), en_iyi_an=self.gc_an.value()))
        for w in (self.gc_mb, self.gc_gun, self.gc_kisi, self.gc_an):
            w.valueChanged.connect(lambda _: None if self._v3_yukleniyor_g else self._v3_gt.start())
        gl.addWidget(k)

    def _v3_gecmis_yukle(self):
        def ok(a):
            self._v3_yukleniyor_g = True
            self.gc_acik.setChecked(bool(a.get("bosta_acik")))
            self.gc_mb.setValue(int(a.get("gunluk_mb") or 0))
            self.gc_gun.setValue(int(a.get("tarama_gun") or 3))
            self.gc_kisi.setValue(int(a.get("saatlik_indirme") or 0))
            self.gc_an.setValue(int(a.get("en_iyi_an") or 8))
            self._v3_yukleniyor_g = False
        D.arka(lambda: D.sv.gecmis_api.bosta_ayar(), ok=ok, hata=lambda e: self._toast("hata", "Geçmiş ayarları okunamadı", D.hata_metni(e)))

    def _v3_gecmis_yaz(self, **alan):
        D.arka(lambda: D.sv.gecmis_api.bosta_ayar(**alan), ok=lambda _: self._v3_kaydedildi(),
               hata=lambda e: self._toast("hata", "Kaydedilemedi", D.hata_metni(e)))

    # ============================================================ KAYIT
    def _v3_kayit_kur(self):
        gl = self.sayfa["kayit"]
        k = AyarBolumu("Canlı kayıt", "Varsayılan KAPALI. Açıksa yayıncı yayına başlayınca yayın baştan sona bilgisayara kaydedilir.")
        k.ekle(SinirKutusu("Canlı kayıt çok veri ve disk kullanır (1080p'de saatte yaklaşık 3-4 GB). İnternetin yavaşsa 720p öner.", ton="uyari", ikon="alert-triangle", katlanir=False), False)
        self.kt_kalite = Segment([a for _, a in KALITELER], 0)
        self.kt_kalite.secildi.connect(lambda i: None if self._v3_yukleniyor_k else self._v3_yaz("kayit", kalite=KALITELER[i][0]))
        k.satir("Kayıt kalitesi", "İnternetin yavaşsa 720p öner.", self.kt_kalite, altta=True)
        self.kt_disk = etiket("5 GB", "govde_k")
        k.satir("Disk boş yer uyarısı", "Boş yer bunun altına düşerse kayıt durur (salt gösterilir).", self.kt_disk)
        gl.addWidget(k)
        self.kt_yayinci_k = AyarBolumu("Yayıncı başına kayıt", "Her yayıncı için ayrı açılır/kapanır. Yayına başlayınca kendiliğinden kayıt başlar.")
        gl.addWidget(self.kt_yayinci_k)
        self._v3_kt_anahtar = {}
        self._v3_yukleniyor_k = True

    def _v3_kayit_yukle(self):
        def ok(c):
            self._v3_yukleniyor_k = True
            kal = str(c.get("kalite") or "en_yuksek")
            self.kt_kalite.sec(next((i for i, (a, _) in enumerate(KALITELER) if a == kal), 0), yay=False)
            self.kt_disk.setText(f"{c.get('min_bos_gb', 5)} GB")
            acik = c.get("yayincilar") or {}
            if not self._v3_kt_anahtar:
                for slug in self._v3_yayincilar():
                    a = Anahtar(bool(acik.get(slug)))
                    a.toggled.connect(lambda v, s=slug, an=a: self._v3_kayit_degisti(s, an, v))
                    self.kt_yayinci_k.satir(B_gosterim(slug), "", a)
                    self._v3_kt_anahtar[slug] = a
                if not self._v3_yayincilar():
                    self.kt_yayinci_k.ekle(BosDurum("users", "Henüz yayıncı yok.", "Yayıncılar bölümünden yayıncı ekle."), False)
            else:
                for s, a in self._v3_kt_anahtar.items():
                    a.blockSignals(True); a.setChecked(bool(acik.get(s))); a.blockSignals(False)
            self._v3_yukleniyor_k = False
        D.arka(lambda: Y.config_oku("kayit"), ok=ok, hata=lambda e: self._toast("hata", "Kayıt ayarları okunamadı", D.hata_metni(e)))

    def _v3_kayit_degisti(self, slug, anahtar, acik):
        if self._v3_yukleniyor_k:
            return
        if acik and not Onay.sor(self, f"{B_gosterim(slug)} için kayıt açılsın mı?", f"{B_gosterim(slug)} yayına başlayınca kayıt kendiliğinden başlayacak. Bu çok veri ve disk kullanır.", "Vazgeç", "Aç"):
            anahtar.blockSignals(True); anahtar.setChecked(False); anahtar.blockSignals(False)
            return
        D.arka(lambda: D.sv.gecmis_api.kayit_ayar(slug, bool(acik)), ok=lambda _: self._v3_kaydedildi(),
               hata=lambda e: self._toast("hata", "Kaydedilemedi", D.hata_metni(e)))

    # ============================================================ OTO EDİT
    def _v3_oto_kur(self):
        gl = self.sayfa["oto_edit"]
        k = AyarBolumu("Oto edit", "Kesitten dikey, altyazılı video hazırlama. Ham kesit hiç değişmez.")
        self.oe_oto = Anahtar(False)
        self.oe_oto.toggled.connect(lambda a: None if self._v3_yukleniyor_o else self._v3_yaz("oto_edit", otomatik=bool(a)))
        k.satir("Her kesit için otomatik hazırla", "Açarsan kesit inince arka planda düşük öncelikle edit de hazırlanır. Bilgisayarı yavaşlatabilir.", self.oe_oto)
        self.oe_sec = {}
        for kod, ad in OTO_SECENEKLER:
            a = Anahtar(True)
            a.toggled.connect(lambda v, kod=kod: None if self._v3_yukleniyor_o else self._v3_yaz("oto_edit", **{kod: bool(v)}))
            k.satir(ad, "Yeni edit'lerde varsayılan olarak açık gelir.", a)
            self.oe_sec[kod] = a
        self.oe_kanca = Segment(KANCALAR, 0)
        self.oe_kanca.secildi.connect(lambda i: None if self._v3_yukleniyor_o else self._v3_yaz("oto_edit", kanca=KANCALAR[i]))
        k.satir("Kanca süresi", "Videonun açılışındaki tepki anı ne kadar sürsün.", self.oe_kanca, altta=True)
        gl.addWidget(k)
        self._v3_yukleniyor_o = True

    def _v3_oto_yukle(self):
        def ok(c):
            self._v3_yukleniyor_o = True
            self.oe_oto.setChecked(bool(c.get("otomatik")))
            for kod, a in self.oe_sec.items():
                a.setChecked(bool(c.get(kod, True)))
            self.oe_kanca.sec(KANCALAR.index(c.get("kanca")) if c.get("kanca") in KANCALAR else 0, yay=False)
            self._v3_yukleniyor_o = False
        D.arka(lambda: Y.config_oku("oto_edit"), ok=ok, hata=lambda e: self._toast("hata", "Oto edit ayarları okunamadı", D.hata_metni(e)))

    # ============================================================ HAKKINDA (bölüm) + sihirbaz
    def _v3_hakkinda_kur(self):
        gl = self.sayfa["hakkinda_b"]
        k = AyarBolumu("Hakkında", "Sürüm, lisans ve teşekkürler ayrı sayfada.")
        ac = dugme_kilitle(Dugme("Hakkında sayfasını aç", "ikincil", "badge-info", 36))
        ac.clicked.connect(lambda: self.pencere.gezin("hakkinda") if self.pencere is not None else None)
        k.satir("Hakkında", "Sürüm numarası, MIT lisansı, teşekkürler ve üçüncü taraf lisanslar.", ac)
        self.sihirbaz_btn = dugme_kilitle(Dugme("Sihirbazı yeniden aç", "ikincil", "wand-2", 36))
        self.sihirbaz_btn.clicked.connect(self._v3_sihirbaz)
        k.satir("İlk açılış sihirbazı", "Kick anahtarları, bağlantı, YouTube ve modeller için adım adım kurulum.", self.sihirbaz_btn)
        try:
            from arayuz import sihirbaz as _s  # noqa: F401
        except Exception:       # noqa
            try:
                from arayuz.ekranlar import sihirbaz as _s  # noqa: F401
            except Exception:       # noqa
                self.sihirbaz_btn.setEnabled(False)
                self.sihirbaz_btn.setToolTip("Sihirbaz bu sürümde hazır değil.")
        gl.addWidget(k)

    def _v3_sihirbaz(self):
        try:
            from arayuz.sihirbaz import sihirbazi_ac
        except Exception:       # noqa
            try:
                from arayuz.ekranlar.sihirbaz import sihirbazi_ac
            except Exception:       # noqa
                self._toast("bilgi", "Sihirbaz hazır değil", "Bu sürümde ilk açılış sihirbazı bulunmuyor.")
                return
        sihirbazi_ac(self.window() if self.pencere is None else self.pencere)


def B_gosterim(slug):
    from arayuz.ortak import bicim as B
    return B.gosterim_adi(slug or "")
