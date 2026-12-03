"""Canlı önizleme arayüzü (tasarım §17, servis_api §14). Servis köprüsü TAKLİT: ağ yok, mpv yok (CanliVideo'ya sahte ekran/mpv verilir),
gerçek output/ ve data/ kullanılmaz. Köprü baslat() çağrılmaz; testler `k.aktif = True` ile açar."""
import time
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QLabel

@pytest.fixture(autouse=True)
def _genel_sinirlar_acik(gercek_kok):
    """Bu testler günlük MB alanını sınar; o alan yalnız genel 'İndirme ve veri sınırları' AÇIKKEN görünür (3 Aralık)."""
    from arayuz.ortak import sinirlar as SN
    import re
    y = gercek_kok.root / "config.yaml"; t = y.read_text(encoding="utf-8") if y.exists() else ""
    t = re.sub(r"(?m)^sinirlar:.*(?:\n[ \t]+.*)*\n?", "", t) + "\nsinirlar:\n  acik: true\n"          # servis de açık görsün (çip yoklaması)
    y.write_text(t, encoding="utf-8"); SN.ata(True); yield; SN.ata(False)



def _metin(w):
    return " ".join(l.text() for l in w.findChildren(QLabel) if l.text())


# ---------------------------------------------------------------- ortak taklit düzeneği
def _ayar_yuk(pencere_yap, qtbot):
    p = pencere_yap(); p.gezin("ayarlar"); s = p.sayfa("ayarlar")
    qtbot.waitUntil(lambda: bool(s.kayitli), timeout=10000); qtbot.wait(200)
    s.git("onizleme"); qtbot.wait(600)
    return p, s


# ---------------------------------------------------------------- Ayarlar → Önizleme
@pytest.fixture
def ayar(pencere_yap, onz, f2, modal_sahte, qtbot):
    modal_sahte.kur()
    p, s = _ayar_yuk(pencere_yap, qtbot)
    return SimpleNamespace(p=p, s=s, q=qtbot, onz=onz)


def test_ayar_varsayilan_ve_secenekler(ayar):
    s = ayar.s
    from arayuz.ekranlar.ayarlar_onizleme import SIKLIKLAR
    assert SIKLIKLAR == [4, 6, 10, 15, 60]
    assert s._deger("onizleme.kart_sikligi_sn") == 6 and s._deger("onizleme.acik") is True
    assert s._deger("onizleme.detay_video") is True and s._deger("onizleme.gunluk_sinir_mb") is None
    assert [b.text() if hasattr(b, "text") else b for b in s.onz_sik.bs] == [f"{x} sn" for x in SIKLIKLAR] if hasattr(s.onz_sik, "bs") else True
    assert s.onz_sinirsiz.isVisibleTo(s) and not s.onz_mb.isVisibleTo(s)
    assert s.nav["onizleme"].isChecked() and not s.degisiklik_var()


def test_kapaliyken_alanlar_pasif(ayar):
    s, q = ayar.s, ayar.q
    assert s.onz_ayrinti.isEnabled()
    s.an_onz.setChecked(False); q.wait(100)
    assert not s.onz_ayrinti.isEnabled() and s.onz_ayrinti.toolTip() == "Önizleme kapalı"
    assert s.degisiklik_var()
    s.an_onz.setChecked(True); q.wait(100)
    assert s.onz_ayrinti.isEnabled() and not s.degisiklik_var()


def test_sinir_sinirsiz_ve_mb_araligi(ayar):
    s, q = ayar.s, ayar.q
    s.an_onz_sinir.setChecked(True); q.wait(100)
    assert s.onz_mb.isVisibleTo(s) and not s.onz_sinirsiz.isVisibleTo(s)
    assert (s.onz_mb.minimum(), s.onz_mb.maximum()) == (0, 10_000_000) and s.onz_mb.value() == 500   # sessiz kıskaç yok
    h = s._onz_hata_et["gunluk_sinir_mb"]
    assert s._deger("onizleme.gunluk_sinir_mb") == 500 and not h.isVisibleTo(s)
    for v in (1, 9, 100001, 10_000_000):                  # aralık dışı: kıskaçlanmaz, hata + Kaydet pasif
        s.onz_mb.setValue(v); q.wait(100)
        assert s.onz_mb.value() == v and h.isVisibleTo(s) and "10 ile 100.000 MB arasında olmalı" in h.text(), v
        assert not s.b_kaydet.isEnabled(), v
    for v in (10, 100000):
        s.onz_mb.setValue(v); q.wait(100)
        assert not h.isVisibleTo(s) and s.b_kaydet.isEnabled(), v
    s.an_onz_sinir.setChecked(False); q.wait(50)
    assert s._deger("onizleme.gunluk_sinir_mb") is None and s.onz_sinirsiz.isVisibleTo(s)


def test_dogrulama_hatasi_kaydet_pasif(ayar):
    s, q = ayar.s, ayar.q
    s.an_onz_sinir.setChecked(True); s.onz_mb.setValue(5); q.wait(150)
    h = s._onz_hata_et["gunluk_sinir_mb"]
    assert h.isVisibleTo(s) and "10 ile 100.000 MB arasında olmalı" in h.text()
    assert not s.b_kaydet.isEnabled()


def test_kaydet_servisi_cagirir(ayar):
    s, q, onz = ayar.s, ayar.q, ayar.onz
    s.an_onz_sinir.setChecked(True); s.onz_mb.setValue(250); s.onz_sik.sec(0, yay=False); q.wait(100)
    assert s.b_kaydet.isEnabled()
    s.b_kaydet.click(); q.waitUntil(lambda: bool(onz.cagri("onizleme_ayar_kaydet")), timeout=8000)
    a = onz.cagri("onizleme_ayar_kaydet")[0][2]
    assert a == {"kart_sikligi_sn": 4, "gunluk_sinir_mb": 250}, a        # yalnız değişen alanlar
    q.waitUntil(lambda: not s.cubuk.isVisibleTo(s), timeout=8000)


def test_tahmin_metni_ve_canli_yok(ayar):
    s, q, onz = ayar.s, ayar.q, ayar.onz
    q.waitUntil(lambda: s.onz_tahmin.text() != "Tahmin hesaplanıyor…", timeout=5000)
    assert s.onz_tahmin.text() == "Şu an canlı yayıncı yok; veri harcanmıyor."
    s._onz_canli = 2; s._onz_tahmin_yaz({"kart_mb_saat": 60, "detay_mb_saat": 324}, 2, 6)
    assert s.onz_tahmin.text() == "2 canlı yayıncı · 6 sn → ~60 MB/saat · detay videosu ~324 MB/saat"
    s.an_onz_video.setChecked(False); s._onz_tahmin_yaz({"kart_mb_saat": 60, "detay_mb_saat": 324}, 2, 6)
    assert s.onz_tahmin.text().endswith("detay videosu kapalı")
    s.an_onz_sinir.setChecked(True); s.onz_mb.setValue(120); s._onz_bugun_mb = 0
    s._onz_tahmin_yaz({"kart_mb_saat": 60, "detay_mb_saat": 324}, 2, 6)
    assert s.onz_kalan.isVisibleTo(s) and "~2 saat yeter" in s.onz_kalan.text()
    s.an_onz.setChecked(False); s._onz_tahmin_yaz({"kart_mb_saat": 60, "detay_mb_saat": 324}, 2, 6)
    assert s.onz_tahmin.text() == "Önizleme kapalı; veri harcanmıyor." and not s.onz_kalan.isVisibleTo(s)


def test_bugun_kullanim_yazisi(ayar):
    s, q, onz = ayar.s, ayar.q, ayar.onz
    onz.kul["bugun_mb"] = 1234.4
    s._onz_yenile(); q.waitUntil(lambda: "1.234" in s.onz_bugun.text(), timeout=5000)
    assert s.onz_bugun.text() == "Bugün şimdiye kadar: 1.234 MB"


# ---------------------------------------------------------------- Üst çubuk çipi
@pytest.fixture
def cip(pencere_yap, onz, qtbot):
    p = pencere_yap(); qtbot.wait(300)
    k = p._onz_kopru
    toast = []
    m = p.merkez
    monkey = m.toasts
    orj = monkey.goster
    monkey.goster = lambda *a, **kw: (toast.append((a, kw)), orj(*a, **kw))[1]
    return SimpleNamespace(p=p, k=k, c=p.cipler["onizleme"], q=qtbot, toast=toast, onz=onz)


def _yaz(cp, ayar=None, kul=None, dar=False):
    cp.p._onz_ayar.update(ayar or {}); cp.p._onz_kul = dict(kul or {})
    cp.p._onizleme_cipi_yaz(dar)
    return cp.c._m


def test_cip_sinirsiz_metin(cip):
    assert _yaz(cip, {"kapali": False, "gunluk_sinir_mb": None}, {"bugun_mb": 141.6}) == "Bugün önizleme 142 MB · tarama 0 MB"
    assert cip.c._ton == "normal"


def test_cip_sinirli_ve_yuzde90_turuncu(cip):
    assert _yaz(cip, {"kapali": False, "gunluk_sinir_mb": 500}, {"bugun_mb": 142, "sinir_mb": 500}) == "Bugün önizleme 142 MB · tarama 0 MB"       # v3.8: tek veri çipi; sınır ipucunda
    assert cip.c._ton == "normal" and "Önizleme sınırı: 500 MB" in cip.c.toolTip()
    _yaz(cip, None, {"bugun_mb": 400, "sinir_mb": 500}); assert cip.c._ton == "uyari"      # v3.8: %80 ve üstü turuncu
    _yaz(cip, None, {"bugun_mb": 399, "sinir_mb": 500}); assert cip.c._ton == "normal"


def test_cip_kapali_ve_dar_mod_ve_tooltip(cip):
    assert _yaz(cip, {"kapali": True}, {"bugun_mb": 5}) == "Önizleme kapalı · tarama 0 MB"
    assert cip.c._ik == "eye-off"
    _yaz(cip, {"kapali": False, "gunluk_sinir_mb": None}, {"bugun_mb": 142}, dar=True)
    assert cip.c._k == "142 / 0 MB" and cip.c._ik == "eye"        # v3.8: dar (XS) kısa metin "önizleme / tarama MB"
    assert "Bugün önizleme 142 MB · tarama 0 MB" in cip.c.toolTip()
    _yaz(cip, {"gunluk_sinir_mb": 500}, {"bugun_mb": 142, "sinir_mb": 500}, dar=True)
    assert cip.c._k == "142 / 0 MB" and "Önizleme sınırı: 500 MB" in cip.c.toolTip()


def test_cip_sinir_doldu_metni_ve_tek_toast(cip):
    kul = {"bugun_mb": 500, "sinir_mb": 500, "doldu": True}
    assert _yaz(cip, {"kapali": False, "gunluk_sinir_mb": 500}, kul) == "Önizleme durdu · sınır doldu"
    assert cip.c._ton == "uyari"
    for _ in range(4):                      # tekrar tekrar yazılsa / sinyal gelse de yığılmaz
        cip.p._onizleme_cipi_yaz(False); cip.k.sinir_doldu.emit()
    assert len(cip.toast) == 1, cip.toast
    assert cip.toast[0][1].get("anahtar") == "onizleme_sinir"
    _yaz(cip, None, {"bugun_mb": 10, "sinir_mb": 500})       # sınır kalktı → bayrak sıfırlanır, tekrar bildirilebilir
    _yaz(cip, None, kul); assert len(cip.toast) == 2
    assert _yaz(cip, None, kul, dar=True) == "Sınır doldu"


def test_cip_kopru_sinyalleri_gunceller(cip):
    cip.k.kullanim_degisti.emit({"bugun_mb": 77, "sinir_mb": 0}); cip.q.wait(50)
    assert cip.c._m == "Önizleme 77 MB · tarama 0 MB"          # 1280 genişlikte çip dar modda (v3.8 veri çipi)
    cip.k.ayar_degisti.emit({"kapali": True}); cip.q.wait(50)
    assert cip.c._m == "Önizleme kapalı · tarama 0 MB"


def test_cip_tiklayinca_ayarlar_onizleme(cip):
    cip.c.click(); cip.q.wait(300)
    assert cip.p.mevcut == "ayarlar" and cip.p.sayfa("ayarlar")._aktif == "onizleme"


# ---------------------------------------------------------------- CanliVideo (sahte mpv/ekran)
class SahteMpv:
    def __init__(self): self.time_pos = 10.0; self.idle_active = False; self.yuklenen = []; self.aid = "no"; self.mute = True; self.volume = 70
    def loadfile(self, u): self.yuklenen.append(u)


class SahteEkran:
    def __init__(self, mpv): self.mpv = mpv; self.birakildi = 0; self.silindi = False
    def birak(self): self.birakildi += 1
    def hide(self): pass
    def setParent(self, p): pass
    def deleteLater(self): self.silindi = True


@pytest.fixture
def video(pencere_yap, onz, qtbot, monkeypatch):
    """Yayıncı Detay'ı açılmış sayfa; CanliVideo._mpv_ac sahte ekran/mpv kurar (QOpenGLWidget/ağ yok)."""
    from arayuz.ortak.canli_video import CanliVideo
    mp = SahteMpv(); ekranlar = []

    def sahte_ac(self, a):
        e = SahteEkran(mp); self.ekran = e; ekranlar.append(e)
    monkeypatch.setattr(CanliVideo, "_mpv_ac", sahte_ac)
    p = pencere_yap(); k = p._onz_kopru; k.aktif = True
    k.detay_ac = k.detay_ac        # gerçek (sv taklit)
    monkeypatch.setattr(p.depo, "canli_mi", lambda ad: True)
    p.yayinciya_git("rraenee"); s = p.sayfa("yayinci"); qtbot.wait(400)
    return SimpleNamespace(p=p, s=s, k=k, v=s.video, mp=mp, ekranlar=ekranlar, onz=onz, q=qtbot)


@pytest.fixture
def video_gercek(pencere_yap, onz, qtbot, monkeypatch):
    """Gerçek CanliVideo._mpv_ac yolu: `mpv` modülü ve _Ekran taklit (GL/ağ yok); URL izin denetimi GERÇEK çalışır."""
    import sys
    from PySide6.QtCore import QObject, Signal
    from arayuz.ortak import canli_video as CV
    mp = SahteMpv(); ekranlar = []

    class Ekran(QObject):
        ilk_kare = Signal(); ctx_hazir = Signal(); ctx_hata = Signal(str)
        def __init__(self, parent=None): super().__init__(); self.mpv = None; self.birakildi = 0; ekranlar.append(self)
        def setGeometry(self, *a): pass
        def show(self): pass
        def hide(self): pass
        def lower(self): pass
        def birak(self): self.birakildi += 1
        def mpv_ata(self, m): self.mpv = m; self.ctx_hazir.emit()
    olus = {"hata": None}

    def MPV(**kw):
        if olus["hata"]: raise olus["hata"]
        return mp
    monkeypatch.setitem(sys.modules, "mpv", SimpleNamespace(MPV=MPV))
    monkeypatch.setattr(CV, "_Ekran", Ekran); monkeypatch.setattr(CV, "_mpv_onyukle", object())
    p = pencere_yap(); k = p._onz_kopru; k.aktif = True
    monkeypatch.setattr(p.depo, "canli_mi", lambda ad: True)
    p.yayinciya_git("rraenee"); s = p.sayfa("yayinci"); qtbot.wait(400)
    return SimpleNamespace(p=p, s=s, k=k, v=s.video, mp=mp, ekranlar=ekranlar, onz=onz, q=qtbot, olus=olus, CV=CV)


def _adres(video, **a):
    video.onz.c.clear()
    from olayani import servis
    video.v.depo.sv.onizleme_adresi = lambda k: {"mpv": {}, **a}


@pytest.mark.parametrize("url", ["file:///etc/passwd", "https://evil.com/x.m3u8", "http://playback.live-video.net/x.m3u8", "av://lavfi:testsrc2"])
def test_izin_disi_url_oynatilmaz(video_gercek, url):
    v, q, g = video_gercek.v, video_gercek.q, video_gercek
    q.waitUntil(lambda: bool(g.mp.yuklenen), timeout=3000)           # izinli ilk adres oynar
    v._durdur(); g.mp.yuklenen.clear()
    _adres(g, url=url)
    v._dene(); q.wait(600)
    assert g.mp.yuklenen == [], f"izin dışı adres loadfile edildi: {url}"
    assert not v.oynuyor_mu() and url not in _panel(v) and "evil" not in _panel(v)
    assert _panel(v) == "Görüntü alınamadı. Kendiliğinden yeniden denenecek.", _panel(v)   # sessiz, küçük hata paneli
    v._tekrar_t.stop()


def test_sahte_bayrakli_lavfi_kabul_bayraksiz_red(video_gercek):
    v, q, g = video_gercek.v, video_gercek.q, video_gercek
    assert g.CV.CanliVideo._url_ok({"url": "av://lavfi:testsrc2", "sahte": True})
    assert not g.CV.CanliVideo._url_ok({"url": "av://lavfi:testsrc2"})
    assert not g.CV.CanliVideo._url_ok({"url": "file:///x", "sahte": True})


def test_hata_metinlerinde_url_ve_jeton_gorunmez(video_gercek, caplog):
    import logging
    v, q, g = video_gercek.v, video_gercek.q, video_gercek
    sir = "https://playback.live-video.net/x.m3u8?token=ABCSECRET123&sig=ZZSECRET"
    assert "SECRET" not in g.CV._tem(f"hata {sir}") and "<url>" in g.CV._tem(f"hata {sir}")
    g.CV._tem("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sig_SECRET") == "<gizli>" or None
    assert "eyJ" not in g.CV._tem("jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.abc")
    v._durdur(); g.olus["hata"] = RuntimeError(f"bağlanamadı {sir}")
    with caplog.at_level(logging.DEBUG):
        v._dene(); q.wait(600)
    kayit = " ".join(r.getMessage() for r in caplog.records)
    assert "SECRET" not in kayit and "ABCSECRET" not in _panel(v) and "playback" not in _panel(v), kayit[:300]
    v._tekrar_t.stop()


def onar_komutu():
    """Kopyalanan komut: işletim sistemine uygun (mutlak) venv python yolu + 'kur.py --onar' (olayani.sistem.venv_arac)."""
    from arayuz.ortak.sistem import onar_komutu as k
    c = k(); assert c.endswith(" kur.py --onar") and "python" in c
    return c


def test_mpv_yok_program_eksik_ve_komut_kopyala(video_gercek):
    from PySide6.QtGui import QGuiApplication
    v, q, g = video_gercek.v, video_gercek.q, video_gercek
    v._durdur(); g.CV._mpv_onyukle = None
    v._dene(); q.wait(100)
    assert "Canlı video için gereken program eksik" in _panel(v) and "kur.py --onar" in _panel(v)
    assert v.panel.dugme.isVisibleTo(v) and v.panel.dugme.text().strip() == "Komutu kopyala"
    v.panel.dugme.click(); q.wait(100)
    assert QGuiApplication.clipboard().text() == onar_komutu()
    assert v.panel.dugme.text().strip() == "Kopyalandı"
    q.wait(2300); assert v.panel.dugme.text().strip() == "Komutu kopyala"


def test_mpv_import_hatasi_program_eksik(video_gercek):
    v, q, g = video_gercek.v, video_gercek.q, video_gercek
    v._durdur(); g.olus["hata"] = ImportError("libmpv.so bulunamadı")
    v._dene(); q.wait(600)
    assert "Canlı video için gereken program eksik" in _panel(v) and "kur.py --onar" in _panel(v)
    assert "libmpv" not in _panel(v)


def test_bant_kesit_programi_eksik_komutu_kopyala(pencere_yap, qtbot):
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QPushButton
    p = pencere_yap(); b = p.bant
    satir = b._satir_E(("arac_yok", 0)); satir.setParent(p); satir.show(); qtbot.wait(100)
    yazi = _metin(satir)
    assert "Kesit programı eksik" in yazi and "kur.py --onar" in yazi
    dugme = next(x for x in satir.findChildren(QPushButton) if x.text().strip() == "Komutu kopyala")
    assert not any(x.text().strip() == "Devam Et" for x in satir.findChildren(QPushButton))
    dugme.click(); qtbot.wait(100)
    assert dugme.text() == "Kopyalandı ✓" and QGuiApplication.clipboard().text() == onar_komutu()
    qtbot.wait(2300); assert dugme.text() == "Komutu kopyala"
    satir.deleteLater()


def _panel(v):
    return v.panel.yaz.text() if v.panel.isVisibleTo(v) else ""


def test_video_oynuyor_ve_panel_gizli(video):
    v, q = video.v, video.q
    q.waitUntil(lambda: bool(video.ekranlar), timeout=5000)
    q.waitUntil(lambda: v.oynuyor_mu(), timeout=5000)      # _tik 1 sn'de bir time_pos görür
    assert not v.panel.isVisibleTo(v) and v.rozet.isVisibleTo(v)


def test_video_paneli_cevrimdisi(video):
    v, q, s = video.v, video.q, video.s
    video.p.depo.canli_mi = lambda ad: False
    video.k.durumlar["rraenee"] = {"durum": "cevrimdisi"}
    v._durdur(); v._dene(); q.wait(100)
    assert _panel(v).startswith("Çevrimdışı") or _panel(v) == "Yayın bitti", _panel(v)
    assert not video.ekranlar or all(e.silindi for e in video.ekranlar)


def test_video_paneli_kapali_sinir_detay_kapali(video):
    v, k, q = video.v, video.k, video.q
    k.ayar["kapali"] = True; v._dene(); q.wait(50)
    assert _panel(v) == "Önizleme kapalı" and v.panel.dugme.text().strip() == "Ayarlar'dan aç"
    k.ayar["kapali"] = False; video.onz.durum["durum"] = "sinir_doldu"; k.durumlar["rraenee"] = {"durum": "sinir_doldu"}; v._dene()
    assert _panel(v) == "Bugünkü önizleme sınırı doldu." and v.panel.dugme.text().strip() == "Ayarlar'dan değiştir"
    k.durumlar["rraenee"] = {"durum": "detay_kapali"}; v._dene()
    assert _panel(v) == "Detay videosu kapalı"
    k.ayar["detay_video"] = False; k.durumlar["rraenee"] = {}; v._dene(); assert _panel(v) == "Detay videosu kapalı"
    v.gecici_ac(); q.wait(100); assert _panel(v) != "Detay videosu kapalı", "[Videoyu aç] geçici açmalı"


def test_video_panel_dugmesi_ayarlara_gider(video):
    v, k, q = video.v, video.k, video.q
    k.ayar["kapali"] = True; v._dene()
    v.panel.dugme.click(); q.wait(300)
    assert video.p.mevcut == "ayarlar" and video.p.sayfa("ayarlar")._aktif == "onizleme"


def test_video_hata_ve_yukleniyor_panelleri(video, monkeypatch):
    v, q = video.v, video.q
    v._durdur(); v._baglaniyor()
    assert _panel(v) == "Bağlanıyor…"
    v._hata("x", "ayrıntı")
    assert _panel(v) == "Görüntü alınamadı. Kendiliğinden yeniden denenecek." and v._tekrar_t.isActive()
    v._tekrar_t.stop()


def test_video_serbest_birakma_cikinca_ve_gizlenince(video):
    v, q, p, onz = video.v, video.q, video.p, video.onz
    q.waitUntil(lambda: v.video_var_mi(), timeout=5000)
    e = video.ekranlar[-1]
    onz.c.clear()
    p.gezin("ana"); q.wait(400)                       # detaydan çıkış
    assert not v.video_var_mi() and e.birakildi >= 1 and e.silindi, "mpv serbest bırakılmadı"
    assert any(x[0] == "onizleme_detay_acik" and x[1] == ("",) for x in onz.c), onz.c


def test_video_pencere_gizlenince_birakilir(video):
    v, k, q, onz = video.v, video.k, video.q, video.onz
    q.waitUntil(lambda: v.video_var_mi(), timeout=5000)
    e = video.ekranlar[-1]
    k.gorunur = False; k.gorunur_degisti.emit(False); q.wait(100)
    assert not v.video_var_mi() and e.birakildi >= 1
    # köprü yoklaması görünürlüğü servise bildirir
    onz.c.clear(); k.pencere_izle(video.p); video.p.hide(); k.gorunur = True; k._gorunur_yokla(); q.wait(300)
    assert any(x[0] == "onizleme_gorunur" and x[1] == (False,) for x in onz.c), onz.c


def test_gecikme_gostergesi_gecersizde_gizli_ve_atlama(video):
    v, s, onz, q = video.v, video.s, video.onz, video.q
    q.waitUntil(lambda: v.video_var_mi(), timeout=5000)
    v._alinan = True; v._baglan_t = time.monotonic()
    onz.konum.update(gecerli=True, canli_geride_sn=6.0, atla=False)
    v._tik(); q.wait(50)
    s.esleme.video_durumu("oynuyor"); s.esleme.geride_ata(6.0)
    assert s.esleme.isVisibleTo(s) and "6 sn geride" in s.esleme.yazi.text()
    onz.konum.update(gecerli=False)
    v._tik(); q.wait(50)
    assert s.esleme._g is None and "sn geride" not in s.esleme.yazi.text() and v.pdt_simdi() is None
    # atla=True -> loadfile + "Canlıya atlandı" + servise bildirim
    onz.konum.update(gecerli=True, canli_geride_sn=9.0, atla=True); v._son_atlama = 0
    onz.c.clear(); video.mp.yuklenen.clear()
    v._tik(); q.waitUntil(lambda: bool(video.mp.yuklenen), timeout=5000)
    assert v.ipucu.text() == "Canlıya atlandı" and v.ipucu.isVisibleTo(v)
    q.waitUntil(lambda: bool([x for x in onz.c if x[0] == "onizleme_canliya_atlandi"]), timeout=3000)


def test_ses_varsayilan_kapali_tek_tikla_acilir(video):
    v, q = video.v, video.q
    from arayuz.ortak import canli_video as CV
    CV._SES.update(acik=False, kanal=None)
    v.ac("rraenee"); q.waitUntil(lambda: v.video_var_mi(), timeout=5000)
    assert CV._SES["acik"] is False and v.ses_d.toolTip() == "Sesi aç"
    v.ses_d.click(); q.wait(50)
    assert CV._SES["acik"] is True and v.ses_d.toolTip() == "Sesi kapat"
    assert video.mp.aid == "auto" and video.mp.mute is False
    v.ac("elraenn"); assert CV._SES["acik"] is False, "yayıncı değişince ses yine kapalı başlamalı"
    CV._SES.update(acik=False, kanal=None)


# ---------------------------------------------------------------- ChatAkisi hizalı mod
def _msg(i, zaman):
    from olayani.chat import ChatMesaj
    return ChatMesaj(zaman=zaman, saat="00:00:00", mesaj_id=f"m{i}", nick=f"n{i}", renk=None, icerik=f"mesaj {i}", parcalar=[])


@pytest.fixture
def akis(qtbot, gercek_kok):
    from arayuz.ortak.bilesenler import ChatAkisi
    from arayuz.ortak import tema
    from PySide6.QtWidgets import QApplication
    tema.font_kur(QApplication.instance()); QApplication.instance().setStyleSheet(tema.qss())
    a = ChatAkisi(100); qtbot.addWidget(a); a.resize(400, 300); a.show()
    pdt = {"t": 1000.0}
    a.hizali_ata(True, lambda: pdt["t"])
    return SimpleNamespace(a=a, pdt=pdt, q=qtbot)


def test_hizali_mesaj_pdt_ulasinca_dusur(akis):
    a, q = akis.a, akis.q
    a.canli_ekle([_msg(1, 1001.0), _msg(2, 1002.0), _msg(3, 1005.0)])
    q.wait(300); assert a.mesaj_sayisi() == 0, "PDT'ye ulaşmadan düşmemeli"
    akis.pdt["t"] = 1001.5; q.wait(300); assert a.mesaj_sayisi() == 1
    akis.pdt["t"] = 1002.5; q.wait(300); assert a.mesaj_sayisi() == 2
    akis.pdt["t"] = 1010.0; q.wait(300); assert a.mesaj_sayisi() == 3


def test_hizali_konum_yoksa_hemen(akis):
    a, q = akis.a, akis.q
    a.hizali_ata(True, lambda: None)
    a.canli_ekle([_msg(1, 9999.0)]); q.wait(300)
    assert a.mesaj_sayisi() == 1


def test_hizali_en_cok_15_sn_bekler(akis, monkeypatch):
    a, q = akis.a, akis.q
    a.canli_ekle([_msg(1, 5000.0)]); q.wait(200); assert a.mesaj_sayisi() == 0
    a._bekle = [(t - 16.0, m) for t, m in a._bekle]; q.wait(300)
    assert a.mesaj_sayisi() == 1, "15 sn aşılınca eşitlenmemiş de olsa düşmeli"


def test_hizali_id_ile_tekrar_ayiklanir(akis):
    a, q = akis.a, akis.q
    a.canli_ekle([_msg(1, 900.0)]); a.canli_ekle([_msg(1, 900.0), _msg(2, 901.0)]); q.wait(300)
    assert a.mesaj_sayisi() == 2
    a.canli_ekle([_msg(2, 901.0)]); q.wait(300); assert a.mesaj_sayisi() == 2


def test_hizali_kapaninca_bekleyenler_hemen_akar(akis):
    a, q = akis.a, akis.q
    a.canli_ekle([_msg(1, 5000.0), _msg(2, 5001.0)]); q.wait(200); assert a.mesaj_sayisi() == 0
    a.hizali_ata(False); q.wait(300); assert a.mesaj_sayisi() == 2 and a.saat_kaynagi is None


def test_hizali_yukari_kaydirinca_durur_canliya_don(akis):
    a, q = akis.a, akis.q
    a.ilk_yukle([_msg(i, 100.0 + i) for i in range(10)]); q.wait(200)
    a.oto = False                                     # kullanıcı yukarı kaydırdı
    a.canli_ekle([_msg(20 + i, 500.0) for i in range(3)]); q.wait(300)
    assert a._bekleyen == 3 and a.yeni.isVisibleTo(a)
    assert a.yeni.text() == "Canlıya dön · 3 yeni", a.yeni.text()
    a.duraklat(True); a.canli_ekle([_msg(30, 500.0)]); q.wait(300)
    assert a.mesaj_sayisi() == 13, "duraklatılmışken model artmamalı"   # 10 + 3 önceki
    a.alta_in(); q.wait(300)
    assert a.oto and not a.yeni.isVisibleTo(a) and a.mesaj_sayisi() >= 11


def test_hizali_satir_siniri(akis):
    a, q = akis.a, akis.q
    a.canli_ekle([_msg(i, 1.0) for i in range(140)]); q.wait(500)
    assert a.mesaj_sayisi() == 100, "ChatAkisi(en_cok=100) sınırı aşıldı"


# ---------------------------------------------------------------- Ana Ekran kartları
@pytest.fixture
def kart(pencere_yap, onz, qtbot, monkeypatch, tmp_path):
    from PySide6.QtGui import QColor, QImage
    p = pencere_yap(); k = p._onz_kopru; k.aktif = True
    monkeypatch.setattr(p.depo, "canli_mi", lambda ad: ad == "rraenee")
    ana = p.sayfa("ana"); kt = ana.kartlar["rraenee"]
    def jpg(ad, renk):
        im = QImage(284, 160, QImage.Format_RGB32); im.fill(QColor(renk)); y = tmp_path / ad; im.save(str(y), "JPG"); return str(y)
    def kare(kanal, yol, zaman):
        k.kareler[kanal] = (yol, zaman); k.kare_hazir.emit(kanal, yol, zaman)      # köprü olayı gibi: kayıt + sinyal
    return SimpleNamespace(p=p, k=k, ana=ana, kt=kt, jpg=jpg, kare=kare, onz=onz, q=qtbot)


def test_kart_kare_hazir_capraz_solma(kart):
    kt, k, q = kart.kt, kart.k, kart.q
    y1, y2 = kart.jpg("a.jpg", "#aa0000"), kart.jpg("b.jpg", "#0000aa")
    kart.kare("rraenee", y1, time.time()); q.wait(100)
    assert kt.kucuk._anahtar is not None and kt.kucuk.pm_eski is None, "ilk kare: solma yok"
    kart.kare("rraenee", y2, time.time() + 1); q.wait(100)
    assert kt.kucuk.pm_eski is not None and kt.kucuk._anim.state() != 0 or kt.kucuk._gecis < 1.0, "yeni kare gelince çapraz solma başlamalı"
    q.waitUntil(lambda: kt.kucuk.pm_eski is None, timeout=3000)


def test_kart_yalniz_canlida_ve_diger_kanal_etkilenmez(kart):
    kt, k, q, ana = kart.kt, kart.k, kart.q, kart.ana
    y = kart.jpg("a.jpg", "#aa0000")
    diger = next(a for a in ana.kartlar if a != "rraenee")
    kart.kare(diger, y, time.time()); q.wait(100)
    assert ana.kartlar[diger].kucuk._anahtar is None, "çevrimdışı kanalın kartına canlı kare girmemeli"


def test_kart_yas_etiketi_30sn_ve_3dk(kart):
    kt, k, q = kart.kt, kart.k, kart.q
    y = kart.jpg("a.jpg", "#aa0000")
    kart.kare("rraenee", y, time.time() - 10); q.wait(100); assert kt.kucuk.yas == ""
    kart.kare("rraenee", y, time.time() - 45); q.wait(100); assert kt.kucuk.yas != "", "30 sn'den eski kareye yaş etiketi gelmeli"
    kart.kare("rraenee", y, time.time() - 400); q.wait(100)
    assert kt.kucuk._anahtar is None, "3 dk'dan eski kare kullanılmamalı (Kick resmi/kapak)"
    k.ayar["kart_sikligi_sn"] = 60
    kart.kare("rraenee", y, time.time() - 60); q.wait(100); assert kt.kucuk.yas == "", "60 sn modunda eşik 90 sn"


def test_kart_cevrimdisinda_son_kapak(kart, monkeypatch):
    kt, k, q = kart.kt, kart.k, kart.q
    y = kart.jpg("a.jpg", "#aa0000"); kart.kare("rraenee", y, time.time()); q.wait(100)
    assert kt.kucuk._anahtar is not None
    monkeypatch.setattr(kart.p.depo, "canli_mi", lambda ad: False)
    kt.guncelle(); q.wait(50)
    assert kt.kucuk._anahtar is None and not kt.kucuk.canli, "çevrimdışında canlı kare değil son kapak gösterilmeli"


def test_kart_onizleme_kapaliyken_ikon(kart):
    kt, k, q = kart.kt, kart.k, kart.q
    k.ayar["kapali"] = True; kt.guncelle(); q.wait(50)
    assert kt.kucuk.kapali_ikon and kt.kucuk.toolTip() == "Önizleme kapalı"
    k.ayar["kapali"] = False; k.sinir_dolu = True; kt.guncelle()
    assert kt.kucuk.kapali_ikon and kt.kucuk.toolTip() == "Günlük önizleme sınırı doldu"


def test_ana_ekran_aktiflesince_kare_sorar_ve_gizlenince_bildirir(kart):
    k, q, onz = kart.k, kart.q, kart.onz
    onz.kare["rraenee"] = {"yol": kart.jpg("s.jpg", "#00aa00"), "zaman": time.time()}
    k.aktif_degisti.emit(True); q.waitUntil(lambda: bool(onz.cagri("kart_kare")), timeout=3000)
    assert [x[1][0] for x in onz.cagri("kart_kare")] == ["rraenee"], "yalnız canlı kanal için kare sorulmalı"
    q.waitUntil(lambda: k.kare("rraenee") is not None, timeout=3000)
    onz.c.clear(); k.pencere_izle(kart.p); kart.p.hide(); k._gorunur_yokla(); q.wait(300)
    assert any(x[0] == "onizleme_gorunur" and x[1] == (False,) for x in onz.c)


# ---------------------------------------------------------------- KORUMA: gerçek motor/önizleme testte asla başlamaz
def test_kesit_motoru_baslat_deneme_ortaminda_cagirmaz(gercek_kok, monkeypatch):
    from arayuz import kesit_depo as KD
    cagri = []
    monkeypatch.setattr(KD.sv, "motor_baslat", lambda *a, **k: cagri.append("motor_baslat"), raising=False)
    monkeypatch.setattr(KD.sv, "kesit_motoru_baslat", lambda *a, **k: cagri.append("kesit_motoru_baslat"), raising=False)
    monkeypatch.setattr(KD, "TAKLIT", False)
    for env, qt, pt in ((None, "offscreen", "x"), ("1", "offscreen", None), ("1", "xcb", "t::x"), (None, "xcb", None), ("0", "xcb", None)):
        for ad, d in (("OLAYANI_GERCEK_ACILIS", env), ("QT_QPA_PLATFORM", qt), ("PYTEST_CURRENT_TEST", pt)):
            monkeypatch.delenv(ad, raising=False) if d is None else monkeypatch.setenv(ad, d)
        KD.kesit_motoru_baslat()
    assert cagri == [], f"koruma delindi: {cagri}"
    monkeypatch.setenv("OLAYANI_GERCEK_ACILIS", "1"); monkeypatch.setenv("QT_QPA_PLATFORM", "xcb"); monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    KD.kesit_motoru_baslat()          # taklit servis: tek izinli durumda çağrı yapılır (korumanın doğru çalıştığının kanıtı)
    assert cagri == ["motor_baslat"]


def test_kopru_baslat_deneme_ortaminda_gercek_onizleme_baslatmaz(pencere_yap, onz, monkeypatch, qtbot):
    p = pencere_yap(); k = p._onz_kopru; sv = p.depo.sv
    baslat = []
    monkeypatch.setattr(sv, "onizleme_baslat", lambda *a, **kw: baslat.append((a, kw)), raising=False)
    monkeypatch.setattr(sv, "onizleme_dinle", lambda f: None, raising=False)
    monkeypatch.setenv("OLAYANI_GERCEK_ACILIS", "1")                 # bayrak olsa bile offscreen + pytest koruması tutmalı
    k.aktif = False; k._bayrak.discard("baslat")
    k.baslat(); qtbot.wait(300)
    assert baslat == [] and not k.aktif, "offscreen/pytest altında gerçek önizleme başladı"
    monkeypatch.delenv("OLAYANI_GERCEK_ACILIS")
    k.baslat(); qtbot.wait(300); assert baslat == [] and not k.aktif
    assert k.gercek_izinli() is False
    k.baslat(sahte=True); qtbot.wait(500)                            # sahte serbest
    assert baslat and baslat[0][1] == {"sahte": True} and k.aktif


def test_uygulama_py_bayragi_yalniz_main_ile_kurar():
    import ast, os, pathlib
    kaynak = pathlib.Path(__file__).resolve().parents[2].joinpath("uygulama.py").read_text(encoding="utf-8")
    t = ast.parse(kaynak)
    def atamalar(dugumler):
        return [n for d in dugumler for n in ast.walk(d) if isinstance(n, ast.Assign) and "OLAYANI_GERCEK_ACILIS" in ast.dump(n)]
    ana = [n for n in t.body if isinstance(n, ast.If) and "__name__" in ast.dump(n.test)]
    assert len(atamalar(ana)) == 1, "bayrak __main__ bloğunda kurulmalı"
    assert not atamalar([n for n in t.body if n not in ana]), "bayrak içe aktarmada kurulmamalı"
    assert os.environ.get("OLAYANI_GERCEK_ACILIS") != "1", "test sürecinde bayrak kurulu"


# ---------------------------------------------------------------- yeni davranışlar
def test_videoyu_ac_zorla_ile_adres_ister_ve_eski_servise_duser(video_gercek):
    v, q, g = video_gercek.v, video_gercek.q, video_gercek
    cagri = []
    def yeni(k, zorla=False): cagri.append(("yeni", zorla)); return {"url": "https://playback.live-video.net/x.m3u8", "mpv": {}}
    v.depo.sv.onizleme_adresi = yeni
    v._durdur(); v.gecici_ac(); q.waitUntil(lambda: bool(cagri), timeout=3000)
    assert cagri[0] == ("yeni", True), cagri
    def eski(k): cagri.append(("eski",)); return {"url": "https://playback.live-video.net/x.m3u8", "mpv": {}}
    v.depo.sv.onizleme_adresi = eski; cagri.clear()
    v._durdur(); v.gecici_ac(); q.waitUntil(lambda: bool(cagri), timeout=3000)
    assert cagri == [("eski",)], "TypeError'da eski çağrıya düşmeli"


def test_gecici_izin_sayfadan_cikinca_biter(video_gercek):
    v, k, q = video_gercek.v, video_gercek.k, video_gercek.q
    k.ayar["detay_video"] = False; k.durumlar["rraenee"] = {"durum": "detay_kapali"}; v._durdur(); v._dene()
    assert _panel(v) == "Detay videosu kapalı"
    v.gecici_ac(); q.wait(100); assert v._gecici_acik is True and _panel(v) != "Detay videosu kapalı"
    video_gercek.p.gezin("ana"); q.wait(300)
    assert v._gecici_acik is False, "sayfadan çıkınca [Videoyu aç] izni bitmeli"
    video_gercek.p.yayinciya_git("rraenee"); q.wait(300); v._durdur(); v._dene()
    assert _panel(v) == "Detay videosu kapalı"


def test_esleme_seridi_gecersiz_konumda_gizli_ve_baglaniyor_yalniz_panelde(video_gercek):
    s, v = video_gercek.s, video_gercek.v
    s.esleme.video_durumu("oynuyor"); s.esleme.geride_ata(6.0); assert s.esleme.isVisibleTo(s)
    s.esleme.geride_ata(None)
    assert "sn geride" not in s.esleme.yazi.text()
    s.esleme.video_durumu("baglaniyor")
    assert not s.esleme.isVisibleTo(s) or "Bağlanıyor" not in s.esleme.yazi.text(), "Bağlanıyor… yalnız panelde olmalı"
    v._durdur(); v._baglaniyor(); assert _panel(v) == "Bağlanıyor…"


def test_anlar_listesi_bugun_dun_tarih_basliklari(pencere_yap, onz, monkeypatch, qtbot):
    p = pencere_yap(); p.yayinciya_git("rraenee"); s = p.sayfa("yayinci"); qtbot.wait(300)
    monkeypatch.setattr(p.depo.sv, "bugun", lambda: "2026-11-25")
    o0 = p.depo.olaylar[0]
    def olay(no, tarih):
        import copy
        o = copy.copy(o0); o.no = no; o.tarih = tarih; return o
    monkeypatch.setattr(p.depo, "olaylar_of", lambda ad: [olay(3, "2026-11-25"), olay(2, "2026-11-24"), olay(1, "2026-11-23")])
    s._anlar_yaz(); qtbot.wait(100)
    basliklar = [l.text() for l in s.findChildren(QLabel) if l.text() in ("BUGÜN", "DÜN", "2026-11-23")]
    assert basliklar == ["BUGÜN", "DÜN", "2026-11-23"], basliklar


def test_chat_satir_yuksekligi_bos_ve_tekrarli_id(qtbot, gercek_kok):
    from olayani.chat import ChatMesaj
    from arayuz.ortak.bilesenler import ChatAkisi
    from arayuz.ortak import tema
    from PySide6.QtWidgets import QApplication
    tema.font_kur(QApplication.instance()); QApplication.instance().setStyleSheet(tema.qss())
    a = ChatAkisi(100); qtbot.addWidget(a); a.resize(300, 400); a.show()
    def m(z, i, icerik): return ChatMesaj(zaman=z, saat="00:00:00", mesaj_id=i, nick="a", renk=None, icerik=icerik, parcalar=[])
    uzun = "çok uzun bir mesaj " * 12
    a.ilk_yukle([m(1, "", "selam"), m(2, "", uzun), m(3, "", "selam")]); qtbot.wait(300)
    h = [a.liste.sizeHintForRow(i) for i in range(3)]
    assert h[1] > h[0] * 2 and abs(h[0] - h[2]) <= 2, f"boş mesaj_id satır yüksekliklerini karıştırdı: {h}"
    a.ilk_yukle([m(4, "AYNI", "kısa"), m(5, "AYNI", uzun)]); qtbot.wait(300)
    h = [a.liste.sizeHintForRow(i) for i in range(2)]
    assert h[1] > h[0] * 2, f"tekrarlı mesaj_id: {h}"


@pytest.mark.parametrize("boyut", [(1280, 800), (1400, 900), (1920, 1080)], ids=lambda b: f"{b[0]}x{b[1]}")
def test_ust_cubuk_yayinci_detayda_cakismaz(pencere_yap, onz, qtbot, boyut):
    from PySide6.QtCore import QRect
    p = pencere_yap(boyut); p.yayinciya_git("rraenee"); qtbot.wait(500)
    ogeler = [(c.kisim, c) for c in p.cipler.values() if c.isVisibleTo(p)] + [("baslik", p.baslik)]
    if p.yol_et.isVisibleTo(p): ogeler.append(("yol", p.yol_et))
    r = [(ad, QRect(w.mapTo(p, w.rect().topLeft()), w.size())) for ad, w in ogeler if w.width() > 0]
    for i, (a1, r1) in enumerate(r):
        assert r1.right() <= p.width(), f"{a1} pencere dışında"
        for a2, r2 in r[i + 1:]:
            assert not r1.intersects(r2), f"{a1} ile {a2} çakışıyor: {r1} {r2}"


def test_ayarlar_canli_sayisi_depo_canli_mi(ayar, monkeypatch):
    s, q = ayar.s, ayar.q
    monkeypatch.setattr(s.depo, "canli_mi", lambda ad: ad in ("rraenee", "elraenn"))
    s._onz_yenile(); q.wait(100)
    assert s._onz_canli == len([a for a in s.depo.yayincilar if a in ("rraenee", "elraenn")]) >= 1
    s._onz_tahmin_yaz({"kart_mb_saat": 10, "detay_mb_saat": 324}, s._onz_canli, 6)
    assert "canlı yayıncı" in s.onz_tahmin.text() and "Şu an canlı yayıncı yok" not in s.onz_tahmin.text()
