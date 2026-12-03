"""kesim.segmentlerden_kes(akilli=True): GOP ortasından kesimde tam istenen an (sentetik 20 sn TS, 320x180, GOP 2 sn)."""
import importlib
import json
import shutil
import subprocess
import sys

import pytest

pytestmark = [pytest.mark.yavas, pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg yok")]
PDT = 1_700_000_000.0


def _ff(*a):
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *a], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def _probe(yol):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(yol)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.fixture(scope="module")
def mod(tmp_path_factory):
    kok = tmp_path_factory.mktemp("akilli_kok")
    mp = pytest.MonkeyPatch()
    mp.setenv("OLAYANI_KOK", str(kok))
    for ad in [m for m in sys.modules if m == "olayani" or m.startswith("olayani.")]:
        del sys.modules[ad]
    kesim = importlib.import_module("olayani.medya.kesim")
    seg = kok / "seg"
    seg.mkdir()
    _ff("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=20", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=20",
        "-c:v", "libx264", "-preset", "ultrafast", "-g", "20", "-keyint_min", "20", "-sc_threshold", "0", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "48k", "-f", "segment", "-segment_time", "2", "-segment_format", "mpegts", str(seg / "s%03d.ts"))
    ts = sorted(seg.glob("s*.ts"))
    assert len(ts) >= 9
    yield type("M", (), dict(kesim=kesim, ts=ts))
    mp.undo()
    for ad in [m for m in sys.modules if m == "olayani" or m.startswith("olayani.")]:
        del sys.modules[ad]


def test_akilli_gop_ortasi(mod, tmp_path):
    yol = tmp_path / "k" / "kesit.mp4"
    bas, bit = PDT + 9.0, PDT + 15.0                         # anahtar kareler çift saniyede -> 9.0 GOP ortası
    (r,) = mod.kesim.segmentlerden_kes(mod.ts, PDT, [(yol, bas, bit)], akilli=True)
    assert r["hata"] is None, r
    assert abs(r["gercek_bas"] - bas) < 0.3 and abs(r["sure"] - 6.0) <= 0.6, r
    j = _probe(yol)
    assert {s["codec_type"] for s in j["streams"]} == {"video", "audio"}
    assert abs(float(j["format"]["duration"]) - 6.0) <= 0.6
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    assert (v["width"], v["height"]) == (320, 180)
    assert mod.kesim.dogrula(yol, r["sure"])["ok"]
    assert not list(yol.parent.glob("*.gecici*"))


def test_akilli_kapali_onceki_anahtar_kare(mod, tmp_path):
    yol = tmp_path / "k2.mp4"
    (r,) = mod.kesim.segmentlerden_kes(mod.ts, PDT, [(yol, PDT + 9.0, PDT + 15.0)], akilli=False)
    assert r["hata"] is None, r
    assert abs(r["gercek_bas"] - (PDT + 8.0)) < 0.5      # önceki anahtar kareye (8.0) kopya
    assert mod.kesim.dogrula(yol, r["sure"])["ok"]


def test_akilli_anahtar_karede_kopya(mod, tmp_path):
    yol = tmp_path / "k3.mp4"
    (r,) = mod.kesim.segmentlerden_kes(mod.ts, PDT, [(yol, PDT + 8.0, PDT + 14.0)], akilli=True)
    assert r["hata"] is None and abs(r["sure"] - 6.0) <= 0.6 and abs(r["gercek_bas"] - (PDT + 8.0)) < 0.3


def test_gecersiz_girdi(mod, tmp_path):
    kotu = tmp_path / "kotu.ts"
    kotu.write_bytes(b"hayir" * 100)
    (r,) = mod.kesim.segmentlerden_kes([kotu], PDT, [(tmp_path / "o.mp4", PDT, PDT + 5)])
    assert r["hata"] and "TS" in r["hata"] and not (tmp_path / "o.mp4").exists()
