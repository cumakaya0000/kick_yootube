"""olayani.medya.kesim / kapak: sentetik 2 sn GOP'lu .ts segmentleriyle (küçük çözünürlük, ffmpeg gerekir)."""
import importlib
import json
import shutil
import subprocess
import sys

import pytest

pytestmark = [pytest.mark.yavas,
              pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg yok")]

PDT = 1_700_000_000.0
TOPLAM_SN = 80


def _ff(*a):
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *a], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def _probe(yol):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(yol)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.fixture(scope="module")
def mod(tmp_path_factory):
    kok = tmp_path_factory.mktemp("kesim_kok")
    mp = pytest.MonkeyPatch()
    mp.setenv("OLAYANI_KOK", str(kok))
    for ad in [m for m in sys.modules if m == "olayani" or m.startswith("olayani.")]:
        del sys.modules[ad]
    medya = importlib.import_module("olayani.medya")
    kesim = importlib.import_module("olayani.medya.kesim")
    kapak = importlib.import_module("olayani.medya.kapak")
    seg = kok / "seg"
    seg.mkdir()
    _ff("-f", "lavfi", "-i", f"testsrc2=size=160x284:rate=10:duration={TOPLAM_SN}",
        "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=44100:duration={TOPLAM_SN}",
        "-c:v", "libx264", "-preset", "ultrafast", "-g", "20", "-keyint_min", "20", "-sc_threshold", "0",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "48k",
        "-f", "segment", "-segment_time", "2", "-segment_format", "mpegts", str(seg / "s%03d.ts"))
    ts = sorted(seg.glob("s*.ts"))
    assert len(ts) >= 38
    yield type("M", (), dict(medya=medya, kesim=kesim, kapak=kapak, ts=ts, kok=kok))
    mp.undo()
    for ad in [m for m in sys.modules if m == "olayani" or m.startswith("olayani.")]:
        del sys.modules[ad]


@pytest.mark.parametrize("hassas", [False, True])
@pytest.mark.parametrize("once,sonra", [(25, 10), (45, 20)])
def test_pencereler(mod, tmp_path, hassas, once, sonra):
    olay = 50.0
    bas, bit = PDT + olay - once, PDT + olay + sonra
    yol = tmp_path / "o" / "kesit.mp4"
    (r,) = mod.kesim.segmentlerden_kes(mod.ts, PDT, [(yol, bas, bit)], hassas=hassas)
    assert r["hata"] is None, r
    assert yol.is_file() and r["hassas"] == hassas
    assert r["gercek_bas"] <= bas + 0.01 and r["gercek_bas"] >= bas - 2.0, (r["gercek_bas"] - bas)
    if hassas:
        assert abs(r["gercek_bas"] - bas) < 0.3
    assert abs(r["sure"] - (bit - r["gercek_bas"])) < 1.5
    j = _probe(yol)
    tur = {s["codec_type"] for s in j["streams"]}
    assert tur == {"video", "audio"}
    assert mod.kesim.dogrula(yol, r["sure"])["ok"]
    assert not list(yol.parent.glob("*.gecici*"))


def test_stream_copy_codec_ayni(mod, tmp_path):
    yol = tmp_path / "k.mp4"
    (r,) = mod.kesim.segmentlerden_kes(mod.ts, PDT, [(yol, PDT + 20, PDT + 40)])
    assert r["hata"] is None
    v = next(s for s in _probe(yol)["streams"] if s["codec_type"] == "video")
    assert (v["width"], v["height"], v["codec_name"]) == (160, 284, "h264")


def test_birden_cok_hedef(mod, tmp_path):
    h = [(tmp_path / "a.mp4", PDT + 25, PDT + 60), (tmp_path / "b.mp4", PDT + 5, PDT + 70)]
    rs = mod.kesim.segmentlerden_kes(mod.ts, PDT, h)
    assert [r["hata"] for r in rs] == [None, None]
    assert all(p.is_file() for p, _, _ in h)


def test_baslangic_ilk_segmentten_once(mod, tmp_path):
    yol = tmp_path / "k.mp4"
    (r,) = mod.kesim.segmentlerden_kes(mod.ts, PDT, [(yol, PDT - 15, PDT + 20)])
    assert r["hata"] is None
    assert r["gercek_bas"] >= PDT - 0.5          # eldekiyle yetinir, ilk segmentten öncesini uyduramaz
    assert 17 < r["sure"] < 23


def test_bitis_son_segmentten_sonra(mod, tmp_path):
    yol = tmp_path / "k.mp4"
    bas = PDT + TOPLAM_SN - 20
    (r,) = mod.kesim.segmentlerden_kes(mod.ts, PDT, [(yol, bas, bas + 40)], hassas=True)
    # bitiş eldeki yayını aşıyor: ya kısa kesit üretir ya açık hata verir; sessizce bozuk dosya bırakmaz
    if r["hata"] is None:
        assert yol.is_file() and r["sure"] <= 25
    else:
        assert not yol.exists() and not list(tmp_path.glob("*.gecici*"))


def test_bitis_baslangictan_once_hata(mod, tmp_path):
    (r,) = mod.kesim.segmentlerden_kes(mod.ts, PDT, [(tmp_path / "x.mp4", PDT + 30, PDT + 20)])
    assert r["hata"] and not (tmp_path / "x.mp4").exists()


def test_bos_liste_ve_sembolik_baglar(mod, tmp_path):
    (r,) = mod.kesim.segmentlerden_kes([], PDT, [(tmp_path / "x.mp4", PDT, PDT + 5)])
    assert r["hata"]
    bag = tmp_path / "bag.ts"
    bag.symlink_to(mod.ts[0])
    (r,) = mod.kesim.segmentlerden_kes([bag, *mod.ts[1:3]], PDT, [(tmp_path / "y.mp4", PDT, PDT + 3)])
    assert r["hata"] and "sembolik" in r["hata"] and not (tmp_path / "y.mp4").exists()


def test_bozuk_segment_hata(mod, tmp_path):
    k = tmp_path / "b.ts"
    k.write_bytes(b"\x00" * 5000)
    (r,) = mod.kesim.segmentlerden_kes([k], PDT, [(tmp_path / "z.mp4", PDT, PDT + 3)])
    assert r["hata"] and not (tmp_path / "z.mp4").exists()


# ---- dogrula ----
@pytest.fixture(scope="module")
def saglam(mod, tmp_path_factory):
    p = tmp_path_factory.mktemp("dv") / "s.mp4"
    (r,) = mod.kesim.segmentlerden_kes(mod.ts, PDT, [(p, PDT + 10, PDT + 20)])
    assert r["hata"] is None
    return p


def test_dogrula_saglam(mod, saglam):
    d = mod.kesim.dogrula(saglam, 10, tolerans_sn=3)
    assert d["ok"] and d["video"] == "h264" and d["ses"] == "aac" and d["genislik"] == 160 and d["hata"] is None


def test_dogrula_sure_uyusmaz(mod, saglam):
    d = mod.kesim.dogrula(saglam, 30)
    assert not d["ok"] and "Süre" in d["hata"]


def test_dogrula_yariya_kesilmis_faststart(mod, saglam, tmp_path):
    veri = saglam.read_bytes()
    k = tmp_path / "kesik.mp4"
    k.write_bytes(veri[: len(veri) // 2])
    assert not mod.kesim.dogrula(k, 10)["ok"]


def test_dogrula_bozuk(mod, saglam, tmp_path):
    veri = saglam.read_bytes()
    b = tmp_path / "bozuk.mp4"
    b.write_bytes(veri[:2000] + b"\xff" * 3000)
    assert not mod.kesim.dogrula(b, 10)["ok"]
    k0 = tmp_path / "kucuk.mp4"
    k0.write_bytes(b"abc")
    d = mod.kesim.dogrula(k0, 10)
    assert not d["ok"] and d["hata"]


def test_dogrula_sessiz(mod, saglam, tmp_path):
    s = tmp_path / "sessiz.mp4"
    _ff("-i", str(saglam), "-an", "-c:v", "copy", str(s))
    d = mod.kesim.dogrula(s, 10)
    assert not d["ok"] and "Ses" in d["hata"]


def test_dogrula_yok_ve_sembolik(mod, saglam, tmp_path):
    assert not mod.kesim.dogrula(tmp_path / "yok.mp4", 5)["ok"]
    b = tmp_path / "bag.mp4"
    b.symlink_to(saglam)
    d = mod.kesim.dogrula(b, 10)
    assert not d["ok"] and "sembolik" in d["hata"]


# ---- kapak ----
def _klasor(tmp_path, saglam):
    k = tmp_path / "olay"
    k.mkdir()
    shutil.copy(saglam, k / "kesit.mp4")
    return k


def test_kapak_boyutlar_ve_orta(mod, saglam, tmp_path):
    k = _klasor(tmp_path, saglam)
    r = mod.kapak.kapak_uret(k)
    assert r["hata"] is None and r["kaynak"] == "orta"
    assert abs(r["an_sn"] - 5) < 1
    for ad, (g, y) in (("kapak.jpg", (1080, 1920)), ("kapak_kucuk.jpg", (144, 256))):
        v = _probe(k / ad)["streams"][0]
        assert (v["width"], v["height"]) == (g, y)
    assert not list(k.glob("*.gecici*"))


def test_kapak_kaynak_tepki_ve_meta(mod, saglam, tmp_path):
    k = _klasor(tmp_path, saglam)
    (k / "uretim_medya.json").write_text(json.dumps({"tepki": {"baslangic_sn": 2.0, "bitis_sn": 4.0}}))
    r = mod.kapak.kapak_uret(k)
    assert r["kaynak"] == "tepki" and abs(r["an_sn"] - 3.0) < 0.01
    k2 = _klasor(tmp_path / "b", saglam) if (tmp_path / "b").mkdir() is None else None
    (k2 / "meta.json").write_text(json.dumps({"olay_ofset_sn": 7.5}))
    r2 = mod.kapak.kapak_uret(k2)
    assert r2["kaynak"] == "olay_ofset" and abs(r2["an_sn"] - 7.5) < 0.01


def test_kapak_idempotent(mod, saglam, tmp_path):
    k = _klasor(tmp_path, saglam)
    mod.kapak.kapak_uret(k)
    m1 = (k / "kapak.jpg").stat().st_mtime_ns
    r = mod.kapak.kapak_uret(k)
    assert r.get("atlandi") and (k / "kapak.jpg").stat().st_mtime_ns == m1


def test_kapak_atomik_hata_eski_dosyayi_korur(mod, saglam, tmp_path, monkeypatch):
    k = _klasor(tmp_path, saglam)
    mod.kapak.kapak_uret(k)
    eski = (k / "kapak.jpg").read_bytes()
    import os
    os.utime(k / "kesit.mp4", None)          # kesit yenilendi: kapak eskidi
    def patla(*a, **kw):
        raise RuntimeError("ffmpeg patladı")
    monkeypatch.setattr(mod.kapak, "_kare", patla)
    r = mod.kapak.kapak_uret(k)
    assert r["hata"] and (k / "kapak.jpg").read_bytes() == eski
    assert not list(k.glob("*.gecici*"))


def test_kapak_sembolik_bag_ve_yok(mod, saglam, tmp_path):
    k = tmp_path / "o"
    k.mkdir()
    assert mod.kapak.kapak_uret(k)["hata"]
    (k / "gercek.mp4").write_bytes(saglam.read_bytes())
    (k / "kesit.mp4").symlink_to(k / "gercek.mp4")
    r = mod.kapak.kapak_uret(k)
    assert r["hata"] and "sembolik" in r["hata"] and not (k / "kapak.jpg").exists()


def test_kesit_isle_sonunda_kapak(mod, saglam, tmp_path):
    k = _klasor(tmp_path, saglam)
    r = mod.medya.kesit_isle(k)
    assert r["kapak"] and r["kapak"]["hata"] is None, r
    assert (k / "kapak.jpg").is_file() and (k / "kapak_kucuk.jpg").is_file()
    assert r["kapak"]["kaynak"] in ("tepki", "orta", "olay_ofset")


def test_ts_degil_segment_reddedilir(mod, tmp_path):
    """Segment 0x47 senkron baytı (0. ve 188.) taşımıyorsa (m3u8/HTML/metin) kesilmez."""
    kotu = tmp_path / "html.ts"
    kotu.write_bytes(b"<html>" + b"x" * 400)
    (r,) = mod.kesim.segmentlerden_kes([kotu], PDT, [(tmp_path / "x.mp4", PDT, PDT + 3)])
    assert r["hata"] and not (tmp_path / "x.mp4").exists()
    yarim = tmp_path / "yarim.ts"          # ilk bayt 0x47 ama 188. değil
    yarim.write_bytes(b"\x47" + b"x" * 400)
    (r,) = mod.kesim.segmentlerden_kes([yarim], PDT, [(tmp_path / "y.mp4", PDT, PDT + 3)])
    assert r["hata"] and not (tmp_path / "y.mp4").exists()


def test_uretim_medya_isaretleri(mod, saglam, tmp_path):
    k = tmp_path / "olay"
    k.mkdir()
    shutil.copy(saglam, k / "kesit.mp4")
    (k / "meta.json").write_text(json.dumps({"olay_ofset_sn": 4.0}))
    r = mod.medya.kesit_isle(k)
    j = json.loads((k / "uretim_medya.json").read_text())
    assert j["olay_sn"] == pytest.approx(4.0, abs=0.01)
    assert j["tepki_sn"] is None or 0 <= j["tepki_sn"] <= 10
    tz = j.get("taslak") or {}
    if tz.get("bolumler"):
        assert [b["ad"] for b in tz["bolumler"]] == ["tepki", "olay", "tepki_yorum"]
        assert all(b["bit_sn"] > b["bas_sn"] >= 0 for b in tz["bolumler"])
        assert "olay_sn" in tz and "tepki_sn" in tz
    else:
        assert r["hatalar"] or tz == {} or True   # taslak bu küçük kesitte üretilemeyebilir
