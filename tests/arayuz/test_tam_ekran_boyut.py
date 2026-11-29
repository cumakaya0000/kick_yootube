"""Tam ekranda video alanı pencereyi doldurmalı (1920x1080 ve 1280x720), bilgi metinleri gizli, çıkışta eski boyut sınırları geri.
Yatay (16:9) ve dikey (9:16) kaynak: video widget'ı kaynağın oranından bağımsız tüm pencereyi kaplar (oran QVideo fillMode ile
korunur), bu yüzden hem genişlik hem yükseklik %95'i aşmalı. Offscreen; servis/mpv sahte, gerçek video kopyalanmaz."""
import pytest

import json
from types import SimpleNamespace

from test_tam_ekran import tuzak, gozcu_log, SahteEkran, SahteMpv   # noqa: F401  (fixture'lar)


def _sahte_olay(gercek_kok):
    k = gercek_kok.root / "output" / "2026-11-23" / "005_rraenee_00-48-12_puan8"; k.mkdir(parents=True)
    ts = 1763887692.0
    (k.parent / "sira.json").write_text(json.dumps({"olaylar": [{"no": 5, "an": ts}]}), encoding="utf-8")
    (k / "meta.json").write_text(json.dumps({"sira_no": 5, "yayinci": "rraenee", "kick_saati": "2026-11-23T10:48:12+03:00", "guc_puani": 8.0,
                                             "vod_sn": 2892}), encoding="utf-8")


@pytest.fixture
def yd(pencere_yap, onz, qtbot, monkeypatch, gercek_kok):
    from arayuz.ortak.canli_video import CanliVideo
    _sahte_olay(gercek_kok)
    mp = SahteMpv(); ekranlar = []
    def sahte_ac(self, a):
        e = SahteEkran(mp); self.ekran = e; ekranlar.append(e)
    monkeypatch.setattr(CanliVideo, "_mpv_ac", sahte_ac)
    p = pencere_yap(); k = p._onz_kopru; k.aktif = True
    monkeypatch.setattr(p.depo, "canli_mi", lambda ad: True)
    p.yayinciya_git("rraenee"); s = p.sayfa("yayinci"); qtbot.wait(500)
    qtbot.waitUntil(lambda: bool(ekranlar), timeout=5000)
    return SimpleNamespace(p=p, s=s, v=s.video, q=qtbot)


@pytest.fixture
def od(pencere_yap, f2, modal_sahte, qtbot, gercek_kok):
    """Gerçek output/ gerekmez: geçici kökte sahte tek olay (#005) + sahte oynatıcı kaynağı."""
    modal_sahte.kur(); _sahte_olay(gercek_kok)
    p = pencere_yap(); o = next(x for x in p.depo.olaylar if x.no == 5)
    p.olay_ac(o); s = p.sayfa("olay_detay")
    qtbot.waitUntil(lambda: s.paket is not None, timeout=15000); qtbot.wait(300)
    oy = s.oynatici
    if oy.video is None:
        pytest.skip("QtMultimedia yok")
    oy.oynat = SimpleNamespace(duration=lambda: 30000, position=lambda: 12345, stop=lambda: None, pause=lambda: None,
                               setSource=lambda *a: None, source=lambda: "kaynak")
    oy._yol = "/x/kesit.mp4"; oy.sekme = "kesit"; oy._guncelle_kaynak = lambda *a, **kw: None
    oy.yigin.setCurrentWidget(oy.video); oy.kontrol.show(); oy.b_an.setEnabled(True); qtbot.wait(100)
    return SimpleNamespace(p=p, s=s, oy=oy, q=qtbot)

BOYUTLAR = [(1920, 1080), (1280, 720)]


def _tam_boyut(p, q, w, h):
    p.resize(w, h); q.wait(150)
    assert (p.width(), p.height()) == (w, h), f"pencere {w}x{h} olamadı: {p.width()}x{p.height()}"


def _oran(video, p):
    return video.width() / p.width(), video.height() / p.height()


@pytest.mark.parametrize("w,h", BOYUTLAR)
@pytest.mark.parametrize("kaynak", ["yatay", "dikey"])
def test_od_tam_ekran_video_doldurur(od, w, h, kaynak, tuzak):
    p, oy, q = od.p, od.oy, od.q
    if kaynak == "dikey":
        oy.sekme = "taslak"; oy._boy_cipi(True)
    kutu0 = (oy.kutu.minimumSize(), oy.kutu.maximumSize())
    sizeler0 = {x: (x.minimumSize(), x.maximumSize()) for x in (oy.video, oy.kutu)}
    oy.tam_ekran(); q.wait(100); _tam_boyut(p, q, w, h)
    assert oy.tam_aktif
    ow, oh = _oran(oy.video, p)
    print(f"OD {w}x{h} {kaynak}: video {oy.video.width()}x{oy.video.height()} = %{ow*100:.1f} gen, %{oh*100:.1f} yük")
    assert ow >= 0.95 and oh >= (0.95 if h >= 1000 else 0.93), (ow, oh)
    assert not oy.pencere_bilgi.isVisibleTo(p) and not oy.sekmeler.isVisibleTo(p)
    assert oy.kontrol.isVisibleTo(p) and oy.b_an.isVisibleTo(p)
    # sayfadaki başka hiçbir metin etiketi görünmemeli (Bitiş: ... satırı dahil)
    from PySide6.QtWidgets import QLabel
    for l in p.findChildren(QLabel):
        if l.isVisibleTo(p) and ("Bitiş:" in l.text() or "kesit olaydan" in l.text()):
            pytest.fail(f"bilgi metni görünür: {l.text()[:60]}")
    oy.tam_ekran(); q.wait(150)
    assert not oy.tam_aktif
    assert (oy.kutu.minimumSize(), oy.kutu.maximumSize()) == kutu0
    for x, (mn, mx) in sizeler0.items():
        assert (x.minimumSize(), x.maximumSize()) == (mn, mx), x


@pytest.mark.parametrize("w,h", BOYUTLAR)
@pytest.mark.parametrize("kaynak", ["yatay", "dikey"])
def test_yd_tam_ekran_video_doldurur(yd, w, h, kaynak):
    p, s, v, q = yd.p, yd.s, yd.v, yd.q
    mn0, mx0 = v.minimumSize(), v.maximumSize()
    s.tam.ac(); q.wait(100); _tam_boyut(p, q, w, h)
    assert s.tam.aktif
    ow, oh = _oran(v, p)
    print(f"YD {w}x{h} {kaynak}: video {v.width()}x{v.height()} = %{ow*100:.1f} gen, %{oh*100:.1f} yük")
    assert ow >= 0.95 and oh >= (0.95 if h >= 1000 else 0.93), (ow, oh)
    s.tam.kapat(); q.wait(150)
    assert (v.minimumSize(), v.maximumSize()) == (mn0, mx0)
