"""Yayıncı profil fotoğrafı: resmi Kick API GET /public/v1/users?id=... (profile_picture) → data/onbellek/avatar/<yayinci>.<uzanti>.

Günde en çok 1 yenileme (mtime); URL değişirse hemen. Tek istekle bütün yayıncıların kimliği sorulur. Hata → eski dosya kalır,
30 dk sonra tekrar denenir. Bilgi (url, zaman) avatar/avatar.json'da. Sadece https + *.kick.com, en çok 2 MB, image/*.
"""
import json
import logging
import os
import time

from . import saglam
from .izin import slug_gecerli
from .kick_api import KOK
from .yayin_bilgisi import thumb_url_guvenli_mi
from .onizleme import metni_temizle

log = logging.getLogger("avatar")
KLASOR = KOK / "data" / "onbellek" / "avatar"
META = KLASOR / "avatar.json"
YENILE_SN = 86400
HATA_BEKLE_SN = 1800
MAX_BAYT = 2_000_000
UZANTI = {"image/webp": "webp", "image/png": "png", "image/jpeg": "jpg", "image/gif": "gif"}


def _meta():
    try:
        d = json.loads(META.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _meta_yaz(m):
    KLASOR.mkdir(parents=True, exist_ok=True)
    g = saglam.gecici_ad(META)
    g.write_text(json.dumps(m, ensure_ascii=False), encoding="utf-8")
    os.replace(g, META)


def yol(slug):
    """Yerel avatar dosyası yolu (str) ya da ''."""
    slug = (slug or "").lower()
    if not slug_gecerli(slug):
        return ""
    ad = (_meta().get(slug) or {}).get("dosya")
    p = KLASOR / ad if ad and "/" not in ad else None
    return str(p) if p and p.is_file() else ""


def url(slug):
    return str((_meta().get((slug or "").lower()) or {}).get("url") or "")


def _indir(oturum, slug, adres):
    r = oturum.get(adres, timeout=20, stream=True, allow_redirects=False)
    try:
        r.raise_for_status()
        tur = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if tur not in UZANTI:
            raise ValueError("içerik türü uygun değil")
        veri = bytearray()
        for p in r.iter_content(65536):
            veri += p
            if len(veri) > MAX_BAYT:
                raise ValueError("avatar çok büyük")
    finally:
        r.close()
    ad = f"{slug}.{UZANTI[tur]}"
    KLASOR.mkdir(parents=True, exist_ok=True)
    g = KLASOR / f"{slug}.tmp"
    g.write_bytes(bytes(veri))
    os.replace(g, KLASOR / ad)
    for baska in KLASOR.glob(f"{slug}.*"):   # uzantı değiştiyse eskisini sil
        if baska.name not in (ad, f"{slug}.tmp") and baska.suffix[1:] in UZANTI.values():
            baska.unlink(missing_ok=True)
    return ad, len(veri)


def yenile(api, kanallar, simdi=None):
    """kanallar: Kick /channels listesi (broadcaster_user_id'li). Vadesi gelenler için 1 /users isteği + indirme.
    Dönüş: {slug: bayt} (bu turda indirilenler). Hata fırlatmaz."""
    simdi = simdi or time.time()
    m = _meta()
    vadeli = {}
    for k in kanallar:
        s = (k.get("slug") or "").lower()
        uid = k.get("broadcaster_user_id")
        if not slug_gecerli(s) or not uid:
            continue
        e = m.get(s) or {}
        if e.get("dosya") and (KLASOR / e["dosya"]).is_file() and simdi - e.get("zaman", 0) < YENILE_SN:
            continue
        if simdi - e.get("deneme", 0) < HATA_BEKLE_SN:
            continue
        vadeli[str(uid)] = s
    if not vadeli:
        return {}
    sonuc = {}
    try:
        for s in vadeli.values():
            m.setdefault(s, {})["deneme"] = simdi
        veri = api.get("/users", params=[("id", i) for i in vadeli]).get("data", [])
        for u in veri:
            s = vadeli.get(str(u.get("user_id")))
            adres = u.get("profile_picture") or ""
            if not s or not adres:
                continue
            e = m.setdefault(s, {})
            if not thumb_url_guvenli_mi(adres):
                log.warning("güvenli olmayan avatar adresi atlandı (%s)", s)
                continue
            try:
                if adres == e.get("url") and e.get("dosya") and (KLASOR / e["dosya"]).is_file():
                    e["zaman"] = simdi    # URL aynı → yeniden indirme yok
                    continue
                e["dosya"], bayt = _indir(api.s, s, adres)
                e["url"], e["zaman"] = adres, simdi
                sonuc[s] = bayt
            except Exception as ex:
                log.warning("avatar indirilemedi (%s): %s", s, metni_temizle(ex))
    except Exception as ex:
        log.warning("avatar bilgisi alınamadı: %s", metni_temizle(ex))
    try:
        _meta_yaz(m)
    except OSError as ex:
        log.warning("avatar bilgisi yazılamadı: %s", metni_temizle(ex))
    return sonuc
