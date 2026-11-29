"""Ölçüm yardımcıları: tepe VRAM (nvidia-smi örnekleme) ve tepe RSS (/proc VmHWM)."""
import os
import subprocess
import threading
import time


def vram_mb():
    try:
        o = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5).stdout
        return int(o.split()[0])
    except Exception:
        return 0


class VramIzleyici:
    """with VramIzleyici() as v: ...; v.taban, v.tepe (MB, sistem toplamı), v.fark = tepe - taban."""

    def __init__(self, aralik=0.4):
        self.aralik, self.taban, self.tepe, self._dur = aralik, 0, 0, threading.Event()

    def __enter__(self):
        self.taban = self.tepe = vram_mb()
        self._t = threading.Thread(target=self._calis, daemon=True)
        self._t.start()
        return self

    def _calis(self):
        while not self._dur.is_set():
            self.tepe = max(self.tepe, vram_mb())
            time.sleep(self.aralik)

    def __exit__(self, *a):
        self._dur.set()
        self._t.join(2)
        self.tepe = max(self.tepe, vram_mb())

    @property
    def fark(self):
        return self.tepe - self.taban


def tepe_rss_mb(pid=None):
    """Sürecin yaşam boyu tepe RSS'i (VmHWM), MB."""
    if os.name == "nt":
        try:
            import psutil
            p = psutil.Process(int(pid)) if pid else psutil.Process()
            info = p.memory_info()
            return int(getattr(info, "peak_wset", info.rss) / 1048576)
        except Exception:
            return 0
    try:
        for s in open(f"/proc/{pid or 'self'}/status"):
            if s.startswith("VmHWM"):
                return int(s.split()[1]) // 1024
    except OSError:
        pass
    return 0
