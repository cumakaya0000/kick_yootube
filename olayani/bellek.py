"""Bellek disiplini: glibc arena sayısını sınırla ve boşa çıkan belleği işletim sistemine geri ver.

Linux (glibc) dışında sessizce hiçbir şey yapmaz (Windows/macOS/musl).
- arena_sinirla(): iş parçacıkları başına ayrı malloc arenası şişmesin (bir ağır tur sonrası RSS sonsuza dek yüksek kalmasın).
- buda(): malloc_trim(0) — serbest kalan sayfaları geri verir. Tespit turu / iş sonrası çağrılır.
"""
import sys

_libc = None
_denendi = False


def _yukle():
    global _libc, _denendi
    if _denendi:
        return _libc
    _denendi = True
    if not sys.platform.startswith("linux"):
        return None
    try:
        import ctypes
        import ctypes.util
        ad = ctypes.util.find_library("c") or "libc.so.6"
        lib = ctypes.CDLL(ad, use_errno=True)
        lib.malloc_trim  # glibc'de var, musl'de yok
        _libc = lib
    except Exception:
        _libc = None
    return _libc


def arena_sinirla(en_cok=2):
    """mallopt(M_ARENA_MAX, en_cok). Süreç girişinde, iş parçacıkları açılmadan önce çağır. Başarılıysa True."""
    lib = _yukle()
    if lib is None:
        return False
    try:
        return bool(lib.mallopt(-8, int(en_cok)))   # M_ARENA_MAX = -8
    except Exception:
        return False


def buda():
    """malloc_trim(0): boş yığın sayfalarını geri ver. Hata vermez; başarılıysa True."""
    lib = _yukle()
    if lib is None:
        return False
    try:
        return bool(lib.malloc_trim(0))
    except Exception:
        return False


def rss_mb():
    """Bu sürecin RSS'i (MB); okunamazsa None (Linux dışı)."""
    try:
        with open("/proc/self/status") as f:
            for satir in f:
                if satir.startswith("VmRSS"):
                    return int(satir.split()[1]) // 1024
    except Exception:
        pass
    return None


# ---------------------------------------------------------------- ağır modülleri yalnız iş sırasında tut
import importlib
import threading

_kilit = threading.Lock()
_kullanim = {}


class _Tembel:
    """İlk özellik erişiminde modülü içe aktarır (süreç boştayken ağır modül belleğe girmez)."""
    def __init__(self, ad):
        self.__dict__["_ad"] = ad

    def __getattr__(self, k):
        return getattr(importlib.import_module(self.__dict__["_ad"]), k)


def tembel(modul_adi):
    """`birlesik = bellek.tembel("olayani.analiz.birlesik")` — kullanılana dek içe aktarılmaz."""
    return _Tembel(modul_adi)


class kullanimda:
    """with bellek.kullanimda("yt_dlp"): ... — içindeyken modulleri_birak o ön eki atmaz."""
    def __init__(self, onek):
        self.onek = onek

    def __enter__(self):
        with _kilit:
            _kullanim[self.onek] = _kullanim.get(self.onek, 0) + 1

    def __exit__(self, *a):
        with _kilit:
            _kullanim[self.onek] = max(0, _kullanim.get(self.onek, 1) - 1)
        return False


def modulleri_birak(onekler):
    """Boştaki ağır modülleri sys.modules'tan at (+ gc + malloc_trim). Kullanımda olan ön ekler atlanır. Atılan modül sayısı döner.
    Sonraki kullanımda yeniden içe aktarılır (ilk çağrı biraz yavaş). Hata vermez."""
    import gc
    n = 0
    try:
        with _kilit:
            atla = {k for k, v in _kullanim.items() if v > 0}
            for onek in onekler:
                if onek in atla:
                    continue
                for ad in [m for m in list(sys.modules) if m == onek or m.startswith(onek + ".")]:
                    sys.modules.pop(ad, None)
                    n += 1
        gc.collect()
        buda()
    except Exception:
        pass
    return n


# ---------------------------------------------------------------- ağır işleri sıraya diz (süreçler arası)
class agir_is:
    """with bellek.agir_is("medya"): ... — değerlendirme/LLM/whisper, oto edit kodlaması, kesit sonrası medya gibi ağır işler
    süreçler arası TEK dosya kilidiyle sırayla çalışır. En çok `bekle_sn` bekler; süre dolarsa (tıkanma/ölü kilit olmasın) yine
    de başlar. Kilit dosyası KOK/data/onbellek/agir_is.kilit (süreç ölünce işletim sistemi bırakır)."""
    def __init__(self, ad="", bekle_sn=3600, kok=None):
        self.ad, self.bekle_sn, self.kok, self.f = ad, bekle_sn, kok, None

    def __enter__(self):
        import time
        try:
            from pathlib import Path
            from . import sistem
            from .kick_api import KOK
            yol = Path(self.kok or KOK) / "data" / "onbellek" / "agir_is.kilit"
            yol.parent.mkdir(parents=True, exist_ok=True)
            f = open(yol, "a+")
            bitis = time.time() + self.bekle_sn
            while not sistem.dosya_kilitle(f, bekle=False):
                if time.time() >= bitis:
                    f.close()
                    return self
                time.sleep(2)
            self.f = f
        except Exception:
            self.f = None
        return self

    def __exit__(self, *a):
        if self.f:
            try:
                from . import sistem
                sistem.dosya_kilidi_birak(self.f)
            except Exception:
                pass
            try:
                self.f.close()
            except Exception:
                pass
            self.f = None
        return False
