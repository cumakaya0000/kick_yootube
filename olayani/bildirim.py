"""Masaüstü bildirimi: platform katmanını kullanır (Linux/Windows tepsi balonu). Hata olursa sessizce geçer."""
from . import sistem as _platform


def bildir(baslik, metin="", acil=False):
    try:
        return _platform.bildir(baslik, metin, acil)
    except Exception:
        return False
