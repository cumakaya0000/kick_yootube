"""Çökme/elektrik kesintisine dayanıklı dosya yardımcıları (JSONL bozuk satırı atlama, benzersiz geçici ad, güvenli ekleme)."""
import itertools
import json
import logging
import os
import threading
from pathlib import Path

log = logging.getLogger("olayani.saglam")
_sayac = itertools.count()
_uyarilan = set()


def gecici_ad(yol):
    """Aynı süreçte iş parçacıkları da çakışmasın: <ad>.<pid>.<thread>.<sayaç>.tmp"""
    yol = Path(yol)
    return yol.with_name(f"{yol.name}.{os.getpid()}.{threading.get_ident()}.{next(_sayac)}.tmp")


def bozuk_say(yol, n=1):
    """Dosya başına bir kez log (her turda log şişmesin)."""
    k = str(yol)
    if k not in _uyarilan:
        if len(_uyarilan) > 500:
            _uyarilan.clear()
        _uyarilan.add(k)
        log.warning("%s içinde bozuk satır atlandı (çökme/elektrik kesintisi olabilir)", k)


def json_satir(satir, yol=""):
    """Bir satırı JSON'a çevirir (bytes ya da str). Bozuksa/NUL varsa/sözlük değilse None."""
    try:
        if isinstance(satir, (bytes, bytearray)):
            satir = bytes(satir).decode("utf-8", "replace")
        satir = satir.strip().strip("\x00")
        if not satir:
            return None
        v = json.loads(satir)
    except ValueError:
        bozuk_say(yol)
        return None
    return v


def jsonl_oku(yol, son_baytlar=None):
    """Dosyadaki geçerli JSON nesneleri (dict) listesi; yoksa []."""
    out = []
    try:
        with open(yol, "rb") as f:
            if son_baytlar:
                boyut = f.seek(0, 2)
                f.seek(max(0, boyut - son_baytlar))
                if f.tell():
                    f.readline()
            for s in f:
                v = json_satir(s, yol)
                if isinstance(v, dict):
                    out.append(v)
    except OSError:
        pass
    return out


def satir_sonu_duzelt(f):
    """Ekleme modunda ('a'/'ab') açık dosyada son bayt '\\n' değilse '\\n' yazar (yarım satıra yapışmasın)."""
    try:
        yol = f.name
        if os.path.getsize(yol) > 0:
            with open(yol, "rb") as g:
                g.seek(-1, 2)
                if g.read(1) != b"\n":
                    f.write(b"\n" if "b" in f.mode else "\n")
    except (OSError, ValueError, TypeError):
        pass
