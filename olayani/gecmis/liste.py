"""Yayıncıların Kick'te duran geçmiş yayınları (VOD). Sıra: yt-dlp KickVideosIE (kick:videos) -> yedek kick.com/api/v2/channels/<slug>/videos
(curl_cffi, Chrome taklidi). Önbellek data/gecmis/liste_<slug>.json (1 saat). Tek küçük istek; ağ çıkışı ag.py'den (proxy desteği)."""
import re
import time
from datetime import datetime, timezone

from .. import ag
from . import ortak

SLUG_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
ONBELLEK_SN = 3600
IZINLI_RESIM = ("kick.com", "kick.com", "web.kick.com", "files.kick.com", "images.kick.com")


class ListeHatasi(Exception):
    pass


def vod_adresi(slug, uuid):
    return f"https://kick.com/{slug}/videos/{uuid}"


def _resim_guvenli(url):
    if not isinstance(url, str) or not url.startswith("https://"):
        return ""
    ana = url.split("/")[2].lower()
    return url if ana == "kick.com" or ana.endswith(".kick.com") else ""


def _utc(s):
    try:
        return datetime.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return 0.0


def _kayit(slug, uuid, baslik, bas, sure, resim, izlenme, canli, kaynak, master=""):
    return {"uuid": uuid, "yayinci": slug, "baslik": str(baslik or "")[:200], "baslangic": float(bas or 0),
            "baslangic_iso": datetime.fromtimestamp(bas or 0, ortak.TR).isoformat(timespec="seconds") if bas else "",
            "sure": float(sure or 0), "kucuk_resim": _resim_guvenli(resim), "izlenme": int(izlenme or 0), "canli": bool(canli),
            "url": vod_adresi(slug, uuid), "kaynak": kaynak,
            "master_url": master if isinstance(master, str) and master.startswith("https://") and master.endswith(".m3u8") else ""}


def _ytdlp(slug):
    """yt-dlp KickVideosIE (düz liste). Eksik alan varsa ListeHatasi -> yedek yola geçilir."""
    from ..kesit import kaynak
    with kaynak._ydl(extract_flat="in_playlist", playlistend=12, socket_timeout=12, retries=0, extractor_retries=0) as y:
        info = y.extract_info(f"https://kick.com/{slug}/videos", download=False)
    out = []
    for e in (info or {}).get("entries") or []:
        m = UUID_RE.search(str(e.get("url") or e.get("id") or ""))
        ts = float(e.get("timestamp") or 0)
        if not m or not ts:
            raise ListeHatasi("yt-dlp listesinde uuid/zaman yok")
        th = e.get("thumbnail") or ((e.get("thumbnails") or [{}])[-1].get("url"))
        out.append(_kayit(slug, m.group(0), e.get("title"), ts, e.get("duration"), th, e.get("view_count"), e.get("is_live"), "yt-dlp"))
    if not out:
        raise ListeHatasi("yt-dlp boş liste verdi")
    return out


def _api(slug):
    from curl_cffi import requests as cr
    px = ag.proxy_adresi() or None
    try:
        r = cr.get(f"https://kick.com/api/v2/channels/{slug}/videos", impersonate="chrome", proxy=px, timeout=25, allow_redirects=False)
    except Exception as e:
        raise ListeHatasi(f"ağ: {str(e)[:100]}")
    if r.status_code in (403, 429):
        from ..kesit import kaynak
        raise kaynak.Engel(f"Kick {r.status_code}")
    if r.status_code != 200:
        raise ListeHatasi(f"HTTP {r.status_code}")
    try:
        d = r.json()
    except ValueError:
        raise ListeHatasi("JSON değil")
    out = []
    for e in d if isinstance(d, list) else []:
        v = e.get("video") or {}
        uuid = str(v.get("uuid") or "")
        if not UUID_RE.fullmatch(uuid):
            continue
        out.append(_kayit(slug, uuid, e.get("session_title"), _utc(e.get("start_time")), float(e.get("duration") or 0) / 1000.0,
                          (e.get("thumbnail") or {}).get("src"), v.get("views") or e.get("views"), e.get("is_live"), "api-v2", e.get("source")))
    return out


def _taklit(slug):
    t = time.time()
    return [_kayit(slug, f"00000000-0000-4000-8000-{i:012d}", f"Taklit yayın {i}", t - 86400 * i - 4 * 3600, 3 * 3600,
                   "", 100 * i, False, "taklit") for i in (1, 2, 3)]


def liste_getir(slug, taze=False):
    """-> {'yayinci', 'kayitlar': [{uuid, yayinci, baslik, baslangic (unix), baslangic_iso, sure (sn), kucuk_resim, izlenme, canli, url, kaynak}],
    'zaman', 'onbellekten': bool, 'hata': str|None}. Yeniden eskiye. Hata olursa eski önbellek (varsa) + hata metni."""
    slug = str(slug or "").lower()
    if not SLUG_RE.match(slug):
        return {"yayinci": slug, "kayitlar": [], "zaman": 0, "onbellekten": False, "hata": "Geçersiz yayıncı adı."}
    yol = ortak.DIZIN / f"liste_{slug}.json"
    eski = ortak.oku(yol, None)
    if eski and not taze and time.time() - float(eski.get("zaman") or 0) < ONBELLEK_SN:
        return {**eski, "onbellekten": True, "hata": None}
    kayitlar, hata = None, None
    if ortak.taklit():
        kayitlar = _taklit(slug)
    else:
        for yontem in (_ytdlp, _api):
            try:
                kayitlar = yontem(slug)
                if yontem is _ytdlp:        # yt-dlp'de küçük resim/master yok: tek küçük istekle API'den tamamla (hata sessiz)
                    try:
                        ek = {x["uuid"]: x for x in _api(slug)}
                        for k in kayitlar:
                            e = ek.get(k["uuid"])
                            if e:
                                k["kucuk_resim"] = k["kucuk_resim"] or e["kucuk_resim"]
                                k["master_url"] = k["master_url"] or e["master_url"]
                    except Exception:
                        pass
                break
            except Exception as e:
                hata = f"{yontem.__name__}: {str(e)[:120]}"
                ortak.log.info("VOD listesi %s: %s", slug, hata)
    if kayitlar is None:
        if eski:
            return {**eski, "onbellekten": True, "hata": hata}
        return {"yayinci": slug, "kayitlar": [], "zaman": 0, "onbellekten": False, "hata": hata}
    kayitlar.sort(key=lambda k: k["baslangic"], reverse=True)
    veri = {"yayinci": slug, "kayitlar": kayitlar, "zaman": time.time()}
    ortak.yaz(yol, veri)
    return {**veri, "onbellekten": False, "hata": None}
