"""4: kesilme/taşma. Her görünür QLabel/QPushButton metni sığmalı; sığmıyorsa eliding + tooltip olmalı. Düğmeler pencere içinde."""
import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QAbstractScrollArea, QLabel, QPushButton, QScrollArea

BOYUTLAR = [(1280, 800), (1920, 1080)]
SAYFALAR = ["ana", "olaylar", "ayarlar", "yayinci", "olay_detay", "yayinci_onizleme", "ayarlar_onizleme"]


def _git(p, sayfa):
    if sayfa == "yayinci_onizleme":      # önizleme açık ama "kapalı" paneli (mpv/GL yok); Yayıncı Detay video kartı + şerit yerleşimi
        k = p._onz_kopru; k.aktif = True; k.ayar["kapali"] = True; p.depo.canli_mi = lambda ad: True
        p.gezin("yayinci", ad="rraenee")
    elif sayfa == "ayarlar_onizleme": p.gezin("ayarlar", bolum="onizleme")
    elif sayfa == "yayinci": p.gezin("yayinci", ad="rraenee")
    elif sayfa == "olay_detay": p.gezin("olay_detay", olay=p.depo.olaylar[0])
    else: p.gezin(sayfa)


def _gorunur(w, p):
    if not w.isVisibleTo(p) or w.width() <= 0 or w.height() <= 0: return False
    # kaydırma alanının kırptığı (görüntü alanı dışındaki) parçalar sayılmaz
    a = w.parentWidget()
    while a and a is not p:
        if isinstance(a, QAbstractScrollArea):
            vp = a.viewport(); r = QRect(w.mapTo(vp, w.rect().topLeft()), w.size())
            return vp.rect().intersects(r)
        a = a.parentWidget()
    return True


def _metin_sigmiyor(w):
    t = w.text().replace("&&", "&")
    if not t.strip() or "<" in t: return None
    if isinstance(w, QLabel) and (w.wordWrap() or w.pixmap() is not None and not w.pixmap().isNull()): return None
    fm = QFontMetrics(w.font()); gerek = fm.horizontalAdvance(t)
    if isinstance(w, QPushButton):
        ic = w.rect().width() - 12 - (w.iconSize().width() + 6 if not w.icon().isNull() else 0)
    else:
        m = w.contentsMargins(); ic = w.contentsRect().width() - m.left() - m.right() + m.left() + m.right()
    return (gerek, ic) if gerek > ic + 1 else None


def tara(p):
    sorunlar = []
    for w in p.findChildren(QLabel) + p.findChildren(QPushButton):
        if not _gorunur(w, p): continue
        s = _metin_sigmiyor(w)
        if s and not w.toolTip():
            sorunlar.append(f"{type(w).__name__}({w.objectName() or ''}) '{w.text()[:40]}' gerek={s[0]} var={s[1]} tooltip yok")
    return sorunlar


@pytest.mark.parametrize("boyut", BOYUTLAR, ids=lambda b: f"{b[0]}x{b[1]}")
@pytest.mark.parametrize("sayfa", SAYFALAR)
def test_metin_sigiyor_ya_da_tooltip(pencere_yap, onz, qtbot, boyut, sayfa):
    p = pencere_yap(boyut); _git(p, sayfa); qtbot.wait(500)
    s = tara(p)
    assert not s, "\n".join(s[:15])


@pytest.mark.parametrize("boyut", BOYUTLAR, ids=lambda b: f"{b[0]}x{b[1]}")
@pytest.mark.parametrize("sayfa", SAYFALAR)
def test_dugmeler_pencere_icinde(pencere_yap, onz, qtbot, boyut, sayfa):
    p = pencere_yap(boyut); _git(p, sayfa); qtbot.wait(400)
    taşan = []
    for b in p.findChildren(QPushButton):
        if not _gorunur(b, p): continue
        r = QRect(b.mapTo(p, b.rect().topLeft()), b.size())
        if r.left() < 0 or r.right() > p.width() or r.left() < 0:
            taşan.append(f"{b.text()!r} x={r.left()}..{r.right()} pencere={p.width()}")
        if b.sizeHint().isValid() and b.text() and b.width() < QFontMetrics(b.font()).horizontalAdvance(b.text()) and not b.toolTip():
            taşan.append(f"{b.text()!r} düğme metinden dar")
    assert not taşan, taşan[:10]


@pytest.mark.parametrize("boyut", BOYUTLAR, ids=lambda b: f"{b[0]}x{b[1]}")
def test_ust_cubuk_cipleri_sigar(pencere_yap, boyut):
    p = pencere_yap(boyut)
    cipler = [c for c in p.cipler.values() if c.isVisibleTo(p)]
    assert cipler
    solu = p.baslik.mapTo(p, p.baslik.rect().topRight()).x()
    onceki = 0
    for c in sorted(cipler, key=lambda c: c.mapTo(p, c.rect().topLeft()).x()):
        r = QRect(c.mapTo(p, c.rect().topLeft()), c.size())
        assert r.right() <= p.width(), f"{c.kisim} pencere dışında"
        assert r.left() >= onceki - 1, f"{c.kisim} öncekiyle çakışıyor"
        onceki = r.right()
        assert QFontMetrics(c.font()).horizontalAdvance(c.goruntulenen()) <= c.width()
    assert cipler and min(c.mapTo(p, c.rect().topLeft()).x() for c in cipler) >= solu, "çipler başlığın üstüne biniyor"


def test_tarayici_kendini_dogrular(pencere_yap, qtbot):
    """Tarayıcının gerçekten bir şey yakaladığını ve yeterince widget gördüğünü doğrular (yanlış-yeşil önlemi)."""
    p = pencere_yap()
    assert sum(1 for w in p.findChildren(QLabel) if _gorunur(w, p)) > 40
    k = QLabel("çok uzun bir metin burada taşmalı", p.sayfa("ana")); k.setFixedWidth(30); k.move(5, 5); k.show()
    assert _metin_sigmiyor(k) is not None
