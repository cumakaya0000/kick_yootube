"""Yayıncının herkese açık KENDİ hesapları (YouTube, Kick, Instagram ...). Açıklamanın en altındaki "Teşekkürler" bölümü bunlardan kurulur.
Depo: data/yayinci_hesaplari.json ({"hesaplar": {slug: [...]}, "acik": {slug: {tur: bool}}, "tarama": {slug: unix}}).
Programla gelen başlangıç listesi: olayani/hesaplar_baslangic.json ({slug: [{tur, ad, url}]}). Öncelik: elle > kick (tara) > başlangıç."""
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import sistem

TURLER = ("youtube", "kick", "instagram", "tiktok", "x", "discord", "twitch", "facebook")
TUR_AD = {"youtube": "YouTube", "kick": "Kick", "instagram": "Instagram", "tiktok": "TikTok", "x": "X", "discord": "Discord",
          "twitch": "Twitch", "facebook": "Facebook"}
VARSAYILAN_ACIK = {"youtube": True, "kick": True, "instagram": True}
ALAN_ADLARI = {"youtube": ("youtube.com", "youtu.be"), "kick": ("kick.com",), "instagram": ("instagram.com",), "tiktok": ("tiktok.com",),
               "x": ("x.com", "twitter.com"), "discord": ("discord.gg", "discord.com"), "twitch": ("twitch.tv",), "facebook": ("facebook.com", "fb.com")}
KAYNAK_SIRA = {"baslangic": 1, "kick": 2, "elle": 3}
SLUG_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
ENGEL_RE = re.compile(r"[\s\x00-\x1f\x7f\"'<>\\`]")
_KILIT = threading.Lock()


class HesapHatasi(ValueError):
    pass


def _depo_yolu():
    return sistem.veri_klasoru() / "data" / "yayinci_hesaplari.json"


def _baslangic_yolu():
    return Path(__file__).with_name("hesaplar_baslangic.json")


def _json(yol, varsayilan):
    try:
        v = json.loads(Path(yol).read_text(encoding="utf-8"))
        return v if isinstance(v, type(varsayilan)) else varsayilan
    except (OSError, ValueError):
        return varsayilan


def _depo_oku():
    d = _json(_depo_yolu(), {})
    return {a: (d.get(a) if isinstance(d.get(a), dict) else {}) for a in ("hesaplar", "acik", "tarama")}


def _depo_yaz(d):
    yol = _depo_yolu()
    yol.parent.mkdir(parents=True, exist_ok=True)
    fd, gecici = tempfile.mkstemp(dir=str(yol.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(gecici, yol)
    finally:
        if os.path.exists(gecici):
            os.unlink(gecici)


def _slug(slug):
    s = str(slug or "").strip().lower()
    if not SLUG_RE.match(s):
        raise HesapHatasi("Geçersiz yayıncı adı.")
    return s


# ---------------------------------------------------------------- URL doğrulama
def tur_bul(url):
    """URL'nin alan adından tür (bilinmiyorsa None)."""
    try:
        h = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return None
    h = re.sub(r"^(www|m|mobile)\.", "", h)
    for tur, alanlar in ALAN_ADLARI.items():
        if any(h == a or h.endswith("." + a) for a in alanlar):
            return tur
    return None


def url_duzelt(tur, girdi):
    """Girdiyi temiz https adresine çevirir; geçersizse HesapHatasi. Yalnız https, bilinen alan adı, kullanıcı bilgisi/port/boşluk yok."""
    g = str(girdi or "").strip()
    if not g or len(g) > 200 or ENGEL_RE.search(g):
        raise HesapHatasi("Adres geçersiz.")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", g, re.I):
        g = "https://" + g
    if not g.lower().startswith(("https://", "http://")):
        raise HesapHatasi("Adres https ile başlamalı.")
    g = "https://" + g.split("://", 1)[1]
    try:
        p = urlsplit(g)
        port = p.port
    except ValueError:
        raise HesapHatasi("Adres geçersiz.")
    if p.username or p.password or port or not p.hostname:
        raise HesapHatasi("Adres geçersiz.")
    bulunan = tur_bul(g)
    if bulunan is None or (tur and tur != bulunan):
        raise HesapHatasi("Bu adres %s hesabı gibi görünmüyor." % TUR_AD.get(tur, "bilinen"))
    if re.fullmatch(r"https://[^/]+/?", g):
        raise HesapHatasi("Adres bir hesaba işaret etmeli.")
    return g


def _kayit(tur, url, kaynak):
    return {"tur": tur, "ad": TUR_AD[tur], "url": url, "kaynak": kaynak}


def _temiz_liste(liste, hatalar=None):
    """Giriş listesini doğrulanmış kayıtlara çevirir (tür başına bir kayıt)."""
    out, gorulen = [], set()
    for e in liste or []:
        if not isinstance(e, dict):
            continue
        url0 = str(e.get("url") or "")
        try:
            tur = e.get("tur") if e.get("tur") in TURLER else tur_bul("https://" + re.sub(r"^https?://", "", url0.strip()))
            if tur not in TURLER:
                raise HesapHatasi("Tür bilinmiyor.")
            url = url_duzelt(tur, url0)
        except HesapHatasi as x:
            if hatalar is not None:
                hatalar.append("%s: %s" % (url0[:60] or str(e.get("ad") or "?")[:60], x))
            continue
        if tur in gorulen:
            continue
        gorulen.add(tur)
        r = _kayit(tur, url, e.get("kaynak") if e.get("kaynak") in KAYNAK_SIRA else "elle")
        if "acik" in e:
            r["acik"] = bool(e["acik"])
        out.append(r)
    return out


# ---------------------------------------------------------------- okuma / yazma
def al(slug):
    """-> [{"tur","ad","url","kaynak":"elle|kick|baslangic","acik":bool}] (sıra: YouTube, Kick, Instagram, TikTok, X, Discord, Twitch, Facebook). Kick her zaman var."""
    s = _slug(slug)
    baslangic = _temiz_liste([dict(e, kaynak="baslangic") for e in (_json(_baslangic_yolu(), {}).get(s) or []) if isinstance(e, dict)])
    depo = _depo_oku()
    kayitli = _temiz_liste(depo["hesaplar"].get(s))
    secilen = {}
    for e in baslangic + kayitli:       # aynı öncelikte sonraki (kayıtlı) kazanır
        eski = secilen.get(e["tur"])
        if not eski or KAYNAK_SIRA[e["kaynak"]] >= KAYNAK_SIRA[eski["kaynak"]]:
            secilen[e["tur"]] = e
    if "kick" not in secilen:
        secilen["kick"] = _kayit("kick", "https://kick.com/" + s, "kick")
    acik_depo = depo["acik"].get(s) if isinstance(depo["acik"].get(s), dict) else {}
    sonuc = []
    for tur in TURLER:
        if tur in secilen:
            e = {k: v for k, v in secilen[tur].items() if k != "acik"}
            e["acik"] = bool(acik_depo[tur]) if tur in acik_depo else VARSAYILAN_ACIK.get(tur, False)
            sonuc.append(e)
    return sonuc


def kaydet(slug, liste):
    """Arayüzün düzenlediği listeyi kaydeder; URL'ler doğrulanır, geçersizler atılır.
    -> {"hesaplar": al(slug), "hatalar": [str]}. Kaynağı verilmeyen kayıt "elle" sayılır; "acik" tür başına saklanır."""
    s = _slug(slug)
    hatalar = []
    temiz = _temiz_liste(liste, hatalar)
    with _KILIT:
        d = _depo_oku()
        d["hesaplar"][s] = [{k: v for k, v in e.items() if k not in ("acik", "ad")} for e in temiz]
        d["acik"][s] = {e["tur"]: e["acik"] for e in temiz if "acik" in e}
        _depo_yaz(d)
    return {"hesaplar": al(s), "hatalar": hatalar}


def tesekkur_metni(slug):
    """"Teşekkürler <Ad>!" + açık hesaplar satır satır (YouTube: https://...)."""
    from .youtube import oneri
    s = _slug(slug)
    satirlar = ["%s: %s" % (TUR_AD[e["tur"]], e["url"]) for e in al(s) if e["acik"]]
    return "\n".join(["Teşekkürler %s!" % oneri.gorunen_ad(s)] + satirlar)


# ---------------------------------------------------------------- Kick sayfasından tarama
KICK_ALANLARI = {"youtube": "youtube", "instagram": "instagram", "twitter": "x", "tiktok": "tiktok", "discord": "discord", "facebook": "facebook"}
_SABLON = {"instagram": "https://instagram.com/%s", "tiktok": "https://tiktok.com/@%s", "x": "https://x.com/%s", "facebook": "https://facebook.com/%s",
           "twitch": "https://twitch.tv/%s", "discord": "https://discord.gg/%s", "youtube": "https://youtube.com/%s"}


def _sosyal_url(tur, v):
    """Kick'in 'user' alanındaki değer (kullanıcı adı, "@ad", "c/ad" ya da tam adres) -> doğrulanmış https adresi ya da None."""
    v = str(v or "").strip()
    if not v or len(v) > 150:
        return None
    try:
        if re.match(r"^(https?://|www\.)", v, re.I) or tur_bul("https://" + v):
            return url_duzelt(tur, v)
        if tur == "youtube" and re.fullmatch(r"(?:c|channel|user)/[\w.-]{1,80}", v):
            return url_duzelt(tur, "https://youtube.com/" + v)
        h = v.lstrip("@")
        if not re.fullmatch(r"[\w.-]{1,60}", h):
            return None
        if tur == "youtube" and v.startswith("@"):
            return url_duzelt(tur, "https://youtube.com/@" + h)
        if tur in ("instagram", "x", "facebook", "tiktok", "twitch"):
            h = h.lstrip("@")
        return url_duzelt(tur, _SABLON[tur] % h) if tur in _SABLON else None
    except HesapHatasi:
        return None


def _kick_getir(slug):
    """Kick kanal sayfası verisi (herkese açık; curl_cffi + ag.py proxy). -> (durum 'tamam|engel|hata', dict|None)."""
    from . import ag
    try:
        from curl_cffi import requests as cr
        r = cr.get("https://kick.com/api/v2/channels/%s" % slug, impersonate="chrome", proxy=ag.proxy_adresi() or None, timeout=25, allow_redirects=False)
    except Exception:       # noqa
        return "hata", None
    if r.status_code in (403, 429):
        return "engel", None
    if r.status_code != 200:
        return "hata", None
    try:
        d = r.json()
    except ValueError:
        return "hata", None
    return "tamam", d if isinstance(d, dict) else None


def tara(slug, zorla=False):
    """Kick kanal sayfasındaki sosyal alanları (yalnız user.instagram/youtube/... ; bio/e-posta alınmaz) okur. Yayıncı başına günde en çok 1;
    403/429 -> sessizce durur. Elle girilen kayıt ezilmez. -> {"durum": "tamam|bugun_yapildi|engel|hata", "bulunan": [tur]}"""
    s = _slug(slug)
    with _KILIT:
        d = _depo_oku()
        if not zorla and time.time() - float(d["tarama"].get(s) or 0) < 86400:
            return {"durum": "bugun_yapildi", "bulunan": []}
        d["tarama"][s] = time.time()
        _depo_yaz(d)
    durum, veri = _kick_getir(s)
    if durum != "tamam" or not veri:
        return {"durum": durum if durum != "tamam" else "hata", "bulunan": []}
    user = veri.get("user") if isinstance(veri.get("user"), dict) else {}
    yeni = {}
    for alan, tur in KICK_ALANLARI.items():
        url = _sosyal_url(tur, user.get(alan))
        if url:
            yeni[tur] = _kayit(tur, url, "kick")
    with _KILIT:
        d = _depo_oku()
        mevcut = _temiz_liste(d["hesaplar"].get(s))
        kalan = [e for e in mevcut if e["kaynak"] == "elle" or (e["kaynak"] != "kick" and e["tur"] not in yeni)]
        elle = {e["tur"] for e in kalan if e["kaynak"] == "elle"}
        d["hesaplar"][s] = [{k: v for k, v in e.items() if k not in ("acik", "ad")} for e in kalan] + \
                           [{k: v for k, v in e.items() if k != "ad"} for t, e in yeni.items() if t not in elle]
        _depo_yaz(d)
    return {"durum": "tamam", "bulunan": list(yeni)}
