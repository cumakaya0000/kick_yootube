"""Masaüstü bildirimi (notify-send). Hata olursa sessizce geçer."""
import subprocess


def bildir(baslik, metin="", acil=False):
    try:
        subprocess.run(["notify-send", "-a", "Olay Anı", "-u", "critical" if acil else "normal",
                        "--", baslik, metin], timeout=5, check=False)
    except Exception:
        pass
