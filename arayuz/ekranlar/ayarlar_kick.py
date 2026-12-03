"""Ayarlar → Kick (hesap + kurulum denetimi), Ayarlar → Sınırlar (tek anahtar) ve Bağlantı bölümündeki Tailscale kartı. `AyarlarSayfasi` bu mixin'i kalıtır.
Anında kaydedilir (Kaydet çubuğu yok); servis çağrıları arka iş parçacığında. Sınır alanlarının pasif/'sınırsız' görünümü `_sinir_uygula` ile tek yerden yönetilir."""
from __future__ import annotations

import shiboken6
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from arayuz import depo_f2 as D
from arayuz.ortak import sinirlar as SN
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler import Dugme
from arayuz.ortak.bilesenler2 import Anahtar, AyarBolumu, dugme_kilitle, etiket
from arayuz.ortak.kick_kartlari import KickHesapKarti, KurulumDenetimi, TailscaleKarti, hata_cumlesi


def sinirli_alan(widget, metin="Sınırsız"):
    """Kontrolü [kontrol][etiket] olarak sarar; etiket yalnız sınırlar kapalıyken görünür. -> (sarmal, etiket)"""
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(8)
    h.addWidget(widget)
    et = etiket(metin, "govde_k", T.YAZI)
    et.setToolTip("İndirme ve veri sınırları kapalı. Açmak için Ayarlar → Sınırlar.")
    et.hide()
    h.addWidget(et)
    return w, et


class KickAyarMixin:
    def _kick_sv(self):
        d = getattr(self, "depo", None)
        return d.sv if d is not None and getattr(d, "taklit", False) else D.sv

    def _kick_kota_var(self):
        try:
            from arayuz.ekranlar.bant import kota_metni
            return bool(kota_metni(self.depo.durum)) if self.depo is not None else False
        except Exception:       # noqa
            return False

    # ------------------------------------------------------------ kurulum
    def _ders_ac(self):
        from arayuz.sihirbaz import A_KICK, sihirbazi_ac
        sihirbazi_ac(self.window() if self.pencere is None else self.pencere, adim=A_KICK)

    def _kick_kur(self):
        # --- Kick bölümü
        gl = self.sayfa["kick"]
        self.kick_hesap = KickHesapKarti(self._kick_sv, self._toast)
        gl.addWidget(self.kick_hesap)
        k = AyarBolumu("Kurulumu denetle", "Chat'in sana ulaşması için gereken her adım tek tek denetlenir; eksik olanın ne yapılacağı yanında yazar.")
        self.kick_denetim = KurulumDenetimi(self._kick_sv, self._toast)
        self.b_ders = dugme_kilitle(Dugme("Dersi aç", "ikincil", "wand-2", 36))
        self.b_ders.clicked.connect(self._ders_ac)
        k.satir("Adım adım Kick dersi", "Kick'te hangi düğmeye basacağın, hangi kutuya ne yazacağın tek tek anlatılır.", self.b_ders)
        k.ekle(self.kick_denetim, False)
        gl.addWidget(k)
        # --- Sınırlar bölümü
        gl2 = self.sayfa["sinirlar"]
        b = AyarBolumu("İndirme ve veri sınırları", "Kick'i ve internetini yormamak için konan sınırlar. Varsayılan KAPALI: sınır yok, sayaçlar yine görünür.")
        self.sn_anahtar = Anahtar(False)
        self.sn_anahtar.setAccessibleName("İndirme ve veri sınırları")
        self._sn_yukleniyor = True
        self.sn_anahtar.toggled.connect(self._sinir_anahtar)
        b.satir("İndirme ve veri sınırları", "Açıkken saatlik indirme sınırı, günlük kesit/tarama ve önizleme veri sınırları uygulanır; değerlerini Kesit, Geçmiş ve Önizleme bölümlerinden ayarlarsın. "
                "Kapalıyken bunların hiçbiri uygulanmaz.", self.sn_anahtar)
        self.sn_durum = etiket("", "kucuk", T.YAZI2, kelime=True)
        b.ekle(self.sn_durum, False)
        self.sn_koruma = etiket("Kick'in engelleme korumaları her zaman açık kalır: 403/429'da 30 dk bekleme, art arda 3 engelde durma, tek seferde tek indirme, diskte 2 GB'tan az yer kalırsa durma.",
                                "kucuk", T.YAZI3, kelime=True)
        b.ekle(self.sn_koruma, False)
        gl2.addWidget(b)
        SN.durum.degisti.connect(self._sinir_uygula)
        self._sn_yukleniyor = False
        # --- Bağlantı bölümüne Tailscale kartı (en üste)
        self.ts_kart = TailscaleKarti(self._kick_sv, self._toast, self._kick_kota_var)
        self.sayfa["baglanti"].insertWidget(0, self.ts_kart)
        self._sinir_uygula(SN.acik())

    def _kick_git(self, slug):
        if slug == "sinirlar":
            self._sinir_yukle()

    # ------------------------------------------------------------ sınırlar
    def _sinir_yukle(self):
        SN.yukle(self._kick_sv(), D.arka, ok=lambda a: shiboken6.isValid(self) and self._sinir_uygula(a))

    def _sinir_anahtar(self, acik):
        if self._sn_yukleniyor:
            return
        SN.yazildi()
        istek = SN.surum()

        def ok(r):
            if istek != SN.surum():           # bu arada yeniden değiştirildi: sonuncusu geçerli
                return
            SN.yazildi()
            if not shiboken6.isValid(self):
                return
            SN.ata((r or {}).get("acik", acik))
            self._v3_kaydedildi()

        def hata(e):
            if not shiboken6.isValid(self):
                return
            self._sn_yukleniyor = True
            self.sn_anahtar.setChecked(not acik)
            self._sn_yukleniyor = False
            self._toast("hata", "Sınır ayarı kaydedilemedi", hata_cumlesi(e))
        D.arka(lambda: self._kick_sv().sinirlar_ayarla(bool(acik)), ok=ok, hata=hata)

    def _sinir_uygula(self, acik):
        """Sınırlar kapalıyken saatlik/günlük sınır alanları pasif ve 'Sınırsız' yazar; açıkken normaldir."""
        acik = bool(acik)
        if self.sn_anahtar.isChecked() != acik:
            self._sn_yukleniyor = True
            self.sn_anahtar.setChecked(acik)
            self._sn_yukleniyor = False
        self.sn_durum.setText("Sınırlar AÇIK: ayarlanan değerler uygulanır." if acik else "Sınırlar KAPALI: indirme, tarama ve önizlemede sınır yok.")
        for ad in ("k_saat", "k_saat_sifirla", "gc_mb", "gc_kisi", "an_onz_sinir", "onz_mb", "onz_sinir_sifirla"):
            w = getattr(self, ad, None)
            if w is not None:
                w.setEnabled(acik)
        for ad in ("k_saat_sinirsiz", "gc_mb_sinirsiz", "gc_kisi_sinirsiz"):
            w = getattr(self, ad, None)
            if w is not None:
                w.setVisible(not acik)
        if hasattr(self, "an_onz_sinir"):
            self._onz_sinir_gorunum()
            self.onz_sinirsiz.setToolTip("" if acik else "İndirme ve veri sınırları kapalı. Açmak için Ayarlar → Sınırlar.")
