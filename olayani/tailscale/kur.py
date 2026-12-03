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


def _indir_dogrula(s, url, hedef, bildir):
    """url'yi hedefe indirir, yanındaki .sha256 ile doğrular. Tutmazsa RuntimeError."""
    sha = s.get(url + ".sha256", timeout=20)
    sha.raise_for_status()
    beklenen = sha.text.split()[0].strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", beklenen):
        raise RuntimeError("sha256 dosyası geçersiz.")
    h = hashlib.sha256()
    with s.get(url, stream=True, timeout=(20, 60)) as r:
        r.raise_for_status()
        toplam, alinan = int(r.headers.get("Content-Length") or 0), 0
        with open(hedef, "wb") as f:
            for parca in r.iter_content(1 << 16):
                f.write(parca)
                h.update(parca)
                alinan += len(parca)
                if toplam:
                    bildir(5 + int(85 * alinan / toplam), "İndiriliyor")
    if h.hexdigest() != beklenen:
        raise RuntimeError("İndirilen dosyanın sha256 değeri tutmuyor; silindi.")


def _yonetici_calistir(dosya, arg):
    """Windows: tek bir yönetici onayı (UAC) penceresiyle çalıştırır ve bitmesini bekler. -> çıkış kodu."""
    import subprocess
    kod = ("$p = Start-Process -FilePath $env:OA_DOSYA -ArgumentList $env:OA_ARG -Verb RunAs -Wait -PassThru; exit $p.ExitCode")
    import os
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", kod], timeout=900,
                          env=dict(os.environ, OA_DOSYA=dosya, OA_ARG=arg), creationflags=sistem.alt_surec_bayraklari()).returncode


def _windows_kur(bildir, s, taban):
    """Resmi MSI'ı indirir, doğrular, kurar (Windows bir kez 'Evet' sorar). Olmazsa indirme sayfası bağlantısı döner."""
    hedef = klasor()
    hedef.mkdir(parents=True, exist_ok=True)
    msi = hedef / "tailscale-kurulum.msi"
    try:
        bildir(2, "Sürüm aranıyor")
        j = s.get(taban + "?mode=json", timeout=20).json()
        ad = (j.get("MSIs") or {}).get(_mimari() or "")
        if not ad or not re.fullmatch(r"tailscale-setup-[\w.]+-\w+\.msi", ad):
            raise RuntimeError("Bu bilgisayar için Tailscale kurucusu bulunamadı.")
        _indir_dogrula(s, taban + ad, msi, bildir)
        bildir(92, "Kuruluyor; Windows sorarsa 'Evet'e bas")
        kod = _yonetici_calistir("msiexec.exe", f'/i "{msi}" /passive /norestart')
        if kod not in (0, 3010) or not kurulu_mu():
            raise RuntimeError("kurulum onaylanmadı" if kod in (1, 1223, 1602) else f"kurulum kodu {kod}")
    except Exception as e:      # noqa
        return {"ok": False, "neden": f"Tailscale kurulamadı: {e}. Tekrar dene ya da açılan sayfadan elle kur.", "baglanti": WINDOWS_KURUCU, "yol": ""}
    finally:
        msi.unlink(missing_ok=True)
    bildir(100, "Hazır")
    return {"ok": True, "neden": "", "yol": ikili()}


def indir(ilerleme=None, oturum=None, taban=TABAN):
    """Linux: indir + doğrula + aç. -> {'ok','neden','yol'}. ilerleme(yuzde:int, metin:str). Windows: kurulu değilse resmi kurucu bağlantısı."""
    if sistem.WINDOWS:
        if kurulu_mu():
            return {"ok": True, "neden": "", "yol": ikili()}
        return _windows_kur(ilerleme or (lambda y, m: None), oturum or ag.oturum(), taban)
    bildir = ilerleme or (lambda y, m: None)
    s = oturum or ag.oturum()
    hedef = klasor()
    hedef.mkdir(parents=True, exist_ok=True)
    arsiv = hedef / "indirilen.tgz"
    try:
        bildir(2, "Sürüm aranıyor")
        ad, url = surum_bul(s, taban)
        _indir_dogrula(s, url, arsiv, bildir)
        bildir(92, "Açılıyor")
        guvenli_ac(arsiv, hedef)
    except Exception as e:      # noqa
        return {"ok": False, "neden": f"Tailscale indirilemedi: {e}", "yol": ""}
    finally:
        arsiv.unlink(missing_ok=True)
    bildir(100, "Hazır")
    return {"ok": True, "neden": "", "yol": str(hedef / "tailscale")}
