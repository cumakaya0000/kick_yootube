"""Platform katmanı (Windows + Linux): yollar, dış araçlar, bildirim, anahtar deposu, CUDA, küçük işletim sistemi yardımcıları.

Diğer modüller işletim sistemine özel şeyleri (/home, notify-send, xdg-open, nice/ionice, fcntl, /proc) buradan almalı.
Bu dosya Qt'ye bağlı DEĞİL (Qt yalnız tepsi balonu için, varsa, tembel içe aktarılır).

Komut satırı:  python -m olayani.sistem [--bilgi | --gizli-tasi [--env-sil] | --duman]
"""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

log = logging.getLogger("olayani.sistem")

UYGULAMA = "OlayAni"
HIZMET = "olayani"                                  # keyring servis adı
WINDOWS = sys.platform.startswith("win")
LINUX = sys.platform.startswith("linux")
MAC = sys.platform == "darwin"
SISTEM = "windows" if WINDOWS else "linux" if LINUX else "mac" if MAC else sys.platform

KOD = Path(__file__).resolve().parent.parent        # kodun durduğu klasör (PyInstaller'da _internal/ ya da _MEIPASS)
KICK_ANAHTARLARI = ("KICK_CLIENT_ID", "KICK_CLIENT_SECRET")


# ---------------------------------------------------------------- kurulu / geliştirici modu
def paketli_mi() -> bool:
    """PyInstaller ile donmuş (Windows kurulum.exe) uygulama mı."""
    return bool(getattr(sys, "frozen", False))


def kurulu_mu() -> bool:
    """Kurulu mod: paketli exe, kur.sh ile kurulmuş kopya (OLAYANI_KURULU=1 ya da kod klasöründe KURULU işareti)."""
    return paketli_mi() or os.environ.get("OLAYANI_KURULU") == "1" or (KOD / "KURULU").exists()


def _linux_veri_koku() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "olayani"


def _windows_veri_koku() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / UYGULAMA


def kurulum_koku() -> Path:
    """Kurulu modda uygulamanın (araçlar, uygulama kopyası) bulunduğu klasör."""
    if paketli_mi():
        return Path(sys.executable).resolve().parent
    return _windows_veri_koku() if WINDOWS else _linux_veri_koku()


def veri_klasoru() -> Path:
    """Kullanıcı verisi (config.yaml, .env, data/, output/, logs/ BURADA yaşar = projedeki KOK).
    Öncelik: OLAYANI_KOK > kurulu mod (Linux ~/.local/share/olayani/veri, Windows %LOCALAPPDATA%\\OlayAni) > geliştirici (proje klasörü)."""
    e = os.environ.get("OLAYANI_KOK")
    if e:
        return Path(e).resolve()
    if kurulu_mu():
        return (_windows_veri_koku() if WINDOWS else _linux_veri_koku() / "veri")
    return KOD


def ayar_klasoru() -> Path:
    """config.yaml / .env / gizli.enc klasörü (şimdilik veri klasörüyle aynı; proje config.yaml'ı KOK'ta arıyor)."""
    return veri_klasoru()


def onbellek_klasoru() -> Path:
    if kurulu_mu() and LINUX and not os.environ.get("OLAYANI_KOK"):
        return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "olayani"
    return veri_klasoru() / "data" / "onbellek"


def log_klasoru() -> Path:
    return veri_klasoru() / "logs"


def klasor_hazirla(p: Path, ozel: bool = False) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    if ozel and not WINDOWS:
        try:
            p.chmod(0o700)
        except OSError:
            pass
    return p


# ---------------------------------------------------------------- dış araçlar
def arac_klasorleri() -> list[Path]:
    """Paketli araçların aranacağı klasörler (PATH'ten ÖNCE): <kurulum>/araclar, <veri>/araclar, <veri>/data/araclar, OLAYANI_ARACLAR."""
    adaylar = []
    for e in (os.environ.get("OLAYANI_ARACLAR") or "").split(os.pathsep):
        if e:
            adaylar.append(Path(e))
    if kurulu_mu():
        adaylar.append(kurulum_koku() / "araclar")
    adaylar += [veri_klasoru() / "araclar", veri_klasoru() / "data" / "araclar"]
    if paketli_mi():
        adaylar.append(Path(getattr(sys, "_MEIPASS", KOD)) / "araclar")
    gorulen, sonuc = set(), []
    for a in adaylar:
        if str(a) not in gorulen:
            gorulen.add(str(a)); sonuc.append(a)
    return sonuc


def arac_bul(ad: str) -> str | None:
    """ffmpeg/ffprobe/yt-dlp/mpv/streamlink/nvidia-smi: önce paketli klasörler, sonra PATH. Bulunamazsa None."""
    dosya = ad + (".exe" if WINDOWS and not ad.lower().endswith(".exe") else "")
    for k in arac_klasorleri():
        for yol in (k / dosya, k / ad / dosya):
            if yol.is_file():
                return str(yol)
    return shutil.which(ad)


def libmpv_klasoru() -> Path | None:
    """Windows'ta libmpv-2.dll'nin durduğu paketli klasör (yoksa None); Linux'ta sistem libmpv.so kullanılır."""
    if not WINDOWS:
        return None
    for k in arac_klasorleri():
        for d in (k, k / "mpv"):
            if (d / "libmpv-2.dll").is_file():
                return d
    return None


def yolu_hazirla() -> list[str]:
    """Paketli araç klasörlerini bu sürecin PATH'inin BAŞINA ekler (böylece mevcut `shutil.which("ffmpeg")` /
    subprocess(["ffmpeg"...]) çağrıları değişmeden paketli sürümü bulur) ve Windows'ta libmpv-2.dll klasörünü DLL
    aramasına ekler. Girişte bir kez çağır (paket/windows/girdi.py ve paket/linux/olayani sarmalayıcısı çağırır). Eklenenleri döner."""
    eklenen = []
    yol = os.environ.get("PATH", "")
    var = yol.split(os.pathsep)
    adaylar = [k for k in arac_klasorleri() if k.is_dir()]
    lm = libmpv_klasoru()
    if lm:
        adaylar.append(lm)
    for k in reversed(adaylar):
        if str(k) not in var:
            yol = str(k) + os.pathsep + yol; eklenen.append(str(k))
    os.environ["PATH"] = yol
    if lm and hasattr(os, "add_dll_directory"):
        try:
            os.add_dll_directory(str(lm))
        except OSError:
            pass
    return eklenen


def alt_surec_bayraklari() -> int:
    """Windows'ta alt süreç açılırken konsol penceresi çıkmasın (creationflags=...). Linux'ta 0."""
    return 0x08000000 if WINDOWS else 0            # CREATE_NO_WINDOW


def dusuk_oncelik_oneki(nice: int = 15) -> list[str]:
    """Alt süreç komutunun başına: Linux nice <nice> + ionice idle (varsa). Windows'ta [] (bayrak için dusuk_oncelik_bayragi)."""
    if WINDOWS:
        return []
    o = []
    if shutil.which("nice"):
        o += ["nice", "-n", str(nice)]
    if shutil.which("ionice"):
        o += ["ionice", "-c", "3"]
    return o


def agir_is_oneki(nice: int = 19) -> list[str]:
    """Belleği çok kullanan iş (yerel LLM, whisper analizi): düşük öncelik + bellek biterse çekirdek önce bunu kapatır."""
    o = ["choom", "-n", "800", "--"] if not WINDOWS and shutil.which("choom") else []
    return o + dusuk_oncelik_oneki(nice)


def bos_bellek_mb() -> int | None:
    """Kullanılabilir bellek (MB; Linux MemAvailable, Windows GlobalMemoryStatusEx). Ölçülemiyorsa None (o zaman hiçbir iş bekletilmez)."""
    if WINDOWS:
        try:
            import ctypes

            class _Durum(ctypes.Structure):
                _fields_ = [("uzunluk", ctypes.c_ulong), ("yuk", ctypes.c_ulong)] + [
                    (a, ctypes.c_ulonglong) for a in ("toplam", "bos", "sayfa_toplam", "sayfa_bos", "sanal_toplam", "sanal_bos", "ek")]
            d = _Durum()
            d.uzunluk = ctypes.sizeof(d)
            return int(d.bos // 1048576) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(d)) else None
        except (OSError, AttributeError):
            return None
    try:
        with open("/proc/meminfo") as f:
            for s in f:
                if s.startswith("MemAvailable:"):
                    return int(s.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def bellek_bekle(mb: int, azami_sn: float, iptal=None, aralik: float = 15.0) -> bool:
    """Boş bellek ≥ mb olana kadar (en çok azami_sn) bekler. True = yeterli; False = süre doldu / iptal."""
    bitis = time.time() + azami_sn
    while True:
        b = bos_bellek_mb()
        if b is None or b >= mb:
            return True
        if time.time() >= bitis or (iptal and iptal()):
            return False
        time.sleep(min(aralik, max(0.1, bitis - time.time())))


def bellek_bekcisi(mb: int, ne_yap, aralik: float = 2.0):
    """Arka plan iş parçacığı: boş bellek mb'nin altına inerse ne_yap() bir kez çağrılır."""
    def dongu():
        while True:
            b = bos_bellek_mb()
            if b is None:
                return
            if b < mb:
                return ne_yap()
            time.sleep(aralik)
    import threading
    t = threading.Thread(target=dongu, daemon=True, name="bellek-bekcisi")
    t.start()
    return t


def alt_surecler(pid: int) -> list[int]:
    """Doğrudan alt süreçlerin pid'leri (Linux /proc, Windows psutil)."""
    if not LINUX:
        try:
            return [c.pid for c in _psutil().Process(pid).children()]
        except Exception:       # noqa
            return []
    try:
        return [int(x) for t in os.listdir(f"/proc/{pid}/task") for x in
                Path(f"/proc/{pid}/task/{t}/children").read_text().split()]
    except (OSError, ValueError):
        return []


def dusuk_oncelik_bayragi() -> int:
    """Windows creationflags: BELOW_NORMAL + NO_WINDOW; Linux 0."""
    return (0x00004000 | 0x08000000) if WINDOWS else 0


def kendini_dusuk_oncelige_al(nice: int = 19) -> None:
    """Bu süreci düşük öncelikli yapar (hata sessiz)."""
    try:
        if WINDOWS:
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00004000)
        else:
            os.nice(max(0, nice - os.nice(0)))
            if shutil.which("ionice"):
                subprocess.run(["ionice", "-c3", "-p", str(os.getpid())], check=False, capture_output=True, timeout=5)
    except Exception as e:      # noqa
        log.debug("öncelik düşürülemedi: %s", e)


# ---------------------------------------------------------------- süreç / kilit / klasör açma
def surec_canli_mi(pid: int) -> bool:
    if not pid or pid < 0:
        return False
    if WINDOWS:
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))      # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            kod = ctypes.c_ulong()
            ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(kod))
            return bool(ok) and kod.value == 259                               # STILL_ACTIVE
        finally:
            ctypes.windll.kernel32.CloseHandle(h)
    if LINUX and os.path.isdir("/proc/self"):
        return os.path.exists(f"/proc/{int(pid)}")             # sinyal göndermeden (başka kodun os.kill'ine karışmaz)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def surec_sonlandir_sonuc(pid: int, zorla: bool = False) -> str:
    """Sonlandırma isteği gönderir. Dönüş: 'tamam' | 'yok' (süreç zaten yok) | 'izin' (izin verilmedi) | 'hata'."""
    try:
        if WINDOWS:
            r = subprocess.run(["taskkill", "/PID", str(pid), "/T"] + (["/F"] if zorla else []), capture_output=True,
                               creationflags=alt_surec_bayraklari(), timeout=15)
            if r.returncode == 0:
                return "tamam"
            return "hata" if surec_canli_mi(pid) else "yok"
        import signal
        os.kill(pid, signal.SIGKILL if zorla else signal.SIGTERM)
        return "tamam"
    except ProcessLookupError:
        return "yok"
    except PermissionError:
        return "izin"
    except Exception:       # noqa
        return "hata"


def surec_sonlandir(pid: int, zorla: bool = False) -> bool:
    """Linux: SIGTERM/SIGKILL; Windows: taskkill. Başarılı gönderim True."""
    try:
        if WINDOWS:
            r = subprocess.run(["taskkill", "/PID", str(pid), "/T"] + (["/F"] if zorla else []), capture_output=True,
                               creationflags=alt_surec_bayraklari(), timeout=15)
            return r.returncode == 0
        import signal
        os.kill(pid, signal.SIGKILL if zorla else signal.SIGTERM)
        return True
    except Exception:       # noqa
        return False


_KILIT_YERI = 0x3FFFFFFF


def dosya_kilitle(f, bekle: bool = True) -> bool:
    """Açık dosya nesnesine tüm süreçler arası dışlayıcı kilit (Linux fcntl.flock, Windows msvcrt.locking). bekle=False: alınamazsa False."""
    try:
        if WINDOWS:
            import msvcrt
            f.seek(_KILIT_YERI)                # dosyanın çok ötesi: Windows kilitli baytı başkasına okutmaz, içerik (pid) okunabilir kalsın
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK if bekle else msvcrt.LK_NBLCK, 1)
            f.seek(0)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | (0 if bekle else fcntl.LOCK_NB))
        return True
    except OSError:
        return False


def dosya_kilidi_birak(f) -> None:
    try:
        if WINDOWS:
            import msvcrt
            f.seek(_KILIT_YERI)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_UN)
    except OSError:
        pass


def klasoru_ac(yol) -> bool:
    """Klasörü/dosyayı dosya yöneticisinde açar (Linux xdg-open, Windows os.startfile, mac open)."""
    yol = str(yol)
    try:
        if WINDOWS:
            os.startfile(yol)                                                  # noqa
            return True
        komut = ["open" if MAC else "xdg-open", yol]
        if not shutil.which(komut[0]):
            return False
        subprocess.Popen(komut, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, start_new_session=True)
        return True
    except Exception as e:      # noqa
        log.warning("klasör açılamadı: %s", e)
        return False


# ---------------------------------------------------------------- süreç bilgisi / öncelik / yeni oturum (Linux: /proc, Windows: psutil ya da ctypes)
def _psutil():
    try:
        import psutil
        return psutil
    except ImportError:
        return None


def python_yolu(kok=None) -> str:
    """Alt süreçler için Python: kok/.venv içindekiyle aynı (varsa), yoksa çalışan yorumlayıcı."""
    kok = Path(kok or KOD)
    for a in (kok / ".venv" / "bin" / "python", kok / ".venv" / "Scripts" / "python.exe"):
        if a.exists():
            return str(a)
    return sys.executable


def venv_arac(ad: str, kok=None) -> str:
    """Sanal ortamdaki araç (ör. yt-dlp) yolu; yoksa arac_bul(ad); o da yoksa yalnız ad."""
    kok = Path(kok or KOD)
    for a in (kok / ".venv" / "bin" / ad, kok / ".venv" / "Scripts" / (ad + ".exe")):
        if a.exists():
            return str(a)
    return arac_bul(ad) or ad


_AYRI_GRUP = None


def ayri_grup_oneki() -> list[str]:
    """Uzun yaşayan servis komutunun başına: kendi systemd kullanıcı grubu (scope). Böylece başlatan konsol/arayüz bellek
    yetersizliğinden kapatılırsa servis onunla birlikte kapanmaz. Pid değişmez (exec). systemd yoksa []."""
    global _AYRI_GRUP
    if not LINUX or os.environ.get("PYTEST_CURRENT_TEST"):
        return []
    if _AYRI_GRUP is None:
        onek = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "-p", "OOMPolicy=continue", "--"]
        try:
            tamam = bool(shutil.which("systemd-run")) and subprocess.run(
                onek + ["true"], stdin=subprocess.DEVNULL, capture_output=True, timeout=5).returncode == 0
        except (OSError, subprocess.SubprocessError):
            tamam = False
        _AYRI_GRUP = onek if tamam else []
    return list(_AYRI_GRUP)


def yeni_oturum_ayari(dusuk: bool = False) -> dict:
    """subprocess.Popen'e **ile verilir: süreç üst sürecin ölümünden/Ctrl+C'sinden bağımsız, kendi oturumunda/grubunda başlar.
    dusuk=True: Windows'ta ayrıca BELOW_NORMAL öncelik (Linux'ta öncelik komut önekiyle: dusuk_oncelik_oneki)."""
    if WINDOWS:
        return {"creationflags": 0x00000200 | 0x08000000 | (0x00004000 if dusuk else 0)}   # NEW_PROCESS_GROUP | NO_WINDOW | BELOW_NORMAL
    return {"start_new_session": True}


def surec_grubunu_sonlandir(proc, zorla: bool = False) -> bool:
    """yeni_oturum_ayari() ile açılmış sürecin TÜM ağacını sonlandırır (Linux killpg, Windows taskkill /T)."""
    try:
        if WINDOWS:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T"] + (["/F"] if zorla else []), capture_output=True,
                           creationflags=alt_surec_bayraklari(), timeout=15)
        else:
            import signal
            os.killpg(proc.pid, signal.SIGKILL if zorla else signal.SIGTERM)
        return True
    except Exception:       # noqa
        return False


def sinyal_yenile_var_mi() -> bool:
    """SIGUSR1 benzeri 'yeniden aç' sinyali bu sistemde var mı (Windows'ta yok → bayrak dosyası kullanılır)."""
    import signal
    return hasattr(signal, "SIGUSR1")


def surec_yenile_sinyali(pid: int) -> bool:
    """Linux: SIGUSR1 gönderir. Windows: False (çağıran bayrak dosyası yazar)."""
    if not sinyal_yenile_var_mi():
        return False
    import signal
    os.kill(pid, signal.SIGUSR1)
    return True


def surec_pidleri() -> list[int]:
    """Çalışan süreçlerin pid listesi (Linux /proc, aksi halde psutil; yoksa [])."""
    if LINUX:
        try:
            return [int(d) for d in os.listdir("/proc") if d.isdigit()]
        except OSError:
            return []
    ps = _psutil()
    return list(ps.pids()) if ps else []


def surec_komut(pid) -> list[str]:
    """Sürecin komut satırı argümanları ([] = okunamadı)."""
    if LINUX:
        try:
            return [a for a in Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="ignore").split("\0") if a]
        except OSError:
            return []
    ps = _psutil()
    try:
        return list(ps.Process(int(pid)).cmdline()) if ps else []
    except Exception:       # noqa
        return []


def surec_ortam(pid) -> dict:
    """Sürecin ortam değişkenleri ({} = okunamadı)."""
    if LINUX:
        try:
            out = {}
            for e in Path(f"/proc/{pid}/environ").read_bytes().split(b"\0"):
                if b"=" in e:
                    k, _, v = e.partition(b"=")
                    out[k.decode(errors="ignore")] = v.decode(errors="ignore")
            return out
        except OSError:
            return {}
    ps = _psutil()
    try:
        return dict(ps.Process(int(pid)).environ()) if ps else {}
    except Exception:       # noqa
        return {}


def surec_baslangic(pid) -> float | None:
    """Sürecin başlama zamanı (epoch sn) ya da None."""
    if LINUX:
        try:
            alanlar = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
            btime = next(int(s.split()[1]) for s in Path("/proc/stat").read_text().splitlines() if s.startswith("btime"))
            return btime + int(alanlar[19]) / os.sysconf("SC_CLK_TCK")
        except (OSError, ValueError, IndexError, StopIteration):
            return None
    ps = _psutil()
    try:
        return float(ps.Process(int(pid)).create_time()) if ps else None
    except Exception:       # noqa
        return None


def surec_rss_mb(pid="self", cocuklarla: bool = False, tepe: bool = False) -> float:
    """Süreç RSS'i (MB; 0 = okunamadı). cocuklarla=True: doğrudan çocuklar dahil. tepe=True: yaşam boyu tepe (Linux VmHWM)."""
    p = os.getpid() if pid in (None, "self") else int(pid)
    if LINUX:
        anahtar = "VmHWM:" if tepe else "VmRSS:"
        toplam = 0.0
        adaylar = [p]
        if cocuklarla:
            for d in surec_pidleri():
                try:
                    st = Path(f"/proc/{d}/stat").read_text().rsplit(")", 1)[1].split()
                    if d != p and int(st[1]) == p:
                        adaylar.append(d)
                except (OSError, IndexError, ValueError):
                    continue
        for d in adaylar:
            try:
                with open(f"/proc/{d}/status") as f:
                    for satir in f:
                        if satir.startswith(anahtar):
                            toplam += int(satir.split()[1]) / 1024.0
                            break
            except (OSError, ValueError, IndexError):
                continue
        return toplam
    ps = _psutil()
    if ps:
        try:
            pr = ps.Process(p)
            return sum(x.memory_info().rss for x in [pr] + (pr.children() if cocuklarla else [])) / 1048576
        except Exception:       # noqa
            return 0.0
    if WINDOWS:
        try:
            import ctypes
            from ctypes import wintypes

            class _PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t), ("a", ctypes.c_size_t), ("b", ctypes.c_size_t),
                            ("c", ctypes.c_size_t), ("d", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            k32, ps32 = ctypes.windll.kernel32, ctypes.windll.psapi
            k32.OpenProcess.restype = wintypes.HANDLE
            h = k32.OpenProcess(0x1000 | 0x0010, False, p)          # QUERY_LIMITED_INFORMATION | VM_READ
            if not h:
                return 0.0
            try:
                m = _PMC()
                m.cb = ctypes.sizeof(m)
                if not ps32.GetProcessMemoryInfo(h, ctypes.byref(m), m.cb):
                    return 0.0
                return (m.PeakWorkingSetSize if tepe else m.WorkingSetSize) / 1048576
            finally:
                k32.CloseHandle(h)
        except Exception:       # noqa
            return 0.0
    return 0.0


def surec_dusur(nice: int = 10, disk: bool = True) -> int:
    """Bu SÜREÇ düşük öncelikli (Linux nice + disk idle; Windows BELOW_NORMAL). -> uygulanan nice (Windows'ta 0)."""
    if WINDOWS:
        kendini_dusuk_oncelige_al()
        return 0
    try:
        os.nice(max(0, nice - os.nice(0)))
    except OSError:
        pass
    if disk:
        _disk_bosta(0)
    return os.nice(0)


def is_parcacigi_dusur(nice: int = 10) -> bool:
    """Yalnız ÇAĞIRAN iş parçacığı düşük öncelikli (Linux; Windows'ta THREAD_PRIORITY_BELOW_NORMAL)."""
    try:
        if WINDOWS:
            import ctypes
            k = ctypes.windll.kernel32
            return bool(k.SetThreadPriority(k.GetCurrentThread(), -1))
        import threading
        tid = threading.get_native_id()
        os.setpriority(os.PRIO_PROCESS, tid, nice)
        _disk_bosta(tid)
        return True
    except (OSError, AttributeError):
        return False


def _disk_bosta(tid: int = 0) -> bool:
    """Linux ioprio_set(IDLE) — ionice programı gerekmez. Başka sistemde False."""
    if not LINUX:
        return False
    try:
        import ctypes
        sc = {"x86_64": 251, "aarch64": 30, "i686": 289}.get(os.uname().machine, 251)
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.syscall(sc, 1, tid, 3 << 13) == 0
    except Exception:       # noqa
        return False


# ---------------------------------------------------------------- bildirim
_tepsi = None            # arayüzün kaydettiği QSystemTrayIcon (Qt süreci)
_aktarici = None


def tepsi_kaydet(tepsi) -> None:
    """Arayüz, QSystemTrayIcon'unu bir kez buraya verir; Windows'ta (ve notify-send yoksa Linux'ta) bildirimler tepsi balonu olur.
    Her iş parçacığından güvenle çağrılabilir (Qt sinyaliyle ana iş parçacığına aktarılır)."""
    global _tepsi, _aktarici
    _tepsi = tepsi
    try:
        from PySide6.QtCore import QObject, Qt, Signal
        from PySide6.QtWidgets import QSystemTrayIcon

        class _Aktarici(QObject):
            ileti = Signal(str, str, bool)

        _aktarici = _Aktarici(tepsi)
        _aktarici.ileti.connect(
            lambda b, m, acil: tepsi.showMessage(b, m, QSystemTrayIcon.MessageIcon.Warning if acil else QSystemTrayIcon.MessageIcon.Information, 15000),
            Qt.ConnectionType.QueuedConnection)
    except Exception as e:      # noqa
        log.warning("tepsi bildirimi kurulamadı: %s", e)
        _aktarici = None


def bildirim_kapali() -> bool:
    """Testler gerçek masaüstüne bildirim yollamasın (pytest içinde ya da OLAYANI_BILDIRIM_YOK ile)."""
    return bool(os.environ.get("OLAYANI_BILDIRIM_YOK"))


def bildir(baslik: str, metin: str = "", acil: bool = False) -> bool:
    """Masaüstü bildirimi. Linux: notify-send; Windows: kayıtlı Qt tepsi balonu, yoksa PowerShell balon ipucu; hiçbiri olmazsa log.
    Asla hata fırlatmaz; gösterildi sanılıyorsa True."""
    if bildirim_kapali():
        return False
    try:
        if _aktarici is not None and (WINDOWS or not shutil.which("notify-send")):
            _aktarici.ileti.emit(str(baslik), str(metin), bool(acil))
            return True
        if LINUX or MAC:
            ns = shutil.which("notify-send")
            if ns:
                subprocess.run([ns, "-a", "Olay Anı", "-u", "critical" if acil else "normal", "--", baslik, metin], timeout=5, check=False)
                return True
        elif WINDOWS:
            return _windows_balon(baslik, metin)
    except Exception as e:      # noqa
        log.debug("bildirim hatası: %s", e)
    log.info("bildirim (gösterilemedi): %s | %s", baslik, metin)
    return False


def bildir_eylemli(baslik: str, metin: str = "", acil: bool = False, eylem: str = "Aç", bekle: int = 60) -> bool:
    """Eylem düğmeli bildirim (Linux notify-send -A). Düğmeye basılırsa True (bloklar, en çok `bekle` sn → iş parçacığında çağır).
    Windows/araç yoksa düz bildirim gösterilir ve False döner."""
    if bildirim_kapali():
        return False
    ns = shutil.which("notify-send") if not WINDOWS else None
    if not ns:
        bildir(baslik, metin, acil)
        return False
    try:
        r = subprocess.run([ns, "-a", "Olay Anı", "-u", "critical" if acil else "normal", "-t", "15000", "-A", f"ac={eylem}",
                            "--", baslik, metin], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=bekle)
        return r.stdout.strip() == "ac"
    except Exception:       # noqa
        return False


def _windows_balon(baslik: str, metin: str) -> bool:
    ps = shutil.which("powershell") or shutil.which("pwsh")
    if not ps:
        return False
    t = lambda s: str(s).replace("'", "''")[:200]
    kod = ("Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing;"
           "$n=New-Object System.Windows.Forms.NotifyIcon; $n.Icon=[System.Drawing.SystemIcons]::Information; $n.Visible=$true;"
           f"$n.ShowBalloonTip(10000,'{t(baslik)}','{t(metin)}',[System.Windows.Forms.ToolTipIcon]::None); Start-Sleep -Seconds 11; $n.Dispose()")
    subprocess.Popen([ps, "-NoProfile", "-WindowStyle", "Hidden", "-Command", kod], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=alt_surec_bayraklari())
    return True


# ---------------------------------------------------------------- anahtar deposu (keyring + güvenli yedek)
def _yedek_dosya() -> Path:
    return ayar_klasoru() / "gizli.enc"


def _fernet():
    """Yedek dosyanın anahtarı: makine kimliği + kullanıcı + dosyadaki rastgele tuzdan scrypt. SINIRLI koruma: aynı kullanıcı
    hesabındaki bir süreci engellemez; dosya başka makineye/yedeğe kopyalanınca ya da kazara okununca düz metin sızmaz."""
    import base64
    import hashlib
    from cryptography.fernet import Fernet
    mid = ""
    for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            mid = Path(p).read_text().strip(); break
        except OSError:
            pass
    if not mid:
        mid = os.environ.get("COMPUTERNAME", "") + os.environ.get("USERDOMAIN", "")
    kimlik = f"{mid}|{os.environ.get('USER') or os.environ.get('USERNAME') or ''}|{getattr(os, 'getuid', lambda: 0)()}"
    tuz_yolu = _yedek_dosya().with_suffix(".tuz")
    if tuz_yolu.exists():
        tuz = tuz_yolu.read_bytes()
    else:
        tuz = os.urandom(16)
        klasor_hazirla(tuz_yolu.parent)
        tuz_yolu.write_bytes(tuz)
        if not WINDOWS:
            tuz_yolu.chmod(0o600)
    anahtar = hashlib.scrypt(kimlik.encode(), salt=tuz, n=2 ** 14, r=8, p=1, dklen=32)
    return Fernet(base64.urlsafe_b64encode(anahtar))


def _yedek_oku() -> dict:
    d = _yedek_dosya()
    if not d.exists():
        return {}
    try:
        return json.loads(_fernet().decrypt(d.read_bytes()).decode())
    except Exception as e:      # noqa
        log.warning("gizli.enc okunamadı (%s)", type(e).__name__)
        return {}


def _yedek_yaz(sozluk: dict) -> None:
    d = _yedek_dosya()
    klasor_hazirla(d.parent)
    tmp = d.with_suffix(".tmp")
    tmp.write_bytes(_fernet().encrypt(json.dumps(sozluk).encode()))
    if not WINDOWS:
        tmp.chmod(0o600)
    os.replace(tmp, d)


def _keyring():
    """Gerçek (kullanılabilir) bir anahtar deposu varsa keyring modülü, yoksa None (Linux'ta Secret Service/KWallet yoksa)."""
    if os.environ.get("OLAYANI_GIZLI_DEPO") == "dosya":
        return None
    try:
        import keyring
        from keyring.backends import fail
        k = keyring.get_keyring()
        if isinstance(k, fail.Keyring) or "ChainerBackend" in type(k).__name__ and not getattr(k, "backends", None):
            return None
        return keyring
    except Exception:       # noqa
        return None


def anahtar_deposu_adi() -> str:
    """Arayüzde göstermek için: 'Windows Kimlik Bilgisi Yöneticisi' / 'Sistem anahtar deposu (…)' / 'Şifreli dosya (gizli.enc)'."""
    k = _keyring()
    if k is None:
        return "Şifreli dosya (gizli.enc, yalnız bu kullanıcı)"
    ad = type(k.get_keyring()).__module__.rsplit('.', 1)[-1]
    return "Windows Kimlik Bilgisi Yöneticisi" if WINDOWS else f"Sistem anahtar deposu ({ad})"


def gizli_yaz(ad: str, deger: str) -> str:
    """Gizli değeri saklar; hangi depoya yazıldığını döner ('keyring' | 'dosya')."""
    k = _keyring()
    if k is not None:
        try:
            k.set_password(HIZMET, ad, deger)
            return "keyring"
        except Exception as e:      # noqa
            log.warning("keyring yazılamadı (%s) → şifreli dosya", type(e).__name__)
    s = _yedek_oku(); s[ad] = deger; _yedek_yaz(s)
    return "dosya"


def gizli_oku(ad: str) -> str | None:
    k = _keyring()
    if k is not None:
        try:
            v = k.get_password(HIZMET, ad)
            if v:
                return v
        except Exception as e:      # noqa
            log.debug("keyring okunamadı (%s)", type(e).__name__)
    return _yedek_oku().get(ad) or None


def gizli_sil(ad: str) -> None:
    k = _keyring()
    if k is not None:
        try:
            k.delete_password(HIZMET, ad)
        except Exception:       # noqa
            pass
    s = _yedek_oku()
    if ad in s:
        del s[ad]; _yedek_yaz(s)


def _env_oku(yol: Path) -> dict:
    d = {}
    try:
        for satir in yol.read_text(encoding="utf-8").splitlines():
            satir = satir.strip()
            if satir and not satir.startswith("#") and "=" in satir:
                a, _, v = satir.partition("=")
                d[a.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return d


def kick_kimligi() -> tuple[str | None, str | None]:
    """(KICK_CLIENT_ID, KICK_CLIENT_SECRET): önce ortam değişkeni, sonra anahtar deposu, en son .env (geriye uyum)."""
    env = _env_oku(ayar_klasoru() / ".env")
    sonuc = []
    for a in KICK_ANAHTARLARI:
        sonuc.append(os.environ.get(a) or gizli_oku(a) or env.get(a) or None)
    return sonuc[0], sonuc[1]


def env_den_keyringe_tasi(env_yolu=None, env_den_sil: bool = False) -> dict:
    """.env'deki Kick anahtarlarını anahtar deposuna KOPYALAR (isteğe bağlı). .env varsayılan olarak SİLİNMEZ/DEĞİŞTİRİLMEZ;
    env_den_sil=True ise yalnız başarıyla yazılıp geri okunan anahtarların satırları .env'den çıkarılır (yedeği .env.bak).
    Dönen: {'tasinan': [...], 'depo': 'keyring'|'dosya'|None, 'atlanan': [...]}"""
    yol = Path(env_yolu) if env_yolu else ayar_klasoru() / ".env"
    env = _env_oku(yol)
    sonuc = {"tasinan": [], "atlanan": [], "depo": None}
    for a in KICK_ANAHTARLARI:
        v = env.get(a)
        if not v:
            sonuc["atlanan"].append(a); continue
        sonuc["depo"] = gizli_yaz(a, v)
        if gizli_oku(a) == v:
            sonuc["tasinan"].append(a)
        else:
            sonuc["atlanan"].append(a)
    if env_den_sil and sonuc["tasinan"]:
        shutil.copy2(yol, str(yol) + ".bak")
        kalan = [s for s in yol.read_text(encoding="utf-8").splitlines()
                 if s.split("=", 1)[0].strip() not in sonuc["tasinan"]]
        yol.write_text("\n".join(kalan) + ("\n" if kalan else ""), encoding="utf-8")
    return sonuc


# ---------------------------------------------------------------- CUDA
_cuda_onbellek: dict | None = None


def cuda_bilgi(yenile: bool = False) -> dict:
    """{'var': bool, 'yontem': 'ctranslate2'|'nvidia-smi'|None, 'gpu': 'ad' | None, 'adet': int}. Ağsız, hızlı; sonuç önbelleğe alınır."""
    global _cuda_onbellek
    if _cuda_onbellek is not None and not yenile:
        return _cuda_onbellek
    b = {"var": False, "yontem": None, "gpu": None, "adet": 0}
    if os.environ.get("OLAYANI_CUDA") in ("0", "1"):                       # elle zorlama (test / sorun giderme)
        b.update(var=os.environ["OLAYANI_CUDA"] == "1", yontem="ortam", adet=int(os.environ["OLAYANI_CUDA"]))
        _cuda_onbellek = b
        return b
    smi = arac_bul("nvidia-smi")
    if smi:
        try:
            r = subprocess.run([smi, "--query-gpu=name", "--format=csv,noheader"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8,
                               creationflags=alt_surec_bayraklari())
            adlar = [s.strip() for s in r.stdout.splitlines() if s.strip()]
            if r.returncode == 0 and adlar:
                b.update(gpu=adlar[0], adet=len(adlar), yontem="nvidia-smi")
        except Exception:       # noqa
            pass
    if b["adet"]:
        try:                                                                   # sürücü var; ctranslate2 CUDA'yı gerçekten görüyor mu
            import ctranslate2
            b["var"] = ctranslate2.get_cuda_device_count() > 0
            b["yontem"] = "ctranslate2"
        except Exception:       # noqa
            b["var"] = True                                                    # ctranslate2 yok/başarısız: sürücü yeter (llama.cpp için)
    _cuda_onbellek = b
    return b


def cuda_var_mi() -> bool:
    return bool(cuda_bilgi()["var"])


# ---------------------------------------------------------------- bilgi / duman
def bilgi() -> dict:
    return {"sistem": SISTEM, "python": sys.version.split()[0], "paketli": paketli_mi(), "kurulu": kurulu_mu(),
            "kod": str(KOD), "veri": str(veri_klasoru()), "onbellek": str(onbellek_klasoru()), "log": str(log_klasoru()),
            "arac_klasorleri": [str(k) for k in arac_klasorleri()],
            "araclar": {a: arac_bul(a) for a in ("ffmpeg", "ffprobe", "yt-dlp", "mpv", "streamlink")},
            "anahtar_deposu": anahtar_deposu_adi(), "cuda": cuda_bilgi()["var"]}


def surum() -> str:
    for p in (KOD / "SURUM", KOD / "paket" / "SURUM"):
        try:
            return p.read_text(encoding="utf-8").strip()
        except OSError:
            pass
    return "0.0.0-gelistirme"


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if "--surum" in a:
        print(surum()); return 0
    if "--gizli-tasi" in a:
        print(json.dumps(env_den_keyringe_tasi(env_den_sil="--env-sil" in a), ensure_ascii=False)); return 0
    if "--duman" in a:
        b = bilgi(); b["surum"] = surum()
        print(json.dumps(b, ensure_ascii=False, indent=1)); return 0
    print(json.dumps(bilgi(), ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
