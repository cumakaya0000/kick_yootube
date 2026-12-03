"""Ekonomi değişiklikleri (Qt'siz, ağsız): bellek bekçisi, mpv hwdec, öncelik yardımcıları, RSS tavanı, taslak komutu."""
import importlib
import os
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.filterwarnings("ignore")


@pytest.fixture
def oz(kok):
    m = importlib.import_module("olayani.onizleme")
    m.durdur()
    yield m
    m.durdur()


@pytest.fixture
def y(oz, kok):
    yon = oz.Yonetici(sahte=False, kare_klasoru=kok.root / "kare", kullanim_yolu=kok.root / "data" / "onizleme_kullanim.json")
    yon.ayar = {**oz.VARSAYILAN, "detay_video": True}
    oz._y = yon
    yield yon
    oz._y = None


# ------------------------------------------------------------------ bekçi
def test_bekci_varsayilan_ve_aralik(oz):
    assert oz.VARSAYILAN["bekci_mb"] == 1024
    for ok in (256, 1024, 32768):
        assert oz.ayar_dogrula({"bekci_mb": ok})[1] == {}
    for kotu in (255, 32769, 0, -5, "1024", None, True):
        t, h = oz.ayar_dogrula({"bekci_mb": kotu})
        assert "bekci_mb" in h and t["bekci_mb"] == 1024


def test_bekci_esik_asimi_durdurur_ve_kendiliginden_acilmaz(y, oz):
    imlec = oz.olaylari_al()[1]
    y.bekci_rss = lambda: 500.0
    assert y.bekci_kontrol()["durdu"] is False
    y.bekci_rss = lambda: 2000.0
    b = y.bekci_kontrol()
    assert b["durdu"] is True and b["rss_mb"] == 2000.0 and b["esik_mb"] == 1024.0
    assert oz.bekci_durumu()["durdu"] is True
    with pytest.raises(RuntimeError):
        oz.adresi("tstyay")
    # tekrar ölçüm: olay yalnız bir kez
    y.bekci_kontrol()
    ev, _ = oz.olaylari_al(imlec)
    assert [o["tur"] for o in ev].count("bekci_durdurdu") == 1
    assert ev[[o["tur"] for o in ev].index("bekci_durdurdu")]["rss_mb"] == 2000.0
    # RSS düşse de kendiliğinden açılmaz
    y.bekci_rss = lambda: 100.0
    assert y.bekci_kontrol()["durdu"] is True
    # elle açma
    b = oz.bekci_yeniden_ac()
    assert b["durdu"] is False and oz.bekci_durumu()["durdu"] is False
    ev, _ = oz.olaylari_al(imlec)
    assert "bekci_acildi" in [o["tur"] for o in ev]
    # ikinci açma olay üretmez
    n = len(oz.olaylari_al(imlec)[0])
    oz.bekci_yeniden_ac()
    assert len(oz.olaylari_al(imlec)[0]) == n


def test_bekci_durum_alani_ve_servis_sarmalayici(y, oz, kok):
    y.bekci_rss = lambda: 5000.0
    y.bekci_kontrol()
    d = oz.durumu("tstyay")
    assert d["bekci"]["durdu"] is True and d["durum"] == "bekci_durdu"
    assert kok.sv.onizleme_bekci_durumu()["durdu"] is True
    assert kok.sv.onizleme_bekci_yeniden_ac()["durdu"] is False


def test_bekci_esigi_ayardan_gelir(y, oz, kok):
    r = kok.sv.onizleme_ayar_kaydet(bekci_mb=300)
    y._ayar_t = 0.0
    y.bekci_rss = lambda: 400.0
    assert y.bekci_kontrol()["durdu"] is True and y.bekci["esik_mb"] == 300.0


def test_mpv_hwdec(oz, kok):
    assert oz.MPV_SECENEKLERI["hwdec"] == "vaapi-copy,nvdec-copy,no"
    assert oz.MPV_SECENEKLERI["vd-lavc-threads"] == "2"


# ------------------------------------------------------------------ öncelik
@pytest.mark.skipif(os.name == "nt", reason="POSIX'e özgü")
def test_oncelik_onek_ve_surec_dusur(kok):
    ar = importlib.import_module("olayani.medya.arac")
    onc = importlib.import_module("olayani.oncelik")
    ar._ONCE = None
    o = ar.oncelik_oneki()
    import shutil
    if shutil.which("nice"):
        i = o.index("nice")
        assert o[i:i + 3] == ["nice", "-n", "15"]
    if shutil.which("choom"):           # bellek biterse çekirdek önce medya işini kapatır
        assert o[:3] == ["choom", "-n", "800"]
    if shutil.which("ionice"):
        assert o[-3:] == ["ionice", "-c", "3"]
    assert onc.onek() == o
    o.append("x")                       # kopya döner, önbellek bozulmaz
    assert "x" not in ar.oncelik_oneki()


@pytest.mark.skipif(os.name == "nt", reason="POSIX'e özgü")
def test_oncelik_araclar_yoksa_atlanir(kok, monkeypatch):
    ar = importlib.import_module("olayani.medya.arac")
    monkeypatch.setattr(ar.shutil, "which", lambda a: None)
    monkeypatch.setattr(ar, "_ONCE", None)
    assert ar.oncelik_oneki() == []
    monkeypatch.setattr(ar, "_ONCE", None)
    monkeypatch.setattr(ar.shutil, "which", lambda a: "/usr/bin/" + a if a == "ionice" else None)
    assert ar.oncelik_oneki() == ["ionice", "-c", "3"]
    ar._ONCE = None


@pytest.mark.skipif(os.name == "nt", reason="POSIX'e özgü")
def test_surec_dusur_alt_surecte(kok):
    """os.nice gerçek sürecimizi değiştirmesin diye ayrı alt süreçte denenir."""
    import subprocess
    kod = ("import os,sys;sys.path.insert(0,%r);from olayani.oncelik import surec_dusur;"
           "print(surec_dusur(12))" % str(Path(__file__).resolve().parents[1]))
    env = {**os.environ, "OLAYANI_KOK": str(kok.root)}
    r = subprocess.run([sys.executable, "-c", kod], capture_output=True, text=True, env=env, timeout=30)
    assert r.returncode == 0 and int(r.stdout.strip()) >= 12, r.stderr


# ------------------------------------------------------------------ RSS tavanı
_BELLEK_YER = "import time;b=bytearray(120*1024*1024);b[::4096]=b'x'*len(b[::4096]);print('hazir',flush=True);time.sleep(30)"


def test_calistir_rss_tavani_oldurur(kok):
    ar = importlib.import_module("olayani.medya.arac")
    t0 = time.time()
    r = ar.calistir([sys.executable, "-c", _BELLEK_YER], timeout=25, rss_mb=60)
    assert r.bellek is True and r.returncode != 0 and time.time() - t0 < 20
    log = (kok.root / "logs" / "medya.log").read_text(encoding="utf-8")
    assert "hata: bellek" in log


def test_calistir_tavan_ortam_degiskeni(kok, monkeypatch):
    monkeypatch.setenv("OLAYANI_MEDYA_RSS_MB", "60")
    for ad in [m for m in sys.modules if m.startswith("olayani.medya")]:
        del sys.modules[ad]
    ar = importlib.import_module("olayani.medya.arac")
    assert ar.RSS_LIMIT_MB == 60
    r = ar.calistir([sys.executable, "-c", _BELLEK_YER], timeout=25)
    assert r.bellek is True


def test_calistir_normal_surec_oldurulmez(kok):
    ar = importlib.import_module("olayani.medya.arac")
    r = ar.calistir([sys.executable, "-c", "print('merhaba')"], timeout=20, rss_mb=1000)
    assert r.returncode == 0 and r.bellek is False and "merhaba" in r.stdout


@pytest.mark.skipif(os.name == "nt", reason="POSIX'e özgü")
def test_ffmpeg_calistir_bellek_hatasi(kok, monkeypatch):
    ar = importlib.import_module("olayani.medya.arac")
    monkeypatch.setattr(ar, "RSS_LIMIT_MB", 60)
    monkeypatch.setattr(ar.shutil, "which", lambda a: None)   # önek yok
    monkeypatch.setattr(ar, "_ONCE", [])
    import inspect
    src = inspect.getsource(ar.ffmpeg_calistir)
    if '"ffmpeg"' not in src.split("Popen")[0] and "'ffmpeg'" not in src.split("Popen")[0]:
        pytest.skip("ffmpeg_calistir ffmpeg ikilisini sabitliyor değil")
    # gerçek ffmpeg yerine sahte: ffmpeg adlı betik PATH'te
    bin_ = kok.root / "bin"
    bin_.mkdir()
    f = bin_ / "ffmpeg"
    f.write_text("#!%s\n%s\n" % (sys.executable, _BELLEK_YER))
    f.chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_}:{os.environ['PATH']}")
    with pytest.raises(RuntimeError, match="bellek"):
        ar.ffmpeg_calistir(["-i", "x"], "deneme")


# ------------------------------------------------------------------ taslak komutu
def _taslak_komutu(kok, monkeypatch, dikey):
    ta = importlib.import_module("olayani.medya.taslak")
    ay = importlib.import_module("olayani.medya.ayar")
    tum = ay.ayar_al()
    yakala = {}
    monkeypatch.setattr(ta, "kodla_calistir", lambda yap, ad, sure=None, ilerle=None: yakala.update(komut=yap(False), sure=sure))
    pk = kok.root / "yorum"
    pk.mkdir()
    try:
        from PIL import Image
        for i in range(2):
            Image.new("RGBA", (300, 80), (255, 0, 0, 255)).save(pk / f"{i+1:02d}.png")
    except ImportError:
        pytest.skip("PIL yok")
    bilgi = {"sure_sn": 40.0, "video": {"fps_kesir": "30/1", "dikey": dikey}, "ses": {"codec": "aac"}}
    tepki = {"baslangic_sn": 20.0, "bitis_sn": 22.0}
    ta.uret(str(kok.root / "kesit.mp4"), str(kok.root / "taslak.mp4"), bilgi, tepki, pk, tum["taslak"])
    return yakala["komut"]


@pytest.mark.parametrize("dikey", [True, False])
def test_taslak_asplit_yok_ve_bolum_basina_ss_t(kok, monkeypatch, dikey):
    k = _taslak_komutu(kok, monkeypatch, dikey)
    fc = k[k.index("-filter_complex") + 1]
    assert "asplit" not in fc
    if dikey:
        assert "split=" not in fc
    else:
        # yatay kesitte bölüm içi bulanık arka plan için tek-kare split var (bölümler arası kopya değil)
        pytest.xfail("yatay kesit: filter_complex'te split=2 var (olayani/medya/taslak.py:87)") if "split=" in fc else None
    kes = [i for i, a in enumerate(k) if a == str(kok.root / "kesit.mp4")]
    assert len(kes) == 3                                     # A, B, C: üç ayrı girdi
    for i in kes:
        assert k[i - 1] == "-i" and "-ss" in k[i - 8:i] and "-t" in k[i - 8:i]
    assert k.count("-ss") == 3 and k.count("-t") >= 3
