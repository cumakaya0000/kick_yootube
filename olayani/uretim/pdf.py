"""chat_tam.pdf ve en_cok_yazilanlar.pdf (HTML -> WeasyPrint). docs/tasarim.md §11'e göre; Kick sohbet görünümü, koyu tema."""
import html
import math

from . import rozet
from .veri import parcala

CSS = """
@page { size: A4; margin: 12mm; background: #0B0E11;
  @bottom-left { content: "%(alt)s"; color: #667380; font-size: 8pt; font-family: 'Noto Sans'; }
  @bottom-right { content: "Sayfa " counter(page) "/" counter(pages); color: #667380; font-size: 8pt; font-family: 'Noto Sans'; } }
html, body { background:#0B0E11; }
body { color:#F2F5F7; font-family:'Noto Sans','Noto Color Emoji',sans-serif; font-size:10.5pt; margin:0; }
.kapak { background:#161C22; border:1px solid #2A343E; border-radius:3mm; padding:5mm 6mm; margin-bottom:5mm; height:28mm; position:relative; page-break-inside:avoid; }
.kapak .ad { font-size:22pt; font-weight:700; }
.kapak .puan { position:absolute; right:6mm; top:4mm; font-size:24pt; font-weight:700; color:#FFD166; }
.kapak .alt { color:#9AA7B2; font-size:9pt; margin-top:1.5mm; }
.kapak .tur { color:#FF6B8A; font-size:9pt; font-weight:700; }
.kapak svg.grafik { position:absolute; right:6mm; bottom:3mm; }
.satir { padding:1.6pt 4pt; line-height:1.4; margin-bottom:1.5pt; page-break-inside:avoid; overflow-wrap:anywhere; }
.ts { color:#667380; font-family:'Noto Sans Mono',monospace; font-size:8.5pt; margin-right:5pt; }
.nick { font-weight:700; }
.e { display:inline-block; background:rgba(255,255,255,0.08); color:#F2F5F7; border-radius:8pt; padding:0 6pt; font-size:9.4pt; font-weight:600; margin:0 1pt; }
.chip { display:inline-block; border-radius:3pt; font-size:7.2pt; font-weight:700; padding:0 4pt; margin-left:5pt; white-space:nowrap; }
.kufur { background:rgba(255,159,67,0.09); } .kufur .chip { background:#FF9F43; color:#0B0E11; }
.kisisel { background:#3A0F1C; } .kisisel .chip { background:#FF6B8A; color:#0B0E11; }
.yanit { color:#667380; font-size:8pt; margin-right:3pt; }
.ayirac { color:#667380; font-family:'Noto Sans Mono',monospace; font-size:7.8pt; border-top:1px solid #2A343E; margin:4pt 0 2pt 0; padding-top:1pt; page-break-after:avoid; }
.olay { color:#FF6B8A; font-weight:700; font-size:10pt; background:rgba(232,38,79,0.13); border-top:2px solid #E8264F; margin:6pt 0; padding:3pt 6pt; page-break-inside:avoid; }
.dipnot { color:#9AA7B2; font-size:8.5pt; margin-top:8pt; }
.kart { background:#161C22; border:1px solid #2A343E; border-radius:3mm; padding:3.5mm 4mm; margin-bottom:3.5mm; page-break-inside:avoid; }
.kbas { margin-bottom:2pt; }
.sira { color:#667380; font-family:'Noto Sans Mono',monospace; font-size:9pt; margin-right:6pt; }
.glabel { font-size:16pt; font-weight:700; }
.adet { font-family:'Noto Sans Mono',monospace; color:#FFD166; font-size:14pt; font-weight:700; margin-left:6pt; }
.cubuk { height:3pt; background:#FFD166; border-radius:2pt; margin:3pt 0 4pt 0; }
.kisi { color:#9AA7B2; font-size:8.5pt; margin-top:2pt; }
.ozet { color:#9AA7B2; font-size:9pt; margin:0 0 4mm 0; }
"""


def e(s):
    return html.escape(s, quote=True)


def rozet_html(rozetler):
    return "".join(rozet.svg(b.get("type"), 13) for b in rozetler[:3])


MAX_KARAKTER = 500
MAX_SATIR = 5000


def icerik_html(icerik):
    if len(icerik) > MAX_KARAKTER:
        icerik = icerik[:MAX_KARAKTER] + "…"  # çok uzun mesaj kırpılır
    return "".join(f'<span class="e">{e(p)}</span>' if k == "e" else e(p) for k, p in parcala(icerik))


def _sinif(m):
    isr = m.get("isaret") or []
    if not isr:
        return "", ""
    kisisel = [x for x in isr if x != "küfür"]
    if kisisel:
        return "kisisel", "kişisel bilgi"
    return "kufur", "küfür"


def mesaj_html(m, saat=True):
    sinif, chip = _sinif(m)
    etiket = f'<span class="chip">⚠ {e(chip)}</span>' if chip else ""
    ts = f'<span class="ts">{e(m["saat"])}</span>' if saat else ""
    yn = '<span class="yanit">↪</span>' if m.get("yanit") else ""
    return (f'<div class="satir {sinif}">{ts}{yn}{rozet_html(m["rozetler"])}'
            f'<span class="nick" style="color:{rozet.nick_rengi(m["renk"])}">{e(m["nick"])}</span>'
            f'<span style="color:#9AA7B2">: </span>{icerik_html(m["icerik"])}{etiket}</div>')


def _grafik(b, mesajlar):
    """Mini hız grafiği (sarı çizgi, olay anı kırmızı dikey çizgi)."""
    W, H = 190, 44
    n = max(1, int(b["bit"] - b["bas"]))
    sayac = [0] * (n + 1)
    for m in mesajlar:
        i = int(m["t"] - b["bas"])
        if 0 <= i <= n:
            sayac[i] += 1
    sm = [sum(sayac[max(0, i - 1):i + 2]) / 3 for i in range(len(sayac))]
    mx = max(sm) or 1
    pts = " ".join(f"{i / n * W:.1f},{H - 3 - sm[i] / mx * (H - 8):.1f}" for i in range(len(sm)))
    x = (b["an"] - b["bas"]) / n * W
    return (f'<svg class="grafik" width="{W}" height="{H}" viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg">'
            f'<polyline points="{pts}" fill="none" stroke="#FFD166" stroke-width="1.5" stroke-linejoin="round"/>'
            f'<line x1="{x:.1f}" y1="0" x2="{x:.1f}" y2="{H}" stroke="#E8264F" stroke-width="1.2"/></svg>')


def _kapak(b, baslik_adi, mesajlar):
    return (f'<div class="kapak"><div class="tur">{e(baslik_adi)}</div><div class="ad">{e(b["yayinci"])}</div>'
            f'<div class="puan">{b["guc"]:.1f}x</div>'
            f'<div class="alt">olay #{b["no"]:03d} · olay saati {e(b["saat"])} (Kick, Türkiye)</div>'
            f'<div class="alt">VOD {e(b["vod"])} · pencere {e(b["pencere"])} · {b["mesaj_sayisi"]} mesaj</div>'
            f'{_grafik(b, mesajlar)}</div>')


def _fetcher_olustur():
    """Dış kaynak (http/https/ftp/file) YOK; sadece data: URI. WeasyPrint 70: URLFetcher(allowed_protocols); eski sürüm: işlev."""
    try:
        from weasyprint.urls import URLFetcher
        return URLFetcher(allowed_protocols={"data"})
    except ImportError:
        from weasyprint import default_url_fetcher

        def eski(url, *a, **k):
            if url.startswith("data:"):
                return default_url_fetcher(url)
            raise ValueError(f"dış kaynak engellendi: {url[:60]}")
        return eski


_fetcher_onbellek = []


def _fetcher_al():
    # weasyprint ağır (≈60 MB, ldconfig/gcc çağırır): yalnız PDF yazılırken yüklenir
    if not _fetcher_onbellek:
        _fetcher_onbellek.append(_fetcher_olustur())
    return _fetcher_onbellek[0]


def _yaz(govde, hedef, b):
    from weasyprint import HTML
    ad = "".join(c for c in str(b["yayinci"]) if c not in '"\\%\n\r' and c.isprintable())[:40]
    alt = f'Olay Anı · {ad} · #{b["no"]:03d}'
    HTML(string=f'<!doctype html><html lang="tr"><head><meta charset="utf-8"><style>{CSS.replace("%(alt)s", alt)}</style></head>'
                f"<body>{govde}</body></html>", url_fetcher=_fetcher_al()).write_pdf(str(hedef))


def chat_tam(b, mesajlar, hedef):
    govde = [_kapak(b, "CHAT KAYDI (TAM)", mesajlar)]
    olay_yazildi, son_blok = False, None
    kesildi = max(0, len(mesajlar) - MAX_SATIR)
    for m in mesajlar[:MAX_SATIR]:
        if not olay_yazildi and m["t"] >= b["an"]:
            govde.append(f'<div class="olay">▶ OLAY ANI {e(b["saat"][-8:])}</div>')
            olay_yazildi = True
        blok = int(m["t"] // 10)
        if blok != son_blok:
            govde.append(f'<div class="ayirac">{e(m["saat"][:7])}0</div>')
            son_blok = blok
        govde.append(mesaj_html(m))
    if not mesajlar:
        govde.append('<div class="dipnot">Bu pencerede kayıtlı mesaj yok.</div>')
    if kesildi:
        govde.append(f'<div class="dipnot">Not: sınır nedeniyle ilk {MAX_SATIR} mesaj gösterildi, {kesildi} mesaj daha var (ham kayıt: data/chat_logs).</div>')
    govde.append('<div class="dipnot">Bu raporda ⚠ işaretli mesajlar videoda kullanılmaz. Çok uzun mesajlar 500 karakterde kırpılır.</div>')
    _yaz("".join(govde), hedef, b)


def en_cok(b, gruplar, hedef, ornek_say=3, azami=25):
    goster = [g for g in gruplar if g["adet"] >= 2] or gruplar
    if len(goster) < 6:
        goster = gruplar[:6]
    kalan = max(0, len(goster) - azami)
    goster = goster[:azami]
    mx = max((g["adet"] for g in goster), default=1)
    parcalar = [_kapak(b, "EN ÇOK YAZILANLAR", b.get("_mesajlar", []))]
    parcalar.append(f'<div class="ozet">{len(gruplar)} farklı mesaj grubu; varyasyonlar birleştirildi '
                    f'("ohaaa" = "OHA" = "oha!"; gülme ve klavye çarpmaları kendi içinde). Çoktan aza.</div>')
    for i, g in enumerate(goster, 1):
        gor, ornek = set(), []
        for c in g["ornekler"][:ornek_say]:
            m = next((x for x in g["mesajlar"] if x["icerik"].strip() == c and x["id"] not in gor), None)
            if m:
                gor.add(m["id"])
                ornek.append(mesaj_html(m))
        etiket = icerik_html(g["etiket"]) if g["tur"] in ("normal", "emote") else e(g["etiket"])
        kisi = len({m["nick"] for m in g["mesajlar"]})
        parcalar.append(f'<div class="kart"><div class="kbas"><span class="sira">#{i}</span>'
                        f'<span class="glabel">{etiket}</span><span class="adet">×{g["adet"]}</span></div>'
                        f'<div class="cubuk" style="width:{max(2, g["adet"] / mx * 100):.1f}%"></div>'
                        + "".join(ornek) + f'<div class="kisi">Bu grupta {g["adet"]} mesaj · {kisi} farklı kişi</div></div>')
    if kalan:
        parcalar.append(f'<div class="dipnot">+{kalan} grup daha (tam liste için chat_tam.pdf)</div>')
    parcalar.append('<div class="dipnot">Bu raporda ⚠ işaretli mesajlar videoda kullanılmaz.</div>')
    _yaz("".join(parcalar), hedef, b)


def __getattr__(ad):          # eski ad: pdf._fetcher (tembel)
    if ad == "_fetcher":
        return _fetcher_al()
    raise AttributeError(ad)
