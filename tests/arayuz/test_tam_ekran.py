"""Tam ekran (ortak/tam_ekran.py): Wayland çöküş tuzağı (video widget'ı ASLA setFullScreen/showFullScreen/yeniden ebeveyn),
Yayıncı Detay CanliVideo + Olay Detay oynatıcısı. Offscreen; servis/mpv sahte; log yalnız geçici köke yazılır."""
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from test_ui_onizleme import SahteEkran as _SE, SahteMpv   # noqa: F401  (aynı klasör; taklit mpv/ekran)


class SahteEkran(_SE):
    def setGeometry(self, *a): pass
    def show(self): pass
    def lower(self): pass

GERCEK_LOG = Path(__file__).resolve().parents[2] / "logs" / "arayuz_tam_ekran.log"


@pytest.fixture(autouse=True)
def tuzak(monkeypatch):
    """Video widget'ı kendi başına tam ekrana alınırsa test düşer; pencere showFullScreen'i kaydedilir."""
    from PySide6.QtMultimediaWidgets import QVideoWidget
    cagri = SimpleNamespace(show_full=[])
    def yasak(self, *a): raise AssertionError("QVideoWidget.setFullScreen çağrıldı (Wayland çöküş tuzağı)")
    monkeypatch.setattr(QVideoWidget, "setFullScreen", yasak)
    orj = QWidget.showFullScreen
    def kayit(self, *a):
        cagri.show_full.append(self)
        return orj(self, *a)
    monkeypatch.setattr(QWidget, "showFullScreen", kayit)
    # log: önceki testlerden kalan dosya işleyicileri + önbellek bayrağı sıfırla (gerçek logs/'a yazmasın)
    lg = logging.getLogger("olayani.arayuz.tam_ekran")
    for h in [h for h in lg.handlers if isinstance(h, logging.FileHandler)]:
        lg.removeHandler(h); h.close()
    lg._dosya_hazir = False
    yield cagri
    for h in [h for h in lg.handlers if isinstance(h, logging.FileHandler)]:
        lg.removeHandler(h); h.close()
    lg._dosya_hazir = False


def _gercek_log_degismedi(once):
    assert (GERCEK_LOG.stat().st_mtime if GERCEK_LOG.exists() else None) == once, "gerçek logs/arayuz_tam_ekran.log'a yazıldı"


@pytest.fixture
def gozcu_log():
    return (GERCEK_LOG.stat().st_mtime if GERCEK_LOG.exists() else None)


# ------------------------------------------------------------------------------------------- Yayıncı Detay
@pytest.fixture
def yd(pencere_yap, onz, qtbot, monkeypatch):
    from arayuz.ortak.canli_video import CanliVideo
    mp = SahteMpv(); ekranlar = []
    def sahte_ac(self, a):
        e = SahteEkran(mp); self.ekran = e; ekranlar.append(e)
    monkeypatch.setattr(CanliVideo, "_mpv_ac", sahte_ac)
    p = pencere_yap(); k = p._onz_kopru; k.aktif = True
    monkeypatch.setattr(p.depo, "canli_mi", lambda ad: True)
    p.yayinciya_git("rraenee"); s = p.sayfa("yayinci"); qtbot.wait(500)
    qtbot.waitUntil(lambda: bool(ekranlar), timeout=5000)
    return SimpleNamespace(p=p, s=s, v=s.video, mp=mp, ekranlar=ekranlar, q=qtbot)


def _gorunur_kardesler(pencere):
    return {w for w in pencere.findChildren(QWidget) if w.isVisibleTo(pencere)}


def test_yd_giris_pencere_tam_ekran_ve_digerleri_gizli(yd, tuzak, gozcu_log):
    p, s, v = yd.p, yd.s, yd.v
    ata = v.parentWidget(); once = _gorunur_kardesler(p); yuklenen = list(yd.mp.yuklenen)
    assert s.tam.ac() is True and s.tam.aktif
    assert p in tuzak.show_full and v not in tuzak.show_full, "yalnız ana pencere showFullScreen olmalı"
    assert p.isFullScreen() and v.parentWidget() is ata and not v.isWindow()
    assert v.property("tamEkran") is True
    assert not s.sag_w.isVisibleTo(p), "chat sütunu tam ekranda gizli olmalı"
    assert not p.panel.isVisibleTo(p) if hasattr(p, "panel") and p.panel is not None else True
    assert s.video.isVisibleTo(p)
    gizlenen = once - _gorunur_kardesler(p)
    assert len(gizlenen) > 5
    # çıkış: görünürlük + boyut + pencere durumu geri gelir
    s.tam.kapat(); yd.q.wait(100)
    assert not s.tam.aktif and not p.isFullScreen() and v.property("tamEkran") is False
    assert v.parentWidget() is ata and _gorunur_kardesler(p) >= once - {w for w in once if not w.isVisibleTo(p)}
    assert s.sag_w.isVisibleTo(p)
    assert yd.mp.yuklenen == yuklenen and len(yd.ekranlar) == 1 and yd.ekranlar[0].birakildi == 0 and yd.v.ekran is yd.ekranlar[0]
    _gercek_log_degismedi(gozcu_log)


def test_yd_boyut_ve_yerlesim_geri_gelir(yd):
    p, s, v = yd.p, yd.s, yd.v
    b0 = (v.minimumSize(), v.maximumSize(), v.sizePolicy().horizontalPolicy())
    zincir = []; w = v
    while w is not None and w is not p:
        zincir.append((w, w.minimumSize(), w.maximumSize())); w = w.parentWidget()
    s.tam.ac(); yd.q.wait(100)
    assert v.maximumWidth() == 16777215
    s.tam.kapat(); yd.q.wait(100)
    assert (v.minimumSize(), v.maximumSize(), v.sizePolicy().horizontalPolicy()) == b0
    for w, mn, mx in zincir:
        assert w.minimumSize() == mn and w.maximumSize() == mx, w


def test_yd_esc_cift_tik_ve_dugme(yd, qtbot, tuzak):
    p, s, v = yd.p, yd.s, yd.v
    v.tam_ekran_istendi.emit(); qtbot.wait(50)
    assert s.tam.aktif
    p._esc(); qtbot.wait(50)
    assert not s.tam.aktif and not p.isFullScreen(), "Esc çıkmalı"
    qtbot.mouseDClick(v, Qt.LeftButton); qtbot.waitUntil(lambda: s.tam.aktif, timeout=2000)
    assert v not in tuzak.show_full
    qtbot.mouseDClick(v, Qt.LeftButton); qtbot.waitUntil(lambda: not s.tam.aktif, timeout=2000)
    assert not p.isFullScreen()
    # Esc tam ekranda değilken yutulmaz (panel/çekmece kapatma yoluna düşer)
    from arayuz.ortak.tam_ekran import esc_isle
    assert esc_isle() is False


def test_yd_sayfa_gizlenince_cikar(yd, qtbot):
    p, s = yd.p, yd.s
    s.tam.ac(); qtbot.wait(50)
    assert s.tam.aktif
    p.gezin("ana"); qtbot.wait(150)
    assert not s.tam.aktif and not p.isFullScreen()


def test_yd_icerde_hata_dusurmez_tmp_log(yd, qtbot, monkeypatch, gercek_kok, gozcu_log):
    from arayuz.ortak import tam_ekran as TE
    p, s = yd.p, yd.s
    def bozuk(self, k): raise RuntimeError("deneme hatası")
    monkeypatch.setattr(TE.TamEkran, "_zinciri_ac", bozuk)
    assert s.tam.ac() is False
    assert not s.tam.aktif and not p.isFullScreen() and s.sag_w.isVisibleTo(p)
    tmp_log = gercek_kok.root / "logs" / "arayuz_tam_ekran.log"
    assert tmp_log.exists() and "deneme hatası" in tmp_log.read_text(encoding="utf-8")
    _gercek_log_degismedi(gozcu_log)
    # uygulama hâlâ çalışıyor: ikinci deneme de düşürmez
    assert s.tam.ac() is False and s.tam.degistir() is False


def test_yd_pencere_durumu_geri_gelir(yd, qtbot):
    p, s = yd.p, yd.s
    boy = p.size(); s.tam.ac(); qtbot.wait(100); s.tam.kapat(); qtbot.wait(200)
    assert not p.isFullScreen() and p.size() == boy


# ------------------------------------------------------------------------------------------- Olay Detay
@pytest.fixture
def od(pencere_yap, f2, modal_sahte, qtbot, gercek_kok):
    from test_ui_olay_detay import olay_kesitsiz
    modal_sahte.kur(); olay_kesitsiz(gercek_kok.root)
    p = pencere_yap(); o = next(x for x in p.depo.olaylar if x.no == 5)
    p.olay_ac(o); s = p.sayfa("olay_detay")
    qtbot.waitUntil(lambda: s.paket is not None, timeout=15000); qtbot.wait(300)
    oy = s.oynatici
    if oy.video is None:
        pytest.skip("QtMultimedia yok")
    cag = []
    oy.oynat = SimpleNamespace(duration=lambda: 30000, position=lambda: 12345, stop=lambda: cag.append("stop"), pause=lambda: cag.append("pause"),
                               setSource=lambda *a: cag.append("setSource"), source=lambda: "kaynak")
    oy._yol = "/x/kesit.mp4"; oy.sekme = "kesit"
    oy._guncelle_kaynak = lambda *a, **k: None          # arka plan yenilemesi (kesit dosyası yok) taklit kaynağı sıfırlamasın
    oy.yigin.setCurrentWidget(oy.video); oy.kontrol.show(); oy.b_an.setEnabled(True); qtbot.wait(100)
    cag.clear()
    return SimpleNamespace(p=p, s=s, oy=oy, cag=cag, q=qtbot)


def test_od_giris_cikis(od, tuzak, gozcu_log):
    p, oy, q = od.p, od.oy, od.q
    ata = oy.video.parentWidget(); once = _gorunur_kardesler(p)
    oy.tam_ekran(); q.wait(100)
    assert oy.tam_aktif and p.isFullScreen() and p in tuzak.show_full and oy.video not in tuzak.show_full
    assert oy.video.parentWidget() is ata and not oy.video.isWindow()
    assert oy.kontrol.isVisibleTo(p) and oy.b_an.isVisibleTo(p), "kontrol çubuğu + 'Asıl an burada' tam ekranda görünmeli"
    assert not oy.sekmeler.isVisibleTo(p) and not oy.klip_seridi.isVisibleTo(p)
    assert len(once - _gorunur_kardesler(p)) > 3
    assert od.cag == [], f"tam ekran oynatmayı/kaynağı bozmamalı: {od.cag}"
    assert oy.oynat.position() == 12345 and oy._yol == "/x/kesit.mp4" and oy.sekme == "kesit"
    oy.tam_ekran(); q.wait(100)
    assert not oy.tam_aktif and not p.isFullScreen()
    assert od.cag == [] and oy.kutu.minimumSize() == oy.kutu.maximumSize(), "kutu sabit boyutu geri gelmeli"
    # çıkışta yerleşim 150 ms ertelenip bir kez yeniden kurulur (v3); sekmeler o sırada geçici gizli olabilir
    q.waitUntil(lambda: oy.sekmeler.isVisibleTo(p), timeout=2000)
    _gercek_log_degismedi(gozcu_log)


def test_od_esc_f_cift_tik_ve_gizlenince(od, tuzak):
    p, oy, q = od.p, od.oy, od.q
    q.mouseDClick(oy.video, Qt.LeftButton); q.waitUntil(lambda: oy.tam_aktif, timeout=2000)
    p._esc(); q.wait(50)
    assert not oy.tam_aktif and not p.isFullScreen()
    q.keyClick(oy.video, Qt.Key_F); q.waitUntil(lambda: oy.tam_aktif, timeout=2000)
    q.keyClick(oy.video, Qt.Key_F); q.waitUntil(lambda: not oy.tam_aktif, timeout=2000)
    oy.tam_ekran(); assert oy.tam_aktif
    p.gezin("olaylar"); q.wait(200)           # sayfa gizlenince
    assert not oy.tam_aktif and not p.isFullScreen()
    assert oy.video not in tuzak.show_full


def test_od_hata_dusurmez(od, monkeypatch, gozcu_log, gercek_kok):
    from arayuz.ortak import tam_ekran as TE
    p, oy = od.p, od.oy
    monkeypatch.setattr(TE.TamEkran, "_zinciri_ac", lambda self, k: (_ for _ in ()).throw(RuntimeError("od deneme hatası")))
    oy.tam_ekran()
    assert not oy.tam_aktif and not p.isFullScreen() and oy.sekmeler.isVisibleTo(p)
    assert oy.kutu.minimumSize() == oy.kutu.maximumSize()
    tmp_log = gercek_kok.root / "logs" / "arayuz_tam_ekran.log"
    assert tmp_log.exists() and "od deneme hatası" in tmp_log.read_text(encoding="utf-8")
    _gercek_log_degismedi(gozcu_log)


# ------------------------------------------------------------------------------------------- yerel (native) alt pencere yok + döngü + hız
def _yerel_olanlar(pencere):
    """Üst pencere dışında yerel pencere/alt yüzey taşıyan widget'lar (QVideoWidget/QWindowContainer dahil)."""
    kotu = []
    for w in pencere.findChildren(QWidget):
        ad = w.metaObject().className()
        if w.testAttribute(Qt.WA_NativeWindow) or w.windowHandle() is not None or ad in ("QWindowContainer", "QVideoWidget"):
            kotu.append(ad)
    return kotu


def _giris_cikis_dongusu(p, video, ac_kapat, q, konum_oku=None, tekrar=20):
    from time import perf_counter
    sureler = []
    for _ in range(tekrar):
        t0 = perf_counter(); ac_kapat(); q.wait(1)
        assert p.isFullScreen()
        sureler.append(perf_counter() - t0)
        assert video.property("tamEkran") is True and _yerel_olanlar(p) == []
        ac_kapat(); q.wait(1)
        assert not p.isFullScreen() and not video.property("tamEkran")
        assert _yerel_olanlar(p) == []
        if konum_oku: assert konum_oku() == 12345, "konum korunmalı"
    print(f"GIRIS sn: max={max(sureler):.3f} ort={sum(sureler)/len(sureler):.3f}")
    assert max(sureler) < 0.5, f"giriş uygulama tarafında yavaş: {max(sureler):.3f} sn"
    return sureler


def test_od_video_yerel_degil_ve_dongu(od):
    oy, p, q = od.oy, od.p, od.q
    from arayuz.ortak.video_yuzey import VideoYuzey
    v0 = oy.video
    assert isinstance(v0, VideoYuzey) and _yerel_olanlar(p) == []
    _giris_cikis_dongusu(p, v0, oy.tam_ekran, q, konum_oku=oy.oynat.position)
    assert oy.video is v0 and od.cag == []


def test_yd_video_yerel_degil_ve_dongu(yd):
    p, s, v, q = yd.p, yd.s, yd.v, yd.q
    assert _yerel_olanlar(p) == []
    ekran = v.ekran
    _giris_cikis_dongusu(p, v, s.tam.degistir, q)
    assert v.ekran is ekran and len(yd.ekranlar) == 1, "canlı video yeniden kurulmamalı"


@pytest.mark.skipif(not __import__("os").environ.get("OLAYANI_TAM_EKRAN_OLC"), reason="yalnız elle: gerçek ekranda süre ölçümü (QT_QPA_PLATFORM=wayland)")
def test_od_gercek_ekran_sure_olcumu(od):
    """Elle: OLAYANI_TAM_EKRAN_OLC=1 QT_QPA_PLATFORM=wayland pytest ... -s  (pencere kısa görünür). Girişte: ac() -> pencere ekran boyutunda."""
    from time import perf_counter
    oy, p, q = od.oy, od.p, od.q
    hedef = p.screen().size().width() - 50
    for i in range(3):
        t0 = perf_counter(); oy.tam_ekran(); t1 = perf_counter()
        q.waitUntil(lambda: p.width() >= hedef, timeout=8000); t2 = perf_counter(); q.wait(300)
        print(f"OLC giris {i}: ac()={t1 - t0:.3f}s  pencere tam boy={t2 - t0:.3f}s")
        t0 = perf_counter(); oy.tam_ekran(); q.waitUntil(lambda: not p.isFullScreen() and p.width() < hedef, timeout=8000)
        print(f"OLC cikis {i}: {perf_counter() - t0:.3f}s"); q.wait(300)
