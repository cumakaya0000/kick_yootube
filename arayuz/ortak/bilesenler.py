"""F1 ortak bileşenleri (docs/tasarim.md §3). F2 de bunları kullanır; burada değişiklik gerekiyorsa frontend-1'e iletin.
İçerik: ikon_etiketi, Dugme, Rozet, Kart, SayacKutusu, Cip, Segment, Avatar, Ayirac, NickRenkli, RozetSimgesi, EmotePili,
ChatSatiri (ölçü+çizim motoru), ChatAkisi, HizGrafigi, Sayfa (sayfa tabanı), Elide, Iskelet0 (basit iskelet)."""
import re
import time
from collections import deque
import shiboken6
from pathlib import Path

from PySide6.QtCore import (QAbstractListModel, QEasingCurve, QModelIndex, QPoint, QPointF, QPropertyAnimation, QRect, QRectF,
                            QSize, Qt, QTimer, Signal, Property)
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap,
                           QTransform, QLinearGradient, QKeySequence)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QListView,
                               QMenu, QPushButton, QScrollArea, QSizePolicy, QStyledItemDelegate, QToolTip, QVBoxLayout, QWidget)

from . import tema as T
from .ikon import ikon, piksel, rozet_piksel
from .gorunur import Ertele
from . import bicim as B


# =============================================================== küçük yardımcılar
def ikon_etiketi(ad, boyut=16, renk=None):
    l = QLabel(); l.setFixedSize(boyut, boyut); l.setPixmap(piksel(ad, boyut, renk or T.YAZI2)); return l

class Elide(QLabel):
    """Tek satır, sonu '…', kesilince tam metin tooltip'te. `orta=True` ise ortası kesilir (adres/yol)."""
    def __init__(self, metin="", orta=False, parent=None):
        super().__init__(parent); self._m = metin; self._orta = orta
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred); self.setMinimumWidth(0)
        self.metin_ata(metin)
    def metin_ata(self, m):
        self._m = str(m or ""); self._yenile()
    def metin(self): return self._m
    def _yenile(self):
        w = max(0, self.width())
        e = self.fontMetrics().elidedText(self._m, Qt.ElideMiddle if self._orta else Qt.ElideRight, w)
        QLabel.setText(self, e); self.setToolTip(self._m if e != self._m else "")
    def resizeEvent(self, ev): super().resizeEvent(ev); self._yenile()
    def sizeHint(self): return QSize(min(self.fontMetrics().horizontalAdvance(self._m) + 2, 600), self.fontMetrics().height() + 2)

def etiket(metin="", tip="govde", renk=T.YAZI, elide=False, orta=False):
    l = Elide(metin, orta) if elide else QLabel(metin)
    l.setStyleSheet(f"color:{renk}; {T.tip_qss(tip)}" + (" letter-spacing:0.6px;" if tip == "mikro" else ""))
    return l

class Ayirac(QFrame):
    def __init__(self, dikey=False, parent=None):
        super().__init__(parent); self.setObjectName("Ayirac")
        if dikey: self.setFixedWidth(1)
        else: self.setFixedHeight(1)


# =============================================================== Dugme
class Dugme(QPushButton):
    """Dugme(metin, tur='ikincil'|'birincil'|'hayalet'|'tehlike', ikon='play', boyut=36|40|48). Asla metinden küçülmez.
    Sadece ikonlu: Dugme('', ikon='copy', ipucu='Kopyala'). yukleniyor(True/False)."""
    def __init__(self, metin="", tur="ikincil", ikon=None, boyut=40, ipucu=None, parent=None):
        super().__init__(metin, parent)
        self._tur, self._ikon, self._metin = tur, ikon, metin
        self.setProperty("tur", tur); self.setProperty("boyut", str(boyut))
        self.setCursor(Qt.PointingHandCursor); self.setFocusPolicy(Qt.TabFocus)
        self.setFixedHeight(boyut)
        if not metin: self.setProperty("ikonlu", True); self.setFixedWidth(boyut)
        if ipucu: self.setToolTip(ipucu); self.setAccessibleName(ipucu)
        self._spin = None; self._aci = 0
        self._ikonu_kur(); self._sabitle()
    def _renk(self):
        return "#FFFFFF" if self._tur == "birincil" else (T.HATA_CERCEVE if self._tur == "tehlike" else T.YAZI)
    def _ikonu_kur(self, ad=None, aci=0):
        ad = ad or self._ikon
        if not ad: return
        pm = piksel(ad, 18, self._renk())
        if aci: pm = pm.transformed(QTransform().rotate(aci), Qt.SmoothTransformation)
        if self._metin and not pm.isNull():                  # simge ile yazı arasına 6 px boşluk
            o = pm.devicePixelRatio(); b = QPixmap(int(24 * o), int(18 * o)); b.setDevicePixelRatio(o); b.fill(Qt.transparent)
            r = QPainter(b); r.drawPixmap(QPointF((18 - pm.width() / o) / 2, (18 - pm.height() / o) / 2), pm); r.end(); pm = b
        self.setIcon(pm); self.setIconSize(QSize(24 if self._metin else 18, 18))
    def _sabitle(self):
        if self.text():
            w = self.fontMetrics().horizontalAdvance(self.text()) + (36 if self._ikon else 0) + 34
            self.setMinimumWidth(w)
    def metin_ata(self, m):
        self._metin = m; self.setText(m); self._sabitle()
    def ikon_ata(self, ad):
        self._ikon = ad; self._ikonu_kur()
    def yukleniyor(self, acik=True):
        if acik and self._spin is None:
            self.setEnabled(False); self._onceki = self.text()
            self.setText((self._onceki + "…") if self._onceki else "")
            self._spin = QTimer(self); self._spin.timeout.connect(self._don); self._spin.start(60)
        elif not acik and self._spin is not None:
            self._spin.stop(); self._spin.deleteLater(); self._spin = None
            self.setText(self._onceki); self.setEnabled(True); self._ikonu_kur()
    def _don(self):
        self._aci = (self._aci + 30) % 360; self._ikonu_kur("loader-2", self._aci)


# =============================================================== Rozet
_ROZET = {  # tur: (ikon|None, renk, zemin, çerçeve)
    "canli": (None, T.CANLI, T.CANLI_SOLUK, None), "cevrimdisi": (None, T.YAZI2, T.rgba(T.YAZI3, .18), None),
    "kapali": (None, T.YAZI2, T.rgba(T.YAZI3, .18), None), "sessiz": ("alert-triangle", T.UYARI, "transparent", T.UYARI_CERCEVE),
    "acilis": (None, T.BILGI, T.BILGI_SOLUK, None), "hata": ("x-circle", T.HATA_YAZI, T.HATA_ZEMIN, T.HATA_CERCEVE),
    "baglanti_yok": ("wifi-off", T.HATA_YAZI, T.HATA_ZEMIN, T.HATA_CERCEVE), "bilgi": ("info", T.BILGI, T.BILGI_SOLUK, None),
    "sari": (None, T.SARI, T.SARI_SOLUK, None), "gercek": ("check", T.CANLI, T.CANLI_SOLUK, None),
    "sahte": ("x", T.HATA_CERCEVE, T.HATA_ZEMIN, None), "uyari": ("alert-triangle", T.UYARI, T.UYARI_SOLUK, T.UYARI_CERCEVE),
}
class Rozet(QWidget):
    """Rozet('CANLI', 'canli') — 24 px hap: nokta/ikon + büyük harf mikro yazı. tur: canli cevrimdisi sessiz acilis hata
    baglanti_yok bilgi sari gercek sahte uyari kapali. ayarla(metin, tur) ile değiştirilir."""
    def __init__(self, metin="", tur="bilgi", parent=None):
        super().__init__(parent); self._m = metin.upper(); self._tur = tur; self._n = 1.0
        self.setFixedHeight(24); self._anim = None; self._kur()
    def _kur(self):
        if self._anim is None:
            self._anim = QTimer(self); self._anim.setInterval(100); self._anim.timeout.connect(self._nabiz_adim)
        self._nabiz_ac_kapat()
        f = T.tip("mikro"); self._f = f
        w = QFontMetrics(f).horizontalAdvance(self._m) + 1.1 * len(self._m) + 12 + 16 + 8
        self.setFixedWidth(max(int(w), getattr(self, "_yuva", 0))); self.update()
    def yuva_ata(self, metinler):
        """Genişlik bu metinlerin en genişine sabitlenir: durum değişince yanındakiler oynamaz."""
        self._yuva = max(int(QFontMetrics(self._f).horizontalAdvance(m.upper()) + 1.1 * len(m) + 36) for m in metinler); self._kur()
    def _nabiz_ac_kapat(self):
        # nabız yalnız rozet gerçekten görünürken (sayfa/pencere gizliyken değil) ve en çok 10 fps
        ac = self._tur in ("canli", "acilis") and self.isVisible()
        if ac and not self._anim.isActive(): self._anim.start()
        elif not ac: self._anim.stop(); self._set_n(1.0) if self._n != 1.0 else None
    def _nabiz_adim(self):
        if not self.isVisible(): self._anim.stop(); return
        if self.window().isMinimized(): return          # küçültülmüşken çizim yok (zamanlayıcı yalnız uyanır)
        import math
        self._set_n(.775 + .225 * math.cos(2 * math.pi * (time.monotonic() % 1.0)))
    def showEvent(self, e): super().showEvent(e); self._nabiz_ac_kapat()
    def hideEvent(self, e): super().hideEvent(e); self._anim.stop()
    def ayarla(self, metin, tur=None):
        yeni_m = metin.upper(); yeni_t = tur or self._tur
        if yeni_m == self._m and yeni_t == self._tur: return
        self._m = yeni_m; self._tur = yeni_t; self._kur()
    def _get_n(self): return self._n
    def _set_n(self, v): self._n = v; self.update()
    nabiz = Property(float, _get_n, _set_n)
    def paintEvent(self, e):
        ik, renk, zemin, cerceve = _ROZET.get(self._tur, _ROZET["bilgi"])
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(.5, .5, self.width() - 1, self.height() - 1)
        p.setPen(QPen(QColor(cerceve), 1) if cerceve else Qt.NoPen); p.setBrush(QColor(zemin) if zemin != "transparent" else Qt.NoBrush)
        p.drawRoundedRect(r, 12, 12)
        x = 9
        if ik:
            p.drawPixmap(x, 5, piksel(ik, 14, renk)); x += 19
        else:
            c = QColor(renk); c.setAlphaF(self._n); p.setPen(Qt.NoPen); p.setBrush(c); p.drawEllipse(QPointF(x + 3, 12), 3.5, 3.5); x += 12
        p.setPen(QColor(renk)); p.setFont(self._f)
        p.drawText(QRectF(x, 0, self.width() - x - 6, 24), Qt.AlignVCenter | Qt.AlignLeft, self._m)


# =============================================================== Kart / SayacKutusu / Cip / Segment / Avatar
class Kart(QFrame):
    """Kart(tiklanabilir=False). Tıklanırsa `tiklandi` sinyali. canli_cerceve(True): yeşil çerçeve."""
    tiklandi = Signal()
    def __init__(self, tiklanabilir=False, parent=None):
        super().__init__(parent); self.setObjectName("Kart"); self._t = tiklanabilir
        self.setProperty("tiklanabilir", tiklanabilir)
        if tiklanabilir: self.setCursor(Qt.PointingHandCursor); self.setFocusPolicy(Qt.StrongFocus)
    def canli_cerceve(self, a):
        self.setProperty("canli", a); self.style().unpolish(self); self.style().polish(self)
    def mousePressEvent(self, e):
        if self._t and e.button() == Qt.LeftButton: self._basili = True
        super().mousePressEvent(e)
    def mouseReleaseEvent(self, e):
        if self._t and e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()): self.tiklandi.emit()
        super().mouseReleaseEvent(e)
    def keyPressEvent(self, e):
        if self._t and e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space): self.tiklandi.emit()
        else: super().keyPressEvent(e)
    def paintEvent(self, e):
        super().paintEvent(e)
        if self.hasFocus() and self._t:
            p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); p.setPen(QPen(QColor(T.SARI), 2)); p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(1, 1, self.width() - 2, self.height() - 2), T.R_KART, T.R_KART)

class SayacKutusu(QWidget):
    """SayacKutusu('MESAJ BUGÜN', '12.480', alt='dünden %8 fazla', ton='normal'|'uyari'|'hata'). ayarla(...) ile güncellenir."""
    def __init__(self, baslik, deger="", alt=None, ton="normal", buyuk=True, ipucu=None, parent=None):
        super().__init__(parent)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(2)
        self._tip = "sayi_xl" if buyuk else "sayi_l"
        self.b = etiket(baslik.upper(), "mikro", T.YAZI2, elide=True); self.d = etiket("", self._tip)
        self.a = etiket("", "kucuk", T.YAZI2, elide=True)           # tek satır + sabit yükseklik: alt metin değişince/boşalınca kutu zıplamaz
        for w in (self.b, self.d, self.a): v.addWidget(w)
        self.d.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        v.addStretch(1)
        if ipucu: self.setToolTip(ipucu)
        self.ayarla(deger, alt, ton)
    def ayarla(self, deger, alt=None, ton="normal"):
        renk = {"normal": T.YAZI, "uyari": T.UYARI, "hata": T.HATA_YAZI, "sari": T.SARI}.get(ton, T.YAZI)
        self.d.setText(str(deger)); self.d.setStyleSheet(f"color:{renk}; {T.tip_qss(self._tip)}")
        self.a.metin_ata(alt or ""); self.a.setFixedHeight(self.a.fontMetrics().height() + 2)

class Cip(QLabel):
    """Küçük hap etiket. Cip('Bugün 3 an', tur='sari'|'normal'|'uyari'|'bilgi'). En çok 24 karakter + …"""
    def __init__(self, metin="", tur="normal", ikon=None, parent=None):
        super().__init__(parent); self.ayarla(metin, tur)
    def ayarla(self, metin, tur="normal"):
        renk, zemin, kenar = {"sari": (T.SARI, T.SARI_SOLUK, "transparent"), "uyari": (T.UYARI, T.UYARI_SOLUK, T.UYARI_CERCEVE),
                              "bilgi": (T.BILGI, T.BILGI_SOLUK, "transparent"), "normal": (T.YAZI, T.rgba("#FFFFFF", .07), "transparent"),
                              "yumusak": (T.YAZI2, T.rgba("#FFFFFF", .05), "transparent")}[tur]
        full = str(metin); self.setText(B.kisalt(full, 24)); self.setToolTip(full if len(full) > 24 else "")
        self.setStyleSheet(f"color:{renk}; background:{zemin}; border:1px solid {kenar}; border-radius:11px; padding:2px 10px; font-size:12px; font-weight:600;")
        self.setFixedHeight(24); self.adjustSize(); self.setFixedWidth(self.sizeHint().width())

class Segment(QWidget):
    """Segment(['30 dk','2 sa','Bugün'], baslangic=1) — seçim değişince `secildi(indeks)`."""
    secildi = Signal(int)
    def __init__(self, secenekler, baslangic=0, parent=None):
        super().__init__(parent); self.d = []
        h = QHBoxLayout(self); h.setContentsMargins(3, 3, 3, 3); h.setSpacing(2); self.setObjectName("Kutu")
        self.setStyleSheet(f"QWidget#Kutu{{background:{T.YUKSELTILMIS}; border-radius:{T.R_DUGME}px;}}")
        for i, s in enumerate(secenekler):
            b = QPushButton(s); b.setCheckable(True); b.setCursor(Qt.PointingHandCursor); b.setFixedHeight(30)
            b.setMinimumWidth(b.fontMetrics().horizontalAdvance(s) + 28); b.setFocusPolicy(Qt.TabFocus)
            b.setStyleSheet(f"QPushButton{{border:none; border-radius:8px; padding:0 12px; color:{T.YAZI2}; font-weight:600; background:transparent; min-height:0;}}"
                            f"QPushButton:hover{{color:{T.YAZI};}} QPushButton:checked{{background:{T.HOVER}; color:{T.SARI};}}")
            b.clicked.connect(lambda _=False, i=i: self.sec(i)); h.addWidget(b); self.d.append(b)
        self.sec(baslangic, yay=False)
    def sec(self, i, yay=True):
        for k, b in enumerate(self.d): b.setChecked(k == i)
        self.i = i
        if yay: self.secildi.emit(i)

class Avatar(QWidget):
    """Yuvarlak baş harfli simge (renk addan türer)."""
    def __init__(self, ad="?", boyut=28, parent=None):
        super().__init__(parent); self.setFixedSize(boyut, boyut); self.ayarla(ad)
    def ayarla(self, ad):
        self._h = B.bas_harf(ad); k = sum(map(ord, ad or "?")) % 6
        self._r = ["#E8264F", "#4DA3FF", "#B57BFF", "#2EC4B6", "#FF9F43", "#FF6B8A"][k]; self.update()
    def paintEvent(self, e):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing); c = QColor(self._r); c.setAlphaF(.25)
        p.setPen(Qt.NoPen); p.setBrush(c); p.drawEllipse(self.rect().adjusted(0, 0, -1, -1)); p.setPen(QColor(self._r).lighter(135))
        f = T.font(int(self.height() * .45), 700); p.setFont(f); p.drawText(self.rect(), Qt.AlignCenter, self._h)

class Iskelet0(QFrame):
    """Basit iskelet kutusu (F2'nin Iskelet'i gelene kadar F1 içinde kullanılır)."""
    def __init__(self, en=None, boy=16, parent=None):
        super().__init__(parent); self.setStyleSheet(f"background:{T.HOVER}; border-radius:6px;")
        if en: self.setFixedWidth(en)
        self.setFixedHeight(boy)
        e = QGraphicsOpacityEffect(self); self.setGraphicsEffect(e)
        a = QPropertyAnimation(e, b"opacity", self); a.setDuration(1400); a.setStartValue(1.0); a.setKeyValueAt(.5, .45); a.setEndValue(1.0); a.setLoopCount(-1); a.start()
        self._a = a


# =============================================================== Chat parçaları
ROZET_ADI = {"broadcaster": "Yayıncı", "moderator": "Moderatör", "vip": "VIP", "og": "OG", "verified": "Doğrulanmış",
             "subscriber": "Abone", "founder": "Kurucu", "sub_gifter": "Hediye abone"}
_ROZET_TURLERI = set(ROZET_ADI)

def rozet_adi(tip, metin=""):
    return ROZET_ADI.get(tip) or metin or str(tip)

class NickRenkli(QLabel):
    """Nick (Kick rengi, gerekirse açıklığı artırılmış, 600 ağırlık)."""
    def __init__(self, nick="", renk=None, parent=None):
        super().__init__(nick, parent); self.setStyleSheet(f"color:{T.nick_rengi(renk).name()}; font-weight:600;")

class RozetSimgesi(QLabel):
    """16 px rozet ikonu; tooltip Türkçe ad."""
    def __init__(self, tip, metin="", boyut=16, parent=None):
        super().__init__(parent); self.setFixedSize(boyut, boyut); self.setPixmap(rozet_piksel(tip if tip in _ROZET_TURLERI else "bilinmeyen", boyut))
        self.setToolTip(rozet_adi(tip, metin))

class EmotePili(QLabel):
    """Emote adı hapı (resim yok): KEKW, Pog."""
    def __init__(self, ad, parent=None):
        super().__init__(ad, parent)
        self.setStyleSheet("background:rgba(255,255,255,20); border-radius:10px; padding:1px 8px; font-size:12px; font-weight:600;")
        self.setFixedHeight(20)

_EMOTE_RE = re.compile(r"\[emote:(\d+):([^\]]+)\]")
_MENTION_RE = re.compile(r"^@\S+")

def parcalari_cikar(msg):
    """ChatMesaj -> [(tur, metin)] ; tur: metin | emote | mention."""
    out = []
    pr = getattr(msg, "parcalar", None) or []
    if pr:
        for p in pr:
            if p.tur == "emote": out.append(("emote", p.ad or p.metin))
            else: out += _kelimeler(p.metin)
        return out
    ic = getattr(msg, "icerik", "") or ""; son = 0
    for m in _EMOTE_RE.finditer(ic):
        out += _kelimeler(ic[son:m.start()]); out.append(("emote", m.group(2))); son = m.end()
    out += _kelimeler(ic[son:]); return out

def _kelimeler(t):
    out = []
    for w in re.findall(r"\S+\s*|\s+", t or ""):
        out.append(("mention" if _MENTION_RE.match(w) else "metin", w))
    return out


class ChatSatiri:
    """Chat satırı ölçü + çizim motoru (widget DEĞİL; ChatAkisi'ndeki temsilci kullanır, F2 de ChatAkisi'ni salt okunur kullanır).
    duzenle(msg, genislik) -> (yukseklik, ops); ciz(painter, rect, msg, ops, hover, yayinci_mi)."""
    SAAT_W = 64; LH = 22; PAD_Y = 3; PAD_X = 10
    _f = None

    @classmethod
    def fontlar(cls):
        if cls._f is None or cls._f["san"] != T.SANS:
            cls._f = {"san": T.SANS, "saat": T.font(12, 400, mono=True), "nick": T.font(14, 700), "msg": T.font(14, 400, tnum=False),
                      "pill": T.font(12, 600, tnum=False)}
            for k in ("nick", "msg", "pill"):
                cls._f[k].setFamilies([T.SANS, T.EMOJI])
        return cls._f

    @classmethod
    def duzenle(cls, msg, genis):
        F = cls.fontlar(); fm_m = QFontMetrics(F["msg"]); fm_n = QFontMetrics(F["nick"]); fm_p = QFontMetrics(F["pill"])
        ops = []; x0 = cls.PAD_X; x1 = x0 + cls.SAAT_W; sag = genis - cls.PAD_X
        y = cls.PAD_Y; x = x1
        ops.append(("saat", QRectF(x0, y, cls.SAAT_W - 6, cls.LH), msg.saat))
        roz = [r for r in (getattr(msg, "rozetler", None) or [])]
        for r in roz[:3]:
            ops.append(("rozet", QRectF(x, y + 3, 16, 16), r.tip, rozet_adi(r.tip, r.metin))); x += 18
        if roz:
            x += 2
        if len(roz) > 3:
            pass
        nick = msg.nick + ":"; nw = fm_n.horizontalAdvance(nick) + 6
        if x + nw > sag:
            nick = fm_n.elidedText(nick, Qt.ElideRight, int(sag - x)); nw = sag - x
        ops.append(("nick", QRectF(x, y, nw, cls.LH), nick, T.nick_rengi(msg.renk))); x += nw
        for tur, t in parcalari_cikar(msg):
            if tur == "emote":
                w = fm_p.horizontalAdvance(t) + 16
                if x + w > sag and x > x1: x = x1; y += cls.LH
                ops.append(("emote", QRectF(x, y + 1, w, cls.LH - 2), t)); x += w + 4; continue
            # kelime kelime; çok uzun kelime kırılır
            while t:
                w = fm_m.horizontalAdvance(t)
                if x + w <= sag:
                    ops.append((tur, QRectF(x, y, w, cls.LH), t)); x += w; break
                if x > x1 and fm_m.horizontalAdvance(t.rstrip()) <= sag - x1:
                    x = x1; y += cls.LH; continue
                kal = max(1, int(sag - x)); parca = fm_m.elidedText(t, Qt.ElideNone, kal)
                n = 1
                while n < len(t) and fm_m.horizontalAdvance(t[:n + 1]) <= kal: n += 1
                ops.append((tur, QRectF(x, y, fm_m.horizontalAdvance(t[:n]), cls.LH), t[:n])); t = t[n:]; x = x1; y += cls.LH
        return y + cls.LH + cls.PAD_Y, ops

    @classmethod
    def ciz(cls, p, rect, msg, ops, hover=False, yayinci=False):
        F = cls.fontlar(); p.save(); p.translate(rect.topLeft()); p.setRenderHint(QPainter.Antialiasing)
        if yayinci: p.fillRect(QRect(0, 0, rect.width(), rect.height()), T.renk_a(T.MARKA, .13))
        if hover: p.fillRect(QRect(0, 0, rect.width(), rect.height()), QColor(T.HOVER))
        for op in ops:
            k = op[0]; r = op[1]
            if k == "saat": p.setFont(F["saat"]); p.setPen(QColor(T.YAZI3)); p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, op[2])
            elif k == "rozet": p.drawPixmap(r.topLeft(), rozet_piksel(op[2] if op[2] in _ROZET_TURLERI else "bilinmeyen", 16))
            elif k == "nick": p.setFont(F["nick"]); p.setPen(op[3]); p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, op[2])
            elif k == "emote":
                p.setPen(Qt.NoPen); p.setBrush(QColor(255, 255, 255, 36 if hover else 22)); p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
                p.setFont(F["pill"]); p.setPen(QColor(T.YAZI)); p.drawText(r, Qt.AlignCenter, op[2])
            else:
                p.setFont(F["msg"]); p.setPen(QColor(T.SARI if k == "mention" else T.YAZI)); p.drawText(r, Qt.AlignVCenter | Qt.AlignLeft, op[2])
        p.restore()


class _ChatModel(QAbstractListModel):
    def __init__(self, en_cok=300, parent=None):
        super().__init__(parent); self.l = deque(); self.en_cok = en_cok
    def rowCount(self, parent=QModelIndex()): return len(self.l)
    def data(self, idx, rol=Qt.DisplayRole):
        if rol == Qt.UserRole and 0 <= idx.row() < len(self.l): return self.l[idx.row()]
    def sifirla(self, msgs):
        self.beginResetModel(); self.l = deque(msgs[-self.en_cok:]); self.endResetModel()
    def ekle(self, msgs):
        if not msgs: return
        msgs = list(msgs)[-self.en_cok:]
        tasan = max(0, len(self.l) + len(msgs) - self.en_cok)
        if tasan:
            self.beginRemoveRows(QModelIndex(), 0, tasan - 1)
            for _ in range(tasan): self.l.popleft()
            self.endRemoveRows()
        self.beginInsertRows(QModelIndex(), len(self.l), len(self.l) + len(msgs) - 1)
        self.l.extend(msgs); self.endInsertRows()


class _ChatTemsilci(QStyledItemDelegate):
    def __init__(self, liste, yayinci=None):
        super().__init__(liste); self.liste = liste; self._c = {}; self.yayinci = yayinci; self.soluk = False
    def _duz(self, msg, w):
        k = (id(msg), w)          # mesaj_id boş/tekrarlı olabilir (satırlar üst üste biniyordu); nesne kimliği + nesneyi canlı tut
        d = self._c.get(k)
        if d is None:
            if len(self._c) > 2500: self._c.clear()
            d = self._c[k] = (msg, ChatSatiri.duzenle(msg, w))
        return d[1]
    def sizeHint(self, opt, idx):
        msg = idx.data(Qt.UserRole)
        if msg is None: return QSize(10, 26)
        h, _ = self._duz(msg, self.liste.viewport().width()); return QSize(self.liste.viewport().width(), int(h))
    def paint(self, p, opt, idx):
        msg = idx.data(Qt.UserRole)
        if msg is None: return
        _, ops = self._duz(msg, opt.rect.width())
        if self.soluk: p.setOpacity(.55)
        yay = any(getattr(r, "tip", "") == "broadcaster" for r in (msg.rozetler or [])) or (self.yayinci and msg.nick.lower() == self.yayinci.lower())
        ChatSatiri.ciz(p, opt.rect, msg, ops, self.liste.hover_satir == idx.row(), yay)
        p.setOpacity(1)
    def helpEvent(self, ev, view, opt, idx):
        msg = idx.data(Qt.UserRole)
        if msg is None: return False
        _, ops = self._duz(msg, opt.rect.width()); yer = ev.pos() - opt.rect.topLeft()
        for op in ops:
            if op[0] == "rozet" and op[1].contains(QPointF(yer)):
                tum = ", ".join(rozet_adi(r.tip, r.metin) for r in msg.rozetler)
                QToolTip.showText(ev.globalPos(), tum, view); return True
        QToolTip.hideText(); return False


class ChatAkisi(Ertele, QFrame):
    """Canlı/salt okunur chat listesi. ilk_yukle(msgs), ekle(msgs) (10 fps'ye toplanır), duraklat(bool), alta_in().
    sinyal `durum(bekleyen:int, duraklatildi:bool, oto:bool)`. Otomatik kayma: en alttaysa kayar; yukarı kaydırınca durur, 'Yeni mesajlar ↓' çıkar.
    en_cok=300 mesaj. yayinci=slug verilirse o nick'in satırı vurgulanır."""
    durum = Signal(int, bool, bool)
    devam_istendi = Signal()          # durmuşken 'Yeni mesajlar' düğmesine basıldı
    PAKET_MS = 150            # mesajlar 150 ms'lik paketlerle eklenir (tek tek yeniden düzen yok)
    def __init__(self, en_cok=500, yayinci=None, parent=None):
        super().__init__(parent)
        self.setObjectName("ChatAkisi")
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        self.model = _ChatModel(en_cok); self.liste = _Liste(); self.liste.setModel(self.model)
        self.td = _ChatTemsilci(self.liste, yayinci); self.liste.setItemDelegate(self.td)
        self.liste.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel); self.liste.setSelectionMode(QAbstractItemView.SingleSelection)
        self.liste.setEditTriggers(QAbstractItemView.NoEditTriggers); self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.liste.setUniformItemSizes(False); self.liste.setContextMenuPolicy(Qt.CustomContextMenu)
        self.liste.setFrameShape(QFrame.NoFrame); self.liste.setMouseTracking(True)
        self.liste.customContextMenuRequested.connect(self._menu)
        v.addWidget(self.liste)
        self.oto = True; self.duraklat_ = False; self._tampon = []; self._bekleyen = 0; self._prog = False
        self.hizali = False; self.saat_kaynagi = None; self._bekle = []; self._idler = set()   # hizalı mod (canlı video saatine göre)
        sb = self.liste.verticalScrollBar(); sb.valueChanged.connect(self._kaydi); sb.rangeChanged.connect(self._aralik)
        self.t = QTimer(self); self.t.setInterval(self.PAKET_MS); self.t.timeout.connect(self._bosalt)   # yalnız iş varken çalışır
        self.yeni = QPushButton("Yeni mesajlar", self.liste.viewport()); self.yeni.setIcon(ikon("arrow-down", 16, T.YAZI_TERS)); self.yeni.setCursor(Qt.PointingHandCursor)
        self.yeni.setStyleSheet(f"QPushButton{{background:{T.SARI}; color:{T.YAZI_TERS}; border:none; border-radius:14px; padding:0 14px; min-height:28px; font-weight:700; font-size:12px;}}"
                                f"QPushButton:hover{{background:#FFE08F;}}")
        self.yeni.clicked.connect(self.alta_in); self.yeni.hide()
        self.solma = _Solma(self.liste.viewport()); self.solma.show()
        self.bos = QLabel("", self.liste.viewport()); self.bos.setAlignment(Qt.AlignCenter); self.bos.setWordWrap(True)
        self.bos.setStyleSheet(f"color:{T.YAZI2}; font-size:14px; padding:24px;"); self.bos.hide()

    # ---- dış API
    def hizali_ata(self, acik, kaynak=None):
        """Hizalı mod (docs/tasarim.md §17.1): canli_ekle() mesajları, `kaynak()` (videonun oynattığı Kick zamanı, unix sn) mesajın
        saatine ulaşınca TEK TEK düşer. kaynak None döndürürse (video yok/eşleme geçersiz) gecikmesiz akar. En çok 15 sn bekler."""
        self.hizali = bool(acik); self.saat_kaynagi = kaynak if acik else None
        if not acik: self._hizali_birak(hepsi=True)
    def canli_ekle(self, msgs):
        """Canlı akıştan gelen yeni mesajlar: hizalı modda saat bekler, değilse hemen `ekle`. Aynı mesaj_id iki kez eklenmez."""
        yeni = []
        for m in msgs:
            i = getattr(m, "mesaj_id", None)
            if i:
                if i in self._idler: continue
                self._idler.add(i)
                if len(self._idler) > 1500: self._idler = set(list(self._idler)[-600:])
            yeni.append(m)
        if not self.hizali: self.ekle(yeni); return
        t = time.monotonic(); self._bekle += [(t, m) for m in yeni]; self._bekle.sort(key=lambda x: getattr(x[1], "zaman", 0)); self._zaman()
    def _hizali_birak(self, hepsi=False):
        if not self._bekle: return
        simdi = time.monotonic()
        try: pdt = self.saat_kaynagi() if (self.saat_kaynagi and not hepsi) else None
        except Exception: pdt = None
        cik = []; kal = []
        for t, m in self._bekle:
            if hepsi or pdt is None or getattr(m, "zaman", 0) <= pdt or simdi - t > 15.0: cik.append(m)
            else: kal.append((t, m))
        self._bekle = kal
        if cik: self.ekle(cik)
    def ilk_yukle(self, msgs):
        self._bekle.clear(); self._idler = {getattr(m, "mesaj_id", None) for m in msgs} - {None}
        self._tampon.clear(); self._bekleyen = 0; self.model.sifirla(list(msgs)); self.oto = True
        self._sonra(self.alta_in); self._bildir(); self._bos_goster()
    def ekle(self, msgs):
        self._tampon += list(msgs)
        if len(self._tampon) > self.model.en_cok: del self._tampon[:-self.model.en_cok]      # hiç gösterilemeyecek eski mesajlar tutulmaz
        self._zaman()
        if self.duraklat_: self._bildir(); self._yeni_goster()
    def duraklat(self, a):
        self.duraklat_ = a
        if not a: self._bosalt(); self.yeni.hide()
        elif self._tampon: self._yeni_goster()
        self._bildir()
    def soluk(self, a): self.td.soluk = a; self.liste.viewport().update()
    def bos_metin(self, m):
        """Liste boşken ortada gösterilecek metin ('' = gizle)."""
        self._bos_m = m; self._bos_goster()
    def mesaj_sayisi(self): return self.model.rowCount()
    def en_yeni_zaman(self):
        """Ekranda görünen en yeni satırın Kick created_at'i (epoch sn); satır yoksa None."""
        l = self.model.l
        return float(getattr(l[-1], "zaman", 0) or 0) or None if l else None
    def alta_in(self):
        if self.duraklat_: self.devam_istendi.emit(); self.duraklat(False)
        self.oto = True; self._bekleyen = 0; self._prog = True
        self.liste.scrollToBottom(); self._prog = False; self.yeni.hide(); self._bildir()

    # ---- iç
    def _bos_goster(self):
        m = getattr(self, "_bos_m", "")
        self.bos.setVisible(bool(m) and self.model.rowCount() == 0); self.bos.setText(m); self._yerlestir()
    def _zaman(self):
        if not self.t.isActive(): self.t.start()
    def yenile_ekran(self): self._bosalt()
    def _bosalt(self):
        if self._bekle: self._hizali_birak()
        if self._ertele(): self.t.stop(); return                 # görünmezken eklenmez; görününce tek seferde
        if not self._bekle: self.t.stop()
        if self.duraklat_ or not self._tampon: return
        t, self._tampon = self._tampon, []
        self.model.ekle(t)
        if self.oto: self._sonra(self._alta_sessiz)
        else: self._bekleyen += len(t); self._yeni_goster()
        self._bildir(); self._bos_goster()
    def _sonra(self, fn):
        """Pencere kapanırken silinmiş nesneye erişmeyen güvenli singleShot."""
        def g():
            if shiboken6.isValid(self) and shiboken6.isValid(self.liste): fn()
        QTimer.singleShot(0, g)
    def _alta_sessiz(self):
        if not (shiboken6.isValid(self) and shiboken6.isValid(self.liste)): return
        self._prog = True; self.liste.scrollToBottom(); self._prog = False
    def _aralik(self, a, b):
        if self.oto and not self._prog: self._sonra(self._alta_sessiz)
    def _kaydi(self, v):
        if self._prog: return
        sb = self.liste.verticalScrollBar(); alta = v >= sb.maximum() - 6
        if alta and not self.oto: self.oto = True; self._bekleyen = 0; self.yeni.hide(); self._bildir()
        elif not alta and self.oto: self.oto = False; self._bildir()
    def _yeni_goster(self):
        n = len(self._tampon) if self.duraklat_ else self._bekleyen
        if self.hizali: self.yeni.setText(f"Canlıya dön · {n} yeni" if n else "Canlıya dön")
        else: self.yeni.setText(f"Yeni mesajlar ({n})" if n else "Yeni mesajlar")
        self.yeni.adjustSize(); self.yeni.show(); self._yerlestir()
    def _yerlestir(self):
        vp = self.liste.viewport()
        self.yeni.move((vp.width() - self.yeni.width()) // 2, vp.height() - self.yeni.height() - 12); self.yeni.raise_()
        self.bos.setGeometry(0, 0, vp.width(), vp.height()); self.solma.setGeometry(0, 0, vp.width(), 22); self.solma.raise_()
    def _bildir(self): self.durum.emit(len(self._tampon) if self.duraklat_ else self._bekleyen, self.duraklat_, self.oto)
    def resizeEvent(self, e):
        super().resizeEvent(e); self.td._c.clear(); self.liste.doItemsLayout(); self._yerlestir()
        if self.oto: self._sonra(self._alta_sessiz)
    def _menu(self, pos):
        idx = self.liste.indexAt(pos); msg = idx.data(Qt.UserRole) if idx.isValid() else None
        if not msg: return
        m = QMenu(self); a1 = m.addAction("Nick'i kopyala"); a2 = m.addAction("Mesajı kopyala")
        s = m.exec(self.liste.viewport().mapToGlobal(pos))
        if s == a1: QGuiApplication.clipboard().setText(msg.nick)
        elif s == a2: QGuiApplication.clipboard().setText(getattr(msg, "icerik", "") or "")
    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Copy):
            idx = self.liste.currentIndex(); msg = idx.data(Qt.UserRole) if idx.isValid() else None
            if msg: QGuiApplication.clipboard().setText(f"{msg.nick}: {msg.icerik}"); return
        super().keyPressEvent(e)

class _Solma(QWidget):
    """Üstte kesilen satırı nazikçe soldurur (yarım satır görünmesin)."""
    def __init__(self, p):
        super().__init__(p); self.setAttribute(Qt.WA_TransparentForMouseEvents)
    def paintEvent(self, e):
        g = QLinearGradient(0, 0, 0, self.height()); g.setColorAt(0, QColor(T.KART)); c = QColor(T.KART); c.setAlpha(0); g.setColorAt(1, c)
        QPainter(self).fillRect(self.rect(), g)

class _Liste(QListView):
    hover_satir = -1
    def mouseMoveEvent(self, e):
        i = self.indexAt(e.position().toPoint()).row()
        if i != self.hover_satir: self.hover_satir = i; self.viewport().update()
        super().mouseMoveEvent(e)
    def leaveEvent(self, e): self.hover_satir = -1; self.viewport().update(); super().leaveEvent(e)


# =============================================================== onay diyaloğu (F1 içi basit sürüm)
def onay_sor(parent, baslik, metin, sag="Tamam", sol="Vazgeç", tehlikeli=False):
    """Modal onay; True = sağ düğme. (F2'nin Onay bileşeni gelirse ona geçilebilir.)"""
    from PySide6.QtWidgets import QDialog
    d = QDialog(parent); d.setWindowFlag(Qt.FramelessWindowHint, True); d.setModal(True); d.setFixedWidth(440)
    d.setStyleSheet(f"QDialog{{background:{T.YUKSELTILMIS}; border:1px solid {T.CIZGI_GUCLU}; border-radius:{T.R_DIYALOG}px;}}")
    v = QVBoxLayout(d); v.setContentsMargins(24, 24, 24, 20); v.setSpacing(12)
    v.addWidget(etiket(baslik, "baslik2")); m = etiket(metin, "govde", T.YAZI2); m.setWordWrap(True); v.addWidget(m)
    h = QHBoxLayout(); h.addStretch(1); a = Dugme(sol, "ikincil"); b = Dugme(sag, "tehlike" if tehlikeli else "birincil")
    a.clicked.connect(d.reject); b.clicked.connect(d.accept); h.addWidget(a); h.addWidget(b); v.addSpacing(8); v.addLayout(h); b.setFocus()
    return d.exec() == QDialog.DialogCode.Accepted
