"""Mesaj varyasyonlarını birleştirme, gruplama ve yorum seçimi."""
import random
import re
import time
from collections import Counter, defaultdict

from . import hassas
from .veri import parcala

GULME_EMOJI = set("😂🤣😹💀😆😁")
KLAVYE_SATIRLARI = ["qwertyuıopğü", "asdfghjklşi", "zxcvbnmöç", "qweasd", "asdasd"]
SESLI = set("aeıioöuü")


def tr_kucuk(s):
    return s.replace("İ", "i").replace("I", "ı").lower()


def _sikistir(s):
    return re.sub(r"(.)\1+", r"\1", s)


def _metin_norm(s):
    s = tr_kucuk(s)
    s = re.sub(r"[^\w\s]|_", lambda m: m.group() if ord(m.group()) > 0x2000 and m.group() not in "’‘“”…" else " ", s)
    s = _sikistir(s)
    return re.sub(r"\s+", " ", s).strip()


def _gulme_mi(tok):
    t = _sikistir(tok)
    if len(tok) < 4:
        return False
    if set(t) <= set("ahsjkdl") and len(set(t)) <= 3 and ("h" in t or "j" in t):
        return True
    return bool(re.fullmatch(r"(?:[ae]?h)+[ae]?|(?:he)+h?|(?:xd)+|k[ea]k+w?", t))


def _klavye_mi(tok):
    if len(tok) < 5 or not tok.isalpha():
        return False
    t = tok
    if any(t[i:i + 3] in r for r in KLAVYE_SATIRLARI for i in range(len(t) - 2)):
        return True
    unlu = sum(c in SESLI for c in t)
    if unlu / len(t) < 0.2:
        return True
    return bool(re.search(r"[^aeıioöuü\W\d]{5,}", t))


def anahtar(icerik):
    """(anahtar, tur) — tur: normal | emote | gulme | klavye."""
    parcalar = parcala(icerik)
    metin = " ".join(p for k, p in parcalar if k == "m")
    emoteler = [p for k, p in parcalar if k == "e"]
    norm = _metin_norm(metin)
    if not norm and emoteler:
        sira = [e for i, e in enumerate(emoteler) if i == 0 or e != emoteler[i - 1]]
        return "e:" + "+".join(sira), "emote"
    tokenlar = norm.split()
    if tokenlar:
        if not emoteler and all(_gulme_mi(t) or set(t) <= GULME_EMOJI for t in tokenlar):
            return "~gulme", "gulme"
        if not emoteler and len(tokenlar) == 1 and _klavye_mi(tokenlar[0]):
            return "~klavye", "klavye"
    if not norm:
        return icerik.strip() or "?", "normal"
    es = [e for i, e in enumerate(emoteler) if i == 0 or e != emoteler[i - 1]]
    return norm + ("" if not es else " " + " ".join(f"[{e}]" for e in es)), "normal"


ETIKET = {"gulme": "Gülme (ahaha, sjsj, 😂 ...)", "klavye": "Klavye çarpması"}


def gruplari_kur(mesajlar):
    """Gruplar çoktan aza: [{anahtar, tur, etiket, adet, mesajlar:[msg...], ornekler:[icerik...]}]"""
    gr = defaultdict(list)
    tur = {}
    for m in mesajlar:
        k, t = anahtar(m["icerik"])
        gr[k].append(m)
        tur[k] = t
    cikti = []
    for k, ms in gr.items():
        say = Counter(m["icerik"].strip() for m in ms)
        etiket = ETIKET.get(tur[k]) or say.most_common(1)[0][0]
        cikti.append({"anahtar": k, "tur": tur[k], "etiket": etiket, "adet": len(ms), "mesajlar": ms,
                      "ornekler": [c for c, _ in say.most_common(3)]})
    cikti.sort(key=lambda g: (-g["adet"], g["anahtar"]))
    return cikti


ETIKET_RE = re.compile(r"@\w")


def mesaj_maskele(icerik, maske=True):
    """Mesaj içindeki @nick'leri maskeler (maske=True: @k***23); False: olduğu gibi."""
    if not maske:
        return icerik
    return re.sub(r"@(\w+)", lambda m: "@" + nick_maskele(m.group(1)), icerik)


def uygun_mu(m):
    """Yorum görseline seçilebilir mi: hassas işaretsiz, kısa, nick'i küfürsüz ve mesajda @etiket yok (PDF'te işaretli kalabilir)."""
    return (not m.get("isaret") and 0 < len(m["icerik"].strip()) <= 120 and m["nick"] != "?"
            and not ETIKET_RE.search(m["icerik"]) and not hassas.kufur_mu(m["nick"]))


def yorum_sec(gruplar, adet_min=7, adet_max=8, rng=None, havuz_boyut=15):
    """En çok yazılan gruplardan ağırlıklı rastgele seç. [(grup, mesaj)]. Küfür/kişisel bilgi içerenler elenir."""
    rng = rng or random.Random(time.time_ns())
    havuz = []
    for g in gruplar[:havuz_boyut * 2]:
        temiz = [m for m in g["mesajlar"] if uygun_mu(m)]
        if temiz:
            havuz.append((g, temiz))
        if len(havuz) >= havuz_boyut:
            break
    n = rng.randint(adet_min, adet_max)
    secilen, kalan = [], list(havuz)
    while kalan and len(secilen) < n:
        w = [g["adet"] ** 0.7 for g, _ in kalan]
        i = rng.choices(range(len(kalan)), weights=w)[0]
        g, temiz = kalan.pop(i)
        secilen.append((g, rng.choice(temiz)))
    # grup sayısı yetmediyse en büyük gruplardan ikinci farklı örnek
    for g, temiz in havuz:
        if len(secilen) >= n:
            break
        kullanilan = {m["id"] for _, m in secilen}
        digerleri = [m for m in temiz if m["id"] not in kullanilan and tr_kucuk(m["icerik"]) not in {tr_kucuk(x["icerik"]) for _, x in secilen}]
        if digerleri:
            secilen.append((g, rng.choice(digerleri)))
    secilen.sort(key=lambda gm: gm[1]["t"])
    return secilen


def nick_maskele(nick):
    """kullanici23 -> k***23 (ilk karakter + *** + son 2 karakter); <=3 karakter -> k***"""
    if len(nick) <= 3:
        return nick[:1] + "***"
    return nick[0] + "***" + nick[-2:]
