"""Atılmaya hazır videolar: <veri klasörü>/hazir/<YYYY-MM-DD>_<no>_<yayinci>/ = video.mp4 + kapak.jpg + baslik.txt + aciklama.txt + bilgi.json.
Olay klasöründeki dosyalar değişmez; video sabit bağ (olmazsa kopya) olarak konur. kaldir() yalnız hazir/ içini siler."""
import json
import os
import re
import shutil
import tempfile
import time
from pathlib import Path

from . import sistem, yayin_metni

AD_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{1,4}_[A-Za-z0-9_-]{1,40}$")
KAYNAK_VIDEO = "oto_edit.mp4"


def kok():
    p = sistem.veri_klasoru() / "hazir"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _ad_gecerli(ad):
    return isinstance(ad, str) and bool(AD_RE.match(ad))


def _klasor(ad):
    """Geçerli ad -> hazir/ altındaki klasör yolu; geçersiz ad ya da dışarı kaçan yol -> ValueError."""
    if not _ad_gecerli(ad):
        raise ValueError("Geçersiz kayıt adı.")
    k, ana = kok() / ad, kok().resolve()
    if k.resolve().parent != ana:
        raise ValueError("Yol hazir/ dışına çıkıyor.")
    return k


def _json(yol, varsayilan=None):
    try:
        return json.loads(Path(yol).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return varsayilan if varsayilan is not None else {}


def _yaz(yol, metin):
    yol = Path(yol)
    fd, g = tempfile.mkstemp(dir=str(yol.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(metin)
        os.replace(g, yol)
    finally:
        if os.path.exists(g):
            os.unlink(g)


def _olay_adi(klasor):
    """Olay klasöründen hazır kayıt adı: <YYYY-MM-DD>_<no>_<yayinci>."""
    k = Path(klasor)
    p = k.name.split("_")
    gun = k.parent.name
    if len(p) < 2 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", gun) or not p[0].isdigit() or not re.fullmatch(r"[a-z0-9_-]{1,40}", p[1]):
        raise ValueError("Olay klasörü adı beklenen biçimde değil.")
    return "%s_%d_%s" % (gun, int(p[0]), p[1])


def _sure(video):
    try:
        from .medya import arac
        return round(float(arac.ffprobe_json(video)["format"]["duration"]), 2)
    except Exception:       # noqa
        return 0.0


def _kapak_kaynagi(k):
    for ad in ("oto_edit_kapak.jpg", "kapak.jpg"):
        if (k / ad).is_file():
            return k / ad
    return None


def _kayit(ad):
    k = kok() / ad
    b = _json(k / "bilgi.json")
    v = k / "video.mp4"
    kapak = k / "kapak.jpg"
    kaynak = Path(b.get("olay_klasoru") or "") / KAYNAK_VIDEO
    try:
        guncel = (not b.get("olay_klasoru")) or not kaynak.is_file() or abs(kaynak.stat().st_mtime - float(b.get("kaynak_mtime") or 0)) < 1
    except OSError:
        guncel = True
    def metin(n):
        try:
            return (k / n).read_text(encoding="utf-8")
        except OSError:
            return ""
    return {"ad": ad, "yol": str(k), "video": str(v) if v.is_file() else "", "kapak": str(kapak) if kapak.is_file() else "",
            "baslik": metin("baslik.txt"), "aciklama": metin("aciklama.txt"), "yayinci": b.get("yayinci", ""), "sure_sn": b.get("sure_sn", 0.0),
            "boyut": v.stat().st_size if v.is_file() else 0, "olay_klasoru": b.get("olay_klasoru", ""), "yuklendi": bool(b.get("yuklendi")),
            "zaman": b.get("zaman", ""), "guncel": bool(guncel)}


def hazirla(klasor):
    """Olay klasöründeki oto_edit.mp4 + kapak + yayin_metni'yi hazir/ altına toplar (aynı olay yeniden hazırlanırsa güncellenir, "yuklendi" korunur).
    Başlık yoksa şablon başlık yazılır (LLM açılmaz). Video yoksa FileNotFoundError. -> liste() öğesi"""
    k = Path(klasor)
    kaynak = k / KAYNAK_VIDEO
    if not kaynak.is_file():
        raise FileNotFoundError("oto_edit.mp4 yok; önce videoyu hazırla.")
    ad = _olay_adi(k)
    hedef = _klasor(ad)
    hedef.mkdir(parents=True, exist_ok=True)
    eski = _json(hedef / "bilgi.json")
    if not yayin_metni.oku(k)["baslik"].strip():
        yayin_metni.uret(k, llm=False)
    m = yayin_metni.oku(k)
    v = hedef / "video.mp4"
    gecici = hedef / "video.gecici"
    gecici.unlink(missing_ok=True)
    try:
        os.link(kaynak, gecici)
    except OSError:
        shutil.copy2(kaynak, gecici)
    os.replace(gecici, v)
    gecici.unlink(missing_ok=True)      # ikisi aynı dosyanın bağıysa rename hiçbir şey yapmaz, geçici ad kalır
    kp = _kapak_kaynagi(k)
    if kp:
        shutil.copy2(kp, hedef / "kapak.jpg")
    _yaz(hedef / "baslik.txt", m["baslik"])
    _yaz(hedef / "aciklama.txt", yayin_metni.tam_aciklama(k))
    bilgi = {"olay_klasoru": str(k), "yayinci": ad.split("_", 2)[2], "tarih": ad.split("_")[0], "sure_sn": _sure(v), "kaynak_mtime": kaynak.stat().st_mtime,
             "yuklendi": bool(eski.get("yuklendi")), "zaman": time.strftime("%Y-%m-%dT%H:%M:%S"), "metin_kaynagi": m["kaynak"]}
    _yaz(hedef / "bilgi.json", json.dumps(bilgi, ensure_ascii=False, indent=1))
    return _kayit(ad)


def liste():
    """-> [{"ad","yol","video","kapak","baslik","aciklama","yayinci","sure_sn","boyut","olay_klasoru","yuklendi","zaman","guncel"}] yeniden eskiye."""
    out = []
    for d in kok().iterdir():
        if d.is_dir() and not d.is_symlink() and _ad_gecerli(d.name) and (d / "bilgi.json").is_file():
            out.append(_kayit(d.name))
    out.sort(key=lambda x: x["zaman"], reverse=True)
    return out


def metin_guncelle(ad, baslik, aciklama):
    """Hazır kaydın başlık ve (tam) açıklamasını değiştirir. -> güncel kayıt"""
    k = _klasor(ad)
    if not (k / "bilgi.json").is_file():
        raise FileNotFoundError("Kayıt yok.")
    _yaz(k / "baslik.txt", yayin_metni._temiz(baslik, True, 100))
    _yaz(k / "aciklama.txt", yayin_metni._temiz(aciklama, False, 5000))
    return _kayit(ad)


def yuklendi(ad, deger):
    """"Yüklendi" işaretini koyar/kaldırır. -> güncel kayıt"""
    k = _klasor(ad)
    b = _json(k / "bilgi.json")
    if not b:
        raise FileNotFoundError("Kayıt yok.")
    b["yuklendi"] = bool(deger)
    _yaz(k / "bilgi.json", json.dumps(b, ensure_ascii=False, indent=1))
    return _kayit(ad)


def kaldir(ad):
    """Hazır kaydı siler (yalnız hazir/ altı; geçersiz ad ya da yol kaçışı ValueError). Olay klasörüne dokunmaz. -> True (silindi) / False (yoktu)"""
    k = _klasor(ad)
    if k.is_symlink():
        k.unlink()
        return True
    if not k.is_dir():
        return False
    shutil.rmtree(k)
    return True
