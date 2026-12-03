"""Yorum görselleri: şeffaf zeminli, Kick chat satırı görünümlü PNG (Pillow). Ekran görüntüsü alınmaz."""
import os
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import rozet
from .veri import parcala

FONT_DIZ = [Path("/usr/share/fonts/noto"), Path(__file__).parent / "fontlar"]      # metin yazı tipi programla gelir (Windows/Ubuntu'da sistemde yok)
EMOJI_ADAY = [Path("/usr/share/fonts/noto/NotoColorEmoji.ttf"), Path("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"),
              Path("/usr/share/fonts/google-noto-color-emoji-fonts/NotoColorEmoji.ttf"), Path("/usr/share/fonts/noto-emoji/NotoColorEmoji.ttf"),
              Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "seguiemj.ttf"]
GENISLIK, YAZI, S = 940, 40, 2   # S: süper örnekleme (kenar yumuşatma)
RENK_ROZET = {"subscriber": ("#00e701", "#04210a", "★"), "moderator": ("#00a3ff", "#001a2b", "M"),
              "vip": ("#e8a3ff", "#2a0a3a", "V"), "og": ("#ffb100", "#2b1c00", "OG"),
              "founder": ("#f5c542", "#2b1c00", "F"), "broadcaster": ("#ff3b3b", "#ffffff", "●"),
              "verified": ("#53fc18", "#0a1a02", "✓"), "sub_gifter": ("#7a5cff", "#ffffff", "H")}


def _font_yolu(ad):
    for d in FONT_DIZ:
        if (d / ad).exists():
            return str(d / ad)
    return None


@lru_cache(maxsize=16)
def _font(ad, boyut):
    return ImageFont.truetype(_font_yolu(ad), boyut)


@lru_cache(maxsize=1)
def _emoji_font():
    for y in EMOJI_ADAY:
        try:
            return ImageFont.truetype(str(y), 109)
        except OSError:
            continue
    return None


def _emoji_mi(c):
    o = ord(c)
    return (0x1F000 <= o <= 0x1FFFF or 0x2600 <= o <= 0x27BF or 0x2B00 <= o <= 0x2BFF or 0x2190 <= o <= 0x21FF
            or 0x2300 <= o <= 0x23FF or o in (0x2764, 0x2B50, 0x203C, 0x2049, 0x00A9, 0x00AE))


def _gizli(c):
    return ord(c) in (0x200D, 0xFE0F) or 0x1F3FB <= ord(c) <= 0x1F3FF


@lru_cache(maxsize=512)
def _emoji_resim(c, boyut):
    f = _emoji_font()
    im = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 0), c, font=f, embedded_color=True)
    kutu = im.getbbox()
    if not kutu:
        return None
    im = im.crop(kutu)
    oran = boyut / 128
    return im.resize((max(1, int(im.width * oran)), max(1, int(im.height * oran))), Image.LANCZOS)


def _atomlar(icerik, font, kalin, boyut):
    """Satıra dizilecek parçalar: (tür, veri, genişlik). tür: t metin, em emoji, e emote, b boşluk."""
    atom = []
    for k, p in parcala(icerik):
        if k == "e":
            w = int(font.getlength(p) + 32 * S + 8 * S)
            atom.append(("e", p, w))
            continue
        for tok in re.split(r"(\s+)", p):
            if not tok:
                continue
            if tok.isspace():
                atom.append(("b", " ", int(font.getlength(" "))))
                continue
            cur = ""
            for c in tok:
                if _gizli(c):
                    continue
                if _emoji_mi(c) and _emoji_font():
                    if cur:
                        atom.append(("t", cur, int(font.getlength(cur))))
                        cur = ""
                    atom.append(("em", c, int(boyut * 1.15)))
                else:
                    cur += c
            if cur:
                atom.append(("t", cur, int(font.getlength(cur))))
    return atom


def render(m, nick_goster, genislik=GENISLIK, yazi=YAZI):
    """Tek mesaj için RGBA görsel (docs/tasarim.md §11.4). nick_goster: ekranda yazılacak nick (maskeli ya da gerçek)."""
    gen, boy = genislik * S, yazi * S
    font, kalin = _font("NotoSans-Regular.ttf", boy), _font("NotoSans-Bold.ttf", boy)
    kx, ky, gl, satir_h = 24 * S, 18 * S, 4 * S, 60 * S
    ic_gen = gen - 2 * kx - 2 * gl
    rb = 36 * S
    basl = [("r", (b.get("type") or "").lower(), rb + 4 * S) for b in m["rozetler"][:3]]
    nick_yazi = nick_goster[:24] + ":"
    m = {**m, "icerik": m["icerik"][:200]}
    basl.append(("n", nick_yazi, int(kalin.getlength(nick_yazi + " "))))
    govde = _atomlar(m["icerik"].strip(), font, kalin, boy)
    satirlar, cur, w = [], list(basl), sum(a[2] for a in basl)
    for a in govde:
        if a[0] == "t" and a[2] > ic_gen:
            parca = a[1]
            while parca:
                n = len(parca)
                while n > 1 and font.getlength(parca[:n]) > ic_gen - w:
                    n -= 1
                cur.append(("t", parca[:n], int(font.getlength(parca[:n]))))
                parca = parca[n:]
                if parca:
                    satirlar.append(cur)
                    cur, w = [], 0
            w = sum(x[2] for x in cur)
            continue
        if w + a[2] > ic_gen and a[0] != "b" and cur:
            satirlar.append(cur)
            cur, w = [], 0
        if a[0] == "b" and not cur:
            continue
        cur.append(a)
        w += a[2]
    if cur:
        satirlar.append(cur)
    satirlar = satirlar[:3]
    pil_w = min(gen, max(sum(a[2] for a in s) for s in satirlar) + 2 * kx)
    pil_h = len(satirlar) * satir_h + 2 * ky - (satir_h - 60 * S)
    mg = 4 * S  # gölge payı
    im = Image.new("RGBA", (pil_w + 2 * mg, pil_h + 2 * mg), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((mg, mg + 2 * S, mg + pil_w, mg + pil_h + 2 * S), radius=28 * S, fill=(0, 0, 0, 102))
    pil = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(pil).rounded_rectangle((mg, mg, mg + pil_w, mg + pil_h), radius=28 * S, fill=(11, 14, 17, 199))
    im.alpha_composite(pil)
    d = ImageDraw.Draw(im)
    renk = rozet.nick_rengi(m.get("renk"))
    for si, s in enumerate(satirlar):
        x, y = mg + kx, mg + ky + si * satir_h
        for tur, veri, wd in s:
            ort = y + satir_h // 2
            if tur == "r":
                rozet.pillow_ciz(d, veri, x, ort - rb // 2, rb)
            elif tur == "n":
                d.text((x, ort), veri, font=kalin, fill=renk, anchor="lm")
            elif tur == "t":
                d.text((x, ort), veri, font=font, fill="#F2F5F7", anchor="lm")
            elif tur == "e":
                ef = _font("NotoSans-Regular.ttf", boy)
                pill = Image.new("RGBA", im.size, (0, 0, 0, 0))
                ImageDraw.Draw(pill).rounded_rectangle((x + gl, ort - 27 * S, x + wd - gl, ort + 27 * S), radius=27 * S,
                                                       fill=(255, 255, 255, 38))
                im.alpha_composite(pill)
                d = ImageDraw.Draw(im)
                d.text((x + wd / 2, ort), veri, font=ef, fill="#F2F5F7", anchor="mm")
            elif tur == "em":
                r = _emoji_resim(veri, int(boy * 1.0))
                if r:
                    im.alpha_composite(r, (int(x + (wd - r.width) / 2), int(ort - r.height / 2)))
            x += wd
    return im.resize((max(1, im.width // S), max(1, im.height // S)), Image.LANCZOS)
