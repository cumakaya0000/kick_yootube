"""Otomatik kurulum: programın ihtiyaç duyduğu her parçayı denetler, eksikse kendiliğinden indirip kurar (Windows + Linux).

durum() -> [{'kod','ad','aciklama','tamam','tur'}]   (ağsız, hızlı)   tur: 'arac' (kendiliğinden) | 'sistem' (parola sorar) | 'model' (büyük, arka planda)
kur(kod, ilerleme=None) -> {'ok','neden'}            (bloklar; ilerleme(yuzde:int, metin:str))
Araçlar <veri>/araclar klasörüne iner; GitHub'ın verdiği sha256 tutmazsa kurulmaz. Sistem paketi yalnız kullanıcı düğmeye basıp parolasını yazınca kurulur."""
import ctypes.util
import logging
import os
import platform
import re
import shutil
import subprocess
import tarfile

from . import ag, sistem

log = logging.getLogger("kurulum")
BTBN = ("BtbN/FFmpeg-Builds", "tags/latest", r"ffmpeg-master-latest-linux{}-gpl\.tar\.xz")
CLOUDFLARED = ("cloudflare/cloudflared", "latest", r"cloudflared-linux-{}")
MODELLER = {"whisper": ("Konuşma tanıma modeli", ("whisper",)), "gemma": ("Yapay zekâ yorumcusu", ("llama_cpp", "gemma")),
            "gemma_gorsel": ("Görüntü anlama modeli", ("gemma_gorsel",))}


def klasor():
    return sistem.klasor_hazirla(sistem.veri_klasoru() / "araclar")


def _mimari():
    return {"x86_64": "amd64", "amd64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower(), "")


def _kutuphane(ad):
    return bool(ctypes.util.find_library(ad))


def _modul(ad):
    import importlib.util
    try:
        return importlib.util.find_spec(ad) is not None
    except (ImportError, ValueError):
        return False


def _os_kimlik():
    d = {}
    try:
        for s in open("/etc/os-release", encoding="utf-8"):
            if "=" in s:
                k, v = s.rstrip("\n").split("=", 1)
                d[k] = v.strip('"')
    except OSError:
        pass
    return f" {d.get('ID', '')} {d.get('ID_LIKE', '')} "


def sistem_paketi_komutu():
    """Eksik sistem kütüphaneleri için dağıtıma göre komut (liste, sudo'suz); bilinmiyorsa []."""
    k = _os_kimlik()
    if " arch " in k or " manjaro " in k or " endeavouros " in k:
        return ["pacman", "-S", "--needed", "--noconfirm", "mpv", "pango"]
    if " debian " in k or " ubuntu " in k:
        return ["apt-get", "install", "-y", "libmpv2", "libpango-1.0-0", "libpangoft2-1.0-0", "libegl1", "libxkbcommon-x11-0"]
    if " fedora " in k or " rhel " in k:
        return ["dnf", "install", "-y", "mpv-libs", "pango", "libxkbcommon-x11"]
    return []


def _sistem_tamam():
    if sistem.WINDOWS:
        return bool(sistem.libmpv_klasoru())
    return _kutuphane("mpv") and _kutuphane("pango-1.0")


def durum():
    from .analiz import modeller as M
    from .tailscale import kur as ts
    d = [{"kod": "ffmpeg", "ad": "Video aracı (ffmpeg)", "aciklama": "Kesitleri hazırlar.", "tamam": bool(sistem.arac_bul("ffmpeg") and sistem.arac_bul("ffprobe")), "tur": "arac"},
         {"kod": "ytdlp", "ad": "Yayın indirici (yt-dlp)", "aciklama": "Kesitin videosunu alır.", "tamam": bool(sistem.arac_bul("yt-dlp") or _modul("yt_dlp")), "tur": "arac"},
         {"kod": "tailscale", "ad": "Sabit adres programı (Tailscale)", "aciklama": "Kick'in chat'i sana ulaştırması için sabit, sınırsız adres.", "tamam": ts.kurulu_mu(), "tur": "arac"},
         {"kod": "cloudflared", "ad": "Yedek bağlantı (cloudflared)", "aciklama": "Sabit adres kurulana kadar kullanılır.", "tamam": bool(sistem.arac_bul("cloudflared")), "tur": "arac"},
         {"kod": "sistem", "ad": "Canlı önizleme ve PDF kütüphaneleri", "aciklama": "Canlı görüntü ve rapor için.", "tamam": _sistem_tamam(), "tur": "sistem"}]
    for kod, (ad, _o) in MODELLER.items():
        bayt = sum((b or 0) for _u, _h, b, _s in M.KAYNAKLAR[kod])
        d.append({"kod": kod, "ad": ad, "aciklama": f"~{bayt / 1e9:.1f} GB".replace(".", ","), "tamam": bool(M.yol(kod)), "tur": "model", "bayt": bayt})
    return d


def _github(depo, surum, desen, oturum):
    """-> (ad, adres, boyut, sha256): GitHub sürümündeki dosya. Özeti yoksa RuntimeError (doğrulanamayan dosya kurulmaz)."""
    r = oturum.get(f"https://api.github.com/repos/{depo}/releases/{surum}", timeout=20, headers={"User-Agent": "olayani"})
    r.raise_for_status()
    for a in r.json().get("assets") or []:
        if re.fullmatch(desen, a.get("name") or ""):
            oz = str(a.get("digest") or "")
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", oz):
                raise RuntimeError("dosyanın doğrulama özeti yok")
            return a["name"], a["browser_download_url"], a.get("size"), oz[7:]
    raise RuntimeError("indirilecek dosya bulunamadı")


def _indir(depo, surum, desen, oturum, bildir):
    from .analiz import modeller as M
    bildir(3, "Sürüm aranıyor")
    ad, url, boyut, sha = _github(depo, surum, desen, oturum)
    hedef = klasor() / (ad + ".indirilen")
    bildir(8, "İndiriliyor")
    M.indir(url, hedef, boyut, sha, hiz_bps=50 * 1024 * 1024, oturum=oturum, deneme=5, log=lambda m: bildir(40, "İnternet koptu, kaldığı yerden sürüyor"))
    M._isaret(hedef).unlink(missing_ok=True)
    bildir(90, "Kuruluyor")
    return hedef


def _cloudflared(oturum, bildir):
    p = _indir(CLOUDFLARED[0], CLOUDFLARED[1], CLOUDFLARED[2].format(_mimari()), oturum, bildir)
    p.chmod(0o755)
    os.replace(p, klasor() / "cloudflared")


def _ffmpeg(oturum, bildir):
    p = _indir(BTBN[0], BTBN[1], BTBN[2].format({"amd64": "64", "arm64": "arm64"}[_mimari()]), oturum, bildir)
    try:
        bulunan = set()
        with tarfile.open(p) as t:
            for m in t:
                ad = os.path.basename(m.name)
                if m.isfile() and ad in ("ffmpeg", "ffprobe") and m.name.endswith("/bin/" + ad):
                    gecici = klasor() / (ad + ".yeni")
                    with t.extractfile(m) as k, open(gecici, "wb") as f:
                        shutil.copyfileobj(k, f)
                    gecici.chmod(0o755)
                    os.replace(gecici, klasor() / ad)
                    bulunan.add(ad)
        if bulunan != {"ffmpeg", "ffprobe"}:
            raise RuntimeError("arşivde ffmpeg yok")
    finally:
        p.unlink(missing_ok=True)


def _sistem(bildir):
    komut = sistem_paketi_komutu()
    pk = shutil.which("pkexec")
    if not komut or not pk:
        return {"ok": False, "neden": "Bu dağıtım için kendiliğinden kurulamıyor. Paket yöneticinden mpv ve pango'yu kur."}
    bildir(20, "Parola penceresinde onay ver")
    r = subprocess.run([pk, *komut], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800, env=ag_ortami())
    if r.returncode in (126, 127):
        return {"ok": False, "neden": "Onay verilmedi. İstediğinde tekrar deneyebilirsin; program önizleme olmadan da çalışır."}
    return {"ok": r.returncode == 0, "neden": "" if r.returncode == 0 else "Paket kurulamadı: " + (r.stderr or r.stdout)[-160:].strip()}


def ag_ortami():
    from .analiz import modeller as M
    return M.pip_ortami()


def kur(kod, ilerleme=None, oturum=None):
    bildir = ilerleme or (lambda y, m: None)
    try:
        if kod == "sistem":
            if sistem.WINDOWS:
                return {"ok": False, "neden": "Kurulum dosyası eksik görünüyor; OlayAni-Kurulum dosyasını yeniden çalıştır."}
            r = _sistem(bildir)
        elif kod == "tailscale":
            from . import servis_kurulum
            r = servis_kurulum.tailscale_kur(bildir)
        elif kod in MODELLER:
            from .analiz import modeller as M
            bildir(2, "İndiriliyor; büyük dosya, arka planda sürer")
            M.hepsini_kur(log=lambda m: bildir(-1, str(m)[:90]), pip=kod == "whisper", ogeler=MODELLER[kod][1])
            r = {"ok": bool(M.yol(kod)), "neden": "" if M.yol(kod) else "Model indirilemedi; kaldığı yerden tekrar denenir."}
        elif sistem.WINDOWS:
            return {"ok": False, "neden": "Kurulum dosyası eksik görünüyor; OlayAni-Kurulum dosyasını yeniden çalıştır."}
        elif kod in ("ffmpeg", "cloudflared"):
            if not _mimari():
                raise RuntimeError("bu işlemci için hazır paket yok")
            (_ffmpeg if kod == "ffmpeg" else _cloudflared)(oturum or ag.oturum(), bildir)
            r = {"ok": True, "neden": ""}
        else:
            return {"ok": False, "neden": "Bu parça programla birlikte gelir; programı yeniden kur."}
    except Exception as e:       # noqa
        log.warning("otomatik kurulum %s: %s", kod, e)
        return {"ok": False, "neden": f"Kurulamadı ({type(e).__name__}: {str(e)[:120]}). İnterneti denetleyip tekrar dene."}
    if r.get("ok"):
        bildir(100, "Hazır")
    return r
