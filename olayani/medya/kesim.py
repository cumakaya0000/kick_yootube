"""Kick VOD .ts segmentlerinden pencere kesme + çıktı doğrulama.

segmentlerden_kes(ts_listesi, ilk_pdt_unix, hedefler, hassas=False) -> list[dict]
dogrula(yol, beklenen_sn, tolerans_sn=3.0) -> dict
"""
import json, os, subprocess, tempfile, time
from pathlib import Path

from .arac import log, guvenli_dosya_mi, calistir, video_kodlayici

_TS_ZAMAN_SINIRI = 600


def _ffprobe(args, zaman=120):
    r = calistir(["ffprobe", "-v", "error", "-protocol_whitelist", "file"] + args, timeout=zaman)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip()[:300])
    return r.stdout


def _liste_dosyasi(ts, klasor):
    yol = Path(klasor) / "liste.txt"
    satirlar = ["ffconcat version 1.0"]
    for p in ts:
        s = str(Path(p).resolve()).replace("'", "'\\''")
        satirlar.append(f"file '{s}'")
    yol.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    return yol


def _girdi_args(liste):
    return ["-f", "concat", "-safe", "0", "-protocol_whitelist", "file,concat", "-i", str(liste)]


def _ts_mi(p):
    """MPEG-TS eşzamanlama baytı: 0. ve 188. baytlar 0x47 olmalı (m3u8/metin ise reddedilir)."""
    with open(p, "rb") as f:
        b = f.read(189)
    return len(b) >= 189 and b[0] == 0x47 and b[188] == 0x47


def _anahtar_kareler(liste):
    """Birleşik akıştaki video anahtar kare zamanları (sn, akış saati) ve ilk video zamanı."""
    cikti = _ffprobe(["-select_streams", "v:0",
                      "-show_entries", "packet=pts_time,flags", "-of", "csv=p=0", str(liste)], zaman=300)
    ilk, kf = None, []
    for s in cikti.splitlines():
        a = s.strip().split(",")
        if len(a) < 2 or not a[0]:
            continue
        try:
            t = float(a[0])
        except ValueError:
            continue
        if ilk is None or t < ilk:
            ilk = t
        if "K" in a[1]:
            kf.append(t)
    if ilk is None:
        raise RuntimeError("segmentlerde video paketi bulunamadı")
    return ilk, sorted(kf)


def _ffmpeg(args, zaman=900):
    r = calistir(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error"] + [str(x) for x in args], timeout=zaman)
    if r.returncode != 0 or r.stderr.strip():
        if r.returncode != 0:
            raise RuntimeError(("hata: bellek " if getattr(r, "bellek", False) else "") + r.stderr.strip()[-300:] or f"ffmpeg kod {r.returncode}")
        log(f"[kesim] uyarı: {r.stderr.strip()[-200:]}")


def _akilli_kes(liste, kfler, bg, eg, gecici, tmp):
    """Akıllı kesim: yalnız bg ile sonraki anahtar kare arasındaki ilk GOP kayıpsıza yakın kodlanır, geri kalan KOPYA;
    parçalar MPEG-TS üstünden birleşir (SPS/PPS satır içi kalır), ses kaynaktan kopyalanır. Uygun değilse RuntimeError."""
    sonraki = [k for k in kfler if k > bg + 0.05]
    if not sonraki or sonraki[0] >= eg - 0.5:
        raise RuntimeError("akıllı kesim uygun değil")
    k2 = sonraki[0]
    tmp = Path(tmp)
    a, b, lst = tmp / "a.ts", tmp / "b.ts", tmp / "ac.txt"
    ts_ek = ["-an", "-muxdelay", "0", "-muxpreload", "0", "-f", "mpegts"]
    ek_a = ["-ss", f"{bg:.3f}", "-i", liste, "-t", f"{k2 - bg:.3f}", "-map", "0:v:0", "-fps_mode", "passthrough"]
    try:
        _ffmpeg(ek_a + video_kodlayici(17, "veryfast") + ts_ek + [a])
    except RuntimeError as e:
        if "bellek" in str(e):
            raise
        _ffmpeg(ek_a + video_kodlayici(17, "veryfast", nvenc=False) + ts_ek + [a])
    _ffmpeg(["-ss", f"{k2 + 0.005:.3f}", "-i", liste, "-t", f"{eg - k2:.3f}", "-map", "0:v:0", "-c:v", "copy",
             "-bsf:v", "h264_mp4toannexb", "-avoid_negative_ts", "make_zero"] + ts_ek + [b])
    ses = tmp / "ses.m4a"      # çıkış tarafı -ss: kopyada paket bazında tam kesim (giriş -ss video anahtar karesine atlar)
    _ffmpeg(["-i", liste, "-vn", "-map", "0:a:0", "-ss", f"{bg:.3f}", "-t", f"{eg - bg:.3f}", "-c:a", "copy", ses])
    try:
        vs = float(_ffprobe(["-select_streams", "v:0", "-show_entries", "stream=start_time", "-of", "csv=p=0", str(a)]).strip() or 0)
    except ValueError:
        vs = 0.0
    lst.write_text(f"ffconcat version 1.0\nfile '{a}'\nfile '{b}'\n", encoding="utf-8")
    _ffmpeg(["-itsoffset", f"{-vs:.4f}", "-f", "concat", "-safe", "0", "-protocol_whitelist", "file,concat", "-i", lst, "-i", ses,
             "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-avoid_negative_ts", "make_zero", "-movflags", "+faststart",
             "-f", "mp4", gecici])


def segmentlerden_kes(ts_listesi, ilk_pdt_unix, hedefler, hassas=False, akilli=True):
    """akilli (hassas=False iken): başlangıç anahtar kareye denk değilse akıllı kesim (tam istenen an); olmazsa anahtar kareden kopya."""
    sonuclar = []
    ts = [Path(p) for p in ts_listesi]
    try:
        if not ts:
            raise RuntimeError("segment listesi boş")
        for p in ts:
            guvenli_dosya_mi(p)
            if not _ts_mi(p):
                raise RuntimeError(f"{p.name} geçerli bir MPEG-TS segmenti değil")
    except Exception as e:
        return [{"yol": str(h[0]), "istenen_bas": h[1], "gercek_bas": None, "sure": None, "hassas": hassas,
                 "hata": f"Girdi sorunlu: {e}"} for h in hedefler]
    with tempfile.TemporaryDirectory(prefix="kesim_") as tmp:
        liste = _liste_dosyasi(ts, tmp)
        try:
            # 1) tüm segmentleri kopyayla tek mp4'te birleştir (concat demuxer içinde arama kararsız; mp4'te kesin)
            birlesik = Path(tmp) / "birlesik.mp4"
            _ffmpeg(["-f", "concat", "-safe", "0", "-protocol_whitelist", "file,concat", "-format_whitelist", "concat,mpegts", "-i", liste, "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy", "-avoid_negative_ts", "make_zero", birlesik])
            liste = birlesik
            t0, kfler = _anahtar_kareler(liste)
        except Exception as e:
            return [{"yol": str(h[0]), "istenen_bas": h[1], "gercek_bas": None, "sure": None, "hassas": hassas,
                     "hata": f"Segmentler okunamadı: {e}"} for h in hedefler]
        for yol, bas, bit in hedefler:
            yol = Path(yol)
            r = {"yol": str(yol), "istenen_bas": bas, "gercek_bas": None, "sure": None, "hassas": hassas, "hata": None}
            gecici = yol.with_name(yol.stem + ".gecici.mp4")
            try:
                if bit <= bas:
                    raise RuntimeError("bitiş başlangıçtan önce")
                bg = bas - ilk_pdt_unix + t0          # akış saatinde istenen başlangıç
                eg = bit - ilk_pdt_unix + t0
                if bg < t0 - 0.01:
                    bg = t0                           # pencere ilk segmentten önce başlıyor: eldekiyle yetin
                r["gercek_bas"] = None
                yol.parent.mkdir(parents=True, exist_ok=True)
                gecici.unlink(missing_ok=True)
                onceki = [k for k in kfler if k <= bg + 0.001]
                if hassas:
                    gb = max(bg, t0)
                    kes = ["-i", liste, "-ss", f"{gb:.3f}", "-t", f"{eg - gb:.3f}", "-map", "0:v:0", "-map", "0:a:0?",
                           *video_kodlayici(17, "veryfast"), "-c:a", "copy", "-fps_mode", "passthrough"]
                    kes_yedek = ["-i", liste, "-ss", f"{gb:.3f}", "-t", f"{eg - gb:.3f}", "-map", "0:v:0", "-map", "0:a:0?",
                                 *video_kodlayici(17, "veryfast", nvenc=False), "-c:a", "copy", "-fps_mode", "passthrough"]
                    gercek = gb
                elif akilli and onceki and bg - onceki[-1] > 0.2 and _akilli_dene(liste, kfler, bg, eg, gecici, tmp):
                    kes, gercek = None, bg
                else:
                    kf = onceki[-1] if onceki else kfler[0]
                    gercek = kf
                    kes = ["-ss", f"{kf + 0.005:.3f}", "-i", liste, "-t", f"{eg - kf:.3f}", "-map", "0:v:0", "-map", "0:a:0?",
                           "-c", "copy"]
                son = ["-avoid_negative_ts", "make_zero", "-movflags", "+faststart", "-f", "mp4", gecici]
                try:
                    if kes is not None:
                        _ffmpeg(kes + son)
                except RuntimeError as e:
                    if not hassas or "bellek" in str(e) or "nvenc" not in " ".join(map(str, kes)):
                        raise
                    log(f"[kesim] NVENC başarısız, libx264'e düşülüyor: {e}")
                    _ffmpeg(kes_yedek + son)
                d = dogrula(gecici, eg - gercek, tolerans_sn=0.6 if kes is None else 2.5)
                if not d["ok"]:
                    raise RuntimeError(d["hata"])
                os.replace(gecici, yol)
                r["gercek_bas"] = ilk_pdt_unix + (gercek - t0)
                r["sure"] = d["sure"]
            except Exception as e:
                gecici.unlink(missing_ok=True)
                r["hata"] = f"Kesim başarısız: {str(e)[:250]}"
                log(f"[kesim] {yol.name}: {r['hata']}")
            sonuclar.append(r)
    return sonuclar


def _akilli_dene(liste, kfler, bg, eg, gecici, tmp):
    """Akıllı kesimi dener; başarılı ve doğrulanmışsa True (gecici yazıldı), değilse False (anahtar kareden kopyaya düşülür)."""
    try:
        _akilli_kes(liste, kfler, bg, eg, gecici, tmp)
        d = dogrula(gecici, eg - bg, tolerans_sn=0.6)
        if d["ok"]:
            return True
        log(f"[kesim] akıllı kesim doğrulanamadı, anahtar kareden kopya: {d['hata']}")
    except Exception as e:
        log(f"[kesim] akıllı kesim yapılamadı, anahtar kareden kopya: {str(e)[:150]}")
    Path(gecici).unlink(missing_ok=True)
    return False


def dogrula(yol, beklenen_sn, tolerans_sn=3.0):
    d = {"ok": False, "sure": None, "genislik": None, "yukseklik": None, "fps": None, "video": None, "ses": None,
         "boyut": None, "hata": None}
    try:
        p = Path(yol)
        guvenli_dosya_mi(p)
        d["boyut"] = p.stat().st_size
        if d["boyut"] < 1000:
            d["hata"] = "Dosya çok küçük."
            return d
        j = json.loads(_ffprobe(["-show_format", "-show_streams", "-of", "json", str(p)]))
        v = next((s for s in j["streams"] if s["codec_type"] == "video"), None)
        a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
        d["sure"] = round(float(j["format"].get("duration") or 0), 3)
        if v:
            d["video"] = v.get("codec_name")
            d["genislik"], d["yukseklik"] = int(v["width"]), int(v["height"])
            try:
                n, m = (v.get("avg_frame_rate") or "0/1").split("/")
                d["fps"] = round(float(n) / float(m), 3) if float(m) else None
            except ValueError:
                pass
        if a:
            d["ses"] = a.get("codec_name")
        if not v:
            d["hata"] = "Görüntü akışı yok."
        elif not a:
            d["hata"] = "Ses akışı yok."
        elif abs(d["sure"] - beklenen_sn) > tolerans_sn:
            d["hata"] = f"Süre beklenenden farklı ({d['sure']:.1f} sn, beklenen {beklenen_sn:.1f})."
        if d["hata"]:
            return d
        r = calistir(["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file", "-i", str(p), "-map", "0", "-c", "copy", "-f", "null", "-"], timeout=300)
        if r.returncode != 0 or r.stderr.strip():
            d["hata"] = "Dosya eksik ya da bozuk (paketler tam okunamadı)."
            return d
        son = _ffprobe(["-select_streams", "v:0", "-show_entries", "packet=pts_time,duration_time", "-of", "csv=p=0", str(p)], 120).split()
        if son:
            try:
                a = son[-1].split(",")
                bit = max(float(x[0]) + (float(x[1]) if len(x) > 1 and x[1] not in ("", "N/A") else 0) for x in (y.split(",") for y in son[-30:] if y))
                if bit < d["sure"] - 2.0:
                    d["hata"] = "Dosya yarıda kesilmiş (son kare süreden çok önce bitiyor)."
                    return d
            except (ValueError, IndexError):
                pass
        bas_kontrol = [["-t", "1"]]
        if d["sure"] > 3:
            bas_kontrol.append(["-sseof", "-1"])
        for ek in bas_kontrol:
            r = calistir(["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file", *ek, "-i", str(p), "-f", "null", "-"], timeout=120)
            if r.returncode != 0 or r.stderr.strip():
                d["hata"] = "Dosya bozuk, çözülürken hata verdi."
                return d
        d["ok"] = True
    except subprocess.TimeoutExpired:
        d["hata"] = "Doğrulama zaman aşımına uğradı."
    except Exception as e:
        d["hata"] = f"Dosya okunamadı: {str(e)[:150]}"
    return d
