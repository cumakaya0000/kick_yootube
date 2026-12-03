"""Duyarlı düzen: 1280x720, 1024x640, 800x600'de her ekranda (a) kardeş widget çakışması yok, (b) düğme metni kesik değil,
(c) görünür alan dışına taşan düğme/çip yok. Offscreen görüntüler scratchpad/duyarli/ altına kaydedilir."""
import itertools
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (QAbstractScrollArea, QComboBox, QLabel, QLineEdit, QPushButton, QScrollArea, QWidget)

BOYUTLAR = [(1280, 720), (1024, 640), (800, 600)]
import os
import tempfile
GORSEL = Path(os.environ.get("OLAYANI_TEST_GORSEL") or tempfile.gettempdir()) / "olayani_test_gorsel" / "duyarli"
AYAR_BOLUMLERI = ["yayincilar", "tespit", "kesit", "onizleme", "gorseller", "bildirimler", "indirme", "baslangic", "ag", "tunel", "baglanti", "kick", "sinirlar"]
EKRANLAR = ["ana", "yayinci", "olaylar", "olay_detay"] + [f"ayarlar_{b}" for b in AYAR_BOLUMLERI]


@pytest.fixture(autouse=True)
def _sahte_medya_gurultusu():
    """Sahte (küçük) mp4 dosyaları Qt multimedia'dan 'Could not open media' uyarısı getirir; düzen testiyle ilgisiz, süzülür."""
    import conftest
    yield
    conftest._mesajlar[:] = [m for m in conftest._mesajlar if "mediadataholder" not in m]


def _git(p, e):
    if e == "yayinci": p.gezin("yayinci", ad="rraenee")
    elif e == "olay_detay": p.gezin("olay_detay", olay=p.depo.olaylar[0])
    elif e.startswith("ayarlar_"): p.gezin("ayarlar", bolum=e[8:])
    else: p.gezin(e)


def _kirpilmis(w, p):
    """Kaydırma alanı görünümünün dışında kalıyorsa True (görünmez sayılır)."""
    a = w.parentWidget()
    while a and a is not p:
        if isinstance(a, QAbstractScrollArea):
            vp = a.viewport()
            if not vp.rect().intersects(QRect(w.mapTo(vp, w.rect().topLeft()), w.size())): return True
        a = a.parentWidget()
    return False


def _gorunur(w, p):
    return w.isVisibleTo(p) and w.width() > 2 and w.height() > 2 and not _kirpilmis(w, p)


def _r(w, p):
    return QRect(w.mapTo(p, w.rect().topLeft()), w.size())


def _kesik_dugme(w):
    t = w.text().replace("&&", "&")
    if not t.strip(): return None
    gerek = QFontMetrics(w.font()).horizontalAdvance(t)
    ic = w.width() - 12 - (w.iconSize().width() + 6 if not w.icon().isNull() else 0)
    return (gerek, ic) if gerek > ic + 1 else None


def _ata_kirpan(w, p):
    """w'nin yatayda tamamen sığmadığı ilk üst widget (kaydırma alanına kadar). Qt çocuğu üstünün sınırında keser: kesik görünür."""
    a = w.parentWidget()
    r = _r(w, p)
    while a and a is not p:
        if isinstance(a, QAbstractScrollArea) or isinstance(a.parentWidget(), QAbstractScrollArea): return None
        ra = _r(a, p)
        if a.isVisibleTo(p) and a.width() > 2 and (r.left() < ra.left() - 2 or r.right() > ra.right() + 2): return a
        a = a.parentWidget()
    return None


def tara(p):
    s = []
    kutular = [w for w in p.findChildren(QWidget) if isinstance(w, (QPushButton, QLineEdit, QComboBox)) or (isinstance(w, QLabel) and w.text().strip() and w.pixmap() is None)]
    kutular = [w for w in kutular if _gorunur(w, p) and w.objectName() != "qt_spinbox_lineedit"
               and not (isinstance(w, QLineEdit) and w.parentWidget() and isinstance(w.parentWidget(), (QComboBox,)))]
    for w in kutular:
        if isinstance(w, QPushButton):
            k = _kesik_dugme(w)
            if k: s.append(f"KESIK {type(w).__name__} '{w.text()[:30]}' gerek={k[0]} var={k[1]}")
        r = _r(w, p)
        if isinstance(w, QPushButton) and (r.left() < 0 or r.right() > p.width() or r.bottom() > p.height() + 0):
            vp_ici = False
            if r.left() < 0 or r.right() > p.width(): s.append(f"TASAN '{w.text()[:30]}' x={r.left()}..{r.right()} pencere={p.width()}")
    # üst widget tarafından yatayda kesilen (satırdan taşan) çocuk; kaydırma alanı dışında geçerli
    for w in kutular:
        a = _ata_kirpan(w, p)
        if a is not None: s.append(f"KIRPILMIS {type(w).__name__}'{(w.text() if hasattr(w, 'text') else '')[:22]}' ust={type(a).__name__}")
        if isinstance(w, QLabel) and not w.wordWrap() and w.text().strip() and w.textFormat() != Qt.RichText:
            if QFontMetrics(w.font()).horizontalAdvance(w.text()) > w.width() + 2 and not w.text().endswith("…") and w.toolTip() == "":
                s.append(f"KESIK_ETIKET '{w.text()[:30]}' gerek>{w.width()}")
    for a, b in itertools.combinations(kutular, 2):
        if a.isAncestorOf(b) or b.isAncestorOf(a): continue
        ra, rb = _r(a, p), _r(b, p); i = ra.intersected(rb)
        kardes = a.parentWidget() is b.parentWidget()
        # kardeşlerde 3 px, farklı üst widget'larda (ör. üst üste binen kartlar) küçüğün %35'i
        kucuk = min(ra.width() * ra.height(), rb.width() * rb.height())
        if (kardes and i.width() > 3 and i.height() > 3) or (not kardes and kucuk > 0 and i.width() * i.height() > .35 * kucuk and i.width() > 6 and i.height() > 6):
            ad = lambda w: f"{type(w).__name__}'{(w.text() if hasattr(w, 'text') else '')[:22]}'"
            s.append(f"CAKISMA {ad(a)} x {ad(b)} ({i.width()}x{i.height()})")
    # yatay kaydırma çubuğu: sayfa içi kaydırma alanları yatay taşmasın
    for sa in p.findChildren(QAbstractScrollArea):
        if sa.isVisibleTo(p) and sa.horizontalScrollBar().isVisible() and sa.horizontalScrollBar().maximum() > 0 and isinstance(sa, QScrollArea) and sa.maximumHeight() > 300:
            s.append(f"YATAY_KAYDIRMA {sa.objectName() or type(sa).__name__} tasma={sa.horizontalScrollBar().maximum()}")
    return s


def tara_ust(p):
    s = []
    cipler = [c for c in p.cipler.values() if c.isVisibleTo(p)]
    onceki = 0; solu = max((_r(w, p).right() for w in (p.baslik, p.yol_et) if w.isVisibleTo(p)), default=0)     # gizli başlık yer tutmaz
    for c in sorted(cipler, key=lambda c: _r(c, p).left()):
        r = _r(c, p)
        if r.right() > p.width(): s.append(f"cip {c.kisim} pencere disi")
        if r.left() < onceki - 1: s.append(f"cip {c.kisim} oncekiyle cakisiyor")
        if r.left() < solu: s.append(f"cip {c.kisim} baslik/yol ustune biniyor")
        if QFontMetrics(c.font()).horizontalAdvance(c.goruntulenen()) > c.width(): s.append(f"cip {c.kisim} metin kesik")
        if not c.toolTip(): s.append(f"cip {c.kisim} ipucu yok")
        onceki = r.right()
    if p.zil.isVisibleTo(p) and cipler and _r(p.zil, p).left() < onceki - 1: s.append("zil cipe biniyor")
    return s


@pytest.mark.parametrize("boyut", BOYUTLAR, ids=lambda b: f"{b[0]}x{b[1]}")
@pytest.mark.parametrize("ekran", EKRANLAR)
def test_duyarli(pencere_yap, onz, qtbot, boyut, ekran):
    p = pencere_yap(boyut); _git(p, ekran); qtbot.wait(450)
    assert (p.width(), p.height()) == boyut, "pencere istenen boyuta inemedi (minimumSize)"
    GORSEL.mkdir(parents=True, exist_ok=True)
    p.grab().save(str(GORSEL / f"{ekran}_{boyut[0]}x{boyut[1]}.png"))
    if ekran in ("ana", "yayinci", "olay_detay"): p.grab(QRect(232, 0, p.width() - 232, 56)).save(str(GORSEL / f"ust_cubuk_{ekran}_{boyut[0]}x{boyut[1]}.png"))
    s = tara(p) + tara_ust(p)
    assert not s, "\n".join(s[:15])


@pytest.mark.parametrize("boyut", BOYUTLAR, ids=lambda b: f"{b[0]}x{b[1]}")
def test_duyarli_bant_ve_panel(pencere_yap, onz, qtbot, boyut):
    """Uyarı bandı görünürken de (tünel adresi değişti) çakışma/kesik yok."""
    p = pencere_yap(boyut); p.gezin("olaylar"); qtbot.wait(300)
    b = getattr(p, "bant", None)
    if b is not None and hasattr(b, "show"): b.show()
    qtbot.wait(200)
    s = tara(p) + tara_ust(p)
    assert not s, "\n".join(s[:15])


def test_tarayici_kendini_dogrular(pencere_yap, qtbot):
    p = pencere_yap((1280, 720)); p.gezin("ana"); qtbot.wait(200)
    a = QPushButton("Uzun düğme metni", p.sayfa("ana")); b = QPushButton("Diğer", p.sayfa("ana"))
    a.setFixedWidth(30); a.move(5, 5); b.move(10, 5); a.show(); b.show()
    s = tara(p)
    assert any(x.startswith("KESIK") for x in s) and any(x.startswith("CAKISMA") for x in s)
