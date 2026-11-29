"""Dosya izinleri ve slug doğrulaması (güvenlik)."""
import os
import re
from pathlib import Path

from .kick_api import KOK

SLUG_RE = re.compile(r"^[a-z0-9_-]{1,40}$")


def slug_gecerli(s):
    return bool(isinstance(s, str) and SLUG_RE.fullmatch(s))


def guvenli_slug(s):
    """Geçerliyse küçük harfli slug; değilse ValueError (yol geçişine karşı)."""
    s = (s or "").strip().lower()
    if not slug_gecerli(s):
        raise ValueError(f"geçersiz yayıncı adı: {s[:40]!r}")
    return s


def duzelt(kok=None, olustur=False):
    """data/, data/durum, data/onbellek, logs/ klasörleri 0700; içlerindeki (üst düzey) dosyalar 0600. Hata vermez."""
    kok = Path(kok or KOK)
    ks = kok / "data" / "kesit"
    if ks.is_dir():       # otomatik kesit durum/kuyruk/komut dosyaları: 0700 / 0600
        for d in (ks, ks / "komutlar"):
            try:
                if d.is_dir():
                    os.chmod(d, 0o700)
                    for f in d.iterdir():
                        if f.is_file() and not f.is_symlink():
                            os.chmod(f, 0o600)
            except OSError:
                pass
    for d in (kok / "data", kok / "data" / "durum", kok / "data" / "onbellek", kok / "logs"):
        try:
            if olustur:
                d.mkdir(parents=True, exist_ok=True)
            os.chmod(d, 0o700)
        except OSError:
            continue
        if d.name == "data":
            for alt in ("chat_logs", "klip_linkleri"):
                for yol in [kok / "data" / alt, *((kok / "data" / alt).glob("*"))]:
                    if yol.is_dir():
                        try:
                            os.chmod(yol, 0o700)
                        except OSError:
                            pass
            for yol in [kok / "output", *((kok / "output").glob("*")), *((kok / "output").glob("*/*"))]:
                if yol.is_dir():
                    try:
                        os.chmod(yol, 0o700)
                    except OSError:
                        pass
            continue
        try:
            for f in d.iterdir():
                if f.is_file() and not f.is_symlink():
                    os.chmod(f, 0o600)
        except OSError:
            pass
