"""Olay klasörü: meta.json + chat kaydından pencere mesajları."""
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

from ..kick_api import KOK
from ..tespit import TR, ayarlar, kick_saati, sure_yaz

EMOTE_RX = re.compile(r"\[emote:(\d+):([^\]]+)\]")


def zaman(iso):
    return datetime.fromisoformat(iso[:26].rstrip("Z") + "+00:00").timestamp()


KLASOR_RX = re.compile(r"^\d+_(?P<yayinci>.+)_(?P<s>\d\d)-(?P<d>\d\d)-(?P<sn>\d\d)_puan")


def _klasor_zamani(klasor):
    """Klasör adından + gün klasöründen (yayinci, Kick-TR iso saati) ya da (None, None). Örn. 001_rraenee_00-48-12_puan8."""
    klasor = Path(klasor)
    m = KLASOR_RX.match(klasor.name)
    if not m:
        return None, None
    try:
        gun = datetime.strptime(klasor.parent.name, "%Y-%m-%d")
        t = gun.replace(hour=int(m["s"]), minute=int(m["d"]), second=int(m["sn"]), tzinfo=TR)
    except ValueError:
        return m["yayinci"], None
    return m["yayinci"], t.isoformat()


def meta_oku(klasor):
    """meta.json; 'yayinci'/'kick_saati' yoksa (VOD taramasından ya da kesit-only meta) kesit penceresinden ya da klasör adından doldurulur
    (yalnız bellekte; dosyaya yazılmaz). Çözülemezse alan yine yoktur (çağıran .get ile bakmalı)."""
    meta = json.loads((Path(klasor) / "meta.json").read_text(encoding="utf-8"))
    if not isinstance(meta, dict):
        return {}
    yay, iso = _klasor_zamani(klasor)
    if not meta.get("yayinci") and yay:
        meta["yayinci"] = yay
    if not meta.get("kick_saati"):
        try:
            ks = meta["kesit"]
            once = float(((ks.get("pencere") or {}).get("kesit") or {}).get("once_sn", 25))
            ep = float(ks["pencere_sonuc"]["kesit_baslangic_epoch"]) + once
            iso = datetime.fromtimestamp(ep, TR).isoformat()
        except (KeyError, TypeError, ValueError, AttributeError):
            pass
        if iso:
            meta["kick_saati"] = iso
    return meta


def parcala(icerik):
    """İçeriği [("m", metin), ("e", emote_adi)] parçalarına ayır."""
    r, son = [], 0
    for m in EMOTE_RX.finditer(icerik):
        if m.start() > son:
            r.append(("m", icerik[son:m.start()]))
        r.append(("e", m.group(2)))
        son = m.end()
    if son < len(icerik):
        r.append(("m", icerik[son:]))
    return r


def _t_oku(satir):
    try:
        return zaman(json.loads(satir)["veri"]["created_at"])
    except (ValueError, KeyError, TypeError):
        return None


def _baslangic_ofseti(f, boyut, hedef):
    """Dosyada created_at'i hedefe yakın (ondan önce) bir bayt konumu bul (ikili arama)."""
    lo, hi = 0, boyut
    while hi - lo > 2_000_000:
        orta = (lo + hi) // 2
        f.seek(orta)
        f.readline()
        t = None
        for _ in range(5):
            t = _t_oku(f.readline())
            if t is not None:
                break
        if t is None or t >= hedef:
            hi = orta
        else:
            lo = orta
    return lo


def pencere_mesajlari(yayinci, bas, bit):
    """[bas, bit] (unix) arasındaki chat.message.sent mesajları, zamana göre sıralı, tekrarsız."""
    klasor = KOK / "data" / "chat_logs" / yayinci
    gunler = {kick_saati(bas).date(), kick_saati(bit).date()}
    dosyalar = []
    for g in sorted(gunler):
        d = klasor / f"{g.isoformat()}.jsonl"
        if d.exists():
            dosyalar.append(d)
    if not dosyalar:  # beklenmedik adlandırma: hepsine bak
        dosyalar = sorted(klasor.glob("*.jsonl"))
    gorulen, sonuc = set(), []
    for d in dosyalar:
        with open(d, "rb") as f:
            f.seek(_baslangic_ofseti(f, d.stat().st_size, bas - 60))
            if f.tell():
                f.readline()
            for satir in f:
                if not satir.strip():
                    continue
                try:
                    k = json.loads(satir)
                    if not isinstance(k, dict) or k.get("olay") != "chat.message.sent":
                        continue
                    v = k["veri"]
                    if not isinstance(v, dict):
                        continue
                    t = zaman(v["created_at"])
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                if t > bit + 60:
                    break
                if not (bas <= t <= bit):
                    continue
                mid = v.get("message_id") or k.get("mesaj_id")
                if mid in gorulen:
                    continue
                gorulen.add(mid)
                s = v.get("sender") if isinstance(v.get("sender"), dict) else {}
                kim = s.get("identity") if isinstance(s.get("identity"), dict) else {}
                sonuc.append({
                    "id": mid, "t": t, "saat": kick_saati(t).strftime("%H:%M:%S"),
                    "nick": str(s.get("username") or "?"), "renk": kim.get("username_color") or "",
                    "rozetler": [b for b in (kim.get("badges") or []) if isinstance(b, dict)],
                    "icerik": str(v.get("content") or ""),
                    "yanit": bool(v.get("replies_to")),
                })
    sonuc.sort(key=lambda m: m["t"])
    return sonuc


def ayar(bolum, anahtar, varsayilan):
    """config.yaml'dan okunur; yoksa varsayılan. (Yazma yok.)"""
    try:
        from ..kick_api import ayar_oku
        return (ayar_oku().get(bolum) or {}).get(anahtar, varsayilan)
    except Exception:
        return varsayilan


def pencere(meta):
    """(bas_unix, bit_unix, once_sn, sonra_sn, an_unix)"""
    a = ayarlar()
    once, sonra = int(a["once_sn"]), int(a["sonra_sn"])
    gen = int(ayar("uretim", "pencere_genisletme_sn", 0) or 0)
    an = datetime.fromisoformat(meta["kick_saati"]).timestamp()
    return an - once - gen, an + sonra + gen, once + gen, sonra + gen, an
