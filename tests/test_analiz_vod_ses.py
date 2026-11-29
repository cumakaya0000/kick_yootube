"""olayani/analiz/vod_ses.py: VOD_RE doğrulaması + 7 segmentlik concat akışı (kaynak/ffmpeg taklit; gerçek ağ yok)."""
import importlib
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

GECERLI = "https://kick.com/burakoyunda/videos/01a1f05a-6778-7797-b997-9f986c1e17a6"
KOTU = ["http://kick.com/a/videos/01a1f05a-6778-7797-b997-9f986c1e17a6",
        "https://evil.com/a/videos/01a1f05a-6778-7797-b997-9f986c1e17a6",
        "https://kick.com.evil.com/a/videos/01a1f05a-6778-7797-b997-9f986c1e17a6",
        "https://kick.com/a/videos/01a1f05a-6778-7797-b997-9f986c1e17a6/../x",
        "https://kick.com/a/videos/01a1f05a-6778-7797-b997-9f986c1e17a6?x=1",
        "https://kick.com/a/videos/not-a-uuid", "https://kick.com//videos/01a1f05a-6778-7797-b997-9f986c1e17a6",
        "https://kick.com/a b/videos/01a1f05a-6778-7797-b997-9f986c1e17a6", "file:///etc/passwd", ""]


@pytest.fixture
def vs(kok):
    return SimpleNamespace(m=importlib.import_module("olayani.analiz.vod_ses"), k=importlib.import_module("olayani.kesit.kaynak"))


def test_vod_re(vs):
    assert vs.m.VOD_RE.match(GECERLI)
    for u in KOTU:
        assert not vs.m.VOD_RE.match(u), u


def test_vod_re_satir_sonu(vs):
    assert not vs.m.VOD_RE.match(GECERLI + "\n")


def test_vod_bilgi_kotu_url_ag_oncesi_reddeder(vs, monkeypatch):
    monkeypatch.setattr(vs.k, "_ydl", lambda *a, **k: pytest.fail("kötü adres için yt-dlp çağrılmamalı"))
    for u in KOTU[:3]:
        with pytest.raises(vs.k.Gecici):
            vs.m.vod_bilgi(u)
    with pytest.raises(vs.k.Gecici):
        vs.m.ses_indir(KOTU[1], 0, 10, "/tmp/yok.m4a")


def _sahte(vs, monkeypatch, tmp_path, segsayi=20, ffmpeg_rc=0):
    c = SimpleNamespace(indirilen=[], ffmpeg=[], liste=None, formatlar_cagri=[])

    class Y:
        def extract_info(self, url, download=False):
            return {"timestamp": 1_700_000_000, "duration": 7200, "title": "t"}

    @contextmanager
    def ydl(*a, **k):
        yield Y()
    monkeypatch.setattr(vs.k, "_ydl", ydl)
    f = [(1080, 60.0, "1080p60", "https://x/1080.m3u8"), (160, 30.0, "160p", "https://x/160.m3u8")]
    monkeypatch.setattr(vs.k, "formatlar", lambda url, kal: c.formatlar_cagri.append((url, kal)) or f)
    monkeypatch.setattr(vs.k, "oturum", lambda *a, **k: object())
    segs = [vs.k.Seg(i, f"https://x/160/{i}.ts", 10.0, 1000.0 + i * 10, 1010.0 + i * 10) for i in range(segsayi)]
    c.pl_url = []
    monkeypatch.setattr(vs.k, "playlist_oku", lambda s, url, vod=True: (c.pl_url.append((url, vod)) or segs, True))

    def indir(sess, seg, hedef, hiz_kbps, hiz, iptal):
        c.indirilen.append(seg.idx); open(hedef, "wb").write(b"ts" * 50); return 100
    monkeypatch.setattr(vs.k, "segment_indir", indir)

    def calistir(komut, timeout=None, rss_mb=None, ikili=False):
        c.ffmpeg.append(komut)
        liste = komut[komut.index("-i") + 1]
        c.liste = open(liste).read()
        if ffmpeg_rc == 0:
            open(komut[-1], "wb").write(b"m4a")
        return SimpleNamespace(returncode=ffmpeg_rc, stdout="", stderr="")
    monkeypatch.setattr(vs.m.arac, "calistir", calistir)
    return c


def test_yedi_segment_concat_akisi(vs, monkeypatch, tmp_path):
    c = _sahte(vs, monkeypatch, tmp_path)
    hedef = tmp_path / "alt" / "ses.m4a"
    r = vs.m.ses_indir(GECERLI, 30, 100, hedef)          # t0=1000 → 1030..1100 = 7 segment
    assert c.indirilen == [3, 4, 5, 6, 7, 8, 9] and r["segment"] == 7
    assert c.pl_url == [("https://x/160.m3u8", True)]     # en düşük varyant, VOD kipi
    k = c.ffmpeg[0]
    assert "concat" in k and "-vn" in k and k[k.index("-c:a") + 1] == "copy"
    assert c.liste.count("file '") == 7 and c.liste.splitlines()[0] == "file '000003.ts'"
    assert hedef.read_bytes() == b"m4a" and r["hedef"] == str(hedef)
    assert r["sure"] == 70.0 and r["bayt_indirilen"] == 700 and r["kalite"] == "160p" and r["vod_ofset_bas"] == 30.0
    assert [p.name for p in hedef.parent.iterdir()] == ["ses.m4a"]      # geçici dizin silindi


def test_aralik_disi_vod_yok(vs, monkeypatch, tmp_path):
    _sahte(vs, monkeypatch, tmp_path)
    with pytest.raises(vs.k.VodYok):
        vs.m.ses_indir(GECERLI, 5000, 5100, tmp_path / "a.m4a")


def test_bos_playlist_vod_yok(vs, monkeypatch, tmp_path):
    _sahte(vs, monkeypatch, tmp_path, segsayi=0)
    with pytest.raises(vs.k.VodYok):
        vs.m.ses_indir(GECERLI, 0, 10, tmp_path / "a.m4a")


def test_ffmpeg_basarisiz_gecici_hata_ve_dosya_yok(vs, monkeypatch, tmp_path):
    _sahte(vs, monkeypatch, tmp_path, ffmpeg_rc=1)
    with pytest.raises(vs.k.Gecici):
        vs.m.ses_indir(GECERLI, 0, 20, tmp_path / "a.m4a")
    assert not (tmp_path / "a.m4a").exists() and not list(tmp_path.glob("vodses_*"))


def test_vod_bilgi_alanlari(vs, monkeypatch, tmp_path):
    _sahte(vs, monkeypatch, tmp_path)
    b = vs.m.vod_bilgi(GECERLI)
    assert b["baslangic_unix"] == 1_700_000_000.0 and b["sure"] == 7200.0 and b["formatlar"][0][0] == 1080
