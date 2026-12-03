"""Sistem yardımcıları: dosya/klasör açma ve onarım komutu. İşletim sistemi ayrıntıları burada, olayani.sistem üzerinden."""
from __future__ import annotations

import os


def varsayilan_ile_ac(yol) -> bool:
    """Dosya/klasörü sistemin varsayılan uygulamasıyla açar (Linux/Windows/Mac)."""
    try:
        from olayani import sistem
        return bool(sistem.klasoru_ac(yol))
    except Exception:
        return False


def onar_komutu() -> str:
    """Kullanıcıya gösterilen/kopyalanan onarım komutu (işletim sistemine uygun venv yolu)."""
    try:
        from olayani import sistem
        py = sistem.venv_arac("python")
    except Exception:
        py = None
    if not py:
        py = os.path.join(".venv", "Scripts" if os.name == "nt" else "bin", "python")
    return f"{py} kur.py --onar"
