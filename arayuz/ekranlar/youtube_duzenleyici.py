"""Yükleme düzenleyici (tasarım v3.3): başlık (≤60), açıklama + canlı denetim, etiketler, küçük resim, gizlilik (varsayılan Gizli).
Hiçbir yerde "Yayınla" yoktur; [Kuyruğa ekle] yalnız kuyruğa koyar. Yükleme YouTube ekranındaki [Yükle] ile, kullanıcı isteyince başlar.

YuklemeDuzenleyici(parent, video=<yol>, olay_klasoru=None, is_=None).exec() -> Accepted ise `.sonuc` = {"is": kuyruk işi, "mesaj": toast metni}."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton, QRadioButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from arayuz import depo_f2 as D
from arayuz import depo_youtube as Y
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import AkisDuzeni, Cip, DiyalogTaban, Dugme, Onay, dugme_kilitle, etiket
from arayuz.ortak.ikon import piksel

BASLIK_EN_COK = 60
ETIKET_EN_COK = 12
GIZLILIKLER = [("private", "Gizli", "Yalnız sen görürsün."), ("unlisted", "Listelenmemiş", "Linki olan görür."), ("public", "Herkese açık", "Herkes görür.")]


def _alan_qss():
    return (f"QLineEdit, QPlainTextEdit {{ background:{T.ZEMIN}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_GIRIS}px; "
            f"color:{T.YAZI}; padding:8px 12px; selection-background-color:{T.MARKA}; }}"
            f"QLineEdit:focus, QPlainTextEdit:focus {{ border:2px solid {T.SARI}; }}")


class _Kare(QPushButton):
    """Küçük resim adayı."""
    def __init__(self, yol, sn):
        super().__init__()
        self.yol = yol
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        from arayuz.ortak import kucuk_resim as KR
        pm = KR.pixmap(yol, 120, 68, kapla=False) or QPixmap()
        self.setIcon(QIcon(pm)) if not pm.isNull() else None
        self.setIconSize(QSize(120, 68) if pm.isNull() or pm.width() >= pm.height() else QSize(40, 68))
        self.setFixedSize(132, 80)
        self.setToolTip(f"Kesitin {int(sn)}. saniyesi")
        self.setAccessibleName(f"Küçük resim adayı, {int(sn)}. saniye")
        self.setStyleSheet(f"QPushButton {{ background:{T.ZEMIN}; border:2px solid {T.CIZGI}; border-radius:8px; }}"
                           f"QPushButton:checked {{ border:2px solid {T.SARI}; }} QPushButton:focus {{ border:2px solid {T.SARI}; }}")


class YuklemeDuzenleyici(DiyalogTaban):
    def __init__(self, parent, video="", olay_klasoru=None, is_=None):
        super().__init__(parent, 580, "Yüklemeyi düzenle" if is_ else "Yükleme hazırla")
        self.is_ = is_
        self.video = str(is_["video"] if is_ else video)
        self.olay_klasoru = olay_klasoru
        self.sonuc = None
        self._etiketler: list[str] = list(is_["etiketler"]) if is_ else []
        self._kalip = None
        self._elle = bool(is_)                  # kullanıcı bir şey yazdı mı (öneri üzerine yazarken sorulur)
        self._kucuk = (is_ or {}).get("kucuk_resim") or ""
        self._oneriler: list[dict] = []
        self._gizlilik = (is_ or {}).get("gizlilik") or "private"
        self._kapali = False
        ana = parent.window() if parent is not None else None
        yuk = max(380, min(760, (ana.height() if ana else 700) - 90))
        # kaydırılabilir gövde
        kaydir = QScrollArea()
        kaydir.setWidgetResizable(True)
        kaydir.setFrameShape(QFrame.NoFrame)
        kaydir.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        kaydir.setStyleSheet("QScrollArea { background:transparent; border:none; } QScrollArea > QWidget > QWidget { background:transparent; }")
        kaydir.setFixedHeight(yuk - 120)
        ic = QWidget()
        ic.setStyleSheet("background:transparent;")
        v = QVBoxLayout(ic)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(10)
        kaydir.setWidget(ic)
        self.govde.addWidget(kaydir)
        self._kur(v)
        self.d_vazgec, self.d_ekle = self.butonlar("Vazgeç", "Kaydet" if is_ else "Kuyruğa ekle")
        self.d_ekle.clicked.disconnect()
        self.d_ekle.clicked.connect(lambda: self._kaydet("kuyruk"))
        self.d_taslak = dugme_kilitle(Dugme("Taslağı kaydet", "ikincil", None, 40))
        self.d_taslak.clicked.connect(lambda: self._kaydet("taslak"))
        satir = self.govde.itemAt(self.govde.count() - 1).layout()
        satir.insertWidget(satir.indexOf(self.d_ekle), self.d_taslak)
        self.uyari_et = QLabel("")
        self.uyari_et.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.UYARI}; background:transparent;")
        satir.insertWidget(0, self.uyari_et)
        self._den_t = QTimer(self)
        self._den_t.setSingleShot(True)
        self._den_t.setInterval(450)
        self._den_t.timeout.connect(self._denetle)
        self._sayac_yaz()
        self._denetle()
        QTimer.singleShot(50, self._kareleri_getir)
        if not is_ or not (is_.get("baslik") or "").strip():
            QTimer.singleShot(120, lambda: self._oner(otomatik=True))

    # ------------------------------------------------------------ kurulum
    def _kur(self, v):
        yol = Path(self.video)
        v.addWidget(etiket(f"Video: {yol.name}", "kucuk", T.YAZI2))
        # başlık
        bs = QHBoxLayout()
        bs.addWidget(etiket("Başlık", "govde_k"))
        bs.addStretch()
        self.sayac = QLabel("")
        bs.addWidget(self.sayac)
        v.addLayout(bs)
        br = QHBoxLayout()
        br.setSpacing(8)
        self.baslik = QLineEdit(self.is_["baslik"] if self.is_ else "")
        self.baslik.setStyleSheet(_alan_qss())
        self.baslik.setFixedHeight(40)
        self.baslik.setAccessibleName("Başlık")
        self.baslik.textEdited.connect(self._yazildi)
        br.addWidget(self.baslik, 1)
        self.b_oner = dugme_kilitle(Dugme("Yeni öneri", "ikincil", "sparkles", 40))
        self.b_oner.clicked.connect(lambda: self._oner())
        br.addWidget(self.b_oner)
        v.addLayout(br)
        self.baslik_uyari = QLabel("")
        self.baslik_uyari.setWordWrap(True)
        v.addWidget(self.baslik_uyari)
        # öneri sekmeleri
        self.oneri_satir = QWidget()
        self.oneri_lay = QHBoxLayout(self.oneri_satir)
        self.oneri_lay.setContentsMargins(0, 0, 0, 0)
        self.oneri_lay.setSpacing(6)
        self.oneri_durum = QLabel("")
        self.oneri_durum.setWordWrap(True)
        self.oneri_durum.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        v.addWidget(self.oneri_durum)
        v.addWidget(self.oneri_satir)
        self.oneri_satir.hide()
        # açıklama
        v.addWidget(etiket("Açıklama", "govde_k"))
        self.aciklama = QPlainTextEdit(self.is_["aciklama"] if self.is_ else "")
        self.aciklama.setStyleSheet(_alan_qss())
        self.aciklama.setFixedHeight(8 * 22 + 20)
        self.aciklama.setAccessibleName("Açıklama")
        self.aciklama.textChanged.connect(self._yazildi)
        v.addWidget(self.aciklama)
        self.denetim = QVBoxLayout()
        self.denetim.setSpacing(4)
        v.addLayout(self.denetim)
        self.ovgu_ac = QPushButton("Teşekkür ve bağlantılar ▾")
        self.ovgu_ac.setCheckable(True)
        self.ovgu_ac.setCursor(Qt.PointingHandCursor)
        self.ovgu_ac.setStyleSheet(f"QPushButton {{ border:none; background:transparent; color:{T.BILGI}; font-size:12px; font-weight:600; text-align:left; }}"
                                   f"QPushButton:hover {{ text-decoration:underline; background:transparent; }}")
        self.ovgu_ac.toggled.connect(lambda a: (self.ovgu_et.setVisible(a), self.ovgu_ac.setText("Teşekkür ve bağlantılar " + ("▴" if a else "▾"))))
        self.ovgu_et = QLabel("Öneri üretilince yayıncıyı öven cümle ve hesap bağlantıları açıklamaya kendiliğinden eklenir; her videoda farklı bir şablon seçilir.")
        self.ovgu_et.setWordWrap(True)
        self.ovgu_et.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        self.ovgu_et.hide()
        v.addWidget(self.ovgu_ac, 0, Qt.AlignLeft)
        v.addWidget(self.ovgu_et)
        # etiketler
        eb = QHBoxLayout()
        eb.addWidget(etiket("Etiketler", "govde_k"))
        eb.addStretch()
        self.etiket_say = QLabel("")
        self.etiket_say.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        eb.addWidget(self.etiket_say)
        v.addLayout(eb)
        self.cip_yer = QWidget()
        self.cip_lay = AkisDuzeni(self.cip_yer, 6, 6)
        v.addWidget(self.cip_yer)
        self.etiket_giris = QLineEdit()
        self.etiket_giris.setPlaceholderText("Etiket yaz, Enter'a bas")
        self.etiket_giris.setStyleSheet(_alan_qss())
        self.etiket_giris.setFixedHeight(36)
        self.etiket_giris.setAccessibleName("Etiket ekle")
        self.etiket_giris.returnPressed.connect(self._etiket_ekle)
        v.addWidget(self.etiket_giris)
        self._etiketleri_yaz()
        # küçük resim
        v.addWidget(etiket("Küçük resim", "govde_k"))
        self.kare_yer = QWidget()
        self.kare_lay = AkisDuzeni(self.kare_yer, 8, 8)
        v.addWidget(self.kare_yer)
        self.kare_not = QLabel("Otomatik: kesit ortasından kare. Kareler hazırlanıyor…")
        self.kare_not.setWordWrap(True)
        self.kare_not.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI2}; background:transparent;")
        v.addWidget(self.kare_not)
        self.b_dosya = dugme_kilitle(Dugme("Dosya seç…", "ikincil", "image", 36))
        self.b_dosya.clicked.connect(self._dosya_sec)
        v.addWidget(self.b_dosya, 0, Qt.AlignLeft)
        self._kareler: list[_Kare] = []
        # gizlilik
        v.addWidget(etiket("Gizlilik", "govde_k"))
        self._radyolar = {}
        gr = QHBoxLayout()
        gr.setSpacing(16)
        for kod, ad, ip in GIZLILIKLER:
            r = QRadioButton(ad)
            r.setToolTip(ip)
            r.setChecked(kod == self._gizlilik)
            r.setStyleSheet(f"QRadioButton {{ color:{T.YAZI}; spacing:8px; }} QRadioButton:focus {{ color:{T.SARI}; }}")
            r.toggled.connect(lambda a, k=kod: a and self._gizlilik_sec(k))
            self._radyolar[kod] = r
            gr.addWidget(r)
        gr.addStretch()
        v.addLayout(gr)
        self.gizlilik_not = QLabel("Bu seçimle video yüklendiğinde başkaları görebilir.")
        self.gizlilik_not.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.UYARI}; background:transparent;")
        v.addWidget(self.gizlilik_not)
        self.gizlilik_not.setVisible(self._gizlilik != "private")
        v.addWidget(etiket("Düzenleyici hiçbir şeyi yayınlamaz: yalnız taslak hazırlar. Yüklemek için YouTube sekmesinde 'Yükle'ye basmalısın.", "kucuk", T.YAZI2, kelime=True))

    # ------------------------------------------------------------ yardımcılar
    def _yazildi(self, *_):
        self._elle = True
        self._sayac_yaz()
        self._den_t.start()

    def _sayac_yaz(self):
        n = len(self.baslik.text())
        renk = T.HATA_YAZI if n > BASLIK_EN_COK else (T.UYARI if n >= 55 else T.YAZI2)
        self.sayac.setText(f"{n} / {BASLIK_EN_COK}")
        self.sayac.setStyleSheet(f"{T.tip_qss('kucuk')} color:{renk}; background:transparent;")
        m = ""
        if n > BASLIK_EN_COK:
            m = f"Başlık en fazla {BASLIK_EN_COK} karakter olmalı."
        elif n >= 8 and self.baslik.text() == self.baslik.text().upper() and any(c.isalpha() for c in self.baslik.text()):
            m = "Başlığın tamamı büyük harf; küçük harfle yazmak daha doğal görünür."
        self.baslik_uyari.setText(m)
        self.baslik_uyari.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.HATA_YAZI if n > BASLIK_EN_COK else T.UYARI}; background:transparent;")
        self.baslik_uyari.setVisible(bool(m))

    def _denetle(self):
        b, a, e = self.baslik.text(), self.aciklama.toPlainText(), list(self._etiketler)

        def ok(uyarilar):
            if self._kapali:
                return
            while self.denetim.count():
                w = self.denetim.takeAt(0).widget()
                if w:
                    w.setParent(None)
                    w.deleteLater()
            for u in uyarilar:
                satir = QWidget()
                h = QHBoxLayout(satir)
                h.setContentsMargins(0, 0, 0, 0)
                h.setSpacing(8)
                ik = QLabel()
                ik.setPixmap(piksel("alert-triangle", 14, T.UYARI))
                ik.setFixedSize(14, 14)
                t = QLabel(str(u))
                t.setWordWrap(True)
                t.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.UYARI}; background:transparent;")
                h.addWidget(ik, 0, Qt.AlignTop)
                h.addWidget(t, 1)
                self.denetim.addWidget(satir)
            n = len(uyarilar)
            self.uyari_et.setText(f"{n} uyarı var" if n else "")
        D.arka(Y.denetle, b, a, e, ok=ok, hata=lambda e_: None)

    def _etiketleri_yaz(self):
        while self.cip_lay.count():
            it = self.cip_lay.takeAt(0)
            if it.widget():
                it.widget().setParent(None)
                it.widget().deleteLater()
        for e in self._etiketler:
            c = Cip(e if len(e) <= 24 else e[:23] + "…", "notr", kapat=True)
            c.setToolTip(f"{e} — kaldırmak için tıkla")
            c.tiklandi.connect(lambda e=e: self._etiket_sil(e))
            self.cip_lay.addWidget(c)
        self.cip_lay.invalidate()
        self.etiket_say.setText(f"{len(self._etiketler)} / {ETIKET_EN_COK}")

    def _etiket_ekle(self):
        t = self.etiket_giris.text().strip().lstrip("#")
        self.etiket_giris.clear()
        if not t or t.lower() in [x.lower() for x in self._etiketler]:
            return
        if len(self._etiketler) >= ETIKET_EN_COK:
            self.uyari_et.setText(f"En fazla {ETIKET_EN_COK} etiket eklenebilir.")
            return
        self._etiketler.append(t)
        self._elle = True
        self._etiketleri_yaz()
        self._den_t.start()

    def _etiket_sil(self, e):
        if e in self._etiketler:
            self._etiketler.remove(e)
        self._etiketleri_yaz()
        self._den_t.start()

    def _gizlilik_sec(self, k):
        self._gizlilik = k
        self.gizlilik_not.setVisible(k != "private")

    # ------------------------------------------------------------ küçük resim
    def _kareleri_getir(self):
        if not Path(self.video).is_file():
            self.kare_not.setText("Video dosyası bulunamadı; küçük resim seçilemiyor. Otomatik kare kullanılır.")
            return

        def ok(liste):
            if self._kapali:
                return
            if not liste:
                self.kare_not.setText("Otomatik: kesit ortasından kare. Kare önerisi çıkarılamadı.")
                return
            self.kare_not.setText("Seçmezsen otomatik: kesit ortasından kare." if not self._kucuk else "Seçili küçük resim kullanılacak.")
            for a in liste:
                k = _Kare(a["yol"], a.get("sn", 0))
                k.setChecked(a["yol"] == self._kucuk)
                k.clicked.connect(lambda _=False, kk=k: self._kare_sec(kk))
                self._kareler.append(k)
                self.kare_lay.addWidget(k)
            self.kare_lay.invalidate()
        D.arka(Y.kucuk_resim_adaylari, self.video, ok=ok, hata=lambda e: self.kare_not.setText(
            "Küçük resim kareleri çıkarılamadı. Otomatik kare kullanılır ya da dosya seçebilirsin."))

    def _kare_sec(self, k):
        for x in self._kareler:
            x.setChecked(x is k and k.isChecked())
        self._kucuk = k.yol if k.isChecked() else ""
        self.kare_not.setText("Seçili küçük resim kullanılacak." if self._kucuk else "Seçmezsen otomatik: kesit ortasından kare.")

    def _dosya_sec(self):
        yol, _ = QFileDialog.getOpenFileName(self, "Küçük resim seç", str(Path.home()), "Resim (*.jpg *.jpeg *.png)")
        if not yol:
            return

        def ok(r):
            if r.get("ok"):
                self._kucuk = r["yol"]
                for x in self._kareler:
                    x.setChecked(False)
                self.kare_not.setText("Dosyan 1280x720'ye getirildi ve kullanılacak.")
            else:
                self.kare_not.setText(r.get("neden") or "Bu dosya kullanılamadı. En çok 2 MB'lık JPG ya da PNG seç.")
        D.arka(Y.kucuk_resim_dosyasi, yol, ok=ok, hata=lambda e: self.kare_not.setText(D.hata_metni(e)))

    # ------------------------------------------------------------ öneri
    def _oner(self, otomatik=False):
        if not otomatik and self._elle and (self.baslik.text().strip() or self.aciklama.toPlainText().strip()):
            if not Onay.sor(self, "Elle yazdıklarının üzerine yazılsın mı?", "Yeni öneri başlığı, açıklamayı ve etiketleri değiştirir.", "Hayır", "Evet"):
                return
        self.b_oner.setEnabled(False)
        self.oneri_durum.setText("Öneri hazırlanıyor… (yerel yapay zekâ, birkaç sn)")
        self.oneri_durum.show()

        def ok(t):
            if self._kapali:
                return
            self.b_oner.setEnabled(True)
            self._oneriler = [t]
            self._kalip = t.get("kalip")
            bas = list(t.get("basliklar") or [t.get("baslik") or ""])
            self._oneri_goster(t, bas)
            kaynak = t.get("kaynak")
            self.oneri_durum.setText("" if kaynak in ("llm", "karma") else "Yapay zekâ kapalı; hazır şablondan sade bir öneri getirildi.")
            self.oneri_durum.setVisible(bool(self.oneri_durum.text()))
        D.arka(Y.taslak_uret, self.olay_klasoru, ok=ok, hata=lambda e: (self.b_oner.setEnabled(True), self.oneri_durum.setText(
            "Öneri üretilemedi. Elle yazabilirsin."), self.oneri_durum.show()))

    def _oneri_goster(self, t, basliklar):
        while self.oneri_lay.count():
            w = self.oneri_lay.takeAt(0).widget()
            if w:
                w.setParent(None)
                w.deleteLater()
        self._basliklar = [b for b in basliklar if b]
        for i, b in enumerate(self._basliklar[:3]):
            d = Dugme(f"Öneri {i + 1}", "ikincil", None, 32)
            d.setToolTip(b)
            d.clicked.connect(lambda _=False, i=i: self._oneri_sec(i, t))
            self.oneri_lay.addWidget(dugme_kilitle(d))
        self.oneri_lay.addStretch()
        self.oneri_satir.setVisible(len(self._basliklar) > 1)
        self._oneri_sec(0, t, ilk=True)
        self.aciklama.setPlainText(t.get("aciklama") or "")
        self._etiketler = list(t.get("etiketler") or [])[:ETIKET_EN_COK]
        self._etiketleri_yaz()
        self._elle = False
        self._den_t.start()

    def _oneri_sec(self, i, t, ilk=False):
        if i < len(self._basliklar):
            self.baslik.setText(self._basliklar[i])
            self._sayac_yaz()
            if not ilk:
                self._den_t.start()

    # ------------------------------------------------------------ kaydet
    def _kaydet(self, tur):
        b = self.baslik.text().strip()
        if not b:
            self.uyari_et.setText("Başlık boş olamaz.")
            self.baslik.setFocus()
            return
        if len(b) > BASLIK_EN_COK:
            self.uyari_et.setText(f"Başlık en fazla {BASLIK_EN_COK} karakter olmalı.")
            self.baslik.setFocus()
            return
        if self._gizlilik != "private":
            ad = dict((k, a) for k, a, _ in GIZLILIKLER)[self._gizlilik]
            if not Onay.sor(self, "Bu video herkese açık olacak" if self._gizlilik == "public" else "Bu video listelenmemiş olacak",
                            f"Yükleme bittiğinde video YouTube'da {ad} olarak görünür. Emin misin?", "Gizli bırak", f"Evet, {ad} olsun", tehlikeli=False):
                self._radyolar["private"].setChecked(True)
                return
        a, e, kr = self.aciklama.toPlainText(), list(self._etiketler), (self._kucuk or None)
        onay = self._gizlilik != "private"
        self.d_ekle.setEnabled(False)
        self.d_taslak.setEnabled(False)

        def is_():
            if self.is_:
                Y.is_guncelle(self.is_["id"], baslik=b, aciklama=a, etiketler=e, kucuk_resim=kr)
                r = Y.gizlilik_ayarla(self.is_["id"], self._gizlilik, kullanici_secti=True) or Y.yt().kuyruk.getir(self.is_["id"])
                return r
            return Y.is_ekle(self.video, b, a, e, kr, self._gizlilik, onay, self._kalip)

        def ok(r):
            self.sonuc = {"is": r, "mesaj": "Taslak kaydedildi." if tur == "taslak" else "Kuyruğa eklendi. Yüklemek için 'Yükle'ye bas."}
            self._kapali = True
            self.accept()

        def hata(ex):
            self.d_ekle.setEnabled(True)
            self.d_taslak.setEnabled(True)
            self.uyari_et.setText(D.hata_metni(ex))
        D.arka(is_, ok=ok, hata=hata)

    def done(self, r):
        self._kapali = True
        super().done(r)
