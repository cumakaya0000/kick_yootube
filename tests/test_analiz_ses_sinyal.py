"""olayani/analiz/ses_sinyal.py: sentetik WAV (sessizlik + 2 sn gürültü). Ağsız; ffmpeg yerel dosyayı okur."""
import importlib
import shutil
import wave

import numpy as np
import pytest

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg yok")
SR = 16000


def _wav(yol, toplam_sn, gurultu=None, genlik=0.6, taban=0.002):
    """toplam_sn boyunca çok kısık taban gürültüsü; gurultu=(bas, sure) aralığında yüksek gürültü."""
    rng = np.random.default_rng(1)
    x = rng.normal(0, taban, toplam_sn * SR)
    if gurultu:
        b, s = gurultu
        x[b * SR:(b + s) * SR] = rng.normal(0, genlik, s * SR)
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(yol), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
    return yol


@pytest.fixture
def ss(kok):
    return importlib.import_module("olayani.analiz.ses_sinyal")


def test_saniyelik_tepe_dogru_saniyede(ss, tmp_path):
    oz = ss.saniyelik(_wav(tmp_path / "a.wav", 40, gurultu=(25, 2)))
    assert len(oz["saniye"]) in (39, 40, 41)
    tepe = int(np.argmax(oz["rms_db"]))
    assert tepe in (25, 26)
    assert oz["rms_db"][tepe] > oz["rms_db"][5] + 30
    assert oz["yukselme"][25] > 10 and oz["yukselme"][5] == 0
    assert set(oz) == {"saniye", "rms_db", "aki", "hf", "yukselme", "bagirma"}


def test_saniyelik_bas_sn_kaydirir(ss, tmp_path):
    oz = ss.saniyelik(_wav(tmp_path / "a.wav", 40, gurultu=(25, 2)), bas_sn=10)
    assert oz["saniye"][0] == 10
    assert int(oz["saniye"][int(np.argmax(oz["rms_db"]))]) in (25, 26)


def test_adaylar_en_iyi_an_ve_soguma(ss, tmp_path):
    oz = ss.saniyelik(_wav(tmp_path / "a.wav", 90, gurultu=(30, 2)))
    a = ss.adaylar(oz, n=5, soguma_sn=30)
    assert a and a[0]["saniye"] in (30, 31, 32)
    assert a == sorted(a, key=lambda o: -o["puan"])
    zamanlar = [o["saniye"] for o in a]
    assert all(abs(x - y) >= 30 for i, x in enumerate(zamanlar) for y in zamanlar[i + 1:])
    assert a[0]["bas"] == a[0]["saniye"] - 5 and a[0]["bit"] == a[0]["saniye"] + 3
    assert len(ss.adaylar(oz, n=2)) <= 2


def test_soguma_dar_olunca_daha_cok_aday(ss, tmp_path):
    oz = ss.saniyelik(_wav(tmp_path / "a.wav", 90, gurultu=(30, 2)))
    assert len(ss.adaylar(oz, n=50, soguma_sn=5)) > len(ss.adaylar(oz, n=50, soguma_sn=40))


def test_bos_girdi_bos_liste(ss):
    bos = {k: np.array([]) for k in ("saniye", "rms_db", "aki", "hf", "yukselme", "bagirma")}
    assert ss.adaylar(bos) == []


def test_sessiz_girdide_kimse_patlamaz(ss, tmp_path):
    oz = ss.saniyelik(_wav(tmp_path / "s.wav", 30, taban=0.0))
    a = ss.adaylar(oz)       # tam sessizlik: çökmez, yüksek puanlı sahte tepe üretmez
    assert all(o["puan"] < 3 for o in a)


def test_bos_dosya_bos_sonuc(ss, tmp_path):
    p = tmp_path / "bos.wav"
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR)
    oz = ss.saniyelik(p)
    assert len(oz["saniye"]) == 0 and ss.adaylar(oz) == []
