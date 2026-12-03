"""Ağ katmanı: VOD/canlı bulma (yt-dlp kütüphanesi), HLS playlist ayrıştırma, segment indirme (requests + proxy).
Kibar kullanım: istekler arası >= ISTEK_ARASI_SN, 403/429/Cloudflare → Engel, yönlendirme izlenmez."""
import json
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlparse

from .. import ag, bellek, sistem
from ..kick_api import KOD
from . import ortak

ISTEK_ARASI_SN = 1.0
SEG_MAX_BAYT = 50 * 1024 ** 2          # segment başına üst sınır
PLAYLIST_MAX_BAYT = 2 * 1024 ** 2
MIN_BOS_BAYT = 2 * 1024 ** 3
SEG_TIP = ("video/", "application/octet-stream", "binary/octet-stream")
PL_TIP = ("application/vnd.apple.mpegurl", "application/x-mpegurl", "audio/mpegurl", "audio/x-mpegurl", "text/plain",
          "application/octet-stream", "binary/octet-stream")
FORMAT_RE = re.compile(r"^[0-9a-zA-Z][0-9a-zA-Z_.-]{0,19}$")
VOD_SEG_RE = re.compile(r"^\d{1,9}\.ts(\?.*)?$")
# Kick VOD listelerine sunucu taraflı reklam ekliyor (2026-12): /v1/segment/<hash>/<yapı>/<uuid>/<kalite>/<no> — yayının parçası değil, atlanır
REKLAM_SEG_RE = re.compile(r"^/v1/segment/[0-9a-f]{16,}/[^/]+/[0-9a-f-]{36}/\d{1,3}/\d{1,6}$")


class Engel(Exception):
    """Kick/Cloudflare engeli (403/429/Cloudflare sayfası)."""


class VodYok(Exception):
    """Bu zamanı kapsayan VOD bulunamadı."""


class OlayOncesi(Exception):
    """Olay, VOD başlamadan önce olmuş: video hiç yok, yeniden denemek anlamsız."""


class Gecici(Exception):
    """Geçici sorun (ağ, VOD henüz yetişmedi...). Mesaj kullanıcıya gösterilebilir."""

    def __init__(self, mesaj, kod="ag"):
        super().__init__(mesaj)
        self.kod = kod


class Iptal(Exception):
    pass


_kilit = threading.Lock()
_son_istek = [0.0]


def _bekle():
    with _kilit:
        g = ISTEK_ARASI_SN - (time.time() - _son_istek[0])
        if g > 0:
            time.sleep(g)
        _son_istek[0] = time.time()


def oturum():
    return ag.oturum()


def proxy():
    """Seçili ağ çıkışı (olayani.ag): proxy adresi ya da '' (doğrudan; yt-dlp'de '' = proxy yok, ortam proxy'si de yok sayılır)."""
    return ag.proxy_adresi() or ""


def _kontrol(r):
    tur = (r.headers.get("content-type") or "").lower()
    if r.status_code in (403, 429) or (r.status_code == 503 and "html" in tur):
        raise Engel(f"Kick {r.status_code} döndürdü.")
    if "text/html" in tur and r.status_code < 400:
        raise Engel("Kick beklenmeyen bir web sayfası döndürdü (Cloudflare olabilir).")
    if r.status_code == 404:
        raise VodYok("Dosya bulunamadı (404).")
    if r.status_code >= 400:
        raise Gecici(f"Sunucu hatası {r.status_code}.")


def _tip_ok(r, izinli):
    t = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
    return not t or any(t.startswith(x) if x.endswith("/") else t == x for x in izinli)


def al(sess, url, izinli=None, **kw):
    if not ortak.url_gecerli(url):
        raise Gecici("Geçersiz adres reddedildi.", "bilinmiyor")
    _bekle()
    try:
        r = sess.get(url, timeout=(10, 30), allow_redirects=False, **kw)
    except Exception as e:
        raise Gecici(f"Ağ hatası: {str(e)[:120]}")
    if 300 <= r.status_code < 400:
        r.close()
        raise Gecici("Beklenmeyen yönlendirme.", "bilinmiyor")
    try:
        _kontrol(r)
        if izinli and not _tip_ok(r, izinli):
            raise Gecici("Beklenmeyen içerik türü geldi.", "dosya_bozuk")
    except Exception:
        r.close()
        raise
    return r


# ----------------------------------------------------------------------------------- yt-dlp (kütüphane)
class _Ydl:
    """YoutubeDL sarmalayıcı: `with` içindeyken yt_dlp modülü bellekten atılmaz (bellek.modulleri_birak)."""
    def __init__(self, y):
        self._y = y
        self._k = bellek.kullanimda("yt_dlp")

    def __enter__(self):
        self._k.__enter__()
        try:
            return self._y.__enter__()
        except BaseException:
            self._k.__exit__(None, None, None)
            raise

    def __exit__(self, *a):
        try:
            return self._y.__exit__(*a)
        finally:
            self._k.__exit__(None, None, None)

    def __getattr__(self, k):
        return getattr(self._y, k)


def _ydl(**ek):
    import yt_dlp
    o = {"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 30, "retries": 1,
         "extractor_retries": 1, "proxy": proxy()}       # "" = proxy yok ve ortam proxy'si de yok sayılır
    o.update(ek)
    return _Ydl(yt_dlp.YoutubeDL(o))


def _ydl_hata(e):
    m = str(e)
    if any(x in m for x in ("403", "429", "Forbidden", "Too Many", "Cloudflare", "cf-")):
        return Engel(m[:150])
    if "404" in m or "not found" in m.lower() or "Unable to download JSON" in m and "offline" in m.lower():
        return VodYok(m[:150])
    return Gecici(m[:150])


_liste_onbellek = {}


def vod_listesi(slug):
    z, v = _liste_onbellek.get(slug, (0, None))
    if v is not None and time.time() - z < 60:
        return v
    info = None
    for deneme in range(2):      # telefon proxy'sinde tek seferlik zaman aşımı olağan (#003); bir kez daha dene
        try:
            with _ydl(extract_flat="in_playlist", playlistend=8) as y:
                info = y.extract_info(f"https://kick.com/{slug}/videos", download=False)
            break
        except Exception as e:
            h = _ydl_hata(e)
            if deneme == 1 or not isinstance(h, Gecici):
                raise h
            time.sleep(3)
    v = [e for e in (info or {}).get("entries") or [] if e.get("url") and ortak.url_gecerli(e["url"].split("#")[0])]
    _liste_onbellek[slug] = (time.time(), v)
    return v


def vod_bul(slug, an):
    """Olay zamanını kapsayan VOD girdisi (en geç başlayan, başlangıcı olaydan önce)."""
    adaylar = []
    for e in vod_listesi(slug):
        ts = float(e.get("timestamp") or 0)
        sure = float(e.get("duration") or 0)
        if ts and ts <= an + 120 and (e.get("is_live") or sure == 0 or ts + sure >= an - 60):
            adaylar.append((ts, e))
    if not adaylar:
        raise VodYok("Bu yayının kaydı (VOD) henüz görünmüyor.")
    return max(adaylar, key=lambda x: x[0])[1]


def formatlar(url, kalite_ayar):
    """[(yukseklik, fps, format_id, medya_playlist_url)] yüksekten alçağa; ayara göre üst sınırlı."""
    if not ortak.url_gecerli(url.split("#")[0]):
        raise Gecici("Geçersiz adres reddedildi.", "bilinmiyor")
    info = None
    for deneme in range(2):      # telefon proxy'sinde tek seferlik zaman aşımı (30 sn) olağan; bir kez daha dene
        try:
            with _ydl() as y:
                info = y.extract_info(url, download=False)
            break
        except Exception as e:
            h = _ydl_hata(e)
            if deneme == 1 or not isinstance(h, Gecici):
                raise h
            time.sleep(3)
    f = []
    for x in (info or {}).get("formats") or []:
        u = x.get("url") or ""
        if x.get("height"):
            ortak.cdn_ekle(u)       # Kick'in kendi çıkarımı; yalnız tek-dağıtım CloudFront adı eklenir
        if x.get("height") and "m3u8" in str(x.get("protocol")) and x.get("vcodec") != "none" and ortak.url_gecerli(u):
            f.append((int(x["height"]), float(x.get("fps") or 30), str(x.get("format_id") or f"{x['height']}p"), u))
    tavan = {"1080": 1080, "720": 720}.get(kalite_ayar, 99999)
    f = sorted([x for x in f if x[0] <= tavan] or f, key=lambda x: (x[0], x[1]), reverse=True)
    if not f:
        raise VodYok("Yayının video akışı bulunamadı.")
    return f


# ----------------------------------------------------------------------------------- playlist
@dataclass
class Seg:
    idx: int
    url: str
    sure: float
    bas: float      # PDT unix
    bit: float = 0.0


def playlist_oku(sess, url, vod=True):
    """(segmentler, bitti). Segmentlerde PDT zorunlu (yoksa önceki segmentin bitişi)."""
    r = al(sess, url, izinli=PL_TIP, stream=True)
    try:
        ham = b""
        for parca in r.iter_content(65536):
            ham += parca
            if len(ham) > PLAYLIST_MAX_BAYT:
                raise Gecici("Playlist çok büyük.", "dosya_bozuk")
    except Gecici:
        raise
    except Exception as e:
        raise Gecici(f"Playlist okunamadı: {str(e)[:80]}")
    finally:
        r.close()
    try:
        metin = ham.decode("utf-8", "replace") if ham else (r.text or "")[:PLAYLIST_MAX_BAYT]   # akış boşsa .text
    except Exception:
        metin = ""
    if "#EXTM3U" not in metin[:20]:
        raise Gecici("Playlist beklenen biçimde değil.")
    segs, pdt, sure, bitti, n = [], None, None, False, 0
    for s in metin.splitlines():
        s = s.strip()
        if s.startswith("#EXT-X-PROGRAM-DATE-TIME:"):
            pdt = ortak.iso_unix(s.split(":", 1)[1])
        elif s.startswith("#EXTINF:"):
            try:
                sure = float(s[8:].split(",")[0])
            except ValueError:
                sure = None
        elif s.startswith("#EXT-X-ENDLIST"):
            bitti = True
        elif s and not s.startswith("#") and sure is not None:
            u = urljoin(url, s)
            if vod and REKLAM_SEG_RE.match(urlparse(u).path):
                pdt = sure = None
                continue
            # VOD'da segment ya "123.ts" (göreli) ya da tam adres (.../1080p60/123.ts) olabilir; son parça kontrol edilir
            if vod and not VOD_SEG_RE.match(urlparse(u).path.rsplit("/", 1)[-1]):
                raise Gecici("Beklenmeyen segment adı.", "bilinmiyor")
            if not ortak.url_gecerli(u) or (not vod and not urlparse(u).path.endswith(".ts")):
                raise Gecici("Segment adresi izinli değil.", "bilinmiyor")
            if pdt is None:
                if not segs:
                    raise VodYok("Playlist'te zaman damgası yok.")
                pdt = segs[-1].bit
            segs.append(Seg(n, u, sure, pdt, pdt + sure))
            n += 1
            pdt = sure = None
    return segs, bitti


def secim(segs, bas, bit):
    return [s for s in segs if s.bit > bas and s.bas < bit]


# ----------------------------------------------------------------------------------- indirme
class Hiz:
    """Kayan 6 sn'lik ölçüm."""

    def __init__(self):
        self.k = []

    def ekle(self, n):
        t = time.time()
        self.k.append((t, n))
        self.k = [x for x in self.k if t - x[0] <= 6]

    def bps(self):
        if len(self.k) < 2:
            return 0
        s = self.k[-1][0] - self.k[0][0]
        return int(sum(n for _, n in self.k[1:]) / s) if s > 0 else 0


def segment_indir(sess, seg, hedef, hiz_kbps, hiz, iptal):
    """Tek segmenti parça parça .part'a yazar; hız sınırı uygular. Var olan tam dosyayı atlar."""
    hedef = Path(hedef)
    if hedef.is_file() and hedef.stat().st_size > 0:
        return hedef.stat().st_size
    r = al(sess, seg.url, izinli=SEG_TIP, stream=True)
    try:
        if int(r.headers.get("content-length") or 0) > SEG_MAX_BAYT:
            raise Gecici("Segment beklenenden çok büyük; reddedildi.", "dosya_bozuk")
    except ValueError:
        pass
    kismi = hedef.with_name(hedef.name + ".part")
    toplam, t0, son_disk = 0, time.time(), 0
    try:
        with open(kismi, "wb") as f:
            for parca in r.iter_content(65536):
                if iptal():
                    raise Iptal()
                f.write(parca)
                toplam += len(parca)
                if toplam > SEG_MAX_BAYT:
                    raise Gecici("Segment 50 MB sınırını aştı; iptal edildi.", "dosya_bozuk")
                if toplam - son_disk >= 8 * 1024 ** 2 or not son_disk:
                    son_disk = toplam
                    if shutil.disk_usage(hedef.parent).free < MIN_BOS_BAYT:
                        raise Gecici("Diskte yer kalmadı (2 GB'ın altı); indirme durduruldu.", "disk_dolu")
                hiz.ekle(len(parca))
                if hiz_kbps > 0:
                    gerekli = toplam / (hiz_kbps * 1024)
                    g = gerekli - (time.time() - t0)
                    if g > 0:
                        time.sleep(min(g, 2))
    except (Iptal, Gecici):
        kismi.unlink(missing_ok=True)
        raise
    except Exception as e:
        kismi.unlink(missing_ok=True)
        raise Gecici(f"İndirme koptu: {str(e)[:100]}")
    finally:
        r.close()
    if toplam < 1000:
        kismi.unlink(missing_ok=True)
        raise Gecici("Boş segment geldi.")
    with open(kismi, "rb") as f:        # MPEG-TS: ilk bayt ve 188. bayt 0x47 (senkron baytı)
        b = f.read(189)
    if b[:1] != b"\x47" or (len(b) > 188 and b[188:189] != b"\x47"):
        kismi.unlink(missing_ok=True)
        raise Gecici("İndirilen segment geçerli bir video akışı değil.", "dosya_bozuk")
    kismi.replace(hedef)
    return toplam


def _calistir(kmt, zaman):
    """subprocess.run benzeri; ama kendi süreç grubunda çalışır: zaman aşımında yt-dlp + altındaki ffmpeg birlikte öldürülür."""
    from ..oncelik import onek
    p = subprocess.Popen(onek() + list(kmt), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=ortak.temiz_ortam(),
                         **sistem.yeni_oturum_ayari())
    try:
        out, err = p.communicate(timeout=zaman)
    except subprocess.TimeoutExpired:
        sistem.surec_grubunu_sonlandir(p, zorla=True)
        p.communicate()
        raise
    return subprocess.CompletedProcess(kmt, p.returncode, out, err)


def ytdlp_bolum(vod_url, format_id, bas_ofs, bit_ofs, hedef_klasor):
    """Yedek-1: yt-dlp --download-sections (aynı VOD). Dönüş: mp4 yolu."""
    if not ortak.url_gecerli(vod_url.split("#")[0]) or not FORMAT_RE.match(format_id):
        raise Gecici("Geçersiz VOD adresi/format.", "bilinmiyor")
    hedef_klasor = Path(hedef_klasor)
    hedef_klasor.mkdir(parents=True, exist_ok=True)
    exe = sistem.venv_arac("yt-dlp", KOD)
    kmt = [str(exe), "--no-warnings", "--no-playlist", "--proxy", proxy(), "-f", format_id, "--download-sections",
           f"*{max(0, int(bas_ofs))}-{int(bit_ofs) + 1}", "-o", str(hedef_klasor / "bolum.%(ext)s"), "--", vod_url]
    try:
        r = _calistir(kmt, 1500)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Gecici(f"yt-dlp çalışmadı: {str(e)[:100]}")
    cikti = (r.stderr or "") + (r.stdout or "")
    if r.returncode != 0:
        if any(x in cikti for x in ("HTTP Error 403", "HTTP Error 429", "Cloudflare")):
            raise Engel("Kick engel verdi (yt-dlp).")
        raise Gecici("yt-dlp indiremedi: " + cikti.strip().splitlines()[-1][:120] if cikti.strip() else "yt-dlp indiremedi.")
    dosyalar = sorted(hedef_klasor.glob("bolum.*"))
    dosyalar = [d for d in dosyalar if d.suffix in (".mp4", ".ts", ".mkv")]
    if not dosyalar:
        raise Gecici("yt-dlp dosya üretmedi.")
    return dosyalar[0]


def ytdlp_ts(dosya, hedef):
    """yt-dlp'nin indirdiği mp4/mkv'yi yeniden kodlamadan MPEG-TS'ye çevirir. -> (ts_yolu, onrulo_sn).
    onrulo_sn: dosyanın ilk video paketinin, gösterim başlangıcından (yt-dlp -ss ile istenen an) kaç sn ÖNCE olduğu
    (kopya kesimde anahtar kareye geri gidilir; mp4 düzenleme listesi bunu negatif ilk pts olarak saklar)."""
    dosya, hedef = Path(dosya), Path(hedef)
    try:
        p = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,start_time",
                            "-show_entries", "packet=pts_time", "-read_intervals", "%+3", "-of", "json", str(dosya)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=ortak.temiz_ortam())
        d = json.loads(p.stdout or "{}")
        codec = ((d.get("streams") or [{}])[0].get("codec_name") or "").lower()
        bas = float((d.get("streams") or [{}])[0].get("start_time") or 0)
        pts = [float(x["pts_time"]) for x in d.get("packets") or [] if x.get("pts_time") not in (None, "N/A")]
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise Gecici(f"İndirilen bölüm okunamadı: {str(e)[:80]}", "dosya_bozuk")
    bsf = {"h264": "h264_mp4toannexb", "hevc": "hevc_mp4toannexb"}.get(codec)
    if not bsf:
        raise Gecici(f"İndirilen bölümün video türü ({codec or 'yok'}) TS'ye çevrilemez; kesit alınamadı.", "dosya_bozuk")
    if not pts:
        raise Gecici("İndirilen bölümde video paketi yok.", "dosya_bozuk")
    onrulo = max(0.0, bas - min(pts))
    hedef.parent.mkdir(parents=True, exist_ok=True)
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error", "-i", str(dosya), "-map", "0:v:0", "-map", "0:a:0?",
                            "-c", "copy", "-bsf:v", bsf, "-f", "mpegts", str(hedef)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600, env=ortak.temiz_ortam())
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Gecici(f"TS çevirimi çalışmadı: {str(e)[:80]}", "dosya_bozuk")
    if r.returncode != 0 or not hedef.is_file() or hedef.stat().st_size < 1000:
        raise Gecici("İndirilen bölüm TS'ye çevrilemedi: " + (r.stderr or "").strip()[-100:], "dosya_bozuk")
    return hedef, onrulo


def klip_indir(slug, klip_id, hedef_ad_kok):
    """Kick klibini yt-dlp ile mp4 olarak indirir. Dönüş: yol. (Kick sayfa adresi sabit biçimde kurulur.)"""
    if not ortak.SLUG_RE.match(slug) or not ortak.KLIP_RE.match(klip_id):
        raise Gecici("Geçersiz klip adı.", "bilinmiyor")
    exe = sistem.venv_arac("yt-dlp", KOD)
    kmt = [str(exe), "--no-warnings", "--no-playlist", "--proxy", proxy(), "--merge-output-format", "mp4",
           "--remux-video", "mp4", "-o", f"{hedef_ad_kok}.%(ext)s", "--", f"https://kick.com/{slug}/clips/{klip_id}"]
    try:
        r = _calistir(kmt, 900)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Gecici(f"yt-dlp çalışmadı: {str(e)[:100]}")
    cikti = (r.stderr or "") + (r.stdout or "")
    if r.returncode != 0:
        if any(x in cikti for x in ("HTTP Error 403", "HTTP Error 429", "Cloudflare")):
            raise Engel("Kick engel verdi (klip).")
        raise Gecici("Klip indirilemedi.")
    bul = sorted(Path(str(hedef_ad_kok)).parent.glob(Path(str(hedef_ad_kok)).name + ".mp4"))
    if not bul:
        raise Gecici("Klip dosyası oluşmadı.")
    return bul[0]
