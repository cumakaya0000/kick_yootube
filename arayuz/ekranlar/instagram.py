"""Instagram Reels page: per-event caption/audio details and Meta publishing."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QScrollArea,
                               QSpinBox, QVBoxLayout, QWidget, QFileDialog)

from olayani import instagram as IG
from arayuz.ortak import tema as T
from arayuz.ortak.bilesenler import Dugme, etiket
from arayuz.ortak.calisanlar import arka_plan, hata_metni
from arayuz.ekranlar.youtube import VideoOynatici


class MetaAyarDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent); self.setWindowTitle("Instagram / Meta bağlantı ayarları"); self.resize(560, 250)
        cfg = IG.ayarlari_oku(); root = QVBoxLayout(self)
        form = QFormLayout(); self.app_id = QLineEdit(cfg.get("app_id", "")); self.app_secret = QLineEdit(cfg.get("app_secret", "")); self.app_secret.setEchoMode(QLineEdit.Password)
        self.redirect = QLineEdit(cfg.get("redirect_uri", "http://localhost:8765/oauth/callback"))
        form.addRow("Meta App ID", self.app_id); form.addRow("Meta App Secret", self.app_secret); form.addRow("OAuth yönlendirme adresi", self.redirect); root.addLayout(form)
        note = etiket("Meta uygulamasında Instagram Graph API / Facebook Login ürününü ve instagram_basic, instagram_content_publish, pages_read_engagement izinlerini aç. Yönlendirme URI'sini Meta panelinde aynı şekilde kaydet. Instagram hesabı profesyonel olmalı ve bir Facebook Sayfasına bağlı olmalı.", "kucuk", T.YAZI2); note.setWordWrap(True); root.addWidget(note)
        buttons = QHBoxLayout(); buttons.addStretch(1); cancel = Dugme("Vazgeç", "ikincil", "x", 34); save = Dugme("Kaydet", "birincil", "check", 34); buttons.addWidget(cancel); buttons.addWidget(save); root.addLayout(buttons)
        cancel.clicked.connect(self.reject); save.clicked.connect(self._save)

    def _save(self):
        if not self.app_id.text().strip() or not self.app_secret.text().strip():
            QMessageBox.warning(self, "Eksik bilgi", "Meta App ID ve App Secret gerekli."); return
        IG.ayarlari_yaz(app_id=self.app_id.text().strip(), app_secret=self.app_secret.text().strip(), redirect_uri=self.redirect.text().strip()); self.accept()


class InstagramKesit(QFrame):
    degisti = Signal(object)
    yukle = Signal(object)
    oynat = Signal(object)

    def __init__(self, olay, parent=None):
        super().__init__(parent); self.olay = olay; self.meta = IG.metadata_oku(olay); self.video = Path(olay.klasor_yolu) / "kesit.mp4"
        self.setObjectName("InstagramKesit"); self.setStyleSheet(f"QFrame#InstagramKesit{{background:{T.KART};border:1px solid {T.CIZGI};border-radius:{T.R_KART}px;}}")
        root = QHBoxLayout(self); root.setContentsMargins(14, 14, 14, 14); root.setSpacing(14)
        self.poster = QLabel(); self.poster.setFixedSize(92, 164); self.poster.setAlignment(Qt.AlignCenter); self.poster.setStyleSheet(f"background:{T.YUKSELTILMIS};border-radius:8px;")
        cap = Path(olay.klasor_yolu) / "kapak.jpg"
        if cap.is_file():
            pm = QPixmap(str(cap))
            if not pm.isNull(): self.poster.setPixmap(pm.scaled(self.poster.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else: self.poster.setText("Kapak yok")
        root.addWidget(self.poster, 0, Qt.AlignTop)
        body = QVBoxLayout(); body.setSpacing(8); root.addLayout(body, 1)
        top = QHBoxLayout(); top.addWidget(etiket(f"#{olay.no:03} · {olay.yayinci} · {olay.tarih} {olay.saat[:5]}", "baslik2"), 1)
        self.status = etiket("Hazır", "kucuk", T.YAZI2); top.addWidget(self.status); body.addLayout(top)
        self.caption = QPlainTextEdit(self.meta.get("caption", "")); self.caption.setPlaceholderText("Reels açıklaması ve #etiketler (2.200 karakter)"); self.caption.setMaximumHeight(100); body.addWidget(self.caption)
        musicrow = QHBoxLayout(); self.music = QLineEdit(self.meta.get("music_note", "")); self.music.setPlaceholderText("Ses / müzik notu (parça adı ve sanatçı)"); musicrow.addWidget(self.music, 1)
        self.music_file = Dugme("Müzik dosyası seç", "ikincil", "upload", 34); self.music_file.clicked.connect(self._music_sec); musicrow.addWidget(self.music_file)
        self.music_name = etiket(Path(self.meta.get("music_file", "")).name or "Müzik seçilmedi", "kucuk", T.YAZI3); musicrow.addWidget(self.music_name)
        self.audio = QComboBox(); self.audio.addItem("Özgün ses", "keep"); self.audio.addItem("Müziği karıştır", "mix"); self.audio.addItem("Müzikle değiştir", "replace"); self.audio.addItem("Sessiz", "mute"); self.audio.setCurrentIndex(max(0, self.audio.findData(self.meta.get("audio_mode", "keep")))); musicrow.addWidget(self.audio); body.addLayout(musicrow)
        opts = QHBoxLayout(); self.feed = QCheckBox("Akışta da göster"); self.feed.setChecked(bool(self.meta.get("share_to_feed", True))); opts.addWidget(self.feed)
        self.ai = QCheckBox("Yapay zekâ ile üretilmiş içerik"); self.ai.setChecked(bool(self.meta.get("ai_generated", False))); opts.addWidget(self.ai)
        opts.addWidget(etiket("Kapak zamanı (sn)", "kucuk", T.YAZI2)); self.cover_at = QSpinBox(); self.cover_at.setRange(0, 3600); self.cover_at.setValue(int(self.meta.get("thumb_offset", 0))); opts.addWidget(self.cover_at); opts.addStretch(1); body.addLayout(opts)
        self.cover_at.setToolTip("Instagram API, bu yerel video karesini Reel kapağı olarak kullanır.")
        helptext = etiket("Kendi müzik dosyanı seçip kesitle karıştırabilir/değiştirebilirsin. Instagram’ın lisanslı müzik kataloğu API üzerinden seçilemiyor; telif hakkı olan sesleri kullanma iznin olmalı.", "kucuk", T.YAZI3); helptext.setWordWrap(True); body.addWidget(helptext)
        actions = QHBoxLayout(); self.info = etiket("", "kucuk", T.YAZI2); actions.addWidget(self.info, 1)
        self.preview = Dugme("Önizle", "ikincil", "play", 34); self.preview.clicked.connect(lambda: self.oynat.emit(self.olay)); actions.addWidget(self.preview)
        self.upload = Dugme("Instagram’da paylaş", "birincil", "upload", 36); self.upload.clicked.connect(lambda: self.yukle.emit(self.olay)); actions.addWidget(self.upload); body.addLayout(actions)
        self.caption.textChanged.connect(self._degisti); self.music.textChanged.connect(self._degisti); self.audio.currentIndexChanged.connect(self._degisti); self.feed.toggled.connect(self._degisti); self.ai.toggled.connect(self._degisti); self.cover_at.valueChanged.connect(self._degisti)
        self.update_status(IG.metadata_oku(olay), IG.bagli_mi())

    def metadata(self):
        return {"caption": self.caption.toPlainText().strip(), "music_note": self.music.text().strip(), "audio_mode": self.audio.currentData(),
                "music_file": self.meta.get("music_file", ""), "share_to_feed": self.feed.isChecked(), "ai_generated": self.ai.isChecked(), "thumb_offset": self.cover_at.value()}

    def _music_sec(self):
        path, _ = QFileDialog.getOpenFileName(self, "Müzik/ses dosyası seç", str(Path(self.olay.klasor_yolu)), "Ses (*.mp3 *.m4a *.aac *.wav *.ogg *.flac)")
        if not path: return
        import shutil
        src = Path(path); dst = Path(self.olay.klasor_yolu) / ("instagram_muzik" + src.suffix.lower())
        try: shutil.copy2(src, dst)
        except OSError as e: QMessageBox.warning(self, "Müzik kopyalanamadı", str(e)); return
        self.meta["music_file"] = str(dst); self.music_name.setText(dst.name); self.music_name.setToolTip(str(dst)); self._degisti()

    def _degisti(self, *_): self.degisti.emit(self.olay)

    def update_status(self, meta, connected):
        self.meta = meta; status = meta.get("status", "hazir"); ready = self.video.is_file()
        self.preview.setEnabled(ready); self.caption.setEnabled(status not in ("yukleniyor", "yuklendi")); self.music.setEnabled(status not in ("yukleniyor", "yuklendi"))
        self.music_name.setText(Path(meta.get("music_file", "")).name or "Müzik seçilmedi")
        self.music_name.setToolTip(meta.get("music_file", ""))
        if status == "yuklendi":
            self.status.setText("Paylaşıldı"); link = meta.get("permalink", ""); self.info.setText(link or ("Instagram medya ID: " + str(meta.get("media_id", "")))); self.upload.setText("Paylaşıldı"); self.upload.setEnabled(False)
        elif status == "yukleniyor": self.status.setText("Yükleniyor"); self.info.setText("Instagram videosu yükleniyor / işleniyor…"); self.upload.setText("Yükleniyor…"); self.upload.setEnabled(False)
        elif status == "hata": self.status.setText("Hata"); self.info.setText(meta.get("last_error", "Yükleme başarısız")); self.upload.setText("Tekrar dene"); self.upload.setEnabled(connected and ready)
        else:
            self.status.setText("Hazır" if ready else "Kesit bekleniyor"); self.info.setText(f"{self.video.stat().st_size / 1048576:.1f} MB · {self.video.name}" if ready else "Kesit hazır olduğunda paylaşabilirsin."); self.upload.setText("Instagram’da paylaş"); self.upload.setEnabled(connected and ready)


class InstagramSayfasi(QWidget):
    def __init__(self, depo, pencere=None):
        super().__init__(); self.depo, self.pencere = depo, pencere; self._olaylar = []; self._kartlar = {}; self._scan = False; self._busy = set(); self._imza = None
        root = QVBoxLayout(self); root.setContentsMargins(24, 24, 24, 24); root.setSpacing(14)
        head = QFrame(); head.setStyleSheet(f"QFrame{{background:{T.KART};border:1px solid {T.CIZGI};border-radius:{T.R_KART}px;}}"); hv = QVBoxLayout(head); hv.setContentsMargins(16, 14, 16, 14); hv.setSpacing(9)
        line = QHBoxLayout(); logo = QLabel(); logo.setFixedSize(32, 32); icon = Path(__file__).resolve().parents[1] / "ikonlar" / "instagram.svg"; logo.setPixmap(QPixmap(str(icon))); line.addWidget(logo); line.addWidget(etiket("Instagram Reels", "baslik2")); line.addStretch(1)
        self.account = etiket("Instagram hesabı bağlı değil", "kucuk", T.YAZI2); line.addWidget(self.account)
        self.configure = Dugme("Meta ayarları", "ikincil", "settings", 36); self.configure.clicked.connect(self._ayarlar); line.addWidget(self.configure)
        self.connect = Dugme("Instagram hesabını bağla", "birincil", "link", 36); self.connect.clicked.connect(self._baglan); line.addWidget(self.connect)
        self.refresh = Dugme("Yenile", "ikincil", "refresh-cw", 36); self.refresh.clicked.connect(self.yenile); line.addWidget(self.refresh); hv.addLayout(line)
        self.notice = etiket("Olay kesitleri buradan doğrudan Reels olarak paylaşılır. Instagram profesyonel hesabı + bağlı Facebook Sayfası ve Meta izinleri gerekir. Varsayılan paylaşım eylemi elle başlatılır.", "kucuk", T.YAZI3); self.notice.setWordWrap(True); hv.addWidget(self.notice)
        self.account_picker = QComboBox(); self.account_picker.hide(); self.account_picker.currentIndexChanged.connect(self._hesap_degistir); hv.addWidget(self.account_picker); self._ayar_baslik = head; head.hide()
        filters = QFrame(); filters.setStyleSheet(f"QFrame{{background:{T.KART};border:1px solid {T.CIZGI};border-radius:{T.R_KART}px;}}"); fl = QHBoxLayout(filters); fl.setContentsMargins(12, 9, 12, 9)
        self.publisher = QLineEdit(); self.publisher.setPlaceholderText("Yayıncı ara…"); self.publisher.setClearButtonEnabled(True); self.publisher.setFixedWidth(180); fl.addWidget(self.publisher)
        self.status_filter = QComboBox();
        for label, value in (("Tüm kesitler", "all"), ("Hazır", "ready"), ("Bekleyen", "waiting"), ("Paylaşılan", "uploaded"), ("Hatalı", "error")): self.status_filter.addItem(label, value)
        fl.addWidget(self.status_filter); self.sort = QComboBox(); self.sort.addItem("Yeni → eski", "new"); self.sort.addItem("Eski → yeni", "old"); fl.addWidget(self.sort)
        self.view = QComboBox(); self.view.addItem("Kart görünümü", "card"); self.view.addItem("Izgara görünümü", "grid"); fl.addWidget(self.view); fl.addStretch(1); root.addWidget(filters)
        self.count = etiket("Instagram kesitleri taranıyor…", "kucuk", T.YAZI2); root.addWidget(self.count)
        self.empty = etiket("Henüz olay kesiti yok.", "govde", T.YAZI2); self.empty.setAlignment(Qt.AlignCenter); root.addWidget(self.empty)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QFrame.NoFrame); self.contents = QWidget(); self.layout_cards = QGridLayout(self.contents); self.layout_cards.setContentsMargins(0, 0, 10, 0); self.layout_cards.setHorizontalSpacing(12); self.layout_cards.setVerticalSpacing(12); self.scroll.setWidget(self.contents); root.addWidget(self.scroll, 1)
        self.publisher.textChanged.connect(self._filtrele); self.status_filter.currentIndexChanged.connect(self._filtrele); self.sort.currentIndexChanged.connect(self._filtrele); self.view.currentIndexChanged.connect(self._filtrele)
        self.timer = QTimer(self); self.timer.setInterval(20000); self.timer.timeout.connect(self.yenile)
        self._baglanti_yaz()

    def baslik(self): return "Instagram"
    def yol(self): return []
    def ac(self, olay=None, **_): pass
    def gorundu(self): self.timer.start(); self.yenile()
    def gizlendi(self): self.timer.stop()

    def _ayarlar(self):
        if MetaAyarDialog(self).exec(): self.notice.setText("Meta ayarları kaydedildi.")

    def _baglan(self):
        cfg = IG.ayarlari_oku()
        if not cfg.get("app_id") or not cfg.get("app_secret"):
            if MetaAyarDialog(self).exec(): self._baglan()
            return
        self.connect.setEnabled(False); self.connect.metin_ata("Instagram’a bağlanıyor…")
        def ok(data):
            self.connect.setEnabled(True); self._baglanti_yaz(); self.yenile()
            if data.get("accounts"): self.notice.setText("Birden fazla Instagram profesyonel hesabı bulundu; paylaşım hesabını seç.")
        def hata(err): self.connect.setEnabled(True); self.connect.metin_ata("Instagram hesabını bağla"); self.account.setText(hata_metni(err)); self.account.setToolTip(hata_metni(err))
        arka_plan(IG.baglan, ok=ok, hata=hata)

    def _baglanti_yaz(self):
        data = IG.hesap(); accounts = data.get("accounts", [])
        self.account_picker.blockSignals(True); self.account_picker.clear()
        if accounts:
            self.account_picker.addItem("Instagram hesabı seç…", None)
            for x in accounts: self.account_picker.addItem("@" + (x.get("username") or x.get("page_name") or "Instagram"), x.get("instagram_user_id"))
            current = data.get("instagram_user_id")
            if current:
                ix = self.account_picker.findData(current)
                if ix >= 0: self.account_picker.setCurrentIndex(ix)
            self.account_picker.show()
        else: self.account_picker.hide()
        if IG.bagli_mi():
            self.account.setText("@" + (data.get("username") or "Instagram") + " · " + str(data.get("page_name", "Facebook Sayfası"))); self.connect.metin_ata("Hesap bağlı")
        else:
            self.account.setText("Hesap seçilmeli" if accounts else "Instagram hesabı bağlı değil"); self.connect.metin_ata("Hesapları yeniden bağla" if accounts else "Instagram hesabını bağla")
        self.account_picker.blockSignals(False)

    def _hesap_degistir(self, ix):
        igid = self.account_picker.itemData(ix)
        if igid:
            try: IG.hesap_sec(igid); self._baglanti_yaz(); self._olaylar_yaz(self._olaylar)
            except Exception as e: self.notice.setText(str(e))

    def yenile(self):
        if self._scan: return
        self._scan = True; self.refresh.setEnabled(False)
        def oku():
            if getattr(self.depo, "taklit", False): return list(self.depo.olaylar)
            from olayani import servis
            olaylar = []
            for gun in servis.gunleri_listele():
                for o in servis.olaylari_getir(gun):
                    if (Path(o.klasor_yolu) / "kesit.mp4").is_file() or (Path(o.klasor_yolu) / "instagram.json").is_file() or (o.kesit_durumu or {}).get("durum") in ("kuyrukta", "iniyor", "isleniyor", "vod_bekleniyor"): olaylar.append(o)
            return sorted(olaylar, key=lambda x: (x.an, x.no), reverse=True)
        def ok(xs): self._scan = False; self.refresh.setEnabled(True); self._olaylar_yaz(xs)
        def err(e): self._scan = False; self.refresh.setEnabled(True); self.count.setText(hata_metni(e))
        arka_plan(oku, ok=ok, hata=err)

    def _olaylar_yaz(self, olaylar):
        self._olaylar = olaylar or []; signature = tuple((IG.olay_anahtari(o), (Path(o.klasor_yolu) / "kesit.mp4").is_file(), IG.metadata_oku(o).get("status")) for o in self._olaylar)
        if signature != self._imza:
            self._imza = signature
            while self.layout_cards.count():
                item = self.layout_cards.takeAt(0); w = item.widget()
                if w: w.deleteLater()
            self._kartlar.clear()
            for o in self._olaylar:
                card = InstagramKesit(o, self.contents); card.degisti.connect(lambda ev: self._kaydet(ev)); card.yukle.connect(self._yukle); card.oynat.connect(self._onizle); self._kartlar[IG.olay_anahtari(o)] = card
        for o in self._olaylar:
            c = self._kartlar.get(IG.olay_anahtari(o))
            if c: c.update_status(IG.metadata_oku(o), IG.bagli_mi())
        self._filtrele()

    def _filtrele(self, *_):
        if not hasattr(self, "_olaylar"): return
        q = self.publisher.text().strip().casefold(); state = self.status_filter.currentData(); rows = []
        for o in self._olaylar:
            m = IG.metadata_oku(o); ready = (Path(o.klasor_yolu) / "kesit.mp4").is_file(); status = m.get("status", "hazir")
            if q and q not in str(o.yayinci).casefold(): continue
            if state == "ready" and (not ready or status in ("yuklendi", "hata")): continue
            if state == "waiting" and (ready or status == "yuklendi"): continue
            if state == "uploaded" and status != "yuklendi": continue
            if state == "error" and status != "hata": continue
            card = self._kartlar.get(IG.olay_anahtari(o))
            if card: rows.append((o, card))
        rows.sort(key=lambda x: (x[0].an, x[0].no), reverse=self.sort.currentData() == "new")
        while self.layout_cards.count(): self.layout_cards.takeAt(0)
        for c in self._kartlar.values(): c.hide()
        cols = 2 if self.view.currentData() == "grid" else 1
        for i, (_o, c) in enumerate(rows): c.show(); self.layout_cards.addWidget(c, i // cols, i % cols)
        self.layout_cards.setColumnStretch(0, 1)
        if cols == 2: self.layout_cards.setColumnStretch(1, 1)
        self.empty.setVisible(not rows); self.count.setText(f"{len(rows)} kesit gösteriliyor · toplam {len(self._olaylar)} olay")

    def _kaydet(self, olay):
        card = self._kartlar.get(IG.olay_anahtari(olay))
        if card: IG.metadata_yaz(olay, **card.metadata())

    def _yukle(self, olay):
        key = IG.olay_anahtari(olay)
        if key in self._busy: return
        card = self._kartlar.get(key)
        if not card: return
        self._kaydet(olay); self._busy.add(key); IG.metadata_yaz(olay, status="yukleniyor")
        card.update_status(IG.metadata_oku(olay), IG.bagli_mi())
        def done(_): self._busy.discard(key); self._imza = None; self.yenile()
        def fail(e): self._busy.discard(key); IG.metadata_yaz(olay, status="hata", last_error=hata_metni(e)); self._imza = None; self._olaylar_yaz(self._olaylar)
        def prog(n):
            c = self._kartlar.get(key)
            if c: c.info.setText(f"Instagram’a yükleniyor · %{n}")
        arka_plan(IG.reels_yukle, olay, prog, ok=done, hata=fail)

    def _onizle(self, olay):
        video = Path(olay.klasor_yolu) / "kesit.mp4"
        if video.is_file(): VideoOynatici(video, f"Instagram · #{olay.no:03} · {olay.yayinci}", self).exec()
