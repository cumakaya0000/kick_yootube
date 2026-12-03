# Mantık cumakaya0000/kick (Apache-2.0) YouTube servislerinden uyarlanmıştır; kod yeniden yazılmıştır.
"""Günlük kota sayacı (yerel tahmin; gerçek kota Google'dadır). Pasifik saatiyle gece yarısı sıfırlanır."""
from datetime import datetime, timedelta, timezone

from . import _ortak as o

GUNLUK_SINIR = 10_000
MALIYET = {"videos.insert": 100, "thumbnails.set": 50, "videos.list": 1, "channels.list": 1,
           "playlistItems.list": 1, "videos.update": 50, "search.list": 100}
GUNLUK_YUKLEME_KABA = 100        # videos.insert için ayrıca ~100 çağrı/gün kovası (araştırma)
THUMBNAIL_GUNLUK = 50


def pasifik_simdi(simdi=None):
    simdi = simdi or datetime.now(timezone.utc)
    try:
        from zoneinfo import ZoneInfo
        return simdi.astimezone(ZoneInfo("America/Los_Angeles"))
    except Exception:            # tzdata yoksa (Windows) PST varsay
        return simdi.astimezone(timezone(timedelta(hours=-8)))


def _yol():
    return o.klasor() / "kota.json"


def _yukle(simdi=None):
    gun = pasifik_simdi(simdi).strftime("%Y-%m-%d")
    d = o.json_oku(_yol(), {})
    if d.get("gun") != gun:
        d = {"gun": gun, "kullanilan": 0, "cagrilar": {}}
    return d


def harca(islem, adet=1, simdi=None):
    """Bir API çağrısını sayar. Bilinmeyen işlem 1 birim."""
    with o.KIL:
        d = _yukle(simdi)
        m = MALIYET.get(islem, 1) * adet
        d["kullanilan"] += m
        d["cagrilar"][islem] = d["cagrilar"].get(islem, 0) + adet
        o.json_yaz(_yol(), d)
        return d["kullanilan"]


def durum(simdi=None):
    """-> {gun, kullanilan, sinir, kalan, yuzde, cagrilar, yukleme_sayisi, thumbnail_sayisi, sifirlanma (yerel ISO), taklit_degil}"""
    with o.KIL:
        d = _yukle(simdi)
    p = pasifik_simdi(simdi)
    sonraki = (p + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return {"gun": d["gun"], "kullanilan": d["kullanilan"], "sinir": GUNLUK_SINIR,
            "kalan": max(0, GUNLUK_SINIR - d["kullanilan"]), "yuzde": round(100 * d["kullanilan"] / GUNLUK_SINIR, 1),
            "cagrilar": d["cagrilar"], "yukleme_sayisi": d["cagrilar"].get("videos.insert", 0),
            "thumbnail_sayisi": d["cagrilar"].get("thumbnails.set", 0),
            "sifirlanma": sonraki.astimezone().isoformat(timespec="minutes")}
