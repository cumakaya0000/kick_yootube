"""Resmi statik paketi (pkgs.tailscale.com/stable) kullanıcı klasörüne indirir: sha256 doğrular, arşivi güvenli açar (yol kaçağı yok)."""
import hashlib
import logging
import platform
import re
import shutil
import tarfile
from pathlib import Path

from .. import ag, sistem

log = logging.getLogger("tailscale")
TABAN = "https://pkgs.tailscale.com/stable/"
WINDOWS_KURUCU = "https://tailscale.com/download/windows"
ISTENEN = ("tailscale", "tailscaled")


def klasor() -> Path:
    return sistem.veri_klasoru() / "data" / "araclar" / "tailscale"


def _mimari():
    m = platform.machine().lower()
    return {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(m)


def ikili(ad="tailscale"):
    """Kurulu ikili yolu ya da None. Linux: indirilen kopya (yoksa PATH). Windows: PATH / Program Files."""
    if sistem.WINDOWS:
        import os
        for p in (shutil.which("tailscale") or "", os.path.join(os.environ.get("ProgramFiles", ""), "Tailscale", "tailscale.exe")):
            if p and Path(p).is_file():
                return p
        return None
    p = klasor() / ad
    return str(p) if p.is_file() else shutil.which(ad)


def kurulu_mu():
    if sistem.WINDOWS:
        return bool(ikili())
    return bool(ikili("tailscale") and ikili("tailscaled"))


def surum_bul(oturum, taban=TABAN):
    """-> (dosya_adi, tarball_adresi). Önce ?mode=json, olmazsa sayfadaki bağlantı."""
    m = _mimari()
    if not m:
        raise RuntimeError("Bu işlemci için Tailscale paketi bilinmiyor.")
    try:
        j = oturum.get(taban + "?mode=json", timeout=20).json()
        ad = (j.get("Tarballs") or {}).get(m)
        if ad:
            return ad, taban + ad
    except Exception:       # noqa
        pass
    r = oturum.get(taban, timeout=20)
    r.raise_for_status()
    bulunan = re.findall(r"tailscale_[\d.]+_%s\.tgz" % m, r.text)
    if not bulunan:
        raise RuntimeError("Tailscale paketi bulunamadı.")
    return bulunan[0], taban + bulunan[0]


def guvenli_ac(arsiv, hedef):
    """Yalnız 'tailscale' ve 'tailscaled' dosyalarını hedef/<ad> olarak yazar. Mutlak yol, '..', link içeren üye -> RuntimeError."""
    hedef = Path(hedef)
    hedef.mkdir(parents=True, exist_ok=True)
    bulunan = set()
    with tarfile.open(arsiv) as t:
        for m in t.getmembers():
            parcalar = Path(m.name).parts
            if m.name.startswith(("/", "\\")) or ".." in parcalar or (len(m.name) > 1 and m.name[1] == ":"):
                raise RuntimeError("Arşiv güvenli değil (yol kaçağı).")
            if m.issym() or m.islnk() or m.isdev():
                raise RuntimeError("Arşiv güvenli değil (bağlantı/aygıt).")
        for m in t.getmembers():
            ad = Path(m.name).name
            if m.isfile() and ad in ISTENEN:
                veri = t.extractfile(m).read()
                (hedef / ad).write_bytes(veri)
                (hedef / ad).chmod(0o755)
                bulunan.add(ad)
    if bulunan != set(ISTENEN):
        raise RuntimeError("Arşivde tailscale/tailscaled bulunamadı.")


def indir(ilerleme=None, oturum=None, taban=TABAN):
    """Linux: indir + doğrula + aç. -> {'ok','neden','yol'}. ilerleme(yuzde:int, metin:str). Windows: kurulu değilse resmi kurucu bağlantısı."""
    if sistem.WINDOWS:
        if kurulu_mu():
            return {"ok": True, "neden": "", "yol": ikili()}
        return {"ok": False, "neden": "Tailscale kurulu değil. Resmi kurucuyu çalıştır (yönetici izni ister), sonra buraya dön.",
                "baglanti": WINDOWS_KURUCU, "yol": ""}
    bildir = ilerleme or (lambda y, m: None)
    s = oturum or ag.oturum()
    hedef = klasor()
    hedef.mkdir(parents=True, exist_ok=True)
    arsiv = hedef / "indirilen.tgz"
    try:
        bildir(2, "Sürüm aranıyor")
        ad, url = surum_bul(s, taban)
        sha = s.get(url + ".sha256", timeout=20)
        sha.raise_for_status()
        beklenen = sha.text.split()[0].strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64}", beklenen):
            raise RuntimeError("sha256 dosyası geçersiz.")
        h = hashlib.sha256()
        with s.get(url, stream=True, timeout=(20, 60)) as r:
            r.raise_for_status()
            toplam = int(r.headers.get("Content-Length") or 0)
            alinan = 0
            with open(arsiv, "wb") as f:
                for parca in r.iter_content(1 << 16):
                    f.write(parca)
                    h.update(parca)
                    alinan += len(parca)
                    if toplam:
                        bildir(5 + int(85 * alinan / toplam), "İndiriliyor")
        if h.hexdigest() != beklenen:
            raise RuntimeError("İndirilen dosyanın sha256 değeri tutmuyor; silindi.")
        bildir(92, "Açılıyor")
        guvenli_ac(arsiv, hedef)
    except Exception as e:      # noqa
        return {"ok": False, "neden": f"Tailscale indirilemedi: {e}", "yol": ""}
    finally:
        arsiv.unlink(missing_ok=True)
    bildir(100, "Hazır")
    return {"ok": True, "neden": "", "yol": str(hedef / "tailscale")}
