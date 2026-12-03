# Mantık cumakaya0000/kick (Apache-2.0) YouTube servislerinden uyarlanmıştır; kod yeniden yazılmıştır.
"""YouTube paketi ortak yardımcıları: yollar, atomik JSON, taklit anahtarı, yapılandırma, sabitler."""
import json
import logging
import os
import tempfile
import threading
from datetime import datetime
from pathlib import Path

from .. import sistem

log = logging.getLogger("youtube")

KAPSAMLAR = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]
GIZLI_ISTEMCI = "youtube_istemci_gizli"       # client_secret JSON içeriği (keyring)
GIZLI_YENILEME = "youtube_yenileme_tokeni"    # refresh token (keyring)
GIZLILIKLER = ("private", "unlisted", "public")
VARSAYILAN_GIZLILIK = "private"
CHUNK = 256 * 1024 * 40                       # 256 KB'ın katı, ≈10 MB
KIL = threading.RLock()


def taklit_istendi():
    return os.environ.get("OLAYANI_YOUTUBE_TAKLIT", "") not in ("", "0", "false")


def klasor():
    p = sistem.veri_klasoru() / "data" / "youtube"
    p.mkdir(parents=True, exist_ok=True)
    return p


def simdi():
    return datetime.now().astimezone()


def json_oku(yol, varsayilan=None):
    try:
        return json.loads(Path(yol).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return varsayilan


def json_yaz(yol, veri):
    """Atomik yazım (yarım dosya kalmaz)."""
    yol = Path(yol)
    yol.parent.mkdir(parents=True, exist_ok=True)
    fd, gecici = tempfile.mkstemp(dir=str(yol.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(veri, f, ensure_ascii=False, indent=1)
        os.replace(gecici, yol)
    finally:
        if os.path.exists(gecici):
            os.unlink(gecici)


def jsonl_ekle(yol, kayit):
    yol = Path(yol)
    yol.parent.mkdir(parents=True, exist_ok=True)
    with open(yol, "a", encoding="utf-8") as f:
        f.write(json.dumps(kayit, ensure_ascii=False) + "\n")


def jsonl_oku(yol, son=None):
    out = []
    try:
        for s in Path(yol).read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(s))
            except ValueError:
                pass
    except OSError:
        pass
    return out[-son:] if son else out


def ayar():
    """config.yaml 'youtube:' bölümü (yoksa {}). Dosya okunamazsa {}."""
    try:
        from ..kick_api import ayar_oku
        return dict(ayar_oku().get("youtube") or {})
    except Exception:
        return {}
