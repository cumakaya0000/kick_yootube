#!/usr/bin/env python3
"""Olay Anı'nı kullanıcı düzeyinde kurar (sudo YOK). Çalıştır: python kur.py [--otomatik-baslat | --onar | --kontrol]
  --onar: eksik pip paketlerini .venv'e kurar + sistem araçlarını kontrol eder; --kontrol: hiçbir şey kurmadan listeler
Geri almak için: python kaldir.py
Kurulanlar: hicolor simgeleri, uygulama menüsü girdisi, masaüstü kısayolu, (isteğe bağlı) oturum açılışında başlatma."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

PROJE = Path(__file__).resolve().parent
PAKET = PROJE / "paket"
# Bu betik yalnız Linux içindir (Windows kurulumu paket/windows/olayani.iss). Sanal ortamın Python yolu:
VENV_PY = PROJE / ".venv" / "bin" / "python"
SIMGE = PAKET / "simge"
BOYUTLAR = (16, 24, 32, 48, 64, 128, 256, 512)
VERI = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
YAPILANDIR = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
MENU = VERI / "applications/olay-ani.desktop"
OTOMATIK = YAPILANDIR / "autostart/olay-ani.desktop"
TEPSI_ARGUMANI = "--tepside"


def masaustu_klasoru():
    try:
        c = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True, timeout=10).stdout.strip()
        if c:
            return Path(c)
    except Exception:       # noqa
        pass
    return Path.home() / "Desktop"


def hedefler():
    """Kurulan/silinecek bütün dosyalar (kaldir.py de bunu kullanır)."""
    l = [VERI / f"icons/hicolor/{b}x{b}/apps/olay-ani.png" for b in BOYUTLAR]
    l += [VERI / "icons/hicolor/scalable/apps/olay-ani.svg", MENU, masaustu_klasoru() / "olay-ani.desktop", OTOMATIK]
    return l


def onbellek_yenile():
    komutlar = [["update-desktop-database", str(VERI / "applications")],
                ["gtk-update-icon-cache", "-f", "-t", str(VERI / "icons/hicolor")],
                ["xdg-desktop-menu", "forceupdate"],
                ["kbuildsycoca6", "--noincremental"]]
    for k in komutlar:
        if shutil.which(k[0]):
            r = subprocess.run(k, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            print(f"  önbellek: {k[0]} {'tamam' if r.returncode == 0 else '(uyarı, kodu %d)' % r.returncode}")


def exec_tirnak(arg):
    """.desktop Exec argümanı: çift tırnak içinde \\ \" $ ` kaçışı ve % -> %%."""
    a = str(arg).replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$").replace("`", "\\`").replace("%", "%%")
    return '"' + a + '"'


def desktop_metni(tepside=False):
    s = (PAKET / "olay-ani.desktop.sablon").read_text(encoding="utf-8")
    baslatici = Path.home() / ".local" / "bin" / "olayani"
    kurulu = not VENV_PY.exists() and (PROJE / "KURULU").exists() and baslatici.exists()       # kur.sh ile kurulmuş kopya
    exec_ = (exec_tirnak(baslatici) if kurulu else f"{exec_tirnak(VENV_PY)} {exec_tirnak(PROJE / 'uygulama.py')}") + (f" {TEPSI_ARGUMANI}" if tepside else "")
    s = s.replace("Exec=@PYTHON@ @UYGULAMA@", "Exec=" + exec_).replace("@PROJE@", str(PROJE))
    if tepside:
        s += "X-GNOME-Autostart-enabled=true\nX-KDE-autostart-after=panel\n"
    return s


def yaz(yol, metin, calistirilabilir=False):
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(metin, encoding="utf-8")
    yol.chmod(0o755 if calistirilabilir else 0o644)


# Sistem araçları: (komut, Arch paketi). Eksikse sudo ÇALIŞTIRILMAZ, sadece yönerge yazılır.
SISTEM_ARACLARI = (("ffmpeg", "ffmpeg"), ("ffprobe", "ffmpeg"), ("mpv", "mpv"))


def _paket_adi(satir):
    import re
    return re.split(r"[<>=!~;\[ ]", satir.strip(), maxsplit=1)[0].lower().replace("_", "-")


def pip_gerekenler():
    d = PROJE / "requirements.txt"
    if not d.exists():
        return []
    return [_paket_adi(l) for l in d.read_text(encoding="utf-8").splitlines() if l.strip() and not l.lstrip().startswith("#")]


def pip_eksikleri():
    """.venv'de kurulu olmayan requirements paketleri (ağsız, importlib.metadata ile)."""
    py = VENV_PY
    if not py.exists():
        return pip_gerekenler()
    kod = ("import importlib.metadata as m,sys\n"
           "for a in sys.argv[1:]:\n"
           "    try: m.version(a)\n"
           "    except Exception: print(a)")
    r = subprocess.run([str(py), "-c", kod, *pip_gerekenler()], capture_output=True, text=True, timeout=60)
    return r.stdout.split()


def libmpv_var_mi():
    return bool(shutil.which("mpv")) or any(Path(d, "libmpv.so.2").exists() or Path(d, "libmpv.so").exists()
                                             for d in ("/usr/lib", "/usr/lib64", "/usr/lib/x86_64-linux-gnu"))


def sistem_eksikleri():
    """[(komut, paket)] eksik sistem araçları."""
    e = [(k, p) for k, p in SISTEM_ARACLARI if not shutil.which(k)]
    if not libmpv_var_mi() and not any(k == "mpv" for k, _ in e):
        e.append(("libmpv", "mpv"))
    return e


def proxy_bul():
    """Config'teki proxy ayarı (olayani.ag), olmazsa HTTPS_PROXY/HTTP_PROXY ortamı; yoksa None."""
    try:
        sys.path.insert(0, str(PROJE))
        from olayani.ag import proxy_adresi
        p = proxy_adresi()
        if p:
            return p
    except Exception:       # noqa
        pass
    return next((os.environ[k] for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy") if os.environ.get(k)), None)


def onar(kontrol=False):
    """Eksik pip paketlerini kurar (kontrol=True: hiçbir şey kurmaz), sistem araçlarını kontrol eder."""
    py = VENV_PY
    pe = pip_eksikleri()
    print("pip paketleri:", ("EKSİK: " + ", ".join(pe)) if pe else "tamam")
    if pe and not kontrol:
        if not py.exists():
            print("  .venv yok; önce sanal ortamı kur: python -m venv .venv"); pe_kaldi = pe
        else:
            komut = [str(py), "-m", "pip", "install", "-U", "-r", str(PROJE / "requirements.txt")]
            px = proxy_bul()
            if px:
                komut += ["--proxy", px]
            r = subprocess.run(komut, check=False)
            pe_kaldi = pip_eksikleri() if r.returncode == 0 else pe
            print("  pip:", "tamam" if not pe_kaldi else "kurulamadı (ağ/proxy kontrol et): " + ", ".join(pe_kaldi))
        pe = pe_kaldi
    se = sistem_eksikleri()
    for k, p in se:
        print(f"Sistemde {k} yok. Kurmak için: sudo pacman -S {p}")
    if not se:
        print("sistem araçları (ffmpeg, ffprobe, mpv/libmpv): tamam")
    if not pe and not se:
        print("Her şey tamam.")
    return 1 if (pe or se) else 0


def main():
    if "--kontrol" in sys.argv:
        return onar(kontrol=True)
    if "--onar" in sys.argv:
        return onar()
    if not sys.platform.startswith("linux"):
        print("Bu betik Linux içindir."); return 1
    otomatik = "--otomatik-baslat" in sys.argv
    if not (VENV_PY).exists():
        print("Uyarı: python bulunamadı; önce sanal ortamı kur.")
    # 0) config.yaml yoksa kişisel olmayan varsayılandan üret (varsa dokunma)
    cfg, varsayilan = PROJE / "config.yaml", PAKET / "config.varsayilan.yaml"
    if not cfg.exists() and varsayilan.exists():
        shutil.copyfile(varsayilan, cfg)
        print("config.yaml varsayılandan üretildi:", cfg)
    # 1) simgeler
    for b in BOYUTLAR:
        h = VERI / f"icons/hicolor/{b}x{b}/apps/olay-ani.png"
        h.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SIMGE / f"olay-ani-{b}.png", h)
    sv = VERI / "icons/hicolor/scalable/apps/olay-ani.svg"
    sv.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(SIMGE / "olay-ani.svg", sv)
    print(f"Simgeler kuruldu ({len(BOYUTLAR)} PNG + SVG): {VERI}/icons/hicolor/")
    # 2) uygulama menüsü
    yaz(MENU, desktop_metni())
    print("Uygulama menüsü girdisi:", MENU)
    # 3) masaüstü kısayolu (KDE: çalıştırılabilir bit = güvenilir; GNOME/gio için trusted işareti de)
    kisa = masaustu_klasoru() / "olay-ani.desktop"
    if kisa.parent.is_dir():
        yaz(kisa, desktop_metni(), calistirilabilir=True)
        if shutil.which("gio"):
            subprocess.run(["gio", "set", str(kisa), "metadata::trusted", "true"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        print("Masaüstü kısayolu:", kisa)
    else:
        print("Masaüstü klasörü yok, kısayol atlandı:", kisa.parent)
    # 4) oturum açılışında başlatma (isteğe bağlı)
    if otomatik:
        yaz(OTOMATIK, desktop_metni(tepside=True))
        print(f"Oturum açılışında tepside başlatma açıldı: {OTOMATIK}")
    elif OTOMATIK.exists():
        OTOMATIK.unlink(); print("Oturum açılışında başlatma kapatıldı.")
    onbellek_yenile()
    print("Bitti. Uygulama menüsünde 'Olay Anı' diye aranabilir. Geri almak için: python kaldir.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
