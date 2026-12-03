"""Yorum yağmuru: son alanda chat yorumları sağdan/soldan/üstten/alttan/çapraz, rastgele açıyla, üst üste binerek yağar; ekran dolana kadar sürer.

- plan(...)          saf, tohumlu yerleşim + zamanlama (testlenebilir)
- kaplama(...)       plana göre ızgara kaplama oranı (0-1)
- katman_uret(...)   saydam katman videosu (qtrle + isteğe bağlı "tak" sesi); PIL kareleri tek tek ffmpeg'e boru, bellek ~100-300 MB
- ses_uret(...)      "tak" sesleri (48 kHz stereo WAV)
- onizleme(...)      dolu ekranın tek kare görüntüsü (540x960)
Yorumlar kalkmaz: her yorum geldiği anda kalıcıdır; sonradan gelenler üstte durur.
"""
import array
import math
import random
import subprocess
import wave
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

HUCRE = 18                 # kaplama ızgarası (px)
POP_SN = (0.08, 0.12)      # giriş: kayma + 1,25 -> 1,0 ölçek
ILK_SN = 0.15
DOLU_ORAN = 0.85           # sürenin bu kadarında son yorum gelir
ILK_ARALIK = 0.17          # ilk iki yorum arası (sonra geometrik kısalır)
HEDEF_KAPLAMA = 0.955      # ızgara hedefi (>= %90 istenir)
MAKS_ADET = 140
EN_AZ_GORUNUR = 0.25       # ilk yorumlar bu kadar sn üstü kapanmadan görünür
ILK_GRUP = 8


# ---------- geometri ----------

def _kutu(w, h, olcek, aci):
    """Döndürülmüş dikdörtgenin sınır kutusu (bw, bh)."""
    r = math.radians(aci)
    c, s = abs(math.cos(r)), abs(math.sin(r))
    W, H = w * olcek, h * olcek
    return W * c + H * s, W * s + H * c


def _koseler(cx, cy, w, h, olcek, aci):
    r = math.radians(aci)
    c, s = math.cos(r), math.sin(r)
    W, H = w * olcek / 2, h * olcek / 2
    out = []
    for dx, dy in ((-W, -H), (W, -H), (W, H), (-W, H)):
        out.append((cx + dx * c + dy * s, cy - dx * s + dy * c))
    return out


def _maske(cx, cy, w, h, olcek, aci, G, Y):
    m = Image.new("L", (math.ceil(G / HUCRE), math.ceil(Y / HUCRE)), 0)
    ImageDraw.Draw(m).polygon([(x / HUCRE, y / HUCRE) for x, y in _koseler(cx, cy, w, h, olcek, aci)], fill=255)
    return m


def _say(m):
    return m.histogram()[255]


def _zamanlar(n, sure_sn):
    """Aralığı geometrik kısalan zamanlar: tak... tak.. tak tak taktaktak. İlk ~0,15 sn, son ~sürenin %85'i."""
    if n <= 0:
        return []
    t0 = ILK_SN
    tf = max(t0 + 0.05, sure_sn * DOLU_ORAN)
    if n == 1:
        return [round(t0, 4)]
    span = tf - t0
    ilk_n = min(6, n)
    if n <= 8 or span < 1.0:                      # az yorum / kısa süre: düz aralık
        g = span / (n - 1)
        return [round(t0 + i * g, 4) for i in range(n)]
    out = [t0 + i * 0.13 for i in range(ilk_n)]     # tak... tak.. tak
    bas = out[-1] + 0.10
    m = n - ilk_n
    for j in range(1, m + 1):                       # sonra giderek sıklaşır: taktaktak
        u = j / m
        out.append(bas + (tf - bas) * (1 - (1 - u) ** 1.6))
    return [round(x, 4) for x in out]


def _yon_sec(cx, cy, G, Y, rng):
    """Konumdan giriş yönü (en yakın kenar) + %30 rastgele; (ad, dx, dy) giriş kayması piksel."""
    mes = rng.uniform(170, 300)
    if rng.random() < 0.3:
        ad = rng.choice(["sag", "sol", "ust", "alt", "capraz", "capraz"])
    else:
        ox, oy = (cx - G / 2) / (G / 2), (cy - Y / 2) / (Y / 2)
        if abs(ox) * 1.5 > abs(oy):
            ad = "sag" if ox > 0 else "sol"
        else:
            ad = "alt" if oy > 0 else "ust"
    if ad == "sag":
        return ad, mes, 0.0
    if ad == "sol":
        return ad, -mes, 0.0
    if ad == "ust":
        return ad, 0.0, -mes
    if ad == "alt":
        return ad, 0.0, mes
    return "capraz", mes * rng.choice((-1, 1)) * 0.8, mes * rng.choice((-1, 1)) * 0.8


def _aci(rng):
    if rng.random() < 0.72:
        return rng.uniform(-18, 18)
    return rng.choice((-1, 1)) * rng.uniform(25, 55)


def _yerlestir(boyutlar, adet, siralama, sure_sn, tohum, G, Y, hedef):
    """adet yorum yerleştirir (hedef=None: hepsi; sayı: ızgara kaplaması hedefe varınca durur). -> (liste, kaplama)."""
    rng = random.Random(tohum)
    tl = _zamanlar(adet, sure_sn)
    kapli = Image.new("L", (math.ceil(G / HUCRE), math.ceil(Y / HUCRE)), 0)
    top = kapli.size[0] * kapli.size[1]
    ilk_maske = []        # ilk grup maskeleri (zaman kuralı için)
    liste, son_i = [], []
    for k in range(adet):
        i = siralama[k % len(siralama)]
        w, h = boyutlar[i]
        en_iyi = None
        den = 28 if k >= ILK_GRUP else 14
        for _ in range(den):
            o = rng.uniform(1.1, 1.5)
            o = max(o, min(1.7, 560 / w))
            if w * o > 1020:
                o = 1020 / w
            a = _aci(rng)
            bw, bh = _kutu(w, h, o, a)
            m = 8
            cx = rng.uniform(bw / 2 + m, G - bw / 2 - m) if bw < G - 2 * m else G / 2
            cy = rng.uniform(bh / 2 + m, Y - bh / 2 - m)
            mk = _maske(cx, cy, w, h, o, a, G, Y)
            # aynı yorum yan yana gelmesin
            yakin = any(l["i"] == i and abs(l["x"] - cx) < w * 0.65 and abs(l["y"] - cy) < 160 for l in liste[-14:])
            # ilk yorumlar, üstleri kapanmadan >=0,25 sn görünsün
            kapatir = 0
            if k >= 1:
                t = tl[k] if k < len(tl) else 9.0
                for j, (jm, jt) in enumerate(ilk_maske):
                    if t - jt < EN_AZ_GORUNUR and _say(ImageChops.multiply(mk, jm)) > 0:
                        kapatir += 1
            yeni = _say(ImageChops.subtract(mk, kapli))
            if k < ILK_GRUP:
                # dağınık başla: önceki ilk yorumlarla az örtüş
                ort = sum(_say(ImageChops.multiply(mk, jm)) for jm, _ in ilk_maske)
                skor = -ort * 2 + rng.uniform(0, 30)
            else:
                skor = yeni + rng.uniform(0, 0.35 * max(8, yeni))
            skor -= kapatir * 5000 + (3000 if yakin else 0)
            if en_iyi is None or skor > en_iyi[0]:
                en_iyi = (skor, cx, cy, o, a, mk)
        _, cx, cy, o, a, mk = en_iyi
        kapli = ImageChops.lighter(kapli, mk)
        if k < ILK_GRUP:
            ilk_maske.append((mk, tl[k] if k < len(tl) else 0.0))
        yon, dx, dy = _yon_sec(cx, cy, G, Y, rng)
        liste.append({"i": i, "t": tl[k] if k < len(tl) else 0.0, "x": round(cx, 1), "y": round(cy, 1), "aci": round(a, 1), "olcek": round(o, 3),
                      "yon": yon, "dx": round(dx), "dy": round(dy)})
        if hedef is not None and k >= 11 and _say(kapli) / top >= hedef:
            return liste, _say(kapli) / top
    return liste, _say(kapli) / top


def _siralama(n, rng, uzunluk):
    """Aynı yorum art arda (ve son 2'de) gelmez."""
    out, son = [], []
    canta = []
    while len(out) < uzunluk:
        if not canta:
            canta = list(range(n))
            rng.shuffle(canta)
        sec = None
        for j, x in enumerate(canta):
            if x not in son[-min(2, n - 1):] or n == 1:
                sec = j
                break
        if sec is None:
            sec = 0
        x = canta.pop(sec)
        out.append(x)
        son.append(x)
    return out


def _plan_tam(png_boyutlari, sure_sn, tohum, dolsun, G, Y):
    if not png_boyutlari:
        return [], 0.0
    n = len(png_boyutlari)
    rng = random.Random(tohum)
    sira = _siralama(n, rng, MAKS_ADET)
    if not dolsun:
        liste, kap = _yerlestir(png_boyutlari, n, sira, sure_sn, tohum, G, Y, None)
        return liste, kap
    adet = MAKS_ADET
    liste, kap = [], 0.0
    for _ in range(3):
        liste, kap = _yerlestir(png_boyutlari, adet, sira, sure_sn, tohum, G, Y, HEDEF_KAPLAMA)
        if len(liste) == adet:
            break
        adet = len(liste)       # zamanlama gerçek sayıya göre yeniden hesaplanır
    return liste, kap


def plan(png_boyutlari, sure_sn, tohum, dolsun=True, G=1080, Y=1920):
    """png_boyutlari [(w,h)] -> [{"i","t","x","y","aci","olcek", + "yon","dx","dy"}]; x,y = yorum MERKEZİ (px), aci derece (saat yönü tersi)."""
    return _plan_tam(png_boyutlari, sure_sn, tohum, dolsun, G, Y)[0]


def kaplama(liste, png_boyutlari, G=1080, Y=1920):
    """Plandaki yorumların ızgara (18 px) kaplama oranı 0-1 (her hücre en az bir yorumun içinde mi)."""
    kapli = Image.new("L", (math.ceil(G / HUCRE), math.ceil(Y / HUCRE)), 0)
    for l in liste:
        w, h = png_boyutlari[l["i"]]
        kapli = ImageChops.lighter(kapli, _maske(l["x"], l["y"], w, h, l["olcek"], l["aci"], G, Y))
    return _say(kapli) / (kapli.size[0] * kapli.size[1])


# ---------- ses ----------

def ses_uret(plan_liste, hedef_wav, sure_sn, seviye=0.10, sr=48000):
    """Her yorum için kısa "tak" (düşük seviye); 48 kHz stereo 16 bit WAV. -> yol."""
    n = int(sure_sn * sr)
    tampon = array.array("f", [0.0]) * n
    rng = random.Random(len(plan_liste) * 7919 + n)
    for l in plan_liste:
        b = int(l["t"] * sr)
        f = rng.uniform(1500, 2300)
        gen = rng.uniform(0.75, 1.0) * seviye
        uz = int(0.055 * sr)
        for j in range(min(uz, n - b)):
            tt = j / sr
            zarf = math.exp(-tt / 0.011)
            gur = (rng.random() * 2 - 1) * math.exp(-tt / 0.002) * 0.5
            tampon[b + j] += gen * zarf * (math.sin(2 * math.pi * f * tt) + gur)
    pcm = array.array("h", [max(-32768, min(32767, int(x * 32767))) for x in tampon])
    st = array.array("h")
    for x in pcm:
        st.append(x)
        st.append(x)
    with wave.open(str(hedef_wav), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(st.tobytes())
    return str(hedef_wav)


# ---------- çizim ----------

def _ease(u):
    u = max(0.0, min(1.0, u))
    return 1 - (1 - u) ** 3


def _yapistir(tuval, sprite, x0, y0):
    """sprite'ı (sol-üst x0,y0) tuvale alpha_composite (sınır dışını kırparak)."""
    W, H = tuval.size
    sw, sh = sprite.size
    a, b = max(0, x0), max(0, y0)
    c, d = min(W, x0 + sw), min(H, y0 + sh)
    if c <= a or d <= b:
        return
    kes = sprite.crop((a - x0, b - y0, c - x0, d - y0))
    tuval.alpha_composite(kes, (a, b))


class _Sprite:
    """Bir yorumun döndürülmüş hâli; pop karelerinde ölçeklenmiş sürümler üretilir."""

    def __init__(self, png, l, k=1.0, onbellek=None):
        if onbellek is not None and png in onbellek:
            im = onbellek[png]
        else:
            im = Image.open(png).convert("RGBA")
            if onbellek is not None:
                onbellek[png] = im
        w, h = im.size
        im = im.resize((max(2, int(w * l["olcek"] * k)), max(2, int(h * l["olcek"] * k))), Image.LANCZOS if k >= 1 else Image.BILINEAR)
        self.taban = im.rotate(l["aci"], resample=Image.BICUBIC, expand=True) if abs(l["aci"]) > 0.05 else im

    def ver(self, olcek):
        if abs(olcek - 1.0) < 0.004:
            return self.taban
        w, h = self.taban.size
        return self.taban.resize((max(2, int(w * olcek)), max(2, int(h * olcek))), Image.BILINEAR)


def _kare_ciz(taban, aktifler, ft):
    kare = taban.copy()
    for l, sp, d in aktifler:
        u = (ft - l["t"]) / d
        e = _ease(u)
        olcek = 1.0 + 0.25 * (1 - e)
        s = sp.ver(olcek)
        if e < 0.98:
            s = s.copy()
            s.putalpha(s.getchannel("A").point(lambda v, k=min(1.0, e * 1.6): int(v * k)))
        cx = l["x"] + l["dx"] * (1 - e)
        cy = l["y"] + l["dy"] * (1 - e)
        _yapistir(kare, s, int(round(cx - s.size[0] / 2)), int(round(cy - s.size[1] / 2)))
    return kare


def _gercek_kaplama(tuval):
    a = tuval.getchannel("A").resize((tuval.size[0] // 8, tuval.size[1] // 8), Image.BOX)
    h = a.histogram()
    return sum(h[128:]) / (a.size[0] * a.size[1])


def katman_uret(pngler, hedef, sure_sn, fps, tohum, dolsun=True, ses=True, G=1080, Y=1920, liste=None, iptal_kontrol=None):
    """Saydam katman videosu (mov, qtrle RGBA [+ pcm ses]); süre sure_sn. -> {"adet","kaplama","kaplama_plan","plan"}.
    PNG'ler tek tek ffmpeg'e boru (bellek sınırlı)."""
    pngler = [str(p) for p in pngler]
    boy = [Image.open(p).size for p in pngler]
    if liste is None:
        liste, kap_plan = _plan_tam(boy, sure_sn, tohum, dolsun, G, Y)
    else:
        kap_plan = kaplama(liste, boy, G, Y)
    sprite = [_Sprite(pngler[l["i"]], l) for l in liste]
    d_pop = [random.Random(tohum + k).uniform(*POP_SN) for k in range(len(liste))]
    hedef = str(hedef)
    wav = None
    girdi = ["-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{G}x{Y}", "-r", str(fps), "-i", "-"]
    if ses and liste:
        wav = hedef + ".tak.wav"
        ses_uret(liste, wav, sure_sn)
        girdi += ["-i", wav]
    cmd = (["ffmpeg", "-v", "error", "-nostdin", "-y"] + girdi + ["-map", "0:v"] + (["-map", "1:a"] if wav else [])
           + ["-c:v", "qtrle", "-pix_fmt", "argb"] + (["-c:a", "pcm_s16le"] if wav else []) + ["-t", f"{sure_sn:.3f}", "-f", "mov", hedef])
    fps_f = _fps_say(fps)
    n_kare = max(1, int(round(sure_sn * fps_f)))
    taban = Image.new("RGBA", (G, Y), (0, 0, 0, 0))
    bekleyen = list(range(len(liste)))        # henüz tabana işlenmemiş
    son_bayt = None
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for f in range(n_kare):
            if iptal_kontrol:
                iptal_kontrol()
            ft = f / fps_f
            aktif = []
            for k in list(bekleyen):
                t = liste[k]["t"]
                if t > ft:
                    break
                if ft >= t + d_pop[k]:
                    _yapistir(taban, sprite[k].taban, int(round(liste[k]["x"] - sprite[k].taban.size[0] / 2)),
                              int(round(liste[k]["y"] - sprite[k].taban.size[1] / 2)))
                    bekleyen.remove(k)
                else:
                    aktif.append((liste[k], sprite[k], d_pop[k]))
            if aktif or son_bayt is None:
                son_bayt = _kare_ciz(taban, aktif, ft).tobytes()
            p.stdin.write(son_bayt)
        p.stdin.close()
        err = p.stderr.read().decode(errors="replace")
        if p.wait() != 0:
            raise RuntimeError("yağmur katmanı kodlanamadı: " + err[-300:])
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        if wav:
            Path(wav).unlink(missing_ok=True)
    for k in bekleyen:      # süre bitmeden tamamlanmayanlar (çok kısa süre): sadece ölçüm için tabana işle
        _yapistir(taban, sprite[k].taban, int(round(liste[k]["x"] - sprite[k].taban.size[0] / 2)), int(round(liste[k]["y"] - sprite[k].taban.size[1] / 2)))
    return {"adet": len(liste), "kaplama": round(_gercek_kaplama(taban), 3), "kaplama_plan": round(kap_plan, 3), "plan": liste}


def _fps_say(fps):
    s = str(fps)
    if "/" in s:
        a, b = s.split("/")
        return float(a) / float(b)
    return float(s)


def onizleme(pngler, hedef_png, tohum, sure_sn=2.5, dolsun=True, G=1080, Y=1920, kucuk=(540, 960)):
    """Dolu ekranın tek karesi (koyu zemin üstünde): yorum seçicisinde 'ekran dolunca böyle görünür'. < 2 sn."""
    pngler = [str(p) for p in pngler]
    boy = [Image.open(p).size for p in pngler]
    liste, _ = _plan_tam(boy, sure_sn, tohum, dolsun, G, Y)
    k = kucuk[0] / G                      # doğrudan küçük boyutta çiz (hızlı)
    tuval = Image.new("RGBA", kucuk, (24, 24, 28, 255))
    onb = {}
    for l in liste:
        sp = _Sprite(pngler[l["i"]], l, k, onb)
        _yapistir(tuval, sp.taban, int(round(l["x"] * k - sp.taban.size[0] / 2)), int(round(l["y"] * k - sp.taban.size[1] / 2)))
    tuval.convert("RGB").save(str(hedef_png))
    return str(hedef_png)
