"""Kendi rozet ikon setimiz (docs/tasarim.md §5.1.1) — hem SVG (PDF) hem Pillow (PNG) için; Kick görselleri kullanılmaz.
İkonlar 16x16 koordinatında şekil listesi: ("poly", [(x,y)..]) | ("daire", cx, cy, r) | ("kutu", x, y, w, h) | ("cizgi", [(x,y)..])
"""
import math

RENK = {"broadcaster": "#FF5A5F", "moderator": "#00C853", "vip": "#E052FF", "og": "#FFB020", "verified": "#53A8FF",
        "subscriber": "#FFD166", "founder": "#FF8A3D", "sub_gifter": "#4DD6C4"}
VARSAYILAN = "#9AA7B2"
AD = {"broadcaster": "Yayıncı", "moderator": "Moderatör", "vip": "VIP", "og": "OG", "verified": "Doğrulanmış",
      "subscriber": "Abone", "founder": "Kurucu", "sub_gifter": "Hediye abone"}


def _yildiz(cx, cy, r1, r2, n=5):
    return [(cx + (r1 if i % 2 == 0 else r2) * math.sin(i * math.pi / n),
             cy - (r1 if i % 2 == 0 else r2) * math.cos(i * math.pi / n)) for i in range(2 * n)]


IKON = {
    "subscriber": [("poly", _yildiz(8, 8.4, 7.5, 3.2))],
    "broadcaster": [("kutu", 1, 4, 9, 8), ("poly", [(11, 8), (15, 4.5), (15, 11.5)])],
    "moderator": [("poly", [(8, 1), (14, 4), (14, 8), (8, 15), (2, 8), (2, 4)])],
    "vip": [("poly", [(4, 2), (12, 2), (15, 6), (8, 14.5), (1, 6)])],
    "og": [("poly", [(1.5, 12.5), (1.5, 4), (5, 8), (8, 2.5), (11, 8), (14.5, 4), (14.5, 12.5)])],
    "verified": [("daire", 8, 8, 7), ("cizgi", [(4.5, 8.2), (7, 10.6), (11.6, 5.6)])],
    "founder": [("daire", 8, 6, 5), ("poly", [(5, 10.5), (3.5, 15), (8, 13), (12.5, 15), (11, 10.5)])],
    "sub_gifter": [("kutu", 2, 6, 12, 8.5), ("kutu", 1.5, 3.5, 13, 3.5), ("kutu", 7, 3.5, 2, 11)],
    "": [("poly", [(8, 1), (14, 4), (14, 8), (8, 15), (2, 8), (2, 4)])],
}


def ikon(tur):
    tur = (tur or "").lower()
    return tur if tur in IKON else ""


def renk(tur):
    return RENK.get((tur or "").lower(), VARSAYILAN)


def svg(tur, px=14):
    """Satır içi SVG metni (WeasyPrint)."""
    t = ikon(tur)
    c = renk(t)
    parcalar = []
    for s in IKON[t]:
        if s[0] == "poly":
            parcalar.append(f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in s[1])}" fill="{c}"/>')
        elif s[0] == "daire":
            parcalar.append(f'<circle cx="{s[1]}" cy="{s[2]}" r="{s[3]}" fill="{c}"/>')
        elif s[0] == "kutu":
            parcalar.append(f'<rect x="{s[1]}" y="{s[2]}" width="{s[3]}" height="{s[4]}" rx="1" fill="{c}"/>')
        elif s[0] == "cizgi":
            parcalar.append(f'<polyline points="{" ".join(f"{x},{y}" for x, y in s[1])}" fill="none" stroke="#0B0E11" '
                            f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>')
    return (f'<svg width="{px}" height="{px}" viewBox="0 0 16 16" style="vertical-align:-2px;margin-right:2px" '
            f'xmlns="http://www.w3.org/2000/svg">{"".join(parcalar)}</svg>')


def pillow_ciz(draw, tur, x, y, px):
    """Pillow ImageDraw ile (x,y) sol üst, px kare boyut."""
    t = ikon(tur)
    c = renk(t)
    k = px / 16
    for s in IKON[t]:
        if s[0] == "poly":
            draw.polygon([(x + a * k, y + b * k) for a, b in s[1]], fill=c)
        elif s[0] == "daire":
            draw.ellipse((x + (s[1] - s[3]) * k, y + (s[2] - s[3]) * k, x + (s[1] + s[3]) * k, y + (s[2] + s[3]) * k), fill=c)
        elif s[0] == "kutu":
            draw.rounded_rectangle((x + s[1] * k, y + s[2] * k, x + (s[1] + s[3]) * k, y + (s[2] + s[4]) * k), radius=k, fill=c)
        elif s[0] == "cizgi":
            draw.line([(x + a * k, y + b * k) for a, b in s[1]], fill="#0B0E11", width=max(2, int(1.8 * k)), joint="curve")


def _lum(h):
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def nick_rengi(c, zemin="#0B0E11"):
    """Kick nick rengi; zemine karşı kontrast <4,5 ise beyaza doğru açılır."""
    import re
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", c or ""):
        return "#CFD8D4"
    lz = _lum(zemin)
    for i in range(11):
        t = i / 10
        r, g, b = (round(int(c[j:j + 2], 16) * (1 - t) + 255 * t) for j in (1, 3, 5))
        h = f"#{r:02x}{g:02x}{b:02x}"
        if (_lum(h) + 0.05) / (lz + 0.05) >= 4.5:
            return h
    return "#FFFFFF"
