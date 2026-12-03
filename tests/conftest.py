"""Ortak test düzeneği.

KOK yalıtımı: olayani modülleri KOK'u (OLAYANI_KOK) import sırasında okuyup `from .kick_api import KOK` ile
kopyalıyor; bu yüzden her test için (1) geçici bir kök (tmp_path) kurulur, (2) OLAYANI_KOK ona ayarlanır,
(3) sys.modules'tan olayani.* ve dinle silinip TEMİZ yeniden içe aktarılır. Böylece hiçbir test gerçek
proje köküne (data/, output/, config.yaml, logs/) yazamaz; her fixture sonunda eski modül durumu da silinir.
Ağ: socket.connect her testte engellenir (@pytest.mark.ag olanlar hariç, onlar da --ag olmadan atlanır).
"""
import importlib
import logging
import os
import shutil
import socket
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.dont_write_bytecode = True
os.environ["OLAYANI_BILDIRIM_YOK"] = "1"      # testler gerçek masaüstüne bildirim yollamasın (3 Aralık: sahte "adres değişti" bildirimi)
# /tmp RAM'de (tmpfs): geçici test kopyaları diske yazılır
_TEST_TMP = os.environ.setdefault("PYTEST_DEBUG_TEMPROOT", os.path.expanduser("~/.cache/olayani_pytest"))
os.makedirs(_TEST_TMP, exist_ok=True)


def _kalan_surecleri_kapat(taban):
    """Testin ayrı grupta başlattığı süreçler (OLAYANI_KOK'u bu oturumun geçici klasöründe) arkada kalmasın."""
    try:
        from olayani import sistem
        for pid in sistem.surec_pidleri():
            if pid != os.getpid() and str((sistem.surec_ortam(pid) or {}).get("OLAYANI_KOK") or "").startswith(taban):
                sistem.surec_sonlandir_sonuc(pid)
    except Exception:
        pass


def pytest_unconfigure(config):
    """Bu oturumun geçici klasörünü sil (yüzlerce MB birikmesin)."""
    try:
        taban = config._tmp_path_factory._basetemp
        if taban and str(taban).startswith(_TEST_TMP):
            _kalan_surecleri_kapat(str(taban) + os.sep)
            shutil.rmtree(taban, ignore_errors=True)
    except AttributeError:
        pass


GERCEK_KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(GERCEK_KOK))
sys.path.insert(0, str(Path(__file__).resolve().parent))

CONFIG = """# Olay Anı otomasyonu ayarları (test kopyası)

ag:
  # proxy yorumu korunmalı
  proxy_kullan: false
  proxy: "http://10.0.0.1:1080"

# Sınır davranışlarını sınayan testler için açık (gerçek varsayılan: kapalı → test_sinirlar_kick_tailscale)
sinirlar:
  acik: true

# Kick kullanıcı adları
yayincilar:
  - tstyay
  - tstdiger

# Chat dinleyici
dinleyici:
  tespit_sn: 45                # canlı tespit aralığı yorumu
  canli_tespit: true

# Sıçrama tespiti
tespit:
  esik_kat: 3.0           # eşik yorumu korunmalı
  min_mesaj: 20
  taban_dk: 10
"""


def pytest_configure(config):
    config.addinivalue_line("markers", "ag: gerçek ağ gerektirir (varsayılan olarak ATLANIR; --ag ile çalışır)")
    config.addinivalue_line("markers", "yavas: ffmpeg ile gerçek medya üretir (hızlı tur için -m \"not yavas\")")


def pytest_addoption(parser):
    parser.addoption("--ag", action="store_true", default=False, help="gerçek ağ gerektiren testleri de çalıştır")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--ag"):
        return
    atla = pytest.mark.skip(reason="gerçek ağ gerekir (--ag ile çalıştır)")
    for it in items:
        if "ag" in it.keywords:
            it.add_marker(atla)


@pytest.fixture(autouse=True)
def ag_yok(request, monkeypatch):
    if "ag" in request.keywords:
        return

    gercek = socket.socket.connect

    def yasak(self, adres, *a, **k):
        if isinstance(adres, tuple) and adres and adres[0] in ("127.0.0.1", "::1", "localhost"):
            return gercek(self, adres, *a, **k)          # yalnız bu makinedeki sahte sunucular (vekil testleri)
        raise OSError("testlerde ağ yasak")
    monkeypatch.setattr(socket.socket, "connect", yasak)


@pytest.fixture(scope="session", autouse=True)
def gercek_baslangic():
    """Gerçek proje durumunun (sadece OKUMA) başlangıç özeti; koruma testi karşılaştırır."""
    import hashlib
    cfg = GERCEK_KOK / "config.yaml"
    import koruma_yardim
    return {"config": hashlib.sha256(cfg.read_bytes()).hexdigest() if cfg.exists() else None,
            "onizleme": koruma_yardim.onizleme_ozeti(GERCEK_KOK),
            "loglar": koruma_yardim.log_sayilari(GERCEK_KOK)}


def _temizle():
    for ad in [m for m in sys.modules if m == "olayani" or m.startswith("olayani.") or m == "dinle"]:
        del sys.modules[ad]


@pytest.fixture
def kok(tmp_path, monkeypatch):
    """Geçici kök + taze içe aktarılmış servis modülleri. Dönüş: K (K.root, K.sv, K.tp, K.ol, K.dr, K.wh, K.kl, K.yayin)."""
    (tmp_path / "config.yaml").write_text(CONFIG, encoding="utf-8")
    monkeypatch.setenv("OLAYANI_KOK", str(tmp_path))
    _temizle()
    sv = importlib.import_module("olayani.servis")
    K = SimpleNamespace(
        root=tmp_path, sv=sv, tp=importlib.import_module("olayani.tespit"),
        ol=importlib.import_module("olayani.olaylar"), dr=importlib.import_module("olayani.durum"),
        wh=importlib.import_module("olayani.webhook"), kl=importlib.import_module("olayani.klip"),
        yayin=importlib.import_module("olayani.yayin"), ka=importlib.import_module("olayani.kick_api"))
    assert K.ka.KOK == tmp_path.resolve() and K.ka.KOK != GERCEK_KOK, "KOK yalıtımı başarısız"
    yield K
    _temizle()


@pytest.fixture
def dinle_mod(kok, monkeypatch):
    """dinle.py geçici kökte içe aktarılır; KickAPI, Tunel, bildir sahte. Dönüş: (modül, bildirimler listesi)."""
    mod = importlib.import_module("dinle")
    kok_log = logging.getLogger()
    for h in list(kok_log.handlers):
        if getattr(h, "baseFilename", "").startswith(str(kok.root)):
            kok_log.removeHandler(h)
            h.close()

    class SahteAPI:
        def __init__(self):
            pass

        def kanallar(self, s):
            return [{"slug": x, "broadcaster_user_id": i} for i, x in enumerate(s, 1)]

    class SahteTunel:
        olasi_kayip = 0

        def __init__(self, *a):
            pass

        def calisiyor_mu(self):
            return False

    bildirimler = []
    monkeypatch.setattr(mod, "KickAPI", SahteAPI)
    monkeypatch.setattr(mod, "Tunel", SahteTunel, raising=False)  # v2: Tunel kaldırıldı (tünel tutucu)
    monkeypatch.setattr(mod, "bildir", lambda *a, **k: bildirimler.append((a, k)))
    return mod, bildirimler
