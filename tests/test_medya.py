"""olayani.medya.kesit_isle: kısa sentetik kesitle (ffmpeg gerekir). Yavaş işaretli ama varsayılan çalışır."""
import importlib
import json
import shutil
import subprocess
import sys

import pytest

pytestmark = [pytest.mark.yavas,
              pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg yok")]


def _ff(*a):
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *a], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def _probe(yol):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(yol)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def _akis(j, tur):
    return next((s for s in j["streams"] if s["codec_type"] == tur), None)


@pytest.fixture(scope="module")
def ortam(tmp_path_factory):
    """Modül başına bir kez: sentetik kesit (+ seslisiz kopya) üretilir, kesit_isle iki kez çalıştırılır."""
    from types import SimpleNamespace
    kok = tmp_path_factory.mktemp("medya_kok")
    mp = pytest.MonkeyPatch()
    mp.setenv("OLAYANI_KOK", str(kok))
    for ad in [m for m in sys.modules if m == "olayani" or m.startswith("olayani.")]:
        del sys.modules[ad]
    medya = importlib.import_module("olayani.medya")
    try:
        sesli = kok / "sesli"
        sessiz = kok / "sessiz"
        sesli.mkdir(); sessiz.mkdir()
        _ff("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=8",
            "-f", "lavfi", "-i", "aevalsrc=0.03*sin(2*PI*220*t)+if(between(t\\,5\\,5.7)\\,0.9*sin(2*PI*880*t)\\,0):s=44100:d=8",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-shortest",
            str(sesli / "kesit.mp4"))
        _ff("-i", str(sesli / "kesit.mp4"), "-an", "-c:v", "copy", str(sessiz / "kesit.mp4"))
        ilerlemeler = []
        r1 = medya.kesit_isle(sesli, ilerleme=lambda a, y: ilerlemeler.append((a, y)))
        durum1 = json.loads((sesli / "uretim_medya.json").read_text(encoding="utf-8"))
        r2 = medya.kesit_isle(sesli)
        rs = medya.kesit_isle(sessiz)
        yield SimpleNamespace(medya=medya, sesli=sesli, sessiz=sessiz, r1=r1, r2=r2, rs=rs, durum1=durum1,
                              ilerleme=ilerlemeler, kok=kok)
    finally:
        mp.undo()
        for ad in [m for m in sys.modules if m == "olayani" or m.startswith("olayani.")]:
            del sys.modules[ad]


def test_tamam_durumu(ortam):
    assert ortam.r1["durum"] == "tamam" and not ortam.r1["hatalar"], ortam.r1["hatalar"]
    j = json.loads((ortam.sesli / "uretim_medya.json").read_text(encoding="utf-8"))
    assert j["durum"] == "tamam" and j["yuzde"] == 100
    assert ortam.ilerleme and ortam.ilerleme[-1][1] == 100 and all(0 <= y <= 100 for _, y in ortam.ilerleme)


def test_tepki_bulunur_5_sn(ortam):
    t = ortam.r1["tepki"]
    # patlama 5.0-5.7 sn: seçilen pencere patlamanın başını kapsamalı ve ona yakın olmalı
    assert 3.8 <= t["baslangic_sn"] <= 5.0 and t["bitis_sn"] >= 5.3, t
    assert 1.0 <= t["bitis_sn"] - t["baslangic_sn"] <= 2.0
    assert t["yol"].endswith("tepki.mp4")


def test_tepki_mp4_kaynak_cozunurluk_fps(ortam):
    j = _probe(ortam.sesli / "tepki.mp4")
    v = _akis(j, "video")
    assert (v["width"], v["height"]) == (1280, 720)
    assert v["avg_frame_rate"] == "30/1"
    assert 1.0 <= float(j["format"]["duration"]) <= 2.2
    assert _akis(j, "audio") is not None


def test_ses_ham_kopya_yeniden_kodlanmamis(ortam):
    kaynak = _akis(_probe(ortam.sesli / "kesit.mp4"), "audio")
    ham = _akis(_probe(ortam.sesli / "ses_ham.m4a"), "audio")
    assert ham["codec_name"] == "aac" and kaynak["codec_name"] == "aac"
    assert ham["sample_rate"] == kaynak["sample_rate"] and ham["channels"] == kaynak["channels"]
    assert abs(int(ham["bit_rate"]) - int(kaynak["bit_rate"])) / int(kaynak["bit_rate"]) < 0.03
    # paket sayısı aynı = kopya (yeniden kodlama paketleri değiştirir)
    def paket(y):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-count_packets", "-show_entries",
                            "stream=nb_read_packets", "-of", "csv=p=0", str(y)], capture_output=True, text=True)
        return int(r.stdout.strip())
    assert paket(ortam.sesli / "ses_ham.m4a") == paket(ortam.sesli / "kesit.mp4")
    assert ortam.r1["ses_ham"]["codec"] == "aac"


def test_ses_kurgu_wav_48k_pcm(ortam):
    a = _akis(_probe(ortam.sesli / "ses_kurgu.wav"), "audio")
    assert a["sample_rate"] == "48000" and a["codec_name"].startswith("pcm_")
    assert a["channels"] == _akis(_probe(ortam.sesli / "kesit.mp4"), "audio")["channels"]


def test_taslak_dikey_1080x1920_yuv420p(ortam):
    j = _probe(ortam.sesli / "taslak.mp4")
    v = _akis(j, "video")
    assert (v["width"], v["height"], v["pix_fmt"]) == (1080, 1920, "yuv420p")
    assert float(j["format"]["duration"]) > 2
    assert ortam.medya.mp4_mu_gecerli(ortam.sesli / "taslak.mp4")


def test_gecici_dosya_kalmaz(ortam):
    assert not list(ortam.sesli.glob("*.gecici*")) and not list(ortam.sessiz.glob("*.gecici*"))


def test_ikinci_cagri_zaten_guncel(ortam):
    r = ortam.r2
    assert r["durum"] == "tamam"
    assert "güncel" in r["tepki"]["atlandi"]
    for k in ("ses_ham", "ses_kurgu", "taslak"):
        assert "güncel" in r[k]["atlandi"], (k, r[k])


def test_sessiz_kesit_ses_adimlari_atlandi_taslak_uretilir(ortam):
    r = ortam.rs
    assert r["durum"] == "tamam", r["hatalar"]
    assert "atlandi" in r["ses_ham"] and "atlandi" in r["ses_kurgu"]
    assert not (ortam.sessiz / "ses_ham.m4a").exists() and not (ortam.sessiz / "ses_kurgu.wav").exists()
    assert (ortam.sessiz / "tepki.mp4").is_file()
    v = _akis(_probe(ortam.sessiz / "taslak.mp4"), "video")
    assert (v["width"], v["height"]) == (1080, 1920)
    assert json.loads((ortam.sessiz / "uretim_medya.json").read_text(encoding="utf-8"))["durum"] == "tamam"


def test_kesit_bilgisi(ortam):
    b = ortam.medya.kesit_bilgisi(ortam.sesli / "kesit.mp4")
    assert 7.5 <= b["sure_sn"] <= 8.5
    assert (b["video"]["genislik"], b["video"]["yukseklik"], b["video"]["fps"]) == (1280, 720, 30.0)
    assert b["video"]["dikey"] is False and b["video"]["pix_fmt"] == "yuv420p"
    assert b["ses"]["codec"] == "aac" and b["ses"]["ornekleme"] == 44100
    assert ortam.medya.kesit_bilgisi(ortam.sessiz / "kesit.mp4")["ses"] is None


def test_mp4_mu_gecerli(ortam, tmp_path):
    ok = ortam.sesli / "kesit.mp4"
    assert ortam.medya.mp4_mu_gecerli(ok) is True
    veri = ok.read_bytes()
    kesik = tmp_path / "kesik.mp4"
    kesik.write_bytes(veri[: len(veri) // 2])         # moov sonda: yarım dosya okunamaz
    assert ortam.medya.mp4_mu_gecerli(kesik) is False
    bozuk = tmp_path / "bozuk.mp4"
    b = bytearray(veri)
    for i in range(len(b) // 3, len(b) // 3 + 4000):
        b[i] = (b[i] + 77) % 256
    bozuk.write_bytes(bytes(b))
    assert ortam.medya.mp4_mu_gecerli(bozuk) is False
    cop = tmp_path / "cop.mp4"
    cop.write_bytes(b"x" * 5000)
    assert ortam.medya.mp4_mu_gecerli(cop) is False
    assert ortam.medya.mp4_mu_gecerli(tmp_path / "yok.mp4") is False
    assert ortam.medya.mp4_mu_gecerli(tmp_path) is False


def test_kesit_yoksa_hata_istisna_yok(ortam, tmp_path):
    r = ortam.medya.kesit_isle(tmp_path)
    assert r["durum"] == "hata" and r["hatalar"]


def test_bozuk_kesit_istisna_yok(ortam, tmp_path):
    (tmp_path / "kesit.mp4").write_bytes(b"x" * 5000)
    r = ortam.medya.kesit_isle(tmp_path)
    assert r["durum"] == "hata" and r["hatalar"] and not (tmp_path / "taslak.mp4").exists()
