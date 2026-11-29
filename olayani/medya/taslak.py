"""Dikey 1080x1920 Shorts taslağı: tepki -> olay -> tepki tekrar + yorumlar tek tek düşer."""
from pathlib import Path

from .arac import kodla_calistir, ffprobe_json, video_kodlayici


def _png_boyut(p):
    try:
        from PIL import Image
        with Image.open(p) as im:
            return im.size
    except Exception:
        s = ffprobe_json(p)["streams"][0]
        return int(s["width"]), int(s["height"])


def plan(bilgi, tepki, ayar, yorum_sayisi):
    """Bölüm zamanlarını hesaplar: A (açılış tepki), B (olay), C (tepki tekrar + yorumlar)."""
    t = ayar
    dur = bilgi["sure_sn"]
    t0, t1 = tepki["baslangic_sn"], tepki["bitis_sn"]
    d = t1 - t0
    if dur <= t["olay_hedef_sn"] + 2:
        b0, b1 = 0.0, dur
    else:
        b1 = min(dur, t1 + 0.5)
        b0 = max(0.0, b1 - t["olay_hedef_sn"])
    if yorum_sayisi:
        c_sure = max(d, t["yorum_ilk_sn"] + (yorum_sayisi - 1) * t["yorum_aralik_sn"] + t["son_ek_sn"])
    else:
        c_sure = d
    return {"A": (t0, t1), "B": (b0, b1), "C": (t0, t0 + c_sure)}


def yorum_yerlesim(pngler, ayar, dikey):
    ust = ayar["dikey_yorum_ust"] if dikey else ayar["yatay_yorum_ust"]
    alt = ayar["dikey_yorum_alt"] if dikey else ayar["yatay_yorum_alt"]
    ham = []
    for p in pngler:
        w, h = _png_boyut(p)
        k = min(1.0, ayar["yorum_maks_genislik"] / w)
        ham.append((p, w * k, h * k))
    gap = ayar["yorum_aralik_px"]
    toplam = sum(h for _, _, h in ham) + gap * max(0, len(ham) - 1)
    s = min(1.0, (alt - ust) / toplam) if toplam else 1.0
    y = float(ust)
    out = []
    for p, w, h in ham:
        W, H = int(round(w * s / 2) * 2), int(round(h * s / 2) * 2)
        out.append({"png": str(p), "w": max(2, W), "h": max(2, H), "y": int(y)})
        y += h * s + gap * s
    return out


def uret(kesit, hedef, bilgi, tepki, yorum_klasoru, ayar, ilerle=None):
    t = ayar
    G, Y = t["genislik"], t["yukseklik"]
    v, a = bilgi["video"], bilgi["ses"]
    fps = v["fps_kesir"]
    dikey = v["dikey"]
    pngler = sorted(Path(yorum_klasoru).glob("*.png"))[: t["yorum_en_cok"]] if yorum_klasoru and Path(yorum_klasoru).is_dir() else []
    pl = plan(bilgi, tepki, t, len(pngler))
    g = t["gecis_sn"]
    sure = {k: s[1] - s[0] for k, s in pl.items()}
    # çapraz geçiş için her bölüm >= 2g olmalı
    for k in sure:
        if sure[k] < 2 * g + 0.05:
            raise RuntimeError(f"bölüm {k} çok kısa ({sure[k]:.2f} sn)")
    yer = yorum_yerlesim(pngler, t, dikey)
    gir = t["yorum_giris_sn"]

    # Her bölüm kesit'in AYRI girdisi (-ss/-t giriş tarafında): split/asplit yok -> çözülmüş kareler tamponlanmaz,
    # bellek klip uzunluğuna bağlı değil.
    f = []
    sec_girdi = []
    for n, k in enumerate("ABC", 1):
        s0, s1 = pl[k]
        d = sure[k]
        s1k = min(s1, bilgi["sure_sn"])
        sec_girdi += ["-threads", "2", "-ss", f"{s0:.3f}", "-t", f"{max(0.05, s1k - s0):.3f}", "-f", "mov", "-i", kesit]
        pad = max(0.0, s1 - bilgi["sure_sn"]) + 0.2
        girdi = f"[{n-1}:v]setpts=PTS-STARTPTS,fps={fps},"
        girdi += f"tpad=stop_mode=clone:stop_duration={pad:.2f},trim=duration={d:.3f},setpts=PTS-STARTPTS"
        if dikey:
            f.append(f"{girdi},scale={G}:{Y}:force_original_aspect_ratio=increase,crop={G}:{Y},setsar=1,format=yuv420p[s{n}]")
        else:
            f.append(f"{girdi},split=2[b{n}][f{n}]")
            f.append(f"[b{n}]scale={G//4}:{Y//4}:force_original_aspect_ratio=increase,crop={G//4}:{Y//4},"
                     f"gblur=sigma={t['arka_plan_bulaniklik']},eq=brightness={t['arka_plan_parlaklik']},scale={G}:{Y}:flags=bicubic,setsar=1[g{n}]")
            f.append(f"[f{n}]scale={G}:-2:flags=lanczos,setsar=1[o{n}]")
            f.append(f"[g{n}][o{n}]overlay=0:{t['yatay_video_ust']},format=yuv420p[s{n}]")
        if a:
            f.append(f"[{n-1}:a]aformat=sample_fmts=fltp:channel_layouts=stereo,aresample=48000,asetpts=PTS-STARTPTS,apad,"
                     f"atrim=duration={d:.3f},asetpts=PTS-STARTPTS[x{n}]")
    # yorumlar son bölümde (s3)
    cur = "s3"
    girdiler = []
    for i, y in enumerate(yer):
        T = t["yorum_ilk_sn"] + i * t["yorum_aralik_sn"]
        idx = i + 1
        girdiler += ["-i", y["png"]]  # tek kare; kare üretimi filtrede (loop) -> -loop 1 girdi kuyruğu yok
        idx = 3 + i
        f.append(f"[{idx}:v]format=rgba,scale={y['w']}:{y['h']},loop=loop=-1:size=1,setpts=N/({fps})/TB,"
                 f"trim=duration={sure['C']+1:.2f},fade=in:st={T:.2f}:d={gir}:alpha=1[c{i}]")
        f.append(f"[{cur}][c{i}]overlay=x='(W-w)/2':y='{y['y']}-{t['yorum_kayma_px']}*max(0,1-(t-{T:.2f})/{gir})':"
                 f"enable='gte(t,{T:.2f})':format=auto[m{i}]")
        cur = f"m{i}"
    f.append(f"[{cur}]format=yuv420p[s3f]")
    f.append(f"[s1][s2]xfade=transition=fade:duration={g}:offset={sure['A']-g:.3f}[ab]")
    f.append(f"[ab][s3f]xfade=transition=fade:duration={g}:offset={sure['A']+sure['B']-2*g:.3f}[vout]")
    if a:
        f.append(f"[x1][x2]acrossfade=d={g}:c1=tri:c2=tri[xa]")
        f.append(f"[xa][x3]acrossfade=d={g}:c1=tri:c2=tri[aout]")
    toplam = sum(sure.values()) - 2 * g
    def komut_yap(nv):
        komut = sec_girdi + girdiler + ["-filter_complex_threads", "2", "-filter_complex", ";".join(f), "-map", "[vout]"]
        if a:
            komut += ["-map", "[aout]"]
        komut += video_kodlayici(t["crf"], t["preset"], nv) + ["-pix_fmt", "yuv420p",
                  "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
        if a:
            komut += ["-c:a", "aac", "-b:a", t["ses_bit_hizi"], "-ar", "48000"]
        return komut + ["-t", f"{toplam:.3f}", "-movflags", "+faststart", "-f", "mp4", hedef]
    kodla_calistir(komut_yap, "taslak", toplam, ilerle)
    return {"bolumler_kaynak": {k: [round(x, 2) for x in s] for k, s in pl.items()}, "yorum_sayisi": len(yer),
            "sure_sn": round(toplam, 2), "yerlesim": "dikey tam ekran" if dikey else "yatay: bulanık arka plan + ön plan"}
