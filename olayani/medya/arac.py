"""ffmpeg/ffprobe yardımcıları, log, ilerleme."""
import json, os, shutil, subprocess, threading, time
from fractions import Fraction
from pathlib import Path

KOK = Path(os.environ.get("OLAYANI_KOK") or Path(__file__).resolve().parents[2]).resolve()
LOG = KOK / "logs" / "medya.log"


class Iptal(Exception):
    """Kullanıcı işi iptal etti (oto_edit_uret(iptal=...))."""


_IPTAL = threading.local()


def iptal_ayarla(iptal):
    """Bu iş parçacığı için iptal ölçütü: threading.Event ya da çağrılabilir (True -> iptal). None -> kapat."""
    _IPTAL.o = iptal


def iptal_mi(o=None):
    o = o if o is not None else getattr(_IPTAL, "o", None)
    if o is None:
        return False
    try:
        return bool(o.is_set() if hasattr(o, "is_set") else o())
    except Exception:
        return False


def iptal_kontrol():
    if iptal_mi():
        raise Iptal()


def _iptal_bekci(p, bitti):
    """İptal istenirse p'nin tüm süreç ağacını sonlandırır (p yeni oturumda başlamış olmalı)."""
    from .. import sistem
    olcut = getattr(_IPTAL, "o", None)      # iş parçacığına özel; bekçi kendi iş parçacığında çalışır

    def calis():
        while not bitti.is_set() and p.poll() is None:
            if iptal_mi(olcut):
                sistem.surec_grubunu_sonlandir(p)
                time.sleep(2)
                if p.poll() is None:
                    sistem.surec_grubunu_sonlandir(p, zorla=True)
                return
            time.sleep(0.2)
    threading.Thread(target=calis, daemon=True).start()


def oturum_ayari():
    """İptal ölçütü varsa alt süreç kendi grubunda başlar (ağaç sonlandırılabilsin); yoksa {} (eski davranış)."""
    if getattr(_IPTAL, "o", None) is None:
        return {}
    from .. import sistem
    return sistem.yeni_oturum_ayari()


def alt_surec_calistir(komut, timeout=None, durdur_bos_mb=0, **kw):
    """subprocess.run(capture_output, text) benzeri; iptal edilebilir. -> (returncode, stdout, stderr). İptalde Iptal fırlatır.
    durdur_bos_mb: bilgisayarın boş belleği bunun altına inerse süreç öldürülür (returncode sıfırdan farklı)."""
    p = subprocess.Popen(komut, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", **oturum_ayari(), **kw)
    bitti = threading.Event()
    if getattr(_IPTAL, "o", None) is not None:
        _iptal_bekci(p, bitti)
    if durdur_bos_mb:
        def bellek_bekcisi():
            from .. import sistem
            while not bitti.wait(0.5):
                b = sistem.bos_bellek_mb()
                if b is not None and b < durdur_bos_mb:
                    log(f"boş bellek {b} MB < {durdur_bos_mb} MB, alt süreç kapatıldı")
                    p.kill()
                    return
        threading.Thread(target=bellek_bekcisi, daemon=True).start()
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        raise
    finally:
        bitti.set()
    iptal_kontrol()
    return p.returncode, out, err


def log(satir):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {satir}\n")
    except OSError:
        pass


def ffprobe_json(yol):
    r = calistir(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_format", "-show_streams", "-of", "json", str(yol)])
    if r.returncode != 0:
        raise RuntimeError(f"ffprobe hata: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout)


def _fps(s):
    for k in ("avg_frame_rate", "r_frame_rate"):
        try:
            f = Fraction(s.get(k) or "0")
            if f > 0:
                return f
        except (ValueError, ZeroDivisionError):
            pass
    return Fraction(30)


def guvenli_dosya_mi(yol):
    """Sembolik bağ veya düzenli dosya olmayanı reddeder."""
    p = Path(yol)
    if p.is_symlink():
        raise RuntimeError(f"{p.name} sembolik bağ; güvenlik için reddedildi")
    if not p.is_file():
        raise RuntimeError(f"{p.name} düzenli dosya değil")
    return True


def kesit_bilgisi(yol):
    """ffprobe: süre, çözünürlük, fps, codec'ler."""
    guvenli_dosya_mi(yol)
    j = ffprobe_json(yol)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    sure = float(j["format"].get("duration") or (v or {}).get("duration") or 0)
    b = {"yol": str(yol), "sure_sn": round(sure, 3), "boyut_bayt": int(j["format"].get("size") or 0),
         "kapsayici": j["format"].get("format_name"), "video": None, "ses": None}
    if v:
        f = _fps(v)
        rot = 0
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd:
                rot = int(sd["rotation"])
        gen, yuk = int(v["width"]), int(v["height"])
        if abs(rot) % 180 == 90:
            gen, yuk = yuk, gen
        b["video"] = {"codec": v.get("codec_name"), "genislik": gen, "yukseklik": yuk,
                      "fps": float(f), "fps_kesir": f"{f.numerator}/{f.denominator}",
                      "dikey": yuk > gen, "pix_fmt": v.get("pix_fmt"),
                      "bit_hizi": int(v.get("bit_rate") or 0)}
    if a:
        b["ses"] = {"codec": a.get("codec_name"), "kanal": int(a.get("channels") or 0),
                    "ornekleme": int(a.get("sample_rate") or 0), "bit_hizi": int(a.get("bit_rate") or 0)}
    return b


def mp4_mu_gecerli(yol, min_sure=0.2):
    """ffprobe ile okunabilir mi + tüm akışlar çözülebiliyor mu (hızlı bütünlük)."""
    try:
        p = Path(yol)
        if not p.is_file() or p.stat().st_size < 1000:
            return False
        b = kesit_bilgisi(p)
        if not b["video"] or b["sure_sn"] < min_sure:
            return False
        r = calistir(["ffmpeg", "-v", "error", "-xerror", "-protocol_whitelist", "file", "-i", str(p), "-f", "null", "-"], timeout=300)
        return r.returncode == 0 and not r.stderr.strip()
    except Exception:
        return False


RSS_LIMIT_MB = int(os.environ.get("OLAYANI_MEDYA_RSS_MB", "1536"))   # medya ffmpeg süreci başına bellek tavanı
DURDUR_BOS_MB = int(os.environ.get("OLAYANI_MEDYA_DURDUR_MB", "500"))    # bilgisayarda bu kadar boş bellek kalınca ffmpeg durdurulur, sonra yeniden denenir
_ONCE = None


def _bellek_tukendi():
    from .. import sistem
    b = sistem.bos_bellek_mb()
    return b is not None and b < DURDUR_BOS_MB


def oncelik_oneki():
    """Düşük öncelik komut öneki (Linux: nice 15 + disk idle, varsa; Windows: [] — creationflags ayrı)."""
    global _ONCE
    if _ONCE is None:
        from .. import sistem
        _ONCE = sistem.agir_is_oneki(15)        # bellek biterse çekirdek önce bunu kapatır, masaüstünü değil
    return list(_ONCE)


def _rss_mb(pid):
    """Sürecin ve çocuklarının RSS toplamı (MB)."""
    from .. import sistem
    return sistem.surec_rss_mb(pid, cocuklarla=True)


class Sonuc:
    def __init__(self, returncode, stdout, stderr, bellek=False):
        self.returncode, self.stdout, self.stderr, self.bellek = returncode, stdout, stderr, bellek


def calistir(komut, timeout=None, rss_mb=None, ikili=False):
    """Düşük öncelikli, bellek izlemeli subprocess.run benzeri (ffmpeg/ffprobe). RSS tavanı aşılırsa süreç öldürülür
    (sonuc.bellek=True, returncode=-9). Süre aşımı -> subprocess.TimeoutExpired."""
    limit = rss_mb or RSS_LIMIT_MB
    cmd = oncelik_oneki() + [str(x) for x in komut]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **({} if ikili else {"text": True, "errors": "replace"}))
    out, err, durum = [], [], {"bellek": False, "dur": False}

    def izle():
        while not durum["dur"] and p.poll() is None:
            if _rss_mb(p.pid) > limit or _bellek_tukendi():
                durum["bellek"] = True
                p.kill()
                log(f"hata: bellek — {cmd[len(oncelik_oneki()):][0]} RSS > {limit} MB, öldürüldü")
                return
            time.sleep(0.4)
    ths = [threading.Thread(target=izle, daemon=True),
           threading.Thread(target=lambda: out.append(p.stdout.read()), daemon=True),
           threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True)]
    for t in ths:
        t.start()
    try:
        p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()
        durum["dur"] = True
        raise
    for t in ths[1:]:
        t.join(3)
    durum["dur"] = True
    return Sonuc(p.returncode, (b"" if ikili else "").join(out), (b"" if ikili else "").join(err), durum["bellek"])


_NVENC = None


def nvenc_var_mi():
    """h264_nvenc kodlayıcı derlenmiş ve gerçekten açılabiliyor mu (bir kez denenir)."""
    global _NVENC
    if _NVENC is None and os.environ.get("OLAYANI_NVENC") == "0":
        _NVENC = False
    if _NVENC is None:
        try:
            r = calistir(["ffmpeg", "-hide_banner", "-v", "error", "-nostdin", "-f", "lavfi", "-i", "color=c=black:s=256x256:d=0.2",
                          "-frames:v", "3", "-c:v", "h264_nvenc", "-f", "null", "-"], timeout=30, rss_mb=3000)
            _NVENC = r.returncode == 0
        except Exception:
            _NVENC = False
        log(f"nvenc {'kullanılabilir' if _NVENC else 'YOK, libx264'}")
    return _NVENC


def video_kodlayici(crf=17, preset="veryfast", nvenc=True):
    """Kodlama argümanları. NVENC varsa görsel kayıpsıza yakın; yoksa libx264 CRF."""
    if nvenc and nvenc_var_mi():
        return ["-c:v", "h264_nvenc", "-preset", "p6", "-tune", "hq", "-rc", "vbr", "-cq", str(min(19, int(crf) + 2)), "-b:v", "0",
                "-spatial-aq", "1", "-profile:v", "high", "-threads", "2"]
    return ["-c:v", "libx264", "-crf", str(crf), "-preset", preset, "-threads", "4"]


def kodla_calistir(yap, ad, sure=None, ilerle=None):
    """yap(nvenc: bool) -> ffmpeg_calistir args. NVENC patlarsa bir kez libx264'e düşer."""
    if nvenc_var_mi():
        try:
            return ffmpeg_calistir(yap(True), ad, sure, ilerle)
        except RuntimeError as e:
            if "bellek" in str(e):
                raise
            log(f"[{ad}] NVENC başarısız, libx264'e düşülüyor: {e}")
    return ffmpeg_calistir(yap(False), ad, sure, ilerle)


def ffmpeg_calistir(args, ad, toplam_sn=None, ilerle=None):
    """ffmpeg'i çalıştırır; çıktıyı logs/medya.log'a yazar. ilerle(yuzde 0-100)."""
    girdi = []
    for x in args:  # her giriş için yalnızca yerel dosya protokolü
        if x == "-i":
            girdi += ["-protocol_whitelist", "file"]
        girdi.append(str(x))
    komut = oncelik_oneki() + ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-loglevel", "warning", "-progress", "pipe:1", "-nostats"] + girdi
    log(f"[{ad}] " + " ".join(komut))
    t0 = time.time()
    p = subprocess.Popen(komut, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", bufsize=1, **oturum_ayari())
    durum = {"bellek": False, "dur": False, "tepe": 0.0}
    iptal_bitti = threading.Event()
    if getattr(_IPTAL, "o", None) is not None:
        _iptal_bekci(p, iptal_bitti)

    def izle():
        while not durum["dur"] and p.poll() is None:
            r = _rss_mb(p.pid)
            durum["tepe"] = max(durum["tepe"], r)
            if r > RSS_LIMIT_MB or _bellek_tukendi():
                durum["bellek"] = True
                p.kill()
                return
            time.sleep(0.3)
    threading.Thread(target=izle, daemon=True).start()
    hata = []
    th = threading.Thread(target=lambda: hata.extend(p.stderr.readlines()), daemon=True)
    th.start()
    for satir in p.stdout:
        if satir.startswith("out_time_us=") and toplam_sn and ilerle:
            try:
                ilerle(min(99, int(int(satir.split("=")[1]) / 1e6 / toplam_sn * 100)))
            except ValueError:
                pass
    p.wait()
    durum["dur"] = True
    iptal_bitti.set()
    th.join(2)
    iptal_kontrol()
    if hata:
        log(f"[{ad}] ffmpeg: " + " | ".join(h.strip() for h in hata[-15:]))
    log(f"[{ad}] bitti kod={p.returncode} {time.time()-t0:.1f}s tepe_rss={durum['tepe']:.0f}MB")
    if durum["bellek"]:
        log(f"[{ad}] hata: bellek (RSS > {RSS_LIMIT_MB} MB ya da boş bellek < {DURDUR_BOS_MB} MB, öldürüldü)")
        raise RuntimeError(f"hata: bellek ({ad}) yetersiz")
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg ({ad}) hata kodu {p.returncode}: " + " ".join(h.strip() for h in hata[-3:])[:300])
