"""Interactive Windows setup. Does not elevate, bypass policy, or suppress publisher prompts."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV = ROOT / ".venv"
PYTHON = VENV / "Scripts" / "python.exe"
PYTHONW = VENV / "Scripts" / "pythonw.exe"
WINGET_PACKAGES = {
    "ffmpeg": ("Gyan.FFmpeg", "FFmpeg/ffprobe video tools"),
    "cloudflared": ("Cloudflare.cloudflared", "Cloudflare tunnel client"),
    "mpv": ("mpv.net", "mpv/libmpv playback runtime"),
}


def ask(prompt: str) -> bool:
    while True:
        answer = input(f"{prompt} [E/H]: ").strip().casefold()
        if answer in {"e", "evet", "y", "yes"}:
            return True
        if answer in {"h", "hayir", "hayır", "n", "no"}:
            return False
        print("Lütfen E veya H yazın.")


def run(args: list[str], *, check: bool = True) -> int:
    print("\n> " + subprocess.list2cmdline(args))
    result = subprocess.run(args, cwd=ROOT, check=False)
    if check and result.returncode:
        raise RuntimeError(f"Komut başarısız oldu (kod {result.returncode}).")
    return result.returncode


def command_exists(name: str) -> bool:
    return shutil.which(name) is not None


def refresh_user_path() -> None:
    """Add standard WinGet links for this process only; do not edit system settings."""
    links = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links"
    if links.is_dir() and str(links) not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = str(links) + os.pathsep + os.environ.get("PATH", "")
    cloudflare_dirs = [
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "cloudflared",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "cloudflared",
    ]
    for directory in cloudflare_dirs:
        if directory.is_dir():
            os.environ["PATH"] = str(directory) + os.pathsep + os.environ.get("PATH", "")


def copy_mpv_runtime() -> None:
    """Copy libmpv from an mpv.net install to the ignored local runtime folder."""
    roots = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "mpv.net",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "mpv.net",
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "mpv.net",
    ]
    dll = None
    for root in roots:
        if root.is_dir():
            dll = next(root.rglob("libmpv-2.dll"), None) or next(root.rglob("mpv-2.dll"), None)
            if dll:
                break
    if dll:
        target = ROOT / "paket" / "mpv-dev"
        target.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dll, target / "libmpv-2.dll")


def ensure_external_tools() -> None:
    refresh_user_path()
    missing = []
    if not command_exists("ffmpeg") or not command_exists("ffprobe"):
        missing.append("ffmpeg")
    if not command_exists("cloudflared") and not (ROOT / "paket" / "cloudflared.exe").is_file():
        missing.append("cloudflared")
    mpv_dll = ROOT / "paket" / "mpv-dev" / "libmpv-2.dll"
    if not mpv_dll.is_file():
        missing.append("mpv")
    if not missing:
        return

    print("\nEksik medya/ağ araçları:")
    for key in missing:
        package, description = WINGET_PACKAGES[key]
        print(f"  - {description} ({package})")
    print("WinGet yayıncı bilgilerini ve gerekiyorsa Windows UAC onayını kendisi gösterecek.")
    if not command_exists("winget"):
        print("winget bulunamadığı için bu araçları kuramadım. README'deki resmi yayıncı bağlantılarını kullanın.")
        raise RuntimeError("Gerekli medya/ağ araçları eksik ve winget kullanılamıyor.")
    if not ask("Eksik araçları winget üzerinden indirme/kurma işlemlerini başlatayım mı?"):
        raise RuntimeError("Harici araç kurulumuna izin verilmedi.")

    for key in missing:
        package, _ = WINGET_PACKAGES[key]
        code = run(["winget", "install", "--id", package, "--exact", "--interactive"], check=False)
        if code:
            raise RuntimeError(f"{package} kurulamadı. Windows/WinGet uyarısını inceleyin; güvenlik denetimini atlamadım.")
        refresh_user_path()
        if key == "mpv":
            copy_mpv_runtime()
        elif key == "cloudflared":
            copy_cloudflared_runtime()

    refresh_user_path()
    missing_commands = [x for x in ("ffmpeg", "ffprobe") if not command_exists(x)]
    if missing_commands:
        raise RuntimeError("Kurulumdan sonra komut bulunamadı: " + ", ".join(missing_commands))
    if not (mpv_dll.is_file() or (ROOT / "paket" / "mpv-dev" / "mpv-2.dll").is_file()):
        raise RuntimeError("mpv.net kuruldu ancak libmpv DLL'i bulunamadı; README'deki mpv yönergesine bakın.")
    if not command_exists("cloudflared") and not (ROOT / "paket" / "cloudflared.exe").is_file():
        raise RuntimeError("cloudflared kuruldu ancak komut bulunamadı.")


def copy_cloudflared_runtime() -> None:
    """Stage the publisher-installed executable in the ignored local fallback location."""
    executable = shutil.which("cloudflared")
    if not executable:
        for directory in (
            Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "cloudflared",
            Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "cloudflared",
        ):
            candidate = directory / "cloudflared.exe"
            if candidate.is_file():
                executable = str(candidate)
                break
    if executable:
        target = ROOT / "paket" / "cloudflared.exe"
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(executable, target)


def create_local_config() -> None:
    for name, source in (("config.yaml", "config.example.yaml"), (".env", ".env.example")):
        target = ROOT / name
        if not target.exists():
            shutil.copy2(ROOT / source, target)
            print(f"Yerel başlangıç dosyası oluşturuldu: {name}")


def main() -> int:
    if os.name != "nt" or sys.maxsize <= 2**32:
        print("Bu tek tık Windows kurucusu 64-bit Windows içindir.")
        return 1
    if sys.version_info[:2] != (3, 12):
        print(f"Python 3.12 gerekli; şu an {sys.version.split()[0]} çalışıyor.")
        return 1

    print("Olay Anı Windows kurulumu")
    print("Kurulum; Python sanal ortamı, kitaplıklar ve eksik medya/tünel araçları için indirme yapabilir.")
    print("Yönetici olarak çalışmaz; Windows yayıncı, SmartScreen ve UAC onayları atlatılmaz.")
    if not ask("Kuruluma ve gerekli dosyaları indirmeye izin veriyor musunuz?"):
        print("Kurulum iptal edildi; sistem ayarları değiştirilmedi.")
        return 1

    try:
        if not PYTHON.exists():
            print("\nProje için izole Python ortamı oluşturuluyor…")
            venv.EnvBuilder(with_pip=True).create(VENV)
        run([str(PYTHON), "-m", "pip", "install", "--upgrade", "pip"])
        run([str(PYTHON), "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")])
        ensure_external_tools()
        create_local_config()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"\nKurulum tamamlanmadı: {error}")
        return 1

    print("\nKurulum tamamlandı. Uygulama şimdi açılıyor.")
    subprocess.Popen([str(PYTHONW), str(ROOT / "uygulama.py")], cwd=ROOT,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
