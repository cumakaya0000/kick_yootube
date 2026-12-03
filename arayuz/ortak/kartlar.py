"""Sayfa tabanı, MiniOlayKarti ve YayinciKarti (F1). F2 yeni sayfaları `Sayfa`dan türetir."""
import time
from .gorunur import Ertele
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                               QVBoxLayout, QWidget)

from . import tema as T
from . import bicim as B
from .ikon import piksel
from .bilesenler import (Avatar, Cip, Dugme, Elide, Iskelet0, Kart, Rozet, etiket, ikon_etiketi, Ayirac)
from .grafik_mini import MiniGrafik
from .onizleme_kopru import kopru as _kopru
from .avatar_gorsel import avatar_oku, avatar_sahne


class _Icerik(QWidget):
    """Sayfa içeriği: genişliği çocukların metnine göre oynamaz, görünümün tamamını (en çok ICERIK_EN_COK) ister."""
    def sizeHint(self):
        b = super().sizeHint()
        b.setWidth(T.ICERIK_EN_COK)
        return b


class Sayfa(Ertele, QScrollArea):
    """Sayfa tabanı: dikey kaydırma, içerik en çok 1800 px ve ortalı, kenar 24 (içerik ≥1400 ise 32).
    Alt sınıf: self.kok (QVBoxLayout, aralık 24) içine bölümleri ekler. `sinif` 'S'|'M'|'L' (içerik genişliği <1100 / <1400 / ≥1400).
    Beklenen kancalar: baslik() -> str, yol() -> [str] (alt sayfa için, ör. ['Olaylar','#006 · rraenee']), ac(**param), gorundu(), gizlendi()."""
    sinif_degisti = Signal(str)
    BASLIK = ""
    def __init__(self, depo=None, pencere=None):
        super().__init__(); self.depo = depo; self.pencere = pencere; self.sinif = "S"
        self.setWidgetResizable(True); self.setFrameShape(QFrame.NoFrame); self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sar = QWidget(); sar.setObjectName("SayfaSar"); sar.setStyleSheet("QWidget#SayfaSar{background:transparent;}")
        h = QHBoxLayout(sar); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(0)
        self.icerik = _Icerik(); self.icerik.setMaximumWidth(T.ICERIK_EN_COK); self.icerik.setObjectName("SayfaIcerik")
        self.icerik.setStyleSheet("QWidget#SayfaIcerik{background:transparent;}")
        self.kok = QVBoxLayout(self.icerik); self.kok.setContentsMargins(24, 24, 24, 32); self.kok.setSpacing(T.S5)
        h.addWidget(self.icerik, 1, Qt.AlignHCenter); self.setWidget(sar)
        # dar pencerede içerik yatayda kaydırma/taşma yapmaz: görünüm genişliğine sığar (çocuklar kendi düzeniyle sarar/kısalır)
        sar.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred); self.icerik.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    def baslik(self): return self.BASLIK
    def yol(self): return []
    def ac(self, **param): pass
    def gorundu(self): pass
    def gizlendi(self): pass
    def resizeEvent(self, e):
        super().resizeEvent(e)
        from .tam_ekran import aktif_olan
        if aktif_olan() is not None: return          # tam ekranda sayfa kenar boşlukları sıfır kalır (ortak/tam_ekran.py)
        w = min(self.viewport().width(), T.ICERIK_EN_COK); s = "S" if w < 1100 else ("M" if w < 1400 else "L")
        kenar = 32 if w >= 1400 else 24; m = self.kok.contentsMargins()
        if m.left() != kenar: self.kok.setContentsMargins(kenar, 24, kenar, 32)
        if s != self.sinif: self.sinif = s; self.sinif_degisti.emit(s)
    def icerik_genislik(self): return min(self.viewport().width(), T.ICERIK_EN_COK) - 2 * self.kok.contentsMargins().left()


def bolum_basligi(metin, sag=None):
    """'Yayıncılar ........ 4 yayıncı · 2 canlı' satırı. sag: QWidget ya da metin. Döner (widget, sag_etiket|None)."""
    w = QWidget(); h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(etiket(metin, "baslik2")); h.addStretch(1); et = None
    if isinstance(sag, str): et = etiket(sag, "kucuk", T.YAZI2); h.addWidget(et)
    elif sag is not None: h.addWidget(sag)
    return w, et


def dosya_durumlari(olay):
    """(pdf_var, yorum_var, kesit_var) — klasördeki dosyalara bakar (hızlı)."""
    try:
        k = Path(olay.klasor_yolu)
        return ((k / "chat_tam.pdf").exists() and (k / "en_cok_yazilanlar.pdf").exists(),
                (k / "yorumlar").is_dir() and any((k / "yorumlar").glob("*.png")), bool(olay.kesit_var))
    except Exception:
        return False, False, bool(getattr(olay, "kesit_var", False))


class MiniOlayKarti(Kart):
    """280x108 son an kartı. Tıklayınca `olay_ac(olay)` sinyali (pencere gezin('olay_detay', olay=...) yapar)."""
    olay_ac = Signal(object)
    def __init__(self, olay, yeni=False, parent=None):
        super().__init__(True, parent); self.olay = olay; self.setFixedSize(280, 108)
        g = QVBoxLayout(self); g.setContentsMargins(14, 10, 14, 10); g.setSpacing(2)
        r1 = QHBoxLayout(); r1.setSpacing(8)
        no = etiket(f"#{olay.no:03d}", "mono", T.YAZI2); r1.addWidget(no)
        ad = Elide(B.gosterim_adi(olay.yayinci)); ad.setStyleSheet("font-weight:600;"); r1.addWidget(ad, 1)
        r1.addWidget(etiket(olay.saat[:5] if olay.saat else "", "mono", T.YAZI2))
        if not olay.etiket:
            nokta = QLabel(); nokta.setFixedSize(8, 8); nokta.setStyleSheet(f"background:{T.SARI}; border-radius:4px;"); nokta.setToolTip("Henüz etiketlenmedi"); r1.addWidget(nokta)
        g.addLayout(r1)
        r2 = QHBoxLayout(); r2.setSpacing(6)
        p = etiket(B.kat(olay.puan), "sayi_l", T.SARI); r2.addWidget(p)
        if olay.puan >= 10: r2.addWidget(ikon_etiketi("flame", 18, T.SARI))
        if olay.etiket: r2.addWidget(Rozet("Gerçek" if olay.etiket == "gercek" else "Sahte", olay.etiket))
        r2.addStretch(1); g.addLayout(r2)
        r3 = QHBoxLayout(); r3.setSpacing(6)
        if olay.en_cok_yazilanlar:
            e = olay.en_cok_yazilanlar[0]; c = Cip(f"{B.emote_temizle(e.metin)} ×{B.sayi(e.adet)}", "normal"); r3.addWidget(c)
        r3.addStretch(1)
        pdf, yor, kes = dosya_durumlari(olay)
        for ad_, var, tip in (("file-text", pdf, "PDF"), ("images", yor, "Yorum görselleri"), ("clapperboard" if kes else "hourglass", kes, "Kesit")):
            l = ikon_etiketi(ad_, 16, T.CANLI if var else T.YAZI3); l.setToolTip(f"{tip}: {'hazır' if var else 'bekleniyor'}"); r3.addWidget(l)
        g.addLayout(r3)
        self.tiklandi.connect(lambda: self.olay_ac.emit(self.olay))
        self.setToolTip(f"#{olay.no:03d} · {B.gosterim_adi(olay.yayinci)} · {olay.saat} · {B.kat(olay.puan)}")
        if yeni: self.setStyleSheet(f"QFrame#Kart{{border:1px solid {T.SARI};}}")


_pm_onbellek = {}
def _pixmap(yol):
    """Yola göre tek girişli önbellek (canlı kare aynı dosyaya yazıldığı için mtime değişince yenilenir; birikmez)."""
    try:
        mt = Path(yol).stat().st_mtime
    except Exception:
        return None
    o = _pm_onbellek.get(yol)
    if o is None or o[0] != mt:
        pm = QPixmap(yol); o = (mt, pm if not pm.isNull() else None); _pm_onbellek[yol] = o
        if len(_pm_onbellek) > 64: _pm_onbellek.pop(next(iter(_pm_onbellek)))
    return o[1]


class _Kucuk(QWidget):
    """Küçük resim bölgesi: kırpılmış resim, çevrimdışıysa soluk; sağ üstte izleyici + yayın süresi."""
    def __init__(self, ad, parent=None):
        super().__init__(parent); self.ad = ad; self.pm = None; self.canli = False; self.izleyici = None; self.sure = None
        self.setFixedHeight(120); self.pm_eski = None; self.av = None; self._anahtar = None; self._gecis = 1.0; self.yas = ""; self.kapali_ikon = False
        self._anim = QVariantAnimation(self); self._anim.setDuration(400); self._anim.setEasingCurve(QEasingCurve.InOutCubic)
        self._anim.setStartValue(0.0); self._anim.setEndValue(1.0); self._anim.valueChanged.connect(self._gecis_yaz); self._anim.finished.connect(self._gecis_bitti)
        self.rozet = Rozet("Çevrimdışı", "cevrimdisi", self); self.rozet.move(8, 8)
    def _gecis_yaz(self, v): self._gecis = float(v); self.update()
    def _gecis_bitti(self): self.pm_eski = None; self._gecis = 1.0; self.update()
    def _avatar_sahnesi(self):
        return avatar_sahne(self.av, self.width(), self.height()) if self.av is not None else None
    def ayarla(self, pm, canli, izleyici, sure, anahtar=None, yas="", kapali_ikon=False, ipucu="", avatar=None):
        """anahtar: kare kimliği (yol, mtime). Canlıda anahtar değişince eski kare 400 ms'de yeniye çapraz solar (§17.2).
        avatar: canlı değilken (QPixmap) profil fotoğrafı sahnesi; canlı <-> avatar geçişi de aynı çapraz solma."""
        yeni_av = avatar if not canli else None
        if self.isVisible() and self.width() > 0:
            onceki = self._avatar_sahnesi() if self.av is not None else self.pm
            if (self.av is not None) != (yeni_av is not None) and onceki is not None and (yeni_av is not None or pm is not None):
                self.pm_eski = onceki; self._gecis = 0.0; self._anim.stop(); self._anim.start()
        self.av = yeni_av
        if canli and pm is not None and self.pm is not None and anahtar is not None and self._anahtar is not None and anahtar != self._anahtar:
            self.pm_eski = self.pm; self._gecis = 0.0; self._anim.stop(); self._anim.start()
        self.pm, self.canli, self.izleyici, self.sure, self._anahtar = pm, canli, izleyici, sure, anahtar
        self.yas, self.kapali_ikon = yas, kapali_ikon; self.setToolTip(ipucu if kapali_ikon else ""); self.update()
    def _olcekli(self, pm):
        """Smooth ölçekleme pahalı: her çizimde değil, (resim, boyut) değişince bir kez yapılır."""
        k = (pm.cacheKey(), self.width(), self.height()); o = getattr(self, "_olc", None)
        if o is None: o = self._olc = {}
        s = o.get(k)
        if s is None:
            if len(o) > 3: o.clear()
            s = o[k] = pm.scaled(self.size(), Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        return s
    def _cip(self, p, sag, y, ik, metin):
        f = T.font(12, 600); fm = QFontMetrics(f); w = fm.horizontalAdvance(metin) + 14 + 22
        r = QRectF(sag - w, y, w, 22); p.setPen(Qt.NoPen); p.setBrush(QColor(11, 14, 17, 190)); p.drawRoundedRect(r, 11, 11)
        p.drawPixmap(int(r.x() + 7), int(r.y() + 4), piksel(ik, 14, T.YAZI)); p.setPen(QColor(T.YAZI)); p.setFont(f)
        p.drawText(QRectF(r.x() + 24, r.y(), w - 26, 22), Qt.AlignVCenter | Qt.AlignLeft, metin); return w
    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setRenderHint(QPainter.SmoothPixmapTransform)
        path = QPainterPath(); path.addRoundedRect(QRectF(self.rect()), T.R_KUCUK, T.R_KUCUK); p.setClipPath(path)
        sahne = self._avatar_sahnesi()
        if sahne is not None:
            if self.pm_eski is not None and self._gecis < 1.0:
                s0 = self._olcekli(self.pm_eski); p.drawPixmap((self.width() - s0.width()) // 2, (self.height() - s0.height()) // 2, s0); p.setOpacity(self._gecis)
            p.drawPixmap(0, 0, sahne); p.setOpacity(1.0)
        elif self.pm:
            if self.pm_eski is not None and self._gecis < 1.0:
                s0 = self._olcekli(self.pm_eski)
                p.drawPixmap((self.width() - s0.width()) // 2, (self.height() - s0.height()) // 2, s0); p.setOpacity(self._gecis)
            s = self._olcekli(self.pm)
            p.drawPixmap((self.width() - s.width()) // 2, (self.height() - s.height()) // 2, s); p.setOpacity(1.0)
            if not self.canli: p.fillRect(self.rect(), QColor(11, 14, 17, 150))
        else:
            k = sum(map(ord, self.ad)) % 6; r = ["#E8264F", "#4DA3FF", "#B57BFF", "#2EC4B6", "#FF9F43", "#FF6B8A"][k]
            c = QColor(r); c.setAlphaF(.22); p.fillRect(self.rect(), c)
            p.setPen(QColor(r).lighter(140)); p.setFont(T.font(54, 700)); p.drawText(self.rect(), Qt.AlignCenter, B.bas_harf(self.ad))
            if not self.canli: p.fillRect(self.rect(), QColor(11, 14, 17, 90))
        x = self.width() - 8
        if self.sure:
            x -= self._cip(p, x, 8, "clock", B.vod(self.sure)) + 6
        if self.izleyici: self._cip(p, x, 8, "users", B.kisa_sayi(self.izleyici))
        y = self.height() - 8 - 20
        if self.yas:
            f = T.font(11, 600); w = QFontMetrics(f).horizontalAdvance(self.yas) + 14
            p.setPen(Qt.NoPen); p.setBrush(QColor(11, 14, 17, 190)); p.drawRoundedRect(QRectF(8, y, w, 20), 10, 10)
            p.setPen(QColor(T.YAZI2)); p.setFont(f); p.drawText(QRectF(8, y, w, 20), Qt.AlignCenter, self.yas)
        elif self.kapali_ikon:
            p.setPen(Qt.NoPen); p.setBrush(QColor(11, 14, 17, 190)); p.drawEllipse(QRectF(8, y, 22, 22)); p.drawPixmap(12, y + 4, piksel("eye-off", 14, T.YAZI2))


class YayinciKarti(Ertele, Kart):
    """Yayıncı kartı (docs/tasarim.md §4.1.2). guncelle() depo'dan okuyup tüm durumları (canlı, çevrimdışı, sessiz,
    dinleyici kapalı, hiç kayıt yok, yükleniyor, bağlantı yok) çizer. Sinyaller: ac(slug), an_ac(tarih, no)."""
    ac = Signal(str)
    an_ac = Signal(object)
    def __init__(self, ad, depo, parent=None):
        super().__init__(True, parent); self.ad = ad; self.depo = depo; self.setMinimumWidth(320)
        self.eff = QGraphicsOpacityEffect(self); self.eff.setOpacity(1.0); self.setGraphicsEffect(self.eff)
        v = QVBoxLayout(self); v.setContentsMargins(12, 12, 12, 12); v.setSpacing(8)
        self.kucuk = _Kucuk(ad); v.addWidget(self.kucuk)
        self.baslik = Elide(""); self.baslik.setStyleSheet(f"{T.tip_qss('govde_k')}"); v.addWidget(self.baslik)
        self.alt = Elide(""); self.alt.setStyleSheet(f"color:{T.YAZI2}; {T.tip_qss('kucuk')}"); v.addWidget(self.alt)
        g = QHBoxLayout(); g.setSpacing(12)
        self.graf = MiniGrafik("mini"); self.graf.setFixedHeight(56)
        gl = QVBoxLayout(); gl.setSpacing(2); gl.addWidget(self.graf)
        zr = QHBoxLayout(); zr.setContentsMargins(0, 0, 0, 0); self.z_sol = etiket("", "mikro", T.YAZI3); self.z_sag = etiket("", "mikro", T.YAZI3)
        zr.addWidget(self.z_sol); zr.addStretch(1); zr.addWidget(self.z_sag); gl.addLayout(zr); g.addLayout(gl, 1)
        sag = QVBoxLayout(); sag.setSpacing(0); sag.setContentsMargins(0, 4, 0, 0)
        self.deger = etiket("", "sayi_l"); self.birim = etiket("", "kucuk", T.YAZI2)
        self.deger.setAlignment(Qt.AlignRight); self.birim.setAlignment(Qt.AlignRight)
        sag.addWidget(self.deger); sag.addWidget(self.birim); sag.addStretch(1)
        self.sagw = QWidget(); self.sagw.setLayout(sag); self.sagw.setMinimumWidth(96); g.addWidget(self.sagw)
        self.grafw = QWidget(); self.grafw.setLayout(g)
        self.orta = QStackedWidget(); self.orta.setStyleSheet("QStackedWidget{background:transparent;}"); self.orta.addWidget(self.grafw); v.addWidget(self.orta)   # grafik / boş: aynı yer, aynı yükseklik
        self.bos = QWidget(); bl = QVBoxLayout(self.bos); bl.setAlignment(Qt.AlignCenter); bl.setContentsMargins(0, 8, 0, 8)
        ik = ikon_etiketi("radio", 32, T.YAZI3); bl.addWidget(ik, 0, Qt.AlignCenter)
        self.bos_a = etiket("", "govde_k", T.YAZI, ); self.bos_a.setAlignment(Qt.AlignCenter); bl.addWidget(self.bos_a)
        self.bos_b = etiket("Yayına girince burada görünür.", "kucuk", T.YAZI2); self.bos_b.setAlignment(Qt.AlignCenter); bl.addWidget(self.bos_b)
        self.orta.addWidget(self.bos)
        s1 = QHBoxLayout(); s1.setSpacing(8); self.s1a = Elide(""); self.s1a.setStyleSheet(f"color:{T.YAZI2}; font-size:12px;")
        s1.addWidget(self.s1a, 1); self.an_cip = Cip("", "sari"); s1.addWidget(self.an_cip); v.addLayout(s1)
        self.s2 = QPushButton(); self.s2.setCursor(Qt.PointingHandCursor); self.s2.setFlat(True); self.s2.setFocusPolicy(Qt.TabFocus)
        self.s2.setStyleSheet(f"QPushButton{{border:none; background:transparent; text-align:left; padding:0; min-height:20px; color:{T.YAZI2}; font-size:12px; font-weight:400;}}"
                              f"QPushButton:hover{{color:{T.YAZI}; text-decoration:underline;}}")
        self.s2.setFixedHeight(22); self.s2.clicked.connect(self._an_tik); v.addWidget(self.s2)
        for w in (self.an_cip, self.s2):                # gizlenince yeri kalır: kart yüksekliği durumla değişmez
            sp = w.sizePolicy(); sp.setRetainSizeWhenHidden(True); w.setSizePolicy(sp)
        self.tiklandi.connect(lambda: self.ac.emit(self.ad)); self._son_an = None
        self.kopru = _kopru(depo); self.kopru.kare_hazir.connect(self._kare_geldi)
        self.guncelle()

    def _kare_geldi(self, kanal, yol, zaman):
        if kanal == self.ad and self.depo.canli_mi(kanal): self.guncelle()

    def _an_tik(self):
        if self._son_an: self.an_ac.emit(self._son_an)

    def yenile_ekran(self): self.guncelle()

    def guncelle(self):
        if self._ertele(): return
        d = self.depo; ad = self.ad; gad = B.gosterim_adi(ad)
        yd, yi, yb = d.yd(ad), d.yi(ad), d.yb(ad); simdi = time.time()
        canli = d.canli_mi(ad); dinliyor = d.dinleyici_calisiyor(); self.canli_cerceve(canli and dinliyor or canli)
        ag_yok = bool(d.durum and d.durum.ag_durumu == "yok")
        sessiz_dk = (yd.sessiz_dk or 0) if (yd and yd.sessiz) else (int(yi.sessiz_sn // 60) if yi and yi.sessiz_sn else 0)
        if not d.ilk_ist and not d.ilk_durum:
            self.kucuk.ayarla(None, False, None, None); self.baslik.metin_ata("Yükleniyor…"); self.alt.metin_ata(""); return
        # ---- küçük resim + rozet
        yol = (yi.kucuk_resim if yi and yi.kucuk_resim else (yb.thumbnail_yol if yb else None))
        pm = _pixmap(yol) if yol else None
        anahtar = None; yas = ""; kapali_ikon = False; ipucu = ""
        kp = self.kopru
        if canli and kp.aktif:                           # canlı kare (§17.2): yalnız canlıda, 3 dk eskimediyse
            ay = kp.ayar; kare = kp.kare(ad)
            if ay.get("kapali") or kp.sinir_dolu:
                kapali_ikon = True; ipucu = "Önizleme kapalı" if ay.get("kapali") else "Günlük önizleme sınırı doldu"
            elif kare and kare[0]:
                kyas = (simdi - kare[1]) if kare[1] else 0
                kpm = _pixmap(kare[0]) if kyas < 180 else None
                if kpm is not None:
                    pm = kpm; anahtar = (kare[0], kare[1])
                    esik = 90 if int(ay.get("kart_sikligi_sn") or 6) >= 60 else 30
                    if kyas > esik: yas = B.goreli_sn(kyas) if hasattr(B, "goreli_sn") else f"{int(kyas // 60)} dk önce"
        sure = ((yi.yayin_sn if yi and yi.yayin_sn else None) or (yb.yayin_sn if yb and yb.yayin_sn else None) or (yd.yayin_sn if yd else None)) if canli else None
        izl = (yi.izleyici if yi and yi.izleyici else (yb.izleyici if yb else 0)) if canli else None
        av = None
        if not canli:                                    # canlı değil: son kapak yerine profil fotoğrafı (yoksa baş harf yedeği)
            av = avatar_oku(getattr(yi, "avatar_yol", "") if yi else "")
            if av is not None: pm = None
        self.kucuk.ayarla(pm, canli, izl, sure, anahtar, yas, kapali_ikon, ipucu, av)
        if ag_yok: self.kucuk.rozet.ayarla("Bağlantı yok", "baglanti_yok")
        elif canli and sessiz_dk >= 5: self.kucuk.rozet.ayarla("Sessiz", "sessiz")
        elif canli and not dinliyor: self.kucuk.rozet.ayarla("Dinlenmiyor", "kapali")
        elif canli: self.kucuk.rozet.ayarla("Canlı", "canli")
        else: self.kucuk.rozet.ayarla("Çevrimdışı", "cevrimdisi")
        # ---- hiç kayıt yok
        hic = (yi is not None and yi.bugun_mesaj == 0 and not yi.son_mesaj_zamani and not canli and not d.olaylar_of(ad))
        self.orta.setCurrentWidget(self.bos if hic else self.grafw)
        self.eff.setOpacity(.7 if (not dinliyor and d.ilk_durum) else 1.0)
        if hic:
            self.baslik.metin_ata(f"{gad} çevrimdışı"); self.alt.metin_ata(""); self.bos_a.setText(f"{gad} henüz dinlenmedi")
            self.s1a.metin_ata(""); self.an_cip.hide(); self.s2.hide(); return
        # ---- başlık / alt başlık
        if canli:
            bs = (yi.baslik if yi and yi.baslik else (yb.baslik if yb else "")); self.baslik.metin_ata(bs or f"{gad} yayında")
            kat_ = (yi.kategori if yi and yi.kategori else (yb.kategori if yb else "")); self.alt.metin_ata(f"Kategori: {kat_}" if kat_ else "Yayın sürüyor")
            self.baslik.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI};")
        else:
            self.baslik.metin_ata(f"{gad} çevrimdışı"); self.baslik.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI};")
            if yi and yi.son_yayin_bitis:
                t = f"Son yayın {B.goreli(yi.son_yayin_bitis)}"
                if yi.son_yayin_sure_sn: t += f" · {B.sure(yi.son_yayin_sure_sn)} sürdü"
                self.alt.metin_ata(t)
            elif yi and yi.son_mesaj_zamani: self.alt.metin_ata(f"Son mesaj {B.goreli(yi.son_mesaj_zamani)}")
            else: self.alt.metin_ata("Yayına girince burada görünür.")
        # ---- grafik + değer
        bugun = yi.bugun_mesaj if yi else 0
        if canli:
            z, v, nrm = d.hiz_serisi(ad, "30dk"); son_kayit = False
            if not any(x > 0 for x in v):
                for ar in ("2sa", "son"):          # boşsa diskteki son kayıtlı aralığa kay
                    z2, v2, n2 = d.hiz_serisi(ad, ar)
                    if any(x > 0 for x in v2): z, v, nrm = z2, v2, n2; son_kayit = True; break
            self.graf.veri_ata(z, v, nrm, bos_metin="")
            self.z_sol.setText(B.saat(z[0], False) if z else ""); self.z_sag.setText("son kayıt" if son_kayit else "şimdi")
            cur = d.mesaj_dk(ad); not_ = ""
            son_sifir = cur == 0 and any(x > 0 for x in v)
            if son_sifir or not dinliyor:
                nz = [x for x in v if x > 0]; cur = int(nz[-1]) if nz else 0; not_ = "son bilinen"
            if cur == 0:
                self.deger.setText("Sessiz")
                self.birim.setText("veri birikiyor" if (yd and yd.dinlenen_sn and yd.dinlenen_sn < 600) else "son dakikada mesaj yok")
            else: self.deger.setText(B.sayi(cur)); self.birim.setText("msj/dk" + (f" · {not_}" if not_ else ""))
            self.graf.setGraphicsEffect(None)
            self.sagw.show()
        else:
            self.graf.saatlik_ata(d.saatlik(ad)); self.z_sol.setText("00:00"); self.z_sag.setText("şimdi"); self.deger.setText(B.kisa_sayi(bugun)); self.birim.setText("mesaj bugün"); self.sagw.show()
        # ---- alt satırlar
        an_sayi = (yd.bugun_an_sayisi if yd and yd.bugun_an_sayisi else (yi.bugun_an_sayisi if yi else 0))
        if not dinliyor and d.ilk_durum:
            sm = (yi.son_mesaj_zamani or None) if yi else None
            self.s1a.metin_ata("Dinleyici kapalı" + (f" — son kayıt {B.saat(sm, False)}" if sm else ""))
        elif canli and d.mesaj_dk(ad) == 0 and yd and yd.dinlenen_sn and yd.dinlenen_sn < 600:
            self.s1a.metin_ata(f"Dinleyici {B.sure(yd.dinlenen_sn)} önce başladı — veri birikiyor")
        elif canli and sessiz_dk >= 2:
            self.s1a.metin_ata(f"{sessiz_dk} dk'dır mesaj gelmiyor"); self.s1a.setStyleSheet(f"color:{T.UYARI}; font-size:12px;")
        elif canli:
            self.s1a.metin_ata(f"Dinlenen {B.sure(yd.dinlenen_sn)}" if yd and yd.dinlenen_sn else "Dinleniyor"); self.s1a.setStyleSheet(f"color:{T.YAZI2}; font-size:12px;")
        else:
            self.s1a.metin_ata(f"Bugün {B.kisa_sayi(bugun)} mesaj · {B.sayi(an_sayi)} an"); self.s1a.setStyleSheet(f"color:{T.YAZI2}; font-size:12px;")
        if not (canli and sessiz_dk >= 2) and dinliyor: self.s1a.setStyleSheet(f"color:{T.YAZI2}; font-size:12px;")
        if canli or an_sayi: self.an_cip.ayarla(f"Bugün {an_sayi} an", "sari"); self.an_cip.show()
        else: self.an_cip.hide()
        sa = yi.son_an if yi else None
        self.s2.show()
        if sa:
            gecen = (simdi - sa.zaman) if getattr(sa, "zaman", 0) else sa.sn_once
            self.s2.setText(f"Son an: #{sa.no:03d} · {B.goreli_sn(gecen)} · {B.kat(sa.puan)}"); self._son_an = (sa.tarih, sa.no); self.s2.setToolTip("Olay detayını aç")
        else:
            self.s2.setText("Henüz an yakalanmadı"); self._son_an = None; self.s2.setToolTip("")
