"""Yorum seçici (Oto Edit › "Ben seçeceğim"): iki liste (Önerilen / Bütün yorumlar), arama, tikle, [Karıştır], dolu ekran önizlemesi.
YorumSecici(parent, klasor).exec() -> Accepted ise `.sonuc = {"idler": [...], "tohum": int}` (ayrıca yorum_secimi.json'a yazılır).
Havuz okuma / otomatik seçim / gerçek önizleme iş parçacığında; çizim yerel (anında)."""
from __future__ import annotations

import os
import random

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from arayuz import depo_edit as E
from arayuz import depo_f2 as D
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler2 import Cip, DiyalogTaban, Dugme, dugme_kilitle, etiket
from arayuz.ortak.edit_bilesenler import Segment, Tik
from arayuz.ortak.ikon import piksel

OTOMATIK_ADET = 16


class OnizlemeTuvali(QWidget):
    """9:16 dolu ekran önizlemesi. Gerçek servis önizlemesi gelirse onu gösterir; yoksa seçilenleri rastgele yerleştirip kendi çizer."""
    def __init__(self, w=180):
        super().__init__()
        self.setFixedSize(w, int(w * 16 / 9))
        self._y: list[dict] = []
        self._tohum = 1
        self._gercek: QPixmap | None = None
        self.setAccessibleName("Dolu ekran önizlemesi")

    def ata(self, yorumlar, tohum):
        self._y, self._tohum, self._gercek = list(yorumlar), int(tohum), None
        self.update()

    def gercek(self, yol):
        pm = QPixmap(yol)
        if not pm.isNull():
            self._gercek = pm
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self.rect()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#05080B"))
        p.drawRoundedRect(r, 10, 10)
        if self._gercek is not None:
            p.drawPixmap(r, self._gercek.scaled(r.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
            return
        if not self._y:
            p.setPen(QColor(T.YAZI3))
            p.drawText(r.adjusted(14, 0, -14, 0), Qt.AlignCenter | Qt.TextWordWrap, "Yorum seçince ekranın nasıl dolacağı burada görünür.")
            return
        rnd = random.Random(self._tohum)
        f = QFont(T.SANS)
        f.setPixelSize(max(8, self.width() // 17))
        f.setBold(True)
        p.setFont(f)
        fm = QFontMetrics(f)
        sira = []
        while len(sira) < max(24, len(self._y) * 2):            # "ekran dolsun": seçilenler tekrar kullanılır
            ara = self._y[:]
            rnd.shuffle(ara)
            sira += ara
        for y in sira[:60]:
            ad, metin = y.get("nick", ""), y.get("metin", "")
            m = fm.elidedText(metin, Qt.ElideRight, int(self.width() * .7))
            w = fm.horizontalAdvance(ad + ": " + m) + 14
            h = fm.height() + 8
            x, yy = rnd.randint(0, max(1, self.width() - w)), rnd.randint(0, max(1, self.height() - h))
            p.save()
            p.translate(x + w / 2, yy + h / 2)
            p.rotate(rnd.choice([rnd.uniform(-16, 16)] * 3 + [rnd.uniform(-45, 45)]))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(20, 26, 32, 235))
            p.drawRoundedRect(QRectF(-w / 2, -h / 2, w, h), 6, 6)
            p.setPen(T.nick_rengi(y.get("renk")))
            p.drawText(QRectF(-w / 2 + 7, -h / 2, w, h), Qt.AlignVCenter | Qt.AlignLeft, ad + ":")
            p.setPen(QColor(T.YAZI))
            p.drawText(QRectF(-w / 2 + 7 + fm.horizontalAdvance(ad + ": "), -h / 2, w, h), Qt.AlignVCenter | Qt.AlignLeft, m)
            p.restore()


class _Satir(QFrame):
    degisti = Signal(str, bool)

    def __init__(self, y, secili):
        super().__init__()
        self.y = y
        self.setObjectName("YorumSatir")
        self.setFixedHeight(48)
        self.setCursor(Qt.PointingHandCursor)
        h = QHBoxLayout(self)
        h.setContentsMargins(10, 0, 10, 0)
        h.setSpacing(10)
        self.tik = Tik(secili, f"Yorumu seç: {y.get('metin', '')}")
        self.tik.toggled.connect(lambda a: (self._boya(a), self.degisti.emit(y["id"], a)))
        h.addWidget(self.tik)
        n = QLabel(str(y.get("nick", "")))
        n.setStyleSheet(f"color:{T.nick_rengi(y.get('renk')).name()}; font-weight:700; background:transparent;")
        n.setFixedWidth(96)
        n.setToolTip(str(y.get("nick", "")))
        h.addWidget(n)
        self.m = QLabel()
        self.m.setStyleSheet(f"color:{T.YAZI}; background:transparent;")
        self.m.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.m.setMinimumWidth(0)
        self._metin = str(y.get("metin", ""))
        self.m.setToolTip(self._metin)
        h.addWidget(self.m, 1)
        if int(y.get("sayi") or 1) > 1:
            c = Cip(f"×{y['sayi']}", "gri")
            c.setToolTip("Bu mesaj chat'te bu kadar kez yazıldı")
            h.addWidget(c)
        if y.get("komik"):
            c = Cip("komik", "sari")
            h.addWidget(c)
        self._boya(secili)

    def _boya(self, a):
        self.setStyleSheet(f"QFrame#YorumSatir {{ background:{T.SECILI_RGBA if a else T.KART}; border:1px solid {T.MARKA if a else T.CIZGI}; border-radius:{T.R_GIRIS}px; }}")

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.tik.toggle()
        super().mousePressEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.m.setText(QFontMetrics(self.m.font()).elidedText(self._metin, Qt.ElideRight, max(40, self.m.width())))


class YorumSecici(DiyalogTaban):
    def __init__(self, parent, klasor):
        ana = parent.window() if parent is not None else None
        gen = 940 if (ana is None or ana.width() >= 1100) else max(520, ana.width() - 90)
        super().__init__(parent, gen, "Ekrana düşecek yorumları seç")
        if ana is not None:
            self.kutu.setFixedHeight(max(420, min(720, ana.height() - 70)))
        self.klasor = str(klasor)
        self.sonuc = None
        self.havuz = {"onerilen": [], "hepsi": []}
        self.secili: list[str] = []
        self.tohum = int.from_bytes(os.urandom(3), "big")
        self._sekme = "onerilen"
        self._satirlar: dict[str, dict[str, _Satir]] = {"onerilen": {}, "hepsi": {}}
        self._kuruldu = {"onerilen": False, "hepsi": False}
        self._gercek_no = 0
        self.govde.setContentsMargins(20, 18, 20, 16)
        self.govde.setSpacing(10)
        self.govde.addWidget(etiket("Tikli yorumlar videonun son alanında ekrana rastgele düşer. İstediğin kadar seç; ekran dolana kadar tekrar kullanılır.", "kucuk", T.YAZI2, kelime=True))
        self.sekme = Segment([("onerilen", "Önerilen"), ("hepsi", "Bütün yorumlar")], "onerilen", "Liste")
        self.sekme.secildi.connect(self._sekme_sec)
        self.govde.addWidget(self.sekme)
        ara_s = QHBoxLayout()
        ara_s.setSpacing(8)
        self.ara = QLineEdit()
        self.ara.setPlaceholderText("Yorumlarda ara…")
        self.ara.setClearButtonEnabled(True)
        self.ara.setMinimumHeight(40)
        self.ara.setAccessibleName("Yorumlarda ara")
        self.ara.textChanged.connect(self._filtre)
        ara_s.addWidget(self.ara, 1)
        self.sayac = Cip("0 seçili", "marka")
        ara_s.addWidget(self.sayac)
        self.govde.addLayout(ara_s)
        orta = QHBoxLayout()
        orta.setSpacing(14)
        self.alan = QScrollArea()
        self.alan.setWidgetResizable(True)
        self.alan.setFrameShape(QFrame.NoFrame)
        self.alan.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.iw = QWidget()
        self.iw.setStyleSheet("background:transparent;")
        self.il = QVBoxLayout(self.iw)
        self.il.setContentsMargins(0, 0, 4, 0)
        self.il.setSpacing(6)
        self.bos = etiket("Yorumlar okunuyor…", "govde", T.YAZI2, kelime=True)
        self.il.addWidget(self.bos)
        self.il.addStretch(1)
        self.alan.setWidget(self.iw)
        orta.addWidget(self.alan, 1)
        sag = QVBoxLayout()
        sag.setSpacing(8)
        self.tuval = OnizlemeTuvali(170 if gen < 800 else 200)
        sag.addWidget(self.tuval, 0, Qt.AlignHCenter)
        sag.addWidget(etiket("Videoda böyle görünür (örnek yerleşim)", "kucuk", T.YAZI3, kelime=True))
        sag.addStretch(1)
        self.sag = QWidget()
        self.sag.setLayout(sag)
        self.sag.setFixedWidth(210 if gen >= 800 else 180)
        orta.addWidget(self.sag)
        self.govde.addLayout(orta, 1)
        self.mesaj = etiket("", "kucuk", T.UYARI, kelime=True)
        self.mesaj.hide()
        self.govde.addWidget(self.mesaj)
        alt = QHBoxLayout()
        alt.setSpacing(8)
        self.b_kar = dugme_kilitle(Dugme("Karıştır", "ikincil", "shuffle", 40, ipucu="Yeni bir otomatik seçim ve yeni yerleşim"))
        self.b_kar.clicked.connect(self._karistir)
        self.b_temiz = dugme_kilitle(Dugme("Hepsini bırak", "ikincil", "x", 40, ipucu="Bütün tikleri kaldır"))
        self.b_temiz.clicked.connect(self._temizle)
        self.b_iptal = dugme_kilitle(Dugme("Vazgeç", "ikincil", None, 40))
        self.b_iptal.clicked.connect(self.reject)
        self.b_tamam = dugme_kilitle(Dugme("Bunları kullan", "birincil", "check", 40))
        self.b_tamam.clicked.connect(self._tamam)
        self.b_tamam.setDefault(True)
        alt.addWidget(self.b_kar)
        alt.addWidget(self.b_temiz)
        alt.addStretch(1)
        alt.addWidget(self.b_iptal)
        alt.addWidget(self.b_tamam)
        self.govde.addLayout(alt)
        self._gt = QTimer(self)
        self._gt.setSingleShot(True)
        self._gt.setInterval(700)
        self._gt.timeout.connect(self._gercek_iste)
        self._sayac_yaz()
        D.arka(self._oku, ok=self._geldi, hata=self._hata)

    # ------------------------------------------------------------ veri
    def _oku(self):
        h = E.havuz(self.klasor)
        s = E.secim_oku(self.klasor)
        idler = list(s.get("idler") or [])
        if not idler:
            idler = E.otomatik_sec(self.klasor, OTOMATIK_ADET, None)
        return h, idler, s.get("tohum")

    def _geldi(self, r):
        h, idler, tohum = r
        self.havuz = {"onerilen": list(h.get("onerilen") or []), "hepsi": list(h.get("hepsi") or [])}
        var = {y["id"] for y in self.havuz["hepsi"]} | {y["id"] for y in self.havuz["onerilen"]}
        self.secili = [i for i in idler if i in var]
        if tohum is not None:
            self.tohum = int(tohum)
        self.bos.hide()
        self._kur(self._sekme)
        self._goster()
        self._sayac_yaz()
        self._onizle()

    def _hata(self, e):
        self.bos.setText("Yorumlar okunamadı. " + E.hata_metni(e) + " Kapatıp tekrar dene.")
        self.b_tamam.setEnabled(False)

    # ------------------------------------------------------------ liste
    def _kur(self, sek):
        if self._kuruldu[sek]:
            return
        self._kuruldu[sek] = True
        liste = self.havuz[sek]
        if not liste:
            self.bos.setText("Bu listede yorum yok." if sek == "onerilen" else "Bu olayın chat kaydında uygun yorum bulunamadı.")
            self.bos.show()
        for y in liste:
            s = _Satir(y, y["id"] in self.secili)
            s.degisti.connect(self._tik)
            self.il.insertWidget(self.il.count() - 1, s)
            self._satirlar[sek][y["id"]] = s

    def _goster(self):
        q = self.ara.text().strip().lower()
        for sek, d in self._satirlar.items():
            for i, s in d.items():
                s.setVisible(sek == self._sekme and (not q or q in s._metin.lower() or q in str(s.y.get("nick", "")).lower()))
        self.bos.setVisible(not self.havuz[self._sekme] or (bool(q) and not any(s.isVisible() for s in self._satirlar[self._sekme].values())))
        if q and self.havuz[self._sekme]:
            self.bos.setText("Aramana uyan yorum yok.")

    def _sekme_sec(self, k):
        self._sekme = k
        self._kur(k)
        self._goster()

    def _filtre(self, *_):
        self._goster()

    def _tik(self, id_, a):
        if a and id_ not in self.secili:
            self.secili.append(id_)
        elif not a and id_ in self.secili:
            self.secili.remove(id_)
        for d in self._satirlar.values():            # öbür listede aynı yorum varsa tiki eşle
            s = d.get(id_)
            if s is not None and s.tik.isChecked() != a:
                s.tik.blockSignals(True)
                s.tik.setChecked(a)
                s.tik.blockSignals(False)
                s.tik._ikon(a)
                s._boya(a)
        self._sayac_yaz()
        self._onizle()

    def _esle(self):
        for d in self._satirlar.values():
            for i, s in d.items():
                a = i in self.secili
                s.tik.blockSignals(True)
                s.tik.setChecked(a)
                s.tik.blockSignals(False)
                s.tik._ikon(a)
                s._boya(a)

    def _sayac_yaz(self):
        n = len(self.secili)
        self.sayac.yazi.setText(f"{n} seçili")
        self.b_tamam.setEnabled(n > 0 and bool(self.havuz["hepsi"] or self.havuz["onerilen"]))
        self.b_tamam.setToolTip("" if n else "En az bir yorum seç.")

    # ------------------------------------------------------------ eylemler
    def _temizle(self):
        self.secili = []
        self._esle()
        self._sayac_yaz()
        self._onizle()

    def _karistir(self):
        self.tohum = int.from_bytes(os.urandom(3), "big")
        self.b_kar.setEnabled(False)

        def ok(idler):
            self.b_kar.setEnabled(True)
            self.secili = list(idler)
            self._esle()
            self._sayac_yaz()
            self._onizle()

        def hata(e):
            self.b_kar.setEnabled(True)
            self.mesaj.setText(E.hata_metni(e))
            self.mesaj.show()
        D.arka(E.otomatik_sec, self.klasor, OTOMATIK_ADET, self.tohum, ok=ok, hata=hata)

    def _secili_yorumlar(self):
        ara = {y["id"]: y for y in self.havuz["hepsi"] + self.havuz["onerilen"]}
        return [ara[i] for i in self.secili if i in ara]

    def _onizle(self):
        self.tuval.ata(self._secili_yorumlar(), self.tohum)
        self._gercek_no += 1
        if self.secili and not E.taklit_mi():
            self._gt.start()

    def _gercek_iste(self):
        no, idler, tohum = self._gercek_no, list(self.secili), self.tohum

        def ok(yol):
            if yol and no == self._gercek_no:
                self.tuval.gercek(yol)
        D.arka(E.gercek_onizleme, self.klasor, idler, tohum, ok=ok, hata=lambda e: None)

    def _tamam(self):
        if not self.secili:
            return
        self.b_tamam.setEnabled(False)
        idler, tohum = list(self.secili), self.tohum

        def ok(_):
            self.sonuc = {"idler": idler, "tohum": tohum}
            self.accept()

        def hata(e):
            self.b_tamam.setEnabled(True)
            self.mesaj.setText("Seçim kaydedilemedi: " + E.hata_metni(e))
            self.mesaj.show()
        D.arka(lambda: E.secim_yaz(self.klasor, mod="secim", idler=idler, tohum=tohum), ok=ok, hata=hata)
