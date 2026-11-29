"""Yayın bilgisi: başlık, kategori, izleyici, yayın başlangıcı, thumbnail. Resmi API GET /public/v1/channels (60 sn'de bir).

Dosya: data/durum/yayin_bilgisi.json   Thumbnail: data/onbellek/thumb/<yayinci>.jpg (küçük 480px, en çok 2 dk'da bir,
ETag ile koşullu istek → değişmediyse indirilmez). Yayın başlangıçları yayin.kaydet() ile yayinlar.jsonl'e de yazılır.
"""
import io
import logging
import time
from urllib.parse import urlparse
from datetime import datetime

from . import durum as dr
from . import yayin
from .izin import slug_gecerli
from .kick_api import KOK

log = logging.getLogger("yayin_bilgisi")
DOSYA = dr.DURUM_KLASORU / "yayin_bilgisi.json"
THUMB = KOK / "data" / "onbellek" / "thumb"
THUMB_ARALIK_SN = 120
THUMB_MAX_BAYT = 3_000_000
THUMB_MAX_PIKSEL = 20_000_000


def thumb_url_guvenli_mi(url):
    """Sadece https + kick.com (ve alt alan adları: images.kick.com, files.kick.com ...)."""
    try:
        u = urlparse(url)
    except ValueError:
        return False
    h = (u.hostname or "").lower()
    return u.scheme == "https" and (h == "kick.com" or h.endswith(".kick.com")) and not u.username and u.port in (None, 443)


def _unix(iso):
    if not iso or iso.startswith("0001"):
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _thumb_indir(oturum, slug, url, onceki):
    """Dönüş: (yol_ya_da_None, etag, indirme_zamani). Değişmediyse eski bilgi."""
    yol = THUMB / f"{slug}.jpg"
    simdi = time.time()
    if url and not thumb_url_guvenli_mi(url):
        log.warning("güvenli olmayan thumbnail adresi atlandı (%s)", slug)
        url = ""
    if not url:
        return (str(yol) if yol.exists() else None), onceki.get("thumb_etag"), onceki.get("thumb_zamani")
    ayni = onceki.get("thumbnail_url") == url
    if yol.exists() and simdi - (onceki.get("thumb_zamani") or 0) < THUMB_ARALIK_SN:
        return str(yol), onceki.get("thumb_etag"), onceki.get("thumb_zamani")
    basliklar = {"If-None-Match": onceki["thumb_etag"]} if (ayni and onceki.get("thumb_etag") and yol.exists()) else {}
    try:
        r = oturum.get(url, headers=basliklar, timeout=20, stream=True, allow_redirects=False)
        try:
            if r.status_code == 304:
                return str(yol), onceki.get("thumb_etag"), simdi
            r.raise_for_status()
            if not (r.headers.get("Content-Type") or "").lower().startswith("image/"):
                raise ValueError("içerik türü resim değil")
            veri = bytearray()
            for parca in r.iter_content(65536):
                veri += parca
                if len(veri) > THUMB_MAX_BAYT:
                    raise ValueError("thumbnail çok büyük")
        finally:
            r.close()
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = THUMB_MAX_PIKSEL
        Image.open(io.BytesIO(bytes(veri))).verify()
        im = Image.open(io.BytesIO(bytes(veri))).convert("RGB")
        THUMB.mkdir(parents=True, exist_ok=True)
        gecici = yol.with_name(f"{slug}.tmp.jpg")
        im.save(gecici, "JPEG", quality=80)
        gecici.replace(yol)
        return str(yol), r.headers.get("ETag"), simdi
    except Exception as e:
        log.warning("thumbnail indirilemedi (%s): %s", slug, e)
        return (str(yol) if yol.exists() else None), onceki.get("thumb_etag"), onceki.get("thumb_zamani")


def isle(kanallar, oturum, istenen=None):
    """Kick /channels cevabındaki kanal listesini işler; dosyayı yazar. Dönüş: {slug: bilgi}."""
    onceki = (dr.json_oku(DOSYA) or {}).get("yayincilar") or {}
    onceki = onceki if isinstance(onceki, dict) else {}
    try:
        yayin.kaydet(kanallar)
    except Exception as e:
        log.warning("yayın başlangıcı kaydedilemedi: %s", e)
    sonuc = {}
    for k in kanallar:
        slug = (k.get("slug") or "").lower()
        if not slug_gecerli(slug):
            continue
        st = k.get("stream") or {}
        kat = k.get("category") or {}
        eski = onceki.get(slug) or {}
        canli = bool(st.get("is_live"))
        url = st.get("thumbnail") or ""
        yol, etag, tz = _thumb_indir(oturum, slug, url if canli else "", eski)
        sonuc[slug] = {
            "canli": canli, "baslik": k.get("stream_title") or "", "kategori": kat.get("name") or "",
            "izleyici": int(st.get("viewer_count") or 0) if canli else 0, "dil": st.get("language") or "",
            "yayin_baslangic": _unix(st.get("start_time")) if canli else None,
            "thumbnail_url": url if canli else eski.get("thumbnail_url", ""), "thumbnail_yol": yol,
            "thumb_etag": etag, "thumb_zamani": tz,
            "izleyici_tepe": max(int(st.get("viewer_count") or 0),
                                 eski.get("izleyici_tepe", 0) if eski.get("yayin_baslangic") == _unix(st.get("start_time")) else 0)
            if canli else eski.get("izleyici_tepe", 0),
            "bulundu": True, "abone_sayisi": k.get("active_subscribers_count"),
            "son_canli_zamani": time.time() if canli else eski.get("son_canli_zamani"),
        }
    for s in istenen or []:   # istenen ama Kick'in döndürmediği kanallar: "KICK'TE DEĞİL"
        s = s.lower()
        if s not in sonuc and slug_gecerli(s):
            sonuc[s] = {**(onceki.get(s) or {}), "canli": False, "bulundu": False, "izleyici": 0, "yayin_baslangic": None}
    dr.atomik_yaz(DOSYA, {"sema": 1, "yazildi": time.time(), "yayincilar": {**onceki, **sonuc}})
    return sonuc


def yenile(api=None, sluglar=None):
    """Kick'ten çeker (ağ!). api: KickAPI (verilmezse oluşturulur). Dönüş: {slug: bilgi}."""
    from .kick_api import KickAPI, ayar_oku
    api = api or KickAPI()
    sluglar = [s.lower() for s in (sluglar or ayar_oku()["yayincilar"]) if slug_gecerli(s.lower())]
    return isle(api.kanallar(sluglar), api.s, sluglar)


def oku():
    """Dosyadan {slug: bilgi, ...} ve dosya yaşı (sn) ya da ({}, None)."""
    d = dr.json_oku(DOSYA)
    if not isinstance(d, dict) or not isinstance(d.get("yayincilar"), dict):
        return {}, None
    return d["yayincilar"], time.time() - d.get("yazildi", 0)
