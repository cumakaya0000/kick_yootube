"""Küfür ve kişisel bilgi işaretleme. Genişletmek için KUFUR_* listelerine / KISISEL_REGEX'e ekleme yap.

Mesajlar silinmez: PDF'lerde etiketle işaretlenir, yorum görsellerinde hiç kullanılmaz.
"""
import re

# Her yerde (kelimenin başında) aranan kökler: yanlış eşleşme riski düşük.
KUFUR_KOKLER = [
    "amk", "amq", "aq", "amına", "amina", "amcık", "amcik", "orospu", "oruspu", "orspu", "siktir", "sikeyim", "sikik",
    "sikerim", "sikim", "sikti", "yarrak", "yarak", "yarrağ", "dalyarak", "pezevenk", "kahpe", "şerefsiz", "serefsiz",
    "ibne", "puşt", "pust", "yavşak", "yavsak", "gavat", "sürtük", "surtuk", "fahişe", "fahise", "piç",
    "götveren", "gotveren", "taşak", "tasak", "ananı", "anani", "bacını", "bacini", "gerizekalı", "gerizekali",
    "salak", "aptal", "mal oğlu", "dangalak", "embesil", "ezik", "bok", "boktan", "siktiğim", "siktigim",
    "fuck", "shit", "bitch", "nigger", "nigga", "dick", "pussy", "asshole",
]
# Tam sözcük olarak aranan (başka kelimelerin içinde geçebilen) kısa kalıplar.
KUFUR_TAM = ["mk", "mq", "oç", "oc", "sik", "göt", "amg", "s2k", "sikik", "orosbu", "pic", "amı", "döl"]

_HARF_HARITA = str.maketrans({"@": "a", "0": "o", "1": "i", "3": "e", "$": "s", "5": "s", "4": "a", "7": "t"})


def _norm(s):
    s = s.replace("İ", "i").replace("I", "ı").lower()
    s = s.translate(_HARF_HARITA)
    s = re.sub(r"(.)\1{2,}", r"\1\1", s)  # sooook -> sook (kökler yine eşleşir)
    return s


_KOK_RE = re.compile(r"(?<![^\W\d_])(?:" + "|".join(re.escape(k) for k in sorted(KUFUR_KOKLER, key=len, reverse=True)) + r")")
_TAM_RE = re.compile(r"(?<![^\W\d_])(?:" + "|".join(re.escape(k) for k in KUFUR_TAM) + r")(?![^\W\d_])")


def kufur_mu(metin):
    n = _norm(metin)
    if _KOK_RE.search(n) or _TAM_RE.search(n):
        return True
    # "a m k" / "s.i.k.t.i.r" gibi ayrık yazımlar
    bitisik = re.sub(r"[\s.\-_*]+", "", n)
    return len(n) < 25 and any(k in bitisik for k in ("amk", "siktir", "orospu", "amına", "sikeyim")) and bitisik != n


def _luhn(d):
    t = 0
    for i, c in enumerate(reversed(d)):
        n = int(c)
        if i % 2:
            n = n * 2 - 9 if n * 2 > 9 else n * 2
        t += n
    return t % 10 == 0


def _tc_gecerli(d):
    if len(d) != 11 or d[0] == "0":
        return False
    x = list(map(int, d))
    if ((sum(x[0:9:2]) * 7) - sum(x[1:8:2])) % 10 != x[9]:
        return False
    return sum(x[:10]) % 10 == x[10]


KISISEL_REGEX = [
    ("e-posta", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]{2,}")),
    ("IBAN", re.compile(r"\bTR\s?\d{2}(?:\s?\d{4}){5}\s?\d{2}\b", re.I)),
    ("telefon", re.compile(r"(?<!\d)(?:\+?90[\s\-.]?|0[\s\-.]?)?\(?5\d{2}\)?[\s\-.]?\d{3}[\s\-.]?\d{2}[\s\-.]?\d{2}(?!\d)")),
    ("adres", re.compile(r"\b(?:mahalles[iı]|mah\.|sokak|sok\.|cadde(?:si)?|cad\.|apartman[ıi]|apt\.?|daire|kat)\s*(?:no)?[:.]?\s*\d+|\d+\s*(?:\.|nolu)?\s*(?:sokak|cadde|sk\.|cd\.)", re.I)),
]


def kisisel_turleri(metin):
    """Mesajda geçen kişisel bilgi türleri listesi (boşsa yok)."""
    sonuc = []
    for ad, rx in KISISEL_REGEX:
        if rx.search(metin):
            sonuc.append(ad)
    for m in re.finditer(r"(?<!\d)(?:\d[\s\-.]?){11,19}(?!\d)", metin):
        d = re.sub(r"\D", "", m.group())
        if len(d) == 11 and _tc_gecerli(d) and "TC kimlik" not in sonuc:
            sonuc.append("TC kimlik")
        elif 15 <= len(d) <= 16 and _luhn(d) and "kart no" not in sonuc:
            sonuc.append("kart no")
    return sonuc


def isaretler(metin):
    """['küfür', 'telefon', ...] — boş liste = temiz."""
    r = []
    if kufur_mu(metin):
        r.append("küfür")
    r += kisisel_turleri(metin)
    return r


def hassas_mi(metin):
    """Basit arayüz: {"kufur": bool, "kisisel": bool}. (Metin: emote'suz düz metin ya da ham içerik.)"""
    return {"kufur": kufur_mu(metin), "kisisel": bool(kisisel_turleri(metin))}
