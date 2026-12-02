"""YouTube kesit kutusu: olay klasörlerinden kesitleri listeler, metadata'yı saklar ve OAuth ile yükler."""
from __future__ import annotations

import time
import shutil
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal, QDate, QUrl
from PySide6.QtGui import QPixmap
from PySide6.QtGui import QDesktopServices
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDateEdit, QDateTimeEdit, QDialog, QFileDialog, QFrame,
                               QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QScrollArea,
                               QSlider, QTabWidget, QToolButton, QVBoxLayout, QWidget)

from olayani import youtube as YT
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler import Dugme, etiket
from arayuz.ortak.bilesenler2 import Onay, ikon_dugme
from arayuz.ortak.calisanlar import arka_plan, hata_metni


_GORUNURLUK = (("Gizli", "private"), ("Liste dışı", "unlisted"), ("Herkese açık", "public"))


class VideoOynatici(QDialog):
    def __init__(self, yol, baslik, parent=None):
        super().__init__(parent)
        self.setWindowTitle(baslik); self.resize(980, 640)
        self.player = QMediaPlayer(self); self.audio = QAudioOutput(self); self.player.setAudioOutput(self.audio)
        self.video = QVideoWidget(self); self.player.setVideoOutput(self.video)
        root = QVBoxLayout(self); root.setContentsMargins(10, 10, 10, 10); root.setSpacing(8)
        root.addWidget(self.video, 1)
        self.hata = etiket("", "kucuk", T.HATA_YAZI); root.addWidget(self.hata); self.hata.hide()
        bar = QHBoxLayout(); self.play = Dugme("Duraklat", "ikincil", "pause", 34); bar.addWidget(self.play)
        self.seek = QSlider(Qt.Horizontal); self.seek.setRange(0, 0); bar.addWidget(self.seek, 1)
        self.sure = etiket("00:00 / 00:00", "kucuk", T.YAZI2); bar.addWidget(self.sure)
        self.full = Dugme("Tam ekran", "ikincil", "maximize", 34); bar.addWidget(self.full); root.addLayout(bar)
        self.play.clicked.connect(self._oynat_duraklat); self.full.clicked.connect(self._tam_ekran)
        self.seek.sliderMoved.connect(self.player.setPosition)
        self.player.durationChanged.connect(lambda ms: self.seek.setRange(0, ms))
        self.player.positionChanged.connect(self._konum)
        self.player.playbackStateChanged.connect(self._durum)
        self.player.errorOccurred.connect(lambda _e, mesaj: (self.hata.setText(mesaj or "Video oynatılamadı."), self.hata.show()))
        self.player.setSource(QUrl.fromLocalFile(str(Path(yol).resolve())))
        self.player.play()

    @staticmethod
    def _zaman(ms):
        s = max(0, int(ms // 1000)); return f"{s // 60:02d}:{s % 60:02d}"

    def _konum(self, ms):
        if not self.seek.isSliderDown(): self.seek.setValue(ms)
        self.sure.setText(f"{self._zaman(ms)} / {self._zaman(self.player.duration())}")

    def _durum(self, state):
        oynuyor = state == QMediaPlayer.PlaybackState.PlayingState
        self.play.setText("Duraklat" if oynuyor else "Oynat")
        self.play.ikon_ata("pause" if oynuyor else "play")

    def _oynat_duraklat(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState: self.player.pause()
        else: self.player.play()

    def _tam_ekran(self):
        if self.isFullScreen(): self.showNormal(); self.full.metin_ata("Tam ekran"); self.full.ikon_ata("maximize")
        else: self.showFullScreen(); self.full.metin_ata("Pencereye dön"); self.full.ikon_ata("minimize")

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape and self.isFullScreen(): self._tam_ekran(); return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        self.player.stop(); super().closeEvent(event)


class KesitSatiri(QFrame):
    degisti = Signal()
    yukle_istendi = Signal(object)
    kapak_istendi = Signal(object)
    oynat_istendi = Signal(object)
    sil_istendi = Signal(object)

    def __init__(self, olay, depo, parent=None):
        super().__init__(parent); self.olay = olay; self.depo = depo; self._hazir = False
        self.setObjectName("YouTubeKesitKart"); self.setStyleSheet(f"QFrame#YouTubeKesitKart{{background:{T.KART}; border:1px solid {T.CIZGI}; border-radius:{T.R_KART}px;}}")
        self.meta = YT.metadata_oku(olay); self.kesit = Path(olay.klasor_yolu) / "kesit.mp4"; self._bagli = False
        self.kapak = Path(self.meta.get("thumbnail") or (Path(olay.klasor_yolu) / "kapak.jpg"))
        root = QHBoxLayout(self); root.setContentsMargins(14, 14, 14, 14); root.setSpacing(14)
        self.poster = QLabel(); self.poster.setFixedSize(78, 138); self.poster.setAlignment(Qt.AlignCenter); self.poster.setStyleSheet(f"background:{T.YUKSELTILMIS}; border-radius:8px;")
        self._poster_yaz(); root.addWidget(self.poster, 0, Qt.AlignTop)
        body = QVBoxLayout(); body.setSpacing(8); root.addLayout(body, 1)
        head = QHBoxLayout(); self.baslik_olay = etiket(f"#{olay.no:03}  ·  {olay.yayinci}  ·  {olay.tarih} {olay.saat[:5]}", "baslik2"); head.addWidget(self.baslik_olay, 1)
        self.durum = etiket("", "kucuk", T.YAZI2); head.addWidget(self.durum); body.addLayout(head)
        self.title = QLineEdit(self.meta.get("title", "")); self.title.setMaxLength(100); self.title.setPlaceholderText("YouTube başlığı (en fazla 100 karakter)")
        body.addWidget(self.title)
        self.description = QPlainTextEdit(); self.description.setPlainText(self.meta.get("description", "")); self.description.setPlaceholderText("Açıklama")
        self.description.setFixedHeight(76); body.addWidget(self.description)
        self.details_button = QToolButton(); self.details_button.setText("▸  Ek video ayrıntıları"); self.details_button.setCheckable(True); self.details_button.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.details = QWidget(); dg = QGridLayout(self.details); dg.setContentsMargins(0, 4, 0, 2); dg.setHorizontalSpacing(10); dg.setVerticalSpacing(7)
        self.tags = QLineEdit(", ".join(self.meta.get("tags", []))); self.tags.setPlaceholderText("Etiketler, virgülle ayır")
        self.category = QComboBox()
        for name, value in (("Kişiler ve Bloglar", "22"), ("Oyun", "20"), ("Eğlence", "24"), ("Film ve Animasyon", "1"), ("Eğitim", "27"), ("Bilim ve Teknoloji", "28"), ("Müzik", "10"), ("Spor", "17")):
            self.category.addItem(name, value)
        self.category.setCurrentIndex(max(0, self.category.findData(str(self.meta.get("category_id", "22")))))
        self.language = QLineEdit(self.meta.get("language", "tr")); self.language.setPlaceholderText("Dil kodu, ör. tr")
        self.license = QComboBox(); self.license.addItem("YouTube lisansı", "youtube"); self.license.addItem("Creative Commons", "creativeCommon")
        self.license.setCurrentIndex(max(0, self.license.findData(self.meta.get("license", "youtube"))))
        self.audience = QComboBox(); self.audience.addItem("Çocuklara özel değil", False); self.audience.addItem("Çocuklara özel", True)
        self.audience.setCurrentIndex(1 if self.meta.get("made_for_kids", False) else 0)
        self.synthetic = QCheckBox("Gerçekçi değiştirilmiş/sentetik içerik"); self.synthetic.setChecked(bool(self.meta.get("synthetic_media", False)))
        self.embed = QCheckBox("Harici sitelerde oynatmaya izin ver"); self.embed.setChecked(bool(self.meta.get("embeddable", True)))
        self.schedule = QCheckBox("Yayın zamanı planla"); self.schedule.setChecked(bool(self.meta.get("publish_at")))
        self.publish_at = QDateTimeEdit(); self.publish_at.setCalendarPopup(True); self.publish_at.setDisplayFormat("dd.MM.yyyy HH:mm")
        from PySide6.QtCore import QDateTime
        self.publish_at.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        if self.meta.get("publish_at"):
            dt = QDateTime.fromString(str(self.meta["publish_at"]), Qt.ISODate); self.publish_at.setDateTime(dt.toLocalTime() if dt.isValid() else self.publish_at.dateTime())
        self.publish_at.setEnabled(self.schedule.isChecked())
        self.schedule.toggled.connect(lambda on: self.visibility.setCurrentIndex(max(0, self.visibility.findData("private"))) if on else None)
        dg.addWidget(etiket("Etiketler", "kucuk", T.YAZI2), 0, 0); dg.addWidget(self.tags, 0, 1)
        dg.addWidget(etiket("Kategori", "kucuk", T.YAZI2), 0, 2); dg.addWidget(self.category, 0, 3)
        dg.addWidget(etiket("Dil", "kucuk", T.YAZI2), 1, 0); dg.addWidget(self.language, 1, 1)
        dg.addWidget(etiket("Lisans", "kucuk", T.YAZI2), 1, 2); dg.addWidget(self.license, 1, 3)
        dg.addWidget(etiket("Kitle", "kucuk", T.YAZI2), 2, 0); dg.addWidget(self.audience, 2, 1)
        dg.addWidget(self.synthetic, 2, 2, 1, 2); dg.addWidget(self.embed, 3, 0, 1, 2)
        dg.addWidget(self.schedule, 3, 2); dg.addWidget(self.publish_at, 3, 3)
        self.details.setVisible(False); self.details_button.toggled.connect(lambda on: (self.details.setVisible(on), self.details_button.setText("▾  Ek video ayrıntıları" if on else "▸  Ek video ayrıntıları")))
        self.schedule.toggled.connect(self.publish_at.setEnabled)
        body.addWidget(self.details_button); body.addWidget(self.details)
        for w in (self.tags, self.category, self.language, self.license, self.audience, self.synthetic, self.embed, self.schedule, self.publish_at):
            if hasattr(w, "textChanged"): w.textChanged.connect(self.degisti.emit)
            elif hasattr(w, "currentIndexChanged"): w.currentIndexChanged.connect(self.degisti.emit)
            elif hasattr(w, "toggled"): w.toggled.connect(self.degisti.emit)
        self.publish_at.dateTimeChanged.connect(self.degisti.emit)
        tools = QHBoxLayout(); tools.setSpacing(8)
        self.visibility = QComboBox()
        for label, value in _GORUNURLUK: self.visibility.addItem(label, value)
        ix = self.visibility.findData(self.meta.get("privacy", "private")); self.visibility.setCurrentIndex(max(0, ix)); self.visibility.setFixedWidth(150)
        self.visibility.currentIndexChanged.connect(lambda *_: self.visibility.setCurrentIndex(max(0, self.visibility.findData("private"))) if self.schedule.isChecked() else None)
        tools.addWidget(etiket("Görünürlük", "kucuk", T.YAZI2)); tools.addWidget(self.visibility)
        self.cover_button = Dugme("Kapağı seç", "ikincil", "image", 34); self.cover_button.clicked.connect(lambda: self.kapak_istendi.emit(self.olay)); tools.addWidget(self.cover_button)
        self.cover_name = etiket(self.kapak.name if self.kapak.is_file() else "Varsayılan kapak yok", "kucuk", T.YAZI3, elide=True, orta=True); tools.addWidget(self.cover_name, 1)
        body.addLayout(tools)
        actions = QHBoxLayout(); actions.setSpacing(8)
        self.info = etiket("", "kucuk", T.YAZI2); actions.addWidget(self.info, 1)
        self.preview = Dugme("Önizle", "ikincil", "play", 34); self.preview.setToolTip("Kesiti uygulama içinde oynat"); self.preview.clicked.connect(lambda: self.oynat_istendi.emit(self.olay)); actions.addWidget(self.preview)
        self.delete = ikon_dugme("trash-2", "Olayı ve dosyalarını sil", "ikincil", 34); self.delete.clicked.connect(lambda: self.sil_istendi.emit(self.olay)); actions.addWidget(self.delete)
        self.upload = Dugme("YouTube’a yükle", "birincil", "youtube", 36); self.upload.clicked.connect(lambda: self.yukle_istendi.emit(self.olay)); actions.addWidget(self.upload)
        body.addLayout(actions)
        self.title.editingFinished.connect(self.degisti.emit)
        self.description.textChanged.connect(self.degisti.emit)
        self.visibility.currentIndexChanged.connect(self.degisti.emit)
        self._hazir = True; self.durum_yaz()

    def _poster_yaz(self):
        if self.kapak.is_file():
            pm = QPixmap(str(self.kapak))
            if not pm.isNull(): self.poster.setPixmap(pm.scaled(self.poster.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)); return
        self.poster.setText("Kapak\nyok"); self.poster.setStyleSheet(f"color:{T.YAZI3}; background:{T.YUKSELTILMIS}; border-radius:8px;")

    def metadata(self):
        publish_at = self.publish_at.dateTime().toUTC().toString(Qt.ISODate) if self.schedule.isChecked() else ""
        return {"title": self.title.text().strip(), "description": self.description.toPlainText().strip(), "privacy": self.visibility.currentData(),
                "tags": [t.strip() for t in self.tags.text().split(",") if t.strip()], "category_id": self.category.currentData(),
                "language": self.language.text().strip() or "tr", "license": self.license.currentData(),
                "made_for_kids": self.audience.currentData(), "synthetic_media": self.synthetic.isChecked(),
                "embeddable": self.embed.isChecked(), "publish_at": publish_at}

    def guncelle(self, meta, bagli):
        self.meta = meta; self._bagli = bagli
        self.durum_yaz()

    def durum_yaz(self):
        s = self.meta.get("status", "hazir"); vid = self.meta.get("video_id", "")
        duzenlenebilir = s not in ("yukleniyor", "yuklendi")
        self.preview.setEnabled(self.kesit.is_file())
        self.delete.setEnabled(s != "yukleniyor")
        self.title.setEnabled(duzenlenebilir); self.description.setEnabled(duzenlenebilir); self.visibility.setEnabled(duzenlenebilir); self.cover_button.setEnabled(s != "yukleniyor")
        for w in (self.tags, self.category, self.language, self.license, self.audience, self.synthetic, self.embed, self.schedule): w.setEnabled(duzenlenebilir)
        self.publish_at.setEnabled(duzenlenebilir and self.schedule.isChecked())
        if not self.kesit.is_file():
            durum = (getattr(self.olay, "kesit_durumu", None) or {}).get("durum", "bekliyor")
            adlar = {"kuyrukta": "Kesit sırada", "iniyor": "Kesit iniyor", "isleniyor": "Kesit hazırlanıyor", "vod_bekleniyor": "Yayın kaydı bekleniyor"}
            self.durum.setText(adlar.get(durum, "Kesit bekleniyor")); self.info.setText("Kesit tamamlanınca burada yüklemeye hazır görünecek.")
            self.upload.setText("Kesit bekleniyor"); self.upload.setEnabled(False)
        elif s == "yuklendi":
            self.durum.setText("Yüklendi")
            kapak_durum = self.meta.get("thumbnail_status")
            if kapak_durum in ("bekliyor", "isleniyor"): bilgi = "Kapak YouTube işlemesi bitince yüklenecek."
            elif kapak_durum == "hata": bilgi = "Video yüklendi; kapak yüklenemedi: " + str(self.meta.get("last_error", ""))
            else: bilgi = f"Video kimliği: {vid}"
            self.info.setText(bilgi)
            self.upload.setText("Yüklendi"); self.upload.setEnabled(False)
        elif s == "yukleniyor":
            self.durum.setText("Yükleniyor"); self.info.setText("Yükleme sürüyor; pencereyi kapatmadan bekle.")
            self.upload.setText("Yükleniyor…"); self.upload.setEnabled(False)
        elif s == "hata":
            self.durum.setText("Yükleme hatası"); self.info.setText(self.meta.get("last_error", "Tekrar deneyebilirsin.")); self.info.setToolTip(self.meta.get("last_error", ""))
            self.upload.setText("Tekrar dene"); self.upload.setEnabled(self._bagli and self.kesit.is_file() and self.meta.get("yayin_sinif") == "A")
        else:
            sinif = self.meta.get("yayin_sinif"); puan = self.meta.get("yayin_puani")
            gerekce = self.meta.get("yayin_gerekce", "")
            self.durum.setText((f"Yayına hazır · {puan}/100 · A" if sinif == "A" else f"Taslak · {puan}/100 · {sinif or 'puan bekleniyor'}") if self.kesit.is_file() else "Kesit bekleniyor")
            boyut = f"{self.kesit.stat().st_size / (1024*1024):.1f} MB  ·  {self.kesit.name}" if self.kesit.is_file() else "Kesit oluşturuluyor."
            self.info.setText((gerekce + " · " if gerekce else "") + boyut); self.info.setToolTip(gerekce)
            self.upload.setText("YouTube’a yükle" if sinif == "A" else "Taslak · yükleme kapalı")
            self.upload.setEnabled(self._bagli and self.kesit.is_file() and sinif == "A")


class YoutubeSayfasi(QWidget):
    yukleme_ilerleme = Signal(str, int)

    def __init__(self, depo, pencere=None):
        super().__init__(); self.depo, self.pencere = depo, pencere
        self._olaylar = []; self._satirlar = {}; self._scan = False; self._yuklenenler = set(); self._auto_kuyruk = set(); self._kapak_deneme = {}
        self._odak_anahtar = None
        self._otomatik = YT.ayarlari_oku()
        self._imza = None
        self.setObjectName("YouTubeSayfasi")
        root = QVBoxLayout(self); root.setContentsMargins(24, 24, 24, 24); root.setSpacing(16)
        self.sekmeler = QTabWidget(); root.addWidget(self.sekmeler)
        yukleme_sayfasi = QWidget(); yukleme_kok = QVBoxLayout(yukleme_sayfasi); yukleme_kok.setContentsMargins(0, 0, 0, 0); yukleme_kok.setSpacing(16)
        kanal_sayfasi = QWidget(); kanal_kok = QVBoxLayout(kanal_sayfasi); kanal_kok.setContentsMargins(0, 0, 0, 0); kanal_kok.setSpacing(16)
        self.sekmeler.addTab(yukleme_sayfasi, "Video yükleme")
        self.sekmeler.addTab(kanal_sayfasi, "YouTube kanalı")
        top = QFrame(); top.setObjectName("YouTubeUst"); top.setStyleSheet(f"QFrame#YouTubeUst{{background:{T.KART}; border:1px solid {T.CIZGI}; border-radius:{T.R_KART}px;}}")
        v = QVBoxLayout(top); v.setContentsMargins(18, 16, 18, 16); v.setSpacing(10)
        h = QHBoxLayout(); logo = QLabel(); logo.setFixedSize(32, 32); logo.setPixmap(QPixmap(str(Path(__file__).resolve().parents[1] / "ikonlar" / "youtube.svg")))
        h.addWidget(logo); h.addWidget(etiket("YouTube kesitleri", "baslik2")); h.addStretch(1)
        self.bag_d = Dugme("Google hesabını bağla", "ikincil", "link", 36); self.bag_d.clicked.connect(self._baglan); h.addWidget(self.bag_d)
        self.yenile_d = Dugme("Yenile", "ikincil", "refresh-cw", 36); self.yenile_d.clicked.connect(self.yenile); h.addWidget(self.yenile_d); v.addLayout(h)
        h2 = QHBoxLayout(); self.baglanti = etiket("Google hesabı bağlı değil", "kucuk", T.YAZI2); h2.addWidget(self.baglanti)
        h2.addStretch(1)
        self.auto = QCheckBox("Otomatik yükleme kapalı · yalnızca elle yükle"); self.auto.setChecked(False); self.auto.setEnabled(False); self.auto.setToolTip("Kesitler onaylanmadan YouTube'a yüklenmez."); h2.addWidget(self.auto)
        self.auto_gor = QComboBox()
        for label, value in _GORUNURLUK: self.auto_gor.addItem("Otomatik: " + label.lower(), value)
        ix = self.auto_gor.findData(self._otomatik.get("otomatik_gorunurluk", "private")); self.auto_gor.setCurrentIndex(max(0, ix))
        self.auto_gor.setEnabled(False)
        self.auto_gor.currentIndexChanged.connect(self._otomatik_gorunurluk_degisti); h2.addWidget(self.auto_gor); v.addLayout(h2)
        self.aciklama = etiket("Olay klasörlerindeki kesit.mp4 ve kapak.jpg dosyalarıyla eşzamanlı. Otomatik yükleme yalnız bu ayar açıldıktan sonra hazır olan kesitler için çalışır; varsayılan görünürlük gizlidir.", "kucuk", T.YAZI3)
        self.aciklama.setWordWrap(True); v.addWidget(self.aciklama); self._ayar_baslik = top; top.hide()
        filters = QFrame(); filters.setObjectName("YouTubeFiltreler"); filters.setStyleSheet(f"QFrame#YouTubeFiltreler{{background:{T.KART}; border:1px solid {T.CIZGI}; border-radius:{T.R_KART}px;}}")
        fl = QHBoxLayout(filters); fl.setContentsMargins(12, 10, 12, 10); fl.setSpacing(9)
        self.yayinci_filtre = QLineEdit(); self.yayinci_filtre.setPlaceholderText("Yayıncı ara…"); self.yayinci_filtre.setClearButtonEnabled(True); self.yayinci_filtre.setFixedWidth(180); fl.addWidget(self.yayinci_filtre)
        self.tarih_filtre_acik = QCheckBox("Tarihe göre"); fl.addWidget(self.tarih_filtre_acik)
        self.tarih_filtre = QDateEdit(); self.tarih_filtre.setCalendarPopup(True); self.tarih_filtre.setDisplayFormat("dd.MM.yyyy"); self.tarih_filtre.setDate(QDate.currentDate()); self.tarih_filtre.setEnabled(False); self.tarih_filtre.setFixedWidth(125); fl.addWidget(self.tarih_filtre)
        self.durum_filtre = QComboBox()
        for label, value in (("Tüm kesitler", "all"), ("Hazır", "ready"), ("Bekleyen", "waiting"), ("Yüklenen", "uploaded"), ("Hatalı", "error")): self.durum_filtre.addItem(label, value)
        self.durum_filtre.setFixedWidth(130); fl.addWidget(self.durum_filtre)
        self.siralama = QComboBox(); self.siralama.addItem("Puanı yüksek olanlar", "score"); self.siralama.addItem("Yeni → eski", "new"); self.siralama.addItem("Eski → yeni", "old"); self.siralama.setFixedWidth(155); fl.addWidget(self.siralama)
        self.gorunum = "card"
        self.gor_kart = ikon_dugme("table-2", "Kart görünümü", "ikincil", 40); self.gor_kart.setCheckable(True); fl.addWidget(self.gor_kart)
        self.gor_izgara = ikon_dugme("layout-grid", "Izgara görünümü", "ikincil", 40); self.gor_izgara.setCheckable(True); fl.addWidget(self.gor_izgara)
        self.gor_kart.clicked.connect(lambda: self._gorunumu_ata("card")); self.gor_izgara.clicked.connect(lambda: self._gorunumu_ata("grid")); self.gor_kart.setChecked(True)
        self.yayinci_filtre.textChanged.connect(self._gorunum_uygula); self.tarih_filtre_acik.toggled.connect(lambda on: (self.tarih_filtre.setEnabled(on), self._gorunum_uygula()))
        self.tarih_filtre.dateChanged.connect(self._gorunum_uygula); self.durum_filtre.currentIndexChanged.connect(self._gorunum_uygula)
        self.siralama.currentIndexChanged.connect(self._gorunum_uygula)
        yukleme_kok.addWidget(filters)
        self.sayac = etiket("Kesitler taranıyor…", "kucuk", T.YAZI2); yukleme_kok.addWidget(self.sayac)
        self.bos = etiket("Henüz olay kaydı yok.", "govde", T.YAZI2); self.bos.setAlignment(Qt.AlignCenter); self.bos.hide(); yukleme_kok.addWidget(self.bos)
        self.liste = QScrollArea(); self.liste.setWidgetResizable(True); self.liste.setFrameShape(QFrame.NoFrame)
        self.icerik = QWidget(); self.iv = QGridLayout(self.icerik); self.iv.setContentsMargins(0, 0, 12, 0); self.iv.setHorizontalSpacing(12); self.iv.setVerticalSpacing(12); self.liste.setWidget(self.icerik); yukleme_kok.addWidget(self.liste, 1)
        kanal_kart = QFrame(); kanal_kart.setObjectName("YouTubeKanalKart"); kanal_kart.setStyleSheet(f"QFrame#YouTubeKanalKart{{background:{T.KART}; border:1px solid {T.CIZGI}; border-radius:{T.R_KART}px;}}")
        kv = QVBoxLayout(kanal_kart); kv.setContentsMargins(20, 18, 20, 18); kv.setSpacing(12)
        kh = QHBoxLayout(); kanal_logo = QLabel(); kanal_logo.setFixedSize(32, 32); kanal_logo.setPixmap(QPixmap(str(Path(__file__).resolve().parents[1] / "ikonlar" / "youtube.svg")))
        kh.addWidget(kanal_logo); kh.addWidget(etiket("YouTube kanalı", "baslik2")); kh.addStretch(1)
        self.kanal_yenile = Dugme("Kanalı yenile", "ikincil", "refresh-cw", 36); self.kanal_yenile.clicked.connect(self._kanal_yenile); kh.addWidget(self.kanal_yenile)
        self.kanal_ac = Dugme("YouTube Studio'yu aç", "ikincil", "external-link", 36); self.kanal_ac.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://studio.youtube.com/"))); kh.addWidget(self.kanal_ac); kv.addLayout(kh)
        self.kanal_baslik = etiket("Google hesabını bağla", "baslik2", T.YAZI2); kv.addWidget(self.kanal_baslik)
        self.kanal_bilgi = etiket("Bağladığında kanalın ve istatistikleri burada görünür.", "govde", T.YAZI2); self.kanal_bilgi.setWordWrap(True); kv.addWidget(self.kanal_bilgi)
        kanal_kok.addWidget(kanal_kart); kanal_kok.addStretch(1)
        self.kontrol = QTimer(self); self.kontrol.setInterval(15000); self.kontrol.timeout.connect(self.yenile)
        self.kayit_t = QTimer(self); self.kayit_t.setSingleShot(True); self.kayit_t.setInterval(500); self.kayit_t.timeout.connect(self._metadata_kaydet)
        self._baglanti_yaz(); self.yukleme_ilerleme.connect(self._ilerleme)
        if YT.bagli_mi(): self._kanal_yenile()
        if hasattr(depo, "olaylar_degisti"): depo.olaylar_degisti.connect(lambda *_: self.yenile())

    def baslik(self): return "YouTube"
    def yol(self): return []
    def ac(self, olay=None, **_):
        self._odak_anahtar = YT.olay_anahtari(olay) if olay is not None else None
        if olay is not None:
            self.yayinci_filtre.clear(); self.tarih_filtre_acik.setChecked(False); self.durum_filtre.setCurrentIndex(0)
    def gorundu(self): self.kontrol.start(); self.yenile()
    def gizlendi(self): self.kontrol.stop()

    def _baglanti_yaz(self):
        bagli = YT.bagli_mi()
        self.baglanti.setText("Google hesabı bağlı · OAuth token hazır" if bagli else "Google hesabı bağlı değil · önce Google OAuth masaüstü istemci JSON dosyası seç")
        self.bag_d.metin_ata("Hesap izinlerini yenile" if bagli else "Google hesabını bağla")
        self.bag_d.setEnabled(True)
        for satir in self._satirlar.values(): satir.upload.setEnabled(bagli and satir.kesit.is_file() and satir.meta.get("yayin_sinif") == "A" and satir.meta.get("status") not in ("yukleniyor", "yuklendi"))

    def _baglan(self):
        prefs = YT.ayarlari_oku(); yol = prefs.get("client_secret", "")
        if not yol or not Path(yol).is_file():
            yol, _ = QFileDialog.getOpenFileName(self, "Google OAuth masaüstü istemci JSON dosyasını seç", "", "JSON (*.json)")
            if not yol: return
            YT.ayarlari_yaz(client_secret=yol)
        self.bag_d.metin_ata("Google'a bağlanıyor…"); self.bag_d.setEnabled(False)
        def ok(_): self._baglanti_yaz(); self.yenile(); self._kanal_yenile()
        def hata(e): self.bag_d.setEnabled(True); self.bag_d.metin_ata("Google hesabını bağla"); self.baglanti.setText(hata_metni(e))
        arka_plan(YT.baglan, ok=ok, hata=hata)

    def _kanal_yenile(self):
        if not YT.bagli_mi():
            self.kanal_baslik.setText("Google hesabı bağlı değil")
            self.kanal_bilgi.setText("Kanal bilgilerini görmek için Video yükleme sekmesinden Google hesabını bağla.")
            return
        self.kanal_yenile.setEnabled(False); self.kanal_baslik.setText("Kanal bilgileri yükleniyor…")
        def ok(k):
            self.kanal_yenile.setEnabled(True); self.kanal_baslik.setText(k["title"])
            url = f"https://www.youtube.com/channel/{k['id']}" if k.get("id") else "https://www.youtube.com/"
            custom = (" · " + k["custom_url"]) if k.get("custom_url") else ""
            self.kanal_bilgi.setText(f"Abone: {k['subscribers']}  ·  Video: {k['videos']}  ·  Görüntülenme: {k['views']}{custom}\n{url}")
            self.kanal_ac.clicked.disconnect(); self.kanal_ac.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
        def hata(e): self.kanal_yenile.setEnabled(True); self.kanal_baslik.setText("Kanal bilgisi alınamadı"); self.kanal_bilgi.setText(hata_metni(e))
        arka_plan(YT.kanal_bilgisi, ok=ok, hata=hata)

    def _otomatik_degisti(self, acik):
        yeni = {"otomatik": bool(acik)}
        if acik: yeni["otomatik_baslangic"] = time.time() + 1
        else: yeni["otomatik_baslangic"] = 0
        self._otomatik = YT.ayarlari_yaz(**yeni); self.yenile()

    def _otomatik_gorunurluk_degisti(self, *_):
        self._otomatik = YT.ayarlari_yaz(otomatik_gorunurluk=self.auto_gor.currentData())

    def yenile(self):
        if self._scan: return
        self._scan = True; self.yenile_d.setEnabled(False)
        def oku():
            if getattr(self.depo, "taklit", False): return list(self.depo.olaylar)
            return YT.olaylari_listele(self._odak_anahtar)
        def ok(olaylar): self._scan = False; self.yenile_d.setEnabled(True); self._olaylar_yaz(olaylar)
        def hata(e): self._scan = False; self.yenile_d.setEnabled(True); self.sayac.setText(hata_metni(e))
        arka_plan(oku, ok=ok, hata=hata)

    def _olaylar_yaz(self, olaylar):
        self._olaylar = olaylar or []; bagli = YT.bagli_mi()
        imza = tuple((YT.olay_anahtari(o), (Path(o.klasor_yolu) / "kesit.mp4").is_file(), YT.metadata_oku(o).get("status"),
                      YT.metadata_oku(o).get("thumbnail_status")) for o in self._olaylar)
        self.sayac.setText(f"{len(self._olaylar)} olay · {sum((Path(o.klasor_yolu)/'kesit.mp4').is_file() for o in self._olaylar)} hazır kesit")
        self.bos.setVisible(not self._olaylar)
        if imza != self._imza:
            self._imza = imza
            while self.iv.count():
                item = self.iv.takeAt(0); w = item.widget()
                if w: w.setParent(None); w.deleteLater()
            self._satirlar.clear()
            for olay in self._olaylar:
                satir = KesitSatiri(olay, self.depo, self.icerik)
                satir.degisti.connect(lambda o=olay: self._kayit_planla(o))
                satir.yukle_istendi.connect(self._yukleme_baslat); satir.kapak_istendi.connect(self._kapak_sec)
                satir.oynat_istendi.connect(self._onizle); satir.sil_istendi.connect(self._silme_istegi)
                self._satirlar[YT.olay_anahtari(olay)] = satir
        for olay in self._olaylar:
            key = YT.olay_anahtari(olay); satir = self._satirlar.get(key)
            if satir: satir.guncelle(YT.metadata_oku(olay), bagli)
        self._baglanti_yaz(); self._otomatik_yukle()
        self._kapak_islemleri()
        self._gorunum_uygula()
        if self._odak_anahtar:
            satir = self._satirlar.get(self._odak_anahtar)
            if satir:
                secili = satir; key = self._odak_anahtar; self._odak_anahtar = None
                self.sayac.setText(f"{self.sayac.text()} · Seçili olay #{int(key.rsplit('/', 1)[-1]):03}")
                QTimer.singleShot(0, lambda w=secili: self.liste.ensureWidgetVisible(w, 0, 0))

    def _gorunum_uygula(self, *_):
        if not hasattr(self, "_olaylar"): return
        aran = self.yayinci_filtre.text().strip().casefold(); tarih = self.tarih_filtre.date().toString("yyyy-MM-dd") if self.tarih_filtre_acik.isChecked() else ""
        sec = self.durum_filtre.currentData(); olaylar = []
        for o in self._olaylar:
            key = YT.olay_anahtari(o); row = self._satirlar.get(key); meta = YT.metadata_oku(o); has_video = (Path(o.klasor_yolu) / "kesit.mp4").is_file()
            if aran and aran not in str(o.yayinci).casefold(): continue
            if tarih and str(o.tarih) != tarih: continue
            if sec == "ready" and (not has_video or meta.get("status") in ("yuklendi", "hata") or meta.get("yayin_sinif") != "A"): continue
            if sec == "waiting" and (has_video or meta.get("status") == "yuklendi"): continue
            if sec == "uploaded" and meta.get("status") != "yuklendi": continue
            if sec == "error" and meta.get("status") != "hata": continue
            if row: olaylar.append((o, row))
        if self.siralama.currentData() == "score":
            olaylar.sort(key=lambda pair: (float(YT.metadata_oku(pair[0]).get("yayin_puani") or -1), pair[0].an), reverse=True)
        else:
            olaylar.sort(key=lambda pair: (pair[0].an, pair[0].no), reverse=self.siralama.currentData() == "new")
        columns = 2 if self.gorunum == "grid" else 1
        while self.iv.count(): self.iv.takeAt(0)
        for i, (_o, row) in enumerate(olaylar):
            row.setVisible(True); self.iv.addWidget(row, i // columns, i % columns)
        for row in self._satirlar.values():
            if not any(r is row for _, r in olaylar): row.setVisible(False)
        self.iv.setColumnStretch(0, 1)
        if columns == 2: self.iv.setColumnStretch(1, 1)
        self.sayac.setText(f"{len(olaylar)} kesit gösteriliyor · toplam {len(self._olaylar)} olay")
        self.bos.setText("Bu filtrelerle eşleşen kesit yok."); self.bos.setVisible(not olaylar)

    def _gorunumu_ata(self, gorunum):
        self.gorunum = gorunum
        self.gor_kart.setChecked(gorunum == "card"); self.gor_izgara.setChecked(gorunum == "grid")
        self._gorunum_uygula()

    def _onizle(self, olay):
        yol = Path(olay.klasor_yolu) / "kesit.mp4"
        if not yol.is_file():
            self.baglanti.setText("Bu olay için oynatılabilir kesit dosyası bulunamadı."); return
        d = VideoOynatici(yol, f"#{olay.no:03} · {olay.yayinci} · Kesit önizleme", self)
        d.exec()

    def _silme_istegi(self, olay):
        if YT.olay_anahtari(olay) in self._yuklenenler:
            self.baglanti.setText("Yükleme sürerken olay silinemez; yüklemenin bitmesini bekle."); return
        meta = YT.metadata_oku(olay); uzaktaki = meta.get("status") == "yuklendi" and bool(meta.get("video_id"))
        kapsam = ("Olay kaydı ve yerel kesit/kapak/üretim dosyaları silinecek; video YouTube kanalından da kalıcı olarak kaldırılacak. "
                  if uzaktaki else "Olay kaydı ve bu olaya ait yerel kesit, kapak ve üretim dosyaları kalıcı olarak silinecek. ")
        yazi = kapsam + "İşlem geri alınamaz ve tüm uygulama ekranlarına yansır."
        if not Onay.sor(self, "Video ve olay silinsin mi?", yazi, "Vazgeç", "Kalıcı olarak sil", True): return
        def sil(): return YT.olayi_sil(olay)
        def tamam(_):
            self._olaylar = [o for o in self._olaylar if YT.olay_anahtari(o) != YT.olay_anahtari(olay)]
            self._imza = None; self._olaylar_yaz(self._olaylar)
            self.sayac.setText(f"#{olay.no:03} · {olay.yayinci} ve ilişkili dosyalar silindi.")
            if hasattr(self.depo, "olaylar_degisti"):
                guncel = [o for o in self.depo.olaylar if YT.olay_anahtari(o) != YT.olay_anahtari(olay)]
                self.depo.olaylar = guncel; self.depo.olaylar_degisti.emit(guncel)
        arka_plan(sil, ok=tamam, hata=lambda e: self.baglanti.setText(hata_metni(e)))

    def _kayit_planla(self, olay):
        self._kayit_olay = {"olay": olay}; self.kayit_t.start()

    def _metadata_kaydet(self):
        x = getattr(self, "_kayit_olay", None)
        if not x: return
        olay = x["olay"]; satir = self._satirlar.get(YT.olay_anahtari(olay))
        if not satir: return
        YT.metadata_yaz(olay, **satir.metadata()); satir.meta = YT.metadata_oku(olay)

    def _kapak_sec(self, olay):
        yol, _ = QFileDialog.getOpenFileName(self, "YouTube kapak fotoğrafını seç", str(Path(olay.klasor_yolu)), "Görsel (*.jpg *.jpeg *.png)")
        if not yol: return
        kaynak = Path(yol); hedef = Path(olay.klasor_yolu) / ("youtube_kapak" + kaynak.suffix.lower())
        try: shutil.copy2(kaynak, hedef)
        except OSError as e: self.baglanti.setText(f"Kapak kopyalanamadı: {e}"); return
        YT.metadata_yaz(olay, thumbnail=str(hedef), thumbnail_status="bekliyor")
        self._imza = None; self._olaylar_yaz(self._olaylar)

    def _yukleme_baslat(self, olay, otomatik=False):
        key = YT.olay_anahtari(olay)
        if key in self._yuklenenler: return
        if not YT.bagli_mi(): self.baglanti.setText("Önce Google hesabını bağla."); return
        satir = self._satirlar.get(key)
        if satir:
            YT.metadata_yaz(olay, **satir.metadata())
            if otomatik: YT.metadata_yaz(olay, privacy=self._otomatik.get("otomatik_gorunurluk", "private"))
            satir.meta = YT.metadata_oku(olay); satir.durum.setText("Otomatik yükleniyor" if otomatik else "Yükleniyor")
            satir.upload.setEnabled(False); satir.upload.setText("Yükleniyor…")
        self._yuklenenler.add(key)
        def ok(veri):
            self._yuklenenler.discard(key); self._imza = None; self._olaylar_yaz(self._olaylar)
        def hata(e):
            self._yuklenenler.discard(key); msg = hata_metni(e)
            YT.metadata_yaz(olay, status="hata", last_error=msg)
            self._imza = None; self._olaylar_yaz(self._olaylar)
        def prog(n): self.yukleme_ilerleme.emit(key, n)
        arka_plan(YT.yukle, olay, prog, ok=ok, hata=hata)

    def _ilerleme(self, key, n):
        satir = self._satirlar.get(key)
        if satir: satir.info.setText(f"YouTube’a yükleniyor · %{n}")

    def _otomatik_yukle(self):
        # Aday puanlaması kullanıcı onayı yerine geçmez; yükleme daima elle başlatılır.
        return

    def _kapak_islemleri(self):
        if not YT.bagli_mi(): return
        now = time.time()
        for olay in self._olaylar:
            meta = YT.metadata_oku(olay); key = YT.olay_anahtari(olay)
            if meta.get("status") != "yuklendi" or meta.get("thumbnail_status") not in ("bekliyor", "isleniyor"): continue
            kapak = Path(meta.get("thumbnail") or (Path(olay.klasor_yolu) / "kapak.jpg"))
            if not kapak.is_file(): continue
            if now - self._kapak_deneme.get(key, 0) < 90: continue
            self._kapak_deneme[key] = now
            arka_plan(YT.kapak_yukle, olay, ok=lambda _: self._kapak_guncelle(), hata=lambda e, o=olay: self._kapak_hata(o, e))

    def _kapak_guncelle(self):
        self._imza = None; self._olaylar_yaz(self._olaylar)

    def _kapak_hata(self, olay, err):
        YT.metadata_yaz(olay, thumbnail_status="hata", last_error=hata_metni(err)); self._kapak_guncelle()

