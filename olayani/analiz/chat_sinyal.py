"""Chat sinyali: hız (yayıncının kendi normaline göre) + tepki yoğunluğu. FİLTRE YOK; her bileşen 0-1 arası puan.
Rutin patlamalar (selam, abone/bağış teşekkürü, !komut) tepki sayımına girmez, ayrı 'rutin' oranı olarak raporlanır
(puanda düşük ağırlık). Varyasyon birleştirme olayani.uretim.grup'tan (PDF gruplamasıyla aynı) yeniden kullanılır."""
import re
from collections import Counter

from ..uretim import grup, veri

SOK_RE = re.compile(r"^(?:o+h+a+|wtf+|wth+|n+e+|yok art[ıi]k|bu ne|hadi ya|h[aeı]+\?+|n[aeı]+sıl|lan|ulan|ayy+|ya+r+a+b+i+|vay+)\b", re.I)
RUTIN_RE = re.compile(r"(?:^!\S+|hoş\s*geldi|hosgeldi|^selam|^merhaba|^mrb|^sa$|^as$|günaydın|iyi akşamlar|abone\s*ol|"
                      r"teşekkür|tesekkur|gifted|subscribed|\bkicks?\b(?!\.com)|bağış|bagis|takip(?:te)?\s*et)", re.I)
KLIP_RE = re.compile(r"kick\.com/[\w-]+(?:/clips/|\?clip=)|\bclip_[0-9A-Za-z]{10,}")


def _buyuk_mu(s):
    h = [c for c in s if c.isalpha()]
    return len(h) >= 5 and sum(c.isupper() for c in h) / len(h) >= 0.7


def tepki_ozellikleri(mesajlar):
    """mesajlar: veri.pencere_mesajlari biçimi ([{t, nick, icerik, ...}]). -> dict (adetler + oranlar + benzersiz yazar)."""
    n = len(mesajlar)
    sayac = Counter()
    yazar = {"gulme": set(), "sok": set(), "klavye": set(), "emote": set()}
    en_buyuk_grup = (0, set())
    for m in mesajlar:
        ic = m["icerik"].strip()
        if RUTIN_RE.search(ic):
            sayac["rutin"] += 1
            continue
        if KLIP_RE.search(ic):
            sayac["klip"] += 1
        if _buyuk_mu(ic):
            sayac["buyuk"] += 1
        _, tur = grup.anahtar(ic)
        if tur in ("gulme", "klavye", "emote"):
            sayac[tur] += 1
            yazar[tur].add(m["nick"])
        elif SOK_RE.search(grup.tr_kucuk(ic)):
            sayac["sok"] += 1
            yazar["sok"].add(m["nick"])
    for g in grup.gruplari_kur([m for m in mesajlar if not RUTIN_RE.search(m["icerik"].strip())])[:1]:
        en_buyuk_grup = (g["adet"], {m["nick"] for m in g["mesajlar"]})
    yaz = {m["nick"] for m in mesajlar}
    return {"mesaj": n, "yazar": len(yaz), "sayac": dict(sayac), "tepki_yazar": {k: len(v) for k, v in yazar.items()},
            "en_buyuk_grup": en_buyuk_grup[0], "en_buyuk_grup_yazar": len(en_buyuk_grup[1])}


def _sinirla(x):
    return max(0.0, min(1.0, x))


def puanla(mesajlar, sure_sn, normal_hiz=None):
    """Pencere için bileşenler. normal_hiz: yayıncının normal msg/sn'si (yoksa pencerenin kendisi → hiz bileşeni 0).
    -> {'bilesen': {hiz, gulme, sok, klavye, buyuk, emote, ortak_tepki, klip, rutin}, 'ham': {...}} değerler 0-1 (rutin: oran)."""
    f = tepki_ozellikleri(mesajlar)
    n, s = max(f["mesaj"], 1), f["sayac"]
    hiz_kat = (f["mesaj"] / max(sure_sn, 1)) / normal_hiz if normal_hiz else 0.0
    b = {"hiz": _sinirla((hiz_kat - 1) / 4.0) if normal_hiz else 0.0,
         "gulme": _sinirla(s.get("gulme", 0) / n * 2), "sok": _sinirla(s.get("sok", 0) / n * 3),
         "klavye": _sinirla(s.get("klavye", 0) / n * 3), "buyuk": _sinirla(s.get("buyuk", 0) / n * 4),
         "emote": _sinirla(s.get("emote", 0) / n * 2),
         # aynı tepki çok kişide: en büyük grubun benzersiz yazarı (>=15 kişi → tam puan)
         "ortak_tepki": _sinirla(f["en_buyuk_grup_yazar"] / 15.0),
         "klip": _sinirla(s.get("klip", 0) / 3.0), "rutin": s.get("rutin", 0) / n}
    return {"bilesen": b, "ham": dict(f, hiz_kat=hiz_kat)}


def normal_hiz(yayinci, t, geri_dk=10):
    """t öncesi geri_dk dakikanın ortalama msg/sn'si (kayıt yoksa None)."""
    ms = veri.pencere_mesajlari(yayinci, t - geri_dk * 60 - 120, t - 120)
    return len(ms) / (geri_dk * 60) if len(ms) >= 30 else None


def pencere_sinyali(yayinci, t, once=25, sonra=10):
    """Kayıtlı chat'ten t anı için sinyal. Kayıt yoksa None."""
    ms = veri.pencere_mesajlari(yayinci, t - once, t + sonra)
    if not ms:
        return None
    return puanla(ms, once + sonra, normal_hiz(yayinci, t))
