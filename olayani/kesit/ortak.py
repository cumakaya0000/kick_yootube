"""Otomatik kesit: ortak yollar, güvenlik denetimleri, dosya yardımcıları."""
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from .. import durum as dr
from ..kick_api import KOD, KOK

log = logging.getLogger("kesit")
KLASOR = KOK / "data" / "kesit"
CIKTI = KOK / "output"
KOMUTLAR = KLASOR / "komutlar"
KUYRUK = KLASOR / "kuyruk.json"
MOTOR_DURUM = KLASOR / "motor_durum.json"
GECMIS = KLASOR / "gecmis.jsonl"
BILDIRIMLER = KLASOR / "bildirimler.jsonl"
KILIT = KLASOR / "motor.kilit"
PID = KLASOR / "motor_pid.json"
TR = timezone(timedelta(hours=3))

SLUG_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
KLASOR_RE = re.compile(r"^(\d{3})_([a-z0-9_-]{1,40})_(\d\d-\d\d-\d\d)_puan(\d+)$")
TARIH_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
KLIP_RE = re.compile(r"^clip_[0-9A-Za-z]{8,40}$")
IZINLI_ALAN = ("kick.com", "playlist.live-video.net", "hls.live-video.net")   # stream.kick.com ⊂ kick.com
# Kick VOD'ları CloudFront'tan gelir (d26yk4....cloudfront.net, 2026-11-25 ölçüldü). Tüm cloudfront.net AÇILMAZ: yalnız
# Kick sayfasından (yt-dlp çıkarımı) dönen ve tek bir dağıtım adına benzeyen alanlar, en çok 8 tane, süreç ömrü boyunca.
CLOUDFRONT_RE = re.compile(r"^[a-z0-9]{8,32}\.cloudfront\.net$")
_ek_izin = []


def cdn_ekle(url):
    """Kick'in kendi çıkarımından gelen CloudFront adresinin alanını izinli listeye ekler. → eklendi/zaten var mı."""
    try:
        u = urlparse(url)
    except ValueError:
        return False
    h = (u.hostname or "").lower()
    if u.scheme != "https" or not CLOUDFRONT_RE.match(h):
        return False
    if h not in _ek_izin:
        _ek_izin.append(h)
        del _ek_izin[:-8]
    return True


def url_gecerli(url):
    """Yalnız https + Kick alanları (+ Kick'ten çıkarılmış CloudFront alanı)."""
    try:
        u = urlparse(url)
    except ValueError:
        return False
    h = (u.hostname or "").lower()
    return u.scheme == "https" and (h in _ek_izin or any(h == a or h.endswith("." + a) for a in IZINLI_ALAN))


def yol_icinde(yol, kok):
    try:
        return Path(yol).resolve().is_relative_to(Path(kok).resolve())
    except OSError:
        return False


def guvenli_alt(kok, ad):
    """kok/ad: sembolik bağ ya da kök dışına çözülen yol ise ValueError. Yoksa yol yine döner."""
    p = Path(kok) / ad
    if p.is_symlink() or (p.exists() and not yol_icinde(p, kok)):
        raise ValueError(f"{ad} güvenli değil (sembolik bağ)")
    return p


def temiz_ortam():
    """Alt süreçler için ortam: HTTP(S)/ALL_PROXY/NO_PROXY kalıtılmasın (proxy yalnız açık bayrakla verilir)."""
    return {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy", "no_proxy")}


def json_oku(yol, varsayilan=None):
    d = dr.json_oku(yol)
    return d if d is not None else varsayilan


def yaz(yol, veri):
    dr.atomik_yaz(yol, veri)


def jsonl_ekle(yol, kayit):
    yol = Path(yol)
    yol.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(yol, "a", encoding="utf-8") as f:
        f.write(json.dumps(kayit, ensure_ascii=False) + "\n")


def bildirim_yaz(tur, **alan):
    """data/kesit/bildirimler.jsonl (arayüz zili/akışı okur). Dosya 2 MB'ı geçerse son 500 satır kalır."""
    try:
        if BILDIRIMLER.exists() and BILDIRIMLER.stat().st_size > 2_000_000:
            son = BILDIRIMLER.read_text(encoding="utf-8").splitlines()[-500:]
            BILDIRIMLER.write_text("\n".join(son) + "\n", encoding="utf-8")
        jsonl_ekle(BILDIRIMLER, {"zaman": time.time(), "tur": tur, **alan})
    except OSError as e:
        log.warning("bildirim yazılamadı: %s", e)


def iso_unix(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def klasor_bilgisi(klasor):
    """Olay klasöründen {klasor, tarih, no, yayinci, an, puan} ya da None."""
    k = Path(klasor)
    m = KLASOR_RE.match(k.name)
    if not m or not TARIH_RE.match(k.parent.name) or not yol_icinde(k, CIKTI):
        return None
    meta = json_oku(k / "meta.json", {}) or {}
    an = iso_unix(meta.get("kick_saati"))
    if not an:
        try:
            g, s, d = (int(x) for x in m.group(3).split("-"))
            y, a, gn = (int(x) for x in k.parent.name.split("-"))
            an = datetime(y, a, gn, g, s, d, tzinfo=TR).timestamp()
        except ValueError:
            return None
    puan = meta.get("guc_puani")
    return {"klasor": str(k), "tarih": k.parent.name, "no": int(m.group(1)), "yayinci": m.group(2),
            "an": an, "puan": float(puan if puan is not None else m.group(4))}


def olay_klasoru(tarih, no):
    """(tarih, no) → Path | None. İlk parametre Olay benzeri nesne/sözlük de olabilir."""
    if hasattr(tarih, "klasor_yolu"):
        p = Path(tarih.klasor_yolu)
    elif isinstance(tarih, dict) and tarih.get("klasor_yolu"):
        p = Path(tarih["klasor_yolu"])
    else:
        if isinstance(tarih, dict):
            tarih, no = tarih.get("tarih"), tarih.get("no")
        elif isinstance(tarih, (tuple, list)):
            tarih, no = tarih
        if not TARIH_RE.match(str(tarih)):
            return None
        g = CIKTI / str(tarih)
        bul = sorted(g.glob(f"{int(no):03d}_*")) if g.is_dir() else []
        p = max(bul, key=lambda k: (k / "meta.json").stat().st_mtime if (k / "meta.json").exists() else 0) if bul else None
    return p if p and yol_icinde(p, CIKTI) and p.is_dir() else None


def son_gunler(n=2):
    bugun = datetime.now(TR).date()
    return [(bugun - timedelta(days=i)).isoformat() for i in range(n)]


def yayin_canli(slug):
    d = json_oku(KOK / "data" / "durum" / "yayin_bilgisi.json", {}) or {}
    return bool(((d.get("yayincilar") or {}).get(slug) or {}).get("canli"))
