"""Tek kopya kilidi: dosya kilidi (flock/msvcrt; süreç ölünce işletim sistemi bırakır → yarış ve eski pid sorunu yok) + pid dosyası.

Kullanım:  k = Kilit(yol); k.al() → True/False; süreç boyunca nesneyi tut. Kilit dosyasının İÇİ sadece bilgi içindir
(pid); gerçek kilit dosya kilididir. `tutuluyor(yol)` başka biri tutuyor mu diye bakar (kilidi almadan bırakır).
"""
import os
from pathlib import Path

from . import sistem


class Kilit:
    def __init__(self, yol):
        self.yol = Path(yol)
        self.f = None

    def al(self):
        self.yol.parent.mkdir(parents=True, exist_ok=True)
        f = open(self.yol, "a+")
        if not sistem.dosya_kilitle(f, bekle=False):
            f.close()
            return False
        f.seek(0)
        f.truncate()
        f.write(str(os.getpid()))
        f.flush()
        self.f = f
        return True

    def birak(self):
        if self.f:
            try:
                sistem.dosya_kilidi_birak(self.f)
            finally:
                self.f.close()
                self.f = None


def tutuluyor(yol):
    """Kilit başka bir süreç tarafından tutuluyor mu? (Dosya yoksa False.) Kilidi almaz."""
    yol = Path(yol)
    if not yol.exists():
        return False
    try:
        with open(yol, "a+") as f:
            if not sistem.dosya_kilitle(f, bekle=False):
                return True
            sistem.dosya_kilidi_birak(f)
            return False
    except OSError:
        return False


def tutan_pid(yol):
    try:
        return int(Path(yol).read_text().strip())
    except (OSError, ValueError):
        return None
