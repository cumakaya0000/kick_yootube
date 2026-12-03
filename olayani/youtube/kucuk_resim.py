# Mantık cumakaya0000/kick (Apache-2.0) YouTube servislerinden uyarlanmıştır; kod yeniden yazılmıştır.
"""Küçük resim (kapak) adayları: kesitten ffmpeg ile kareler (tepki anı / kanca saniyesi çevresi), 1280x720 yatay ve 1080x1920 dikey.
Kullanıcı kendi dosyasını da seçebilir. YouTube sınırı: 2 MB, JPG/PNG."""
import re
import shutil
import subprocess
from pathlib import Path

from .. import sistem
from . import _ortak as o

SINIR = 2 * 1024 * 1024
FILTRE = {"yatay": (1280, 720), "dikey": (1080, 1920)}


def _arac(ad):
    return sistem.arac_bul(ad) or shutil.which(ad) or ad


def _sure(yol):
    try:
        r = subprocess.run([_arac("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(yol)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        return float(r.stdout.strip())
    except (ValueError, OSError, subprocess.SubprocessError):
        return 0.0


def an_bul(kesit_yolu):
    """Kesit içi 'ilginç an' (sn): olay klasöründeki neden_olay.json 'saniye', yoksa kesit süresinin %40'ı."""
    k = Path(kesit_yolu).parent
    d = o.json_oku(k / "neden_olay.json", {}) or {}
    s = d.get("saniye")
    if isinstance(s, (int, float)) and s >= 0:
        return float(s)
    return round(_sure(kesit_yolu) * 0.4, 2)


def _kare(kesit, sn, hedef, w, h):
    """Kaynak yatay/dikey fark etmez: sığdır + bulanık dolgu."""
    f = (f"split[a][b];[a]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=24:4[bg];"
         f"[b]scale={w}:{h}:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2")
    for q in (2, 5, 9, 15):
        subprocess.run([_arac("ffmpeg"), "-v", "error", "-y", "-ss", "%.2f" % max(0, sn), "-i", str(kesit), "-frames:v", "1",
                        "-vf", f, "-q:v", str(q), str(hedef)], capture_output=True, timeout=60, check=False,
                       creationflags=sistem.alt_surec_bayraklari() if hasattr(sistem, "alt_surec_bayraklari") else 0)
        if Path(hedef).is_file() and Path(hedef).stat().st_size <= SINIR:
            return True
    return Path(hedef).is_file()


def adaylar(kesit_yolu, cikis=None, an_sn=None, sayi=6, dikey=True):
    """-> [{'yol', 'sn', 'bicim': 'yatay'|'dikey'}]; 'sayi' farklı an x (yatay [+ dikey]). Çıkış: data/youtube/kucuk_resimler/<klasör adı>/"""
    kesit = Path(kesit_yolu)
    if not kesit.is_file():
        return []
    cikis = Path(cikis) if cikis else o.klasor() / "kucuk_resimler" / re.sub(r"[^\w.-]", "_", kesit.parent.name)
    cikis.mkdir(parents=True, exist_ok=True)
    an = an_sn if an_sn is not None else an_bul(kesit)
    sure = _sure(kesit) or an + 5
    ofset = [-1.0, -0.5, 0.0, 0.4, 0.8, 1.5, -2.0, 2.5][:max(1, sayi)]
    out = []
    for n, of in enumerate(ofset, 1):
        sn = min(max(0.0, an + of), max(0.0, sure - 0.3))
        for bicim in (("yatay", "dikey") if dikey else ("yatay",)):
            w, h = FILTRE[bicim]
            hedef = cikis / ("aday_%02d_%s.jpg" % (n, bicim))
            if _kare(kesit, sn, hedef, w, h):
                out.append({"yol": str(hedef), "sn": round(sn, 2), "bicim": bicim})
    return out


def kullanici_dosyasi(yol, cikis=None):
    """Kullanıcının seçtiği resmi doğrular; gerekirse 1280x720 JPG kopyası üretir (≤2 MB). -> {'ok','yol','neden'}"""
    from PIL import Image
    p = Path(yol)
    try:
        im = Image.open(p)
        im.load()
    except Exception:       # noqa
        return {"ok": False, "yol": None, "neden": "Resim açılamadı."}
    if p.suffix.lower() in (".jpg", ".jpeg", ".png") and p.stat().st_size <= SINIR and im.size == (1280, 720):
        return {"ok": True, "yol": str(p), "neden": ""}
    cikis = Path(cikis) if cikis else o.klasor() / "kucuk_resimler" / "kullanici"
    cikis.mkdir(parents=True, exist_ok=True)
    hedef = cikis / (p.stem + "_1280x720.jpg")
    im = im.convert("RGB")
    im.thumbnail((1280, 720))
    tuval = Image.new("RGB", (1280, 720), (0, 0, 0))
    tuval.paste(im, ((1280 - im.width) // 2, (720 - im.height) // 2))
    for q in (92, 85, 75, 60):
        tuval.save(hedef, "JPEG", quality=q)
        if hedef.stat().st_size <= SINIR:
            return {"ok": True, "yol": str(hedef), "neden": ""}
    return {"ok": False, "yol": None, "neden": "Resim 2 MB altına indirilemedi."}
