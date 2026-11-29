"""Türkçe biçimleyiciler (tek yer). sayi(12480)->'12.480', kat(50.7)->'50,7x', sure(11520)->'3 sa 12 dk',
goreli(ts)->'3 saat önce', vod(4325)->'1:12:05', saat(ts)->'12:41:07'."""
import time
from datetime import datetime

def sayi(n, ondalik=0):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return "0"
    s = f"{n:,.{ondalik}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")

def kat(x):
    try: return f"{sayi(float(x), 1)}x"
    except (TypeError, ValueError): return "1,0x"

def yuzde(oran, ondalik=1):
    return "%" + sayi(float(oran or 0) * 100, ondalik)

def kisa_sayi(n):
    """12400 -> 12,4B (izleyici)."""
    """Tek kural: 10.000'in altı tam sayı ("4.646"), üstü kısaltma ("12,5B", "1,3 Mn")."""
    n = float(n or 0)
    if n >= 1_000_000: return sayi(n / 1_000_000, 1) + " Mn"
    if n >= 10_000: return sayi(n / 1000, 1) + "B"
    return sayi(n)

def sure(sn):
    sn = int(max(0, sn or 0))
    if sn < 60: return f"{sn} sn"
    d, s = divmod(sn, 60)
    if d < 60: return f"{d} dk"
    sa, d = divmod(d, 60)
    if sa >= 24:
        g, sa = divmod(sa, 24); return f"{g} gün {sa} sa"
    return f"{sa} sa {d} dk" if d else f"{sa} sa"

def vod(sn):
    sn = int(max(0, sn or 0)); sa, r = divmod(sn, 3600); d, s = divmod(r, 60)
    return f"{sa}:{d:02d}:{s:02d}"

def sayac(sn):
    """0:42 / 1:02:07 (geri sayım/ilerleme)."""
    sn = int(max(0, sn)); d, s = divmod(sn, 60)
    return f"{d}:{s:02d}" if d < 60 else vod(sn)

def saat(ts, saniye=True):
    if not ts: return "--:--"
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S" if saniye else "%H:%M")

def goreli_sn(sn):
    """Geçen saniye -> '12 dk önce'."""
    sn = max(0, int(sn or 0))
    if sn < 45: return "az önce"
    if sn < 3600: return f"{max(1, round(sn / 60))} dk önce"
    if sn < 86400: return f"{round(sn / 3600)} saat önce"
    return f"{round(sn / 86400)} gün önce"

def goreli(ts):
    return goreli_sn(time.time() - ts) if ts else "az önce"

def kisalt(m, n=24):
    m = str(m or ""); return m if len(m) <= n else m[: n - 1] + "…"

def bas_harf(ad):
    ad = (ad or "?").strip(); return ad[:1].upper() or "?"

GOSTERIM = {"elraenn": "Elraenn", "rraenee": "RRaenee", "pintipanda": "PintiPanda", "burakoyunda": "Burak Oyunda"}
def gosterim_adi(slug):
    """Kick kullanıcı adından görünen ad (bilinenler özel, ötekiler baş harf büyük)."""
    return GOSTERIM.get(slug, (slug or "").capitalize())


import re as _re
_EMOTE = _re.compile(r"\[emote:\d+:([^\]]+)\]")

def emote_ayir(ham):
    """'oha [emote:1:KEKW]' -> [('metin','oha '), ('emote','KEKW')]. Arayüz emote'u ad hapı olarak çizer."""
    out = []; son = 0; ham = ham or ""
    for m in _EMOTE.finditer(ham):
        if ham[son:m.start()]: out.append(("metin", ham[son:m.start()]))
        out.append(("emote", m.group(1))); son = m.end()
    if ham[son:]: out.append(("metin", ham[son:]))
    return out

def emote_temizle(ham):
    """'[emote:4148074:HYPERCLAP]' -> 'HYPERCLAP'; art arda aynı emote 'HYPERCLAP (×3)' (F2'nin metin_temiz'i ile aynı kural)."""
    ham = ham or ""; adlar = _EMOTE.findall(ham)
    if adlar and not _EMOTE.sub("", ham).strip():
        sayac = []
        for a in adlar:
            if sayac and sayac[-1][0] == a: sayac[-1][1] += 1
            else: sayac.append([a, 1])
        return " ".join(a if n == 1 else f"{a} (×{n})" for a, n in sayac)
    return _EMOTE.sub(lambda m: m.group(1), ham).strip()

def yuzde_kisa(oran):
    """%0 / %0,4 / %12 (gereksiz ',0' yok)."""
    x = float(oran or 0) * 100
    return "%" + (sayi(x, 0) if x >= 10 or x == 0 else sayi(x, 1).replace(",0", ""))
