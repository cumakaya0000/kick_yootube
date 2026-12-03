
import os as _os

if _os.name == "nt" and not getattr(_os.replace, "_olayani", False):      # Windows: hedefi o an okuyan/tarayan biri varsa (virüs tarayıcı dahil) kısa süre beklenip yeniden denenir
    import time as _t
    _asil = _os.replace

    def _replace(a, b, **k):
        for i in range(60):
            try:
                return _asil(a, b, **k)
            except PermissionError:
                if i == 59:
                    raise
                _t.sleep(0.03)
    _replace._olayani = True
    _os.replace = _replace
