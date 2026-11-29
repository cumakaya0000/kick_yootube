"""Canlı önizleme servisi (Qt'siz): kart karesi, video oynatma oturumu bilgisi, chat hizalama, veri sayacı.

Kurallar: önizleme diske VİDEO KAYDETMEZ (yalnız her kanal için 1 JPEG kare, üzerine yazılır). Chat dinlemeyi / kesit
indirmeyi yavaşlatmaz: ayrı iş parçacıkları, kesit motoru indirirken kart karesi çekilmez, hata -> sessizce dur + logs/onizleme.log.
Bütün ağ trafiği (kart + yt-dlp + mpv) 127.0.0.1'deki BAYT SAYAN yerel vekilden geçer (Kick alanları dışına çıkamaz,
proxy_kullan açıkken proxy yoksa doğrudan bağlanmaz). Arayüzle iletişim: fonksiyonlar + olay kuyruğu (onizleme_olaylari).
Ayrıntı: docs/servis_api.md "Canlı önizleme".
"""
import collections
import logging
import logging.handlers
import os
import re
import socket
import statistics
import subprocess
import threading
import time
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse

from . import ag
from . import chat as chat_mod
from . import durum as dr
from .izin import slug_gecerli
from .kick_api import KOK

log = logging.getLogger("onizleme")
KULLANIM_DOSYASI = KOK / "data" / "onizleme_kullanim.json"      # data/durum DIŞINDA (kalıcı sayaç)
KARE_KLASORU = KOK / "data" / "onbellek" / "onizleme"
LOG_DOSYASI = KOK / "logs" / "onizleme.log"
SIKLIKLAR = (4, 6, 10, 15, 60)
VARSAYILAN = {"kart_sikligi_sn": 6, "detay_video": True, "kapali": False, "gunluk_sinir_mb": None, "bekci_mb": 1024}
BEKCI_ARALIK_SN = 10
IZINLI_ALAN = ("kick.com", "playlist.live-video.net", "hls.live-video.net", "playback.live-video.net")  # kesit'inkinden ayrı
ADRES_OMUR_SN = 480           # playlist URL'si ~8 dk'da tazelenir (jeton ~10 dk)
KART_ARALIK_MIN_SN = 4        # kanal başına en çok 1 playlist / 4 sn
ENGEL_BEKLEME_SN = 1800       # 403/429 -> 30 dk geri çekil
KART_RANGE = (24576, 65536, 0)  # 0 = tam parça (üst sınır KART_TAM_MAX)
KART_TAM_MAX = 400_000
KART_BAYT_ORTALAMA = 38_000   # ölçüm: 24 KB Range + 14 KB playlist
DETAY_MB_SAAT = 324.0         # ölçüm: 360p30, ~5,4 MB/dk
PTS_KAYMA = 0.033             # Kick/IVS parça PTS'i = oturum süresi + 0,033 sn
ATLAMA_PAYI_SN = 25.0
TR = timezone(timedelta(hours=3))


# ------------------------------------------------------------------------------------------------ yardımcılar
def host_izinli(host):
    h = (host or "").lower()
    return any(h == a or h.endswith("." + a) for a in IZINLI_ALAN)


def url_izinli(url):
    """Yalnız https + izinli alan (tam alan ya da alt alan; kullanıcı bilgisi/özel port yok)."""
    try:
        u = urlparse(url)
        return u.scheme == "https" and host_izinli(u.hostname) and not u.username and u.port in (None, 443)
    except ValueError:
        return False


_URL_RE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://\S+")
_JETON_RE = re.compile(r"(?i)(token|jwt|sig|signature|key)=[^&\s]+|eyJ[A-Za-z0-9_-]{8,}(\.[A-Za-z0-9_-]+)*|\b[A-Za-z0-9_-]{40,}\b")


def metni_temizle(s, en_fazla=140):
    """Log/arayüze gidecek hata metninden adres, jeton, JWT ve uzun anahtarları siler (oynatma jetonu sızmasın)."""
    s = _JETON_RE.sub("<gizli>", _URL_RE.sub("<url>", str(s)))
    return " ".join(s.split())[:en_fazla]


def _kontrol(r):
    """raise_for_status yerine: mesajda URL olmaz, yalnız durum kodu."""
    if r.status_code >= 400:
        raise RuntimeError(f"Kick/CDN HTTP {r.status_code} verdi")


def tr_tarih(t=None):
    return datetime.fromtimestamp(t if t is not None else time.time(), TR).strftime("%Y-%m-%d")


def _log_kur():
    if any(getattr(h, "_onizleme", False) for h in log.handlers):
        return
    try:
        LOG_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
        h = logging.handlers.RotatingFileHandler(LOG_DOSYASI, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        h._onizleme = True
        log.addHandler(h)
        log.setLevel(logging.INFO)
        log.propagate = False
    except OSError:
        pass


def rss_mb(pid="self"):
    """Süreç RSS'i (MB), /proc/<pid>/status VmRSS. Okunamazsa 0."""
    if os.name == "nt":
        try:
            import psutil
            p = psutil.Process() if pid == "self" else psutil.Process(int(pid))
            return p.memory_info().rss / 1048576
        except Exception:
            return 0.0
    try:
        with open(f"/proc/{pid}/status") as f:
            for satir in f:
                if satir.startswith("VmRSS:"):
                    return int(satir.split()[1]) / 1024.0
    except (OSError, ValueError, IndexError):
        pass
    return 0.0


# ------------------------------------------------------------------------------------------------ ayar
def _oncelik_onek():
    try:
        from .oncelik import onek
        return onek()
    except Exception:
        return ["nice", "-n", "15"]


def ayar_dogrula(d):
    """-> (temiz, hatalar{alan: Türkçe metin}). Eksik alanlar varsayılanla tamamlanır."""
    temiz, hata = dict(VARSAYILAN), {}
    for a, v in (d or {}).items():
        if a == "kart_sikligi_sn":
            if isinstance(v, int) and not isinstance(v, bool) and v in SIKLIKLAR:
                temiz[a] = v
            else:
                hata[a] = "Kare sıklığı 4, 6, 10, 15 ya da 60 saniye olabilir."
        elif a in ("detay_video", "kapali"):
            if isinstance(v, bool):
                temiz[a] = v
            else:
                hata[a] = "Açık ya da kapalı olmalı."
        elif a == "gunluk_sinir_mb":
            if v is None or (isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0):
                temiz[a] = None
            elif isinstance(v, (int, float)) and not isinstance(v, bool) and 10 <= v <= 100_000:
                temiz[a] = float(v) if isinstance(v, float) else int(v)
            else:
                hata[a] = "Günlük sınır boş (sınırsız) ya da 10-100000 MB arası olmalı."
        elif a == "bekci_mb":
            if isinstance(v, (int, float)) and not isinstance(v, bool) and 256 <= v <= 32768:
                temiz[a] = int(v)
            else:
                hata[a] = "Bellek eşiği 256-32768 MB arası olmalı."
        else:
            hata[a] = "Bilinmeyen ayar."
    return temiz, hata


def ayar_oku():
    try:
        from .kick_api import ayar_oku as _a
        ham = (_a() or {}).get("onizleme") or {}
    except Exception:
        ham = {}
    ok = {k: v for k, v in ham.items() if k in VARSAYILAN and ayar_dogrula({k: v})[1] == {}}
    return {**VARSAYILAN, **ok}


def ayar_kaydet(**alan):
    """Verilen alanları config.yaml 'onizleme' bölümüne yazar. Geçersizse servis.AyarHatasi. Anında geçerli olur."""
    from . import servis
    temiz, hata = ayar_dogrula(alan)
    if hata:
        raise servis.AyarHatasi("Önizleme ayarı geçersiz.", hata)
    c = servis._config_yukle()
    hedef = c.setdefault("onizleme", {})
    degisen = []
    for a in alan:
        if hedef.get(a, VARSAYILAN[a]) != temiz[a] or a not in hedef:
            hedef[a] = temiz[a]
            degisen.append(a)
    if degisen:
        servis._config_yaz(c)
        olay("ayar_degisti", alanlar=degisen)
        y = _y
        if y is not None:
            y._ayar_yenile(True)         # sınır/kapalı anında geçerli olsun
    return {"kaydedildi": True, "degisenler": degisen, "ayar": ayar_oku()}


# ------------------------------------------------------------------------------------------------ olay kuyruğu
_olaylar = collections.deque(maxlen=500)
_olay_no = [0]
_dinleyiciler = []
_kilit = threading.RLock()


def olay(tur, **veri):
    """Arayüz için hafif sinyal: kuyruğa ekler ve kayıtlı fonksiyonları (ÇALIŞAN İŞ PARÇACIĞINDA) çağırır."""
    with _kilit:
        _olay_no[0] += 1
        o = {"no": _olay_no[0], "tur": tur, "zaman": time.time(), **veri}
        _olaylar.append(o)
        fonks = list(_dinleyiciler)
    for f in fonks:
        try:
            f(o)
        except Exception:
            log.exception("olay dinleyicisi hata verdi")
    return o


def olaylari_al(imlec=0):
    """imlec'ten sonraki olaylar -> (liste, yeni_imlec). Türler: kullanim_degisti, sinir_doldu, kart_kare_hazir,
    adres_degisti, canliya_atlandi, durum_degisti, ayar_degisti."""
    with _kilit:
        return [o for o in _olaylar if o["no"] > imlec], _olay_no[0]


def dinle(fonksiyon):
    """Olay geldiğinde fonksiyon(olay_sozlugu) çağrılır (iş parçacığında; Qt'de queued sinyale çevir)."""
    with _kilit:
        _dinleyiciler.append(fonksiyon)
    return fonksiyon


# ------------------------------------------------------------------------------------------------ veri sayacı
class KullanimSayaci:
    def __init__(self, yol=None):
        self.yol = Path(yol) if yol else None
        self.k = threading.Lock()
        self.tarih = tr_tarih()
        self.kart = self.video = 0
        self.gecmis = {}
        self.sinir_bayt = 0
        self.sinir_bildirildi = None
        self._yazildi = 0.0
        self._olay_t = 0.0
        self._yukle()

    def _yol(self):
        return self.yol or KULLANIM_DOSYASI

    def _yukle(self):
        d = dr.json_oku(self._yol()) or {}
        if isinstance(d, dict) and d.get("tarih") == self.tarih:
            self.kart, self.video = int(d.get("kart_bayt", 0)), int(d.get("video_bayt", 0))
            self.sinir_bildirildi = d.get("sinir_bildirildi")
        if isinstance(d, dict) and isinstance(d.get("gecmis"), dict):
            self.gecmis = dict(list(d["gecmis"].items())[-30:])

    def _gun(self):
        t = tr_tarih()
        if t != self.tarih:                     # gece 00:00 (Türkiye) sıfırlama
            self.gecmis[self.tarih] = {"kart_bayt": self.kart, "video_bayt": self.video}
            self.gecmis = dict(list(self.gecmis.items())[-30:])
            self.tarih, self.kart, self.video, self.sinir_bildirildi = t, 0, 0, None
            self._yaz(True)

    def _yaz(self, zorla=False):
        if not zorla and time.time() - self._yazildi < 5:
            return
        self._yazildi = time.time()
        try:
            self._yol().parent.mkdir(parents=True, exist_ok=True)
            dr.atomik_yaz(self._yol(), {"sema": 1, "tarih": self.tarih, "kart_bayt": self.kart, "video_bayt": self.video,
                                        "sinir_bildirildi": self.sinir_bildirildi, "gecmis": self.gecmis})
        except OSError:
            log.warning("kullanım dosyası yazılamadı")

    def ekle(self, tur, n):
        if n <= 0:
            return
        yeni_doldu = False
        with self.k:
            self._gun()
            if tur == "video":
                self.video += n
            else:
                self.kart += n
            self._yaz()
            if self.doldu() and self.sinir_bildirildi != self.tarih:
                self.sinir_bildirildi, yeni_doldu = self.tarih, True
                self._yaz(True)
            gonder = time.time() - self._olay_t >= 5
            if gonder:
                self._olay_t = time.time()
        if yeni_doldu:
            olay("sinir_doldu", tarih=self.tarih)
        if gonder:
            olay("kullanim_degisti", **self.ozet())

    def doldu(self):
        s = self.sinir_bayt
        return bool(s) and (self.kart + self.video) >= s

    def ozet(self):
        with self.k:
            self._gun()
            top = self.kart + self.video
            doldu = self.doldu()
            return {"tarih": self.tarih, "bugun_bayt": top, "bugun_kart_bayt": self.kart, "bugun_video_bayt": self.video,
                    "bugun_mb": round(top / 1e6, 2), "gunluk_sinir_bayt": self.sinir_bayt,
                    "sinir_mb": round(self.sinir_bayt / 1e6, 1), "doldu": doldu, "durdu": doldu}

    def bitir(self):
        with self.k:
            self._yaz(True)


# ------------------------------------------------------------------------------------------------ yerel sayan vekil
class Vekil:
    """127.0.0.1:<port> CONNECT vekili: izinli alanlara tünel açar (proxy ayarına uyar), indirilen baytı sayar, sınırda keser."""

    def __init__(self, tur, sayac, sahte_mi=lambda: False):
        self.tur, self.sayac = tur, sayac
        self.s = None
        self.port = 0
        self.adres = ""
        self._dur = threading.Event()
        self._acik, self._acik_k, self._th = set(), threading.Lock(), None
        self._yer = threading.BoundedSemaphore(64)      # eşzamanlı tünel <= 64

    def baslat(self):
        if self.s:
            return self.adres
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", 0))
        s.listen(32)
        self.s, self.port = s, s.getsockname()[1]
        self.adres = f"http://127.0.0.1:{self.port}"
        self._dur.clear()
        self._th = threading.Thread(target=self._dongu, args=(s,), name=f"onizleme-vekil-{self.tur}", daemon=True)
        self._th.start()
        return self.adres

    def durdur(self):
        self._dur.set()
        s, self.s = self.s, None
        if s:
            for f in (lambda: s.shutdown(socket.SHUT_RDWR), s.close):     # accept()'te bekleyen iş parçacığını uyandırır
                try:
                    f()
                except OSError:
                    pass
        with self._acik_k:
            acik = list(self._acik)
            self._acik.clear()
        self._kapat(*acik)                                                  # açık tünelleri kapat
        th, self._th = self._th, None
        if th and th is not threading.current_thread():
            th.join(timeout=3)
        self.adres = ""

    def _dongu(self, s):
        while not self._dur.is_set():
            try:
                c, _ = s.accept()
            except OSError:
                return
            if self._dur.is_set():
                self._kapat(c)
                return
            threading.Thread(target=self._tunel, args=(c,), daemon=True).start()

    @staticmethod
    def _kapat(*soketler):
        for x in soketler:
            try:
                x.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                x.close()
            except OSError:
                pass

    def _hata(self, c, kod):
        try:
            c.sendall(f"HTTP/1.1 {kod} x\r\nConnection: close\r\nContent-Length: 0\r\n\r\n".encode())
        except OSError:
            pass
        self._kapat(c)

    def _tunel(self, c):
        if not self._yer.acquire(blocking=False):
            return self._hata(c, 503)
        with self._acik_k:
            self._acik.add(c)
        try:
            self._tunel_ic(c)
        finally:
            with self._acik_k:
                self._acik.discard(c)
            self._yer.release()

    @staticmethod
    def _ozel_ip(ip):
        import ipaddress
        a = ipaddress.ip_address(ip.split("%")[0])
        return a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast or a.is_unspecified

    def _tunel_ic(self, c):
        u = None
        try:
            c.settimeout(20)
            buf = b""
            while b"\r\n\r\n" not in buf and len(buf) < 8192:
                d = c.recv(4096)
                if not d:
                    return self._kapat(c)
                buf += d
            ilk = buf.split(b"\r\n", 1)[0].decode("latin-1").split()
            if len(ilk) < 2 or ilk[0] != "CONNECT":
                return self._hata(c, 405)
            host, _, port = ilk[1].rpartition(":")
            if port != "443" or not host_izinli(host):
                log.warning("izin dışı tünel reddedildi: %s", ilk[1][:80])
                return self._hata(c, 403)
            if self.sayac.doldu():
                return self._hata(c, 503)
            proxy = ag.proxy_adresi()
            if proxy:
                u = socket.create_connection(ag.host_port(proxy), timeout=20)
                u.sendall(f"CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n".encode())
                yanit = b""
                while b"\r\n\r\n" not in yanit and len(yanit) < 8192:
                    d = u.recv(4096)
                    if not d:
                        break
                    yanit += d
                if b" 200" not in yanit.split(b"\r\n", 1)[0]:
                    return self._hata(c, 502)
                c.sendall(yanit)                    # 200 Connection established
            else:
                infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
                adresler = [x[4][0] for x in infos]
                if not adresler or any(self._ozel_ip(a) for a in adresler):
                    log.warning("özel/loopback adrese çözülen alan reddedildi: %s", host[:60])
                    return self._hata(c, 403)
                # IPv4 adreslerini öne alarak sırayla bağlanmayı dene
                sirali_adresler = sorted(set(adresler), key=lambda ip: 1 if ":" in ip else 0)
                u = None
                son_hata = None
                for hedef_ip in sirali_adresler:
                    try:
                        u = socket.create_connection((hedef_ip, 443), timeout=15)
                        break
                    except OSError as e:
                        son_hata = e
                        continue
                if not u:
                    log.warning("hedefe bağlanılamadı (%s): %s", host[:60], son_hata)
                    return self._hata(c, 502)
                c.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            with self._acik_k:
                self._acik.add(u)
            c.settimeout(60)             # boşta zaman aşımı
            u.settimeout(60)
            threading.Thread(target=self._boru, args=(u, c, True), daemon=True).start()
            self._boru(c, u, False)
        except (OSError, ValueError):
            self._kapat(c, *([u] if u else []))

    def _boru(self, a, b, sayilsin):
        try:
            while True:
                d = a.recv(65536)
                if not d:
                    break
                if sayilsin:
                    self.sayac.ekle(self.tur, len(d))
                    if self.sayac.doldu():
                        break
                b.sendall(d)
        except OSError:
            pass
        finally:
            self._kapat(a, b)


# ------------------------------------------------------------------------------------------------ saat farkı
class SaatFarki:
    """Makine saati ile Kick (HTTP Date) arasındaki fark; sunucu_saati = time.time() + deger."""

    def __init__(self):
        self.ornek = collections.deque(maxlen=24)

    def gozle(self, tarih_basligi, t0, t1):
        try:
            d = parsedate_to_datetime(tarih_basligi).timestamp()
        except (TypeError, ValueError):
            return
        self.ornek.append(d + 0.5 - (t0 + t1) / 2)      # Date saniye çözünürlüklü: ortalama +0,5

    @property
    def deger(self):
        return statistics.median(self.ornek) if self.ornek else 0.0


# ------------------------------------------------------------------------------------------------ playlist
def playlist_coz(metin):
    """HLS medya playlist metni -> {segmentler:[{no,url,sure,pdt,pts}], hedef_sn, ilk_no, prefetch:[url], pts_pdt_farki}.
    pts: Kick/IVS'de ilk parçanın PTS'i = X-NET-LIVE-VIDEO-ELAPSED-SECS (+0,033). pts_pdt_farki: PDT - PTS (sabit)."""
    seg, pre, ilk_no, elapsed, hedef = [], [], 0, None, 6.0
    sure, pdt, ep = None, None, None
    for l in metin.splitlines():
        l = l.strip()
        if l.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            ilk_no = int(float(l.split(":", 1)[1]))
        elif l.startswith("#EXT-X-NET-LIVE-VIDEO-ELAPSED-SECS:"):
            elapsed = float(l.split(":", 1)[1])
        elif l.startswith("#EXT-X-TARGETDURATION:"):
            hedef = float(l.split(":", 1)[1])
        elif l.startswith("#EXT-X-PROGRAM-DATE-TIME:"):
            try:
                pdt = datetime.fromisoformat(l.split(":", 1)[1].replace("Z", "+00:00")).timestamp()
            except ValueError:
                pdt = None
        elif l.startswith("#EXTINF:"):
            try:
                sure = float(l[8:].split(",")[0])
            except ValueError:
                sure = None
        elif l.startswith("#EXT-X-PREFETCH:") and url_izinli(l.split(":", 1)[1]):
            pre.append(l.split(":", 1)[1])
        elif l and not l.startswith("#") and sure is not None:
            if url_izinli(l):
                n = ilk_no + len(seg)
                pts = (elapsed + sum(s["sure"] for s in seg)) + PTS_KAYMA if elapsed is not None else None
                seg.append({"no": n, "url": l, "sure": sure, "pdt": pdt, "pts": pts})
            sure = None
            if pdt is not None:
                pdt = None      # bir sonraki parçanın PDT'si ya etiketten ya da ekleme ile bulunur
    # eksik PDT'leri komşudan doldur
    for i, s in enumerate(seg):
        if s["pdt"] is None and i > 0 and seg[i - 1]["pdt"] is not None:
            s["pdt"] = seg[i - 1]["pdt"] + seg[i - 1]["sure"]
    fark = None
    for s in seg:
        if s["pdt"] is not None and s["pts"] is not None:
            fark = s["pdt"] - s["pts"]
            break
    return {"segmentler": seg, "hedef_sn": hedef, "ilk_no": ilk_no, "prefetch": pre, "pts_pdt_farki": fark}


# ------------------------------------------------------------------------------------------------ kanal durumu
class _Kanal:
    def __init__(self, slug):
        self.slug = slug
        self.url360 = self.url160 = self.url720 = self.url1080 = ""
        self.alinma = 0.0
        self.pts_pdt_farki = None
        self.pdt_ilk = 0.0
        self.hata = ""
        self.hata_t = 0.0
        self.kart_son = 0.0              # son başarılı kare zamanı
        self.kart_deneme = 0.0
        self.kart_goruldu = 0.0          # kart_kare() ile son verilen kare zamanı
        self.kart_bayt = collections.deque(maxlen=20)
        self.engel_bitis = 0.0
        self.ardisik_hata = 0
        self.detay = False
        self.chat_imlec = None
        self.chat_kuyruk = collections.deque(maxlen=2000)
        self.chat_gecikme = collections.deque(maxlen=50)   # varış - created_at (düzeltilmiş), sn
        self.konum_t = 0.0
        self.geride = 0.0
        self.en_dusuk = None
        self.atlama = 0
        self.son_konum = None
        self.gosterilen_kayma = None
        self.dk_say = 0
        self.dk_bayt = 0
        self.kilit = threading.Lock()


class Yonetici:
    """Tek örnek: kart iş parçacığı + chat/bakım iş parçacığı."""

    def __init__(self, sayac=None, sahte=False, kare_klasoru=None, kullanim_yolu=None):
        self.sayac = sayac or KullanimSayaci(kullanim_yolu)
        self.sahte = sahte
        self.kare_klasoru = Path(kare_klasoru) if kare_klasoru else None
        self.kanallar = {}
        self.saat = SaatFarki()
        self.kart_vekil = Vekil("kart", self.sayac)
        self.video_vekil = Vekil("video", self.sayac)
        self.gorunur = True
        self.detay_kanal = ""
        self.ayar = dict(VARSAYILAN)
        self._ayar_t = 0.0
        self._dur = threading.Event()
        self._is = []
        self._kesit_t = (0.0, False)
        self._canli = ({}, 0.0)
        self.sahte_canli = None          # sahte modda {slug,...}; None = ayar listesindeki herkes canlı
        self._baslangic = time.time()
        self._uyan = threading.Event()   # detay_acik: bakım döngüsünü hemen uyandırır (boştayken 0,5 sn yerine 2 sn uyku)
        self.bekci = {"durdu": False, "rss_mb": 0.0, "esik_mb": float(VARSAYILAN["bekci_mb"]), "zaman": 0.0}
        self.bekci_rss = rss_mb          # test: değiştirilebilir

    # ---- yaşam döngüsü
    def baslat(self):
        _log_kur()
        self._dur.clear()
        self._ayar_yenile(True)
        self._is = [threading.Thread(target=self._kart_dongusu, name="onizleme-kart", daemon=True),
                    threading.Thread(target=self._bakim_dongusu, name="onizleme-chat", daemon=True),
                    threading.Thread(target=self._bekci_dongusu, name="onizleme-bekci", daemon=True)]
        for t in self._is:
            t.start()
        log.info("önizleme başladı (sahte=%s)", self.sahte)

    def durdur(self):
        self._dur.set()
        for t in self._is:
            t.join(timeout=5)
        self.kart_vekil.durdur()
        self.video_vekil.durdur()
        self.sayac.bitir()

    # ---- bellek bekçisi (Qt'siz): uygulama süreci RSS > eşik -> önizleme (kartlar + detay video) durur; chat/kesit etkilenmez
    def bekci_kontrol(self):
        """Bir ölçüm yapar (10 sn'de bir döngüden çağrılır; testte doğrudan). Kendiliğinden yeniden AÇMAZ (salınım olmasın)."""
        self._ayar_yenile()
        rss, esik = float(self.bekci_rss()), float(self.ayar["bekci_mb"])
        b = self.bekci
        b["rss_mb"], b["esik_mb"] = round(rss, 1), esik
        if rss > esik and not b["durdu"]:
            b["durdu"], b["zaman"] = True, time.time()
            log.warning("BEKCI: uygulama RSS %.0f MB > eşik %.0f MB -> önizleme durduruldu (chat/kesit sürüyor)", rss, esik)
            olay("bekci_durdurdu", rss_mb=b["rss_mb"], esik_mb=esik)
        return dict(b)

    def bekci_ac(self):
        b = self.bekci
        if b["durdu"]:
            b["durdu"], b["zaman"] = False, time.time()
            for k in self.kanallar.values():
                k.ardisik_hata, k.engel_bitis = 0, 0.0
            log.info("BEKCI: önizleme kullanıcı isteğiyle yeniden açıldı (RSS %.0f MB, eşik %.0f MB)", b["rss_mb"], b["esik_mb"])
            olay("bekci_acildi", rss_mb=b["rss_mb"], esik_mb=b["esik_mb"])
        return dict(b)

    def _bekci_dongusu(self):
        while not self._dur.wait(BEKCI_ARALIK_SN):
            try:
                self.bekci_kontrol()
            except Exception:
                log.exception("bekçi hatası (sessizce sürüyor)")

    def _ayar_yenile(self, zorla=False):
        if zorla or time.time() - self._ayar_t > 5:
            self._ayar_t = time.time()
            yeni = ayar_oku()
            if yeni != self.ayar:
                self.ayar = yeni
            self.sayac.sinir_bayt = int(yeni["gunluk_sinir_mb"] * 1e6) if yeni["gunluk_sinir_mb"] else 0

    def kanal(self, slug):
        slug = (slug or "").lower()
        if not slug_gecerli(slug):
            raise ValueError("geçersiz yayıncı adı")
        with _kilit:
            return self.kanallar.setdefault(slug, _Kanal(slug))

    # ---- durum
    def canli_mi(self, slug):
        if self.sahte:
            return self.sahte_canli is None or slug in self.sahte_canli
        from . import yayin_bilgisi
        b, yas = yayin_bilgisi.oku()
        return bool((b.get(slug) or {}).get("canli")) and yas is not None and yas < 300

    def kesit_iniyor(self):
        t, v = self._kesit_t
        if time.time() - t > 3:
            try:
                from .kesit.api import motor_durumu
                v = motor_durumu().durum == "iniyor"
            except Exception:
                v = False
            self._kesit_t = (time.time(), v)
        return v

    def durum(self, slug):
        a = self.ayar
        k = self.kanal(slug)
        if a["kapali"]:
            d, m = "kapali", "Önizleme kapalı."
        elif self.bekci["durdu"]:
            d, m = "bekci_durdu", "Uygulama çok bellek kullandığı için önizleme durduruldu. Yeniden açabilirsiniz."
        elif self.sayac.doldu():
            d, m = "sinir_doldu", "Günlük veri sınırı doldu; önizleme yarın yeniden başlar."
        elif not self.canli_mi(k.slug):
            d, m = "cevrimdisi", "Yayıncı şu an canlı değil."
        elif k.engel_bitis > time.time():
            d, m = "hata", "Kick geçici olarak engelledi; önizleme bir süre bekliyor."
        elif k.hata and time.time() - k.hata_t < 120:
            d, m = "hata", k.hata
        elif not a["detay_video"] and self.detay_kanal == k.slug:
            d, m = "detay_kapali", "Canlı video ayarlardan kapatılmış."
        else:
            d, m = "calisiyor", ""
        return {"durum": d, "mesaj": m, "kesit_iniyor": self.kesit_iniyor(),
                "kart_aralik_sn": self.kart_araligi(), "detay_kanal": self.detay_kanal, "bekci": dict(self.bekci)}

    def kart_araligi(self):
        return self.ayar["kart_sikligi_sn"] if self.gorunur else 60

    def _hata_yaz(self, k, e, engel=False):
        k.ardisik_hata += 1
        k.hata, k.hata_t = metni_temizle(f"{type(e).__name__}: {e}"), time.time()
        if engel:
            k.engel_bitis = time.time() + ENGEL_BEKLEME_SN
            log.warning("Kick engeli (%s): %d dk geri çekiliyorum", k.slug, ENGEL_BEKLEME_SN // 60)
        else:
            log.warning("%s: %s", k.slug, k.hata)
        olay("durum_degisti", kanal=k.slug, **{"durum": "hata"})

    # ---- ağ
    def _oturum(self, vekil):
        import requests
        s = requests.Session()
        s.trust_env = False
        a = vekil.baslat()
        s.proxies = {"https": a, "http": a}
        return s

    def _al(self, vekil, url, k, **kw):
        """İzinli URL'yi vekil üzerinden çeker; 403/429 -> engel. Dönüş: requests.Response."""
        if not url_izinli(url):
            raise ValueError("izin dışı adres")
        s = self._oturum(vekil)
        t0 = time.time()
        r = s.get(url, timeout=kw.pop("timeout", 20), allow_redirects=False, **kw)
        self.saat.gozle(r.headers.get("Date"), t0, time.time())
        if r.status_code in (403, 429):
            raise _Engel(f"Kick {r.status_code} verdi")
        return r

    def _cikar(self, k, vekil):
        """yt-dlp ile medya playlist adreslerini çıkarır; detay video için HD varyantlar saklanır."""
        if self.sahte:
            k.url360, k.url160, k.alinma, k.pts_pdt_farki = "sahte://360", "sahte://160", time.time(), 0.0
            k.url720 = k.url1080 = "sahte://1080"
            return
        import yt_dlp
        o = {"quiet": True, "no_warnings": True, "skip_download": True, "socket_timeout": 30, "retries": 1,
             "extractor_retries": 1, "proxy": vekil.baslat()}
        try:
            with yt_dlp.YoutubeDL(o) as y:
                info = y.extract_info(f"https://kick.com/{k.slug}", download=False)
        except Exception as e:
            m = str(e)
            if re.search(r"\b(403|429)\b|cloudflare", m, re.I):
                raise _Engel("Kick engel verdi (yt-dlp)")
            raise RuntimeError("Yayın adresi alınamadı: " + metni_temizle(m.splitlines()[-1], 100))
        u = {}
        for x in (info or {}).get("formats") or []:
            h, url = x.get("height"), x.get("url") or ""
            if h in (160, 360, 720, 1080) and "m3u8" in str(x.get("protocol")) and url_izinli(url) and h not in u:
                u[h] = url
        if not any(h in u for h in (720, 1080)):
            raise RuntimeError("Yayında en az 720p HD akış bulunamadı.")
        k.url360, k.url160 = u.get(360, ""), u.get(160, "")
        k.url720, k.url1080, k.alinma = u.get(720, ""), u.get(1080, ""), time.time()

    def adres_hazirla(self, slug, zorla=False):
        k = self.kanal(slug)
        with k.kilit:
            if k.engel_bitis > time.time():
                raise _Engel("Kick engeli sürüyor")
            if zorla or not (k.url1080 or k.url720) or time.time() - k.alinma > ADRES_OMUR_SN:
                eski = k.url1080 or k.url720
                try:
                    self._cikar(k, self.video_vekil)
                    k.ardisik_hata = 0
                except _Engel as e:
                    self._hata_yaz(k, e, True)
                    raise
                except Exception as e:
                    self._hata_yaz(k, e)
                    raise RuntimeError(k.hata) from None
                if eski and eski != (k.url1080 or k.url720):
                    olay("adres_degisti", kanal=k.slug)
            return k

    # ---- kart
    def kare_yolu(self, slug):
        return (self.kare_klasoru or KARE_KLASORU) / f"{slug}.jpg"

    def _kare_sahte(self, k):
        from PIL import Image, ImageDraw
        yol = self.kare_yolu(k.slug)
        yol.parent.mkdir(parents=True, exist_ok=True)
        n = int(time.time() // 1) % 255
        im = Image.new("RGB", (284, 160), (30, (n * 3) % 255, 90 + n // 3))
        ImageDraw.Draw(im).text((10, 70), f"{k.slug} {time.strftime('%H:%M:%S')}", fill=(255, 255, 255))
        gecici = yol.with_name(yol.name + ".tmp.jpg")
        im.save(gecici, "JPEG", quality=70)
        os.replace(gecici, yol)
        self.sayac.ekle("kart", KART_BAYT_ORTALAMA)
        return yol

    def kare_al(self, k):
        """Bir kart karesi: 160p playlist + son parçanın ilk 24 KB'ı -> JPEG. Dönüş: yol."""
        if self.sahte:
            return self._kare_sahte(k)
        self.adres_hazirla(k.slug)
        if not k.url160:
            raise RuntimeError("160p akış yok.")
        bayt0 = self.sayac.kart
        for deneme in range(2):
            r = self._al(self.kart_vekil, k.url160, k)
            if r.status_code in (404, 410) and deneme == 0:
                self.adres_hazirla(k.slug, zorla=True)
                continue
            _kontrol(r)
            break
        pl = playlist_coz(r.text)
        segs = pl["segmentler"]
        if not segs:
            raise RuntimeError("Playlist boş.")
        url = segs[-1]["url"]                    # en son TAMAMLANMIŞ parça (PREFETCH'ler hariç)
        kare = None
        for aralik in KART_RANGE:
            h = {"Range": f"bytes=0-{aralik - 1}"} if aralik else {}
            r2 = self._al(self.kart_vekil, url, k, headers=h, stream=True)
            try:
                if r2.status_code not in (200, 206):
                    _kontrol(r2)
                sinir = aralik if (aralik and r2.status_code == 206) else KART_TAM_MAX
                veri = bytearray()
                for p in r2.iter_content(16384):
                    veri += p
                    if len(veri) >= sinir:
                        break
            finally:
                r2.close()
            kare = self._jpeg(bytes(veri))
            if kare:
                break
        if not kare:
            raise RuntimeError("Karede görüntü çözülemedi.")
        yol = self.kare_yolu(k.slug)
        yol.parent.mkdir(parents=True, exist_ok=True)
        gecici = yol.with_name(yol.name + ".tmp.jpg")
        gecici.write_bytes(kare)
        os.replace(gecici, yol)
        k.kart_bayt.append(self.sayac.kart - bayt0)
        k.dk_say += 1
        k.dk_bayt += self.sayac.kart - bayt0
        return yol

    @staticmethod
    def _jpeg(veri):
        """MPEG-TS baytlarından ilk anahtar kareyi JPEG'e çevirir; eksik/bozuksa None. nice 15 + ionice idle, tek iş parçacığı,
        donanım hızlandırma YOK (tek kare için CPU daha ucuz). Kare bellekte tutulmaz: çağıran dosyaya yazıp bırakır."""
        try:
            p = subprocess.run(_oncelik_onek() + ["ffmpeg", "-v", "error", "-xerror", "-threads", "1", "-filter_threads", "1", "-skip_frame", "nokey",
                                "-f", "mpegts", "-i", "pipe:0", "-frames:v", "1", "-q:v", "4", "-f", "image2pipe",
                                "-vcodec", "mjpeg", "pipe:1"], input=veri, capture_output=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return p.stdout if p.returncode == 0 and p.stdout[:2] == b"\xff\xd8" and len(p.stdout) > 800 else None

    def _kart_dongusu(self):
        while not self._dur.is_set():
            try:
                self._ayar_yenile()
                bekle = 1.0
                if self.ayar["kapali"] or self.bekci["durdu"] or self.sayac.doldu() or self.kesit_iniyor():
                    self._dur.wait(2.0)
                    continue
                simdi = time.time()
                aralik = max(self.kart_araligi(), KART_ARALIK_MIN_SN)
                for slug in self._izlenenler():
                    if self._dur.is_set():
                        break
                    k = self.kanal(slug)
                    if slug == self.detay_kanal and self.ayar["detay_video"]:
                        continue                               # detay videosu açık: o kanalın kartı durur
                    if k.engel_bitis > simdi or not self.canli_mi(slug):
                        continue
                    ek = min(300, 15 * 2 ** min(k.ardisik_hata, 5)) if k.ardisik_hata else 0
                    if simdi - k.kart_deneme < aralik + ek:
                        continue
                    k.kart_deneme = simdi
                    try:
                        yol = self.kare_al(k)
                        k.kart_son, k.ardisik_hata, k.hata = time.time(), 0, ""
                        olay("kart_kare_hazir", kanal=slug, yol=str(yol), zaman=k.kart_son)
                    except _Engel as e:
                        self._hata_yaz(k, e, True)
                    except Exception as e:
                        self._hata_yaz(k, e)
                    if self.kesit_iniyor():
                        break
                self._dur.wait(bekle)
            except Exception:
                log.exception("kart döngüsü hatası (sessizce sürüyor)")
                self._dur.wait(5)

    def _izlenenler(self):
        try:
            from .kick_api import ayar_oku as _a
            return [s.lower() for s in (_a().get("yayincilar") or []) if slug_gecerli(s.lower())]
        except Exception:
            return list(self.kanallar)

    # ---- chat (canlı akış, tek tek)
    def _bakim_dongusu(self):
        while not self._dur.is_set():
            try:
                self._ayar_yenile()
                kn = self.detay_kanal
                if kn:
                    self._chat_cek(self.kanal(kn))
                self.sayac.ozet()                       # gece sıfırlaması tetiklenir
                self._ozet_logla()
            except Exception:
                log.exception("chat döngüsü hatası (sessizce sürüyor)")
            if self.detay_kanal:
                self._dur.wait(0.5)
            else:                                   # detay kapalı: boşta, 2 sn'de bir (detay_acik uyandırır)
                self._uyan.wait(2.0)
                self._uyan.clear()

    _log_t = 0.0
    _log_dk = 0.0

    def _ozet_logla(self):
        """Detay açıkken 10 sn'de bir tek satır ÖZET; her dakika kart özeti. Jeton/URL içermez (metni_temizle)."""
        simdi = time.time()
        kn = self.detay_kanal
        if kn and simdi - self._log_t >= 10:
            self._log_t = simdi
            k = self.kanal(kn)
            r = k.son_konum
            if r and simdi - k.konum_t < 15:
                u = self.sayac.ozet()
                gk = k.gosterilen_kayma
                log.info(metni_temizle(
                    "OZET kanal=%s pdt=%.1f geride=%.1f ham=%.1f en_dusuk=%.1f chat_kayma=%s chat_kayma_tahmin=%.1f chat_gecikme=%.1f "
                    "saat_farki=%.1f gecerli=%d kart_mb=%.2f video_mb=%.2f atlama=%d" % (
                        kn, r.get("oynatilan_pdt", 0), r.get("canli_geride_sn", 0), r.get("geride_ham_sn", 0),
                        r.get("en_dusuk_geride_sn", 0), "-" if gk is None else "%.1f" % gk, r.get("chat_kaymasi_sn", 0),
                        r.get("chat_gecikmesi_sn", 0), self.saat.deger, 1 if r.get("gecerli") else 0,
                        u["bugun_kart_bayt"] / 1e6, u["bugun_video_bayt"] / 1e6, k.atlama), 400))
        if simdi - self._log_dk >= 60:
            ilk = self._log_dk == 0.0
            self._log_dk = simdi
            if not ilk:
                for s, k in list(self.kanallar.items()):
                    if k.dk_say:
                        log.info("KART kanal=%s kare=%d kb=%.1f", s, k.dk_say, k.dk_bayt / 1024)
                    k.dk_say = k.dk_bayt = 0

    def _chat_cek(self, k):
        if self.sahte:
            self._chat_sahte(k)
            return
        if k.chat_imlec is None:
            k.chat_imlec = chat_mod.chat_akisi(k.slug, 1).imlec
            return
        s = chat_mod.chat_yeni(k.slug, k.chat_imlec, 500)
        k.chat_imlec = s.imlec
        simdi = time.time() + self.saat.deger
        for m in s.mesajlar:
            k.chat_kuyruk.append(m)
            if simdi - m.zaman < 120:
                k.chat_gecikme.append(max(0.0, simdi - m.zaman))

    def _chat_sahte(self, k):
        from .chat import ChatMesaj, Parca
        simdi = time.time()
        if simdi - getattr(k, "_sahte_chat_t", 0) < 0.7:
            return
        k._sahte_chat_t = simdi
        n = getattr(k, "_sahte_n", 0) + 1
        k._sahte_n = n
        yaz = ("oha", "ahahah", "KEKW", "helal", "ne oluyor", "sjsjsj")[n % 6]
        k.chat_kuyruk.append(ChatMesaj(zaman=simdi - 1.0, saat=time.strftime("%H:%M:%S"), mesaj_id=f"sahte-{n}",
                                       nick=f"izleyici{n % 40}", renk=("#FF5555", "#55FF55", "#5599FF")[n % 3],
                                       icerik=yaz, parcalar=[Parca("metin", yaz)]))
        k.chat_gecikme.append(1.0)

    # ---- konum / gecikme
    def konum(self, slug, time_pos, chat_zamani=None):
        """_konum_ic + son sonucu saklar (10 sn'lik log özeti için). chat_zamani: arayüzün o an gösterdiği en yeni chat
        satırının created_at'i; verilirse sonuca gosterilen_kayma_sn = oynatilan_pdt - chat_zamani eklenir (+ = chat geride)."""
        r = self._konum_ic(slug, time_pos)
        if chat_zamani and r.get("gecerli"):
            r["gosterilen_kayma_sn"] = round(r["oynatilan_pdt"] - float(chat_zamani), 2)
        k = self.kanal(slug)
        k.son_konum = r
        if "gosterilen_kayma_sn" in r:
            k.gosterilen_kayma = r["gosterilen_kayma_sn"]
        return r

    def _konum_ic(self, slug, time_pos):
        """mpv time-pos (rebase-start-time=no) -> {oynatilan_pdt, canli_geride_sn, en_dusuk_geride_sn, atla, ...}."""
        k = self.kanal(slug)
        fark = k.pts_pdt_farki
        if fark is None or time_pos is None:
            return {"gecerli": False, "oynatilan_pdt": 0.0, "canli_geride_sn": 0.0, "en_dusuk_geride_sn": 0.0, "atla": False,
                    "chat_kaymasi_sn": 0.0, "chat_gecikmesi_sn": self.chat_gecikmesi(k)}
        pdt = float(time_pos) + fark
        ham = time.time() + self.saat.deger - pdt
        if ham < -60.0 or ham > 300.0:      # eşleme tutmuyor (rebase-start-time=no kullanılmıyor ya da yayın yeniden başladı)
            log.warning("konum eşlemesi tutarsız (%s): time_pos=%.1f fark=%.1f ham_geride=%.1f", slug, float(time_pos), fark, ham)
            return {"gecerli": False, "oynatilan_pdt": pdt, "canli_geride_sn": 0.0, "en_dusuk_geride_sn": 0.0, "atla": False,
                    "chat_kaymasi_sn": 0.0, "chat_gecikmesi_sn": self.chat_gecikmesi(k), "geride_ham_sn": round(ham, 1)}
        geride = max(0.0, ham)
        with k.kilit:
            k.konum_t, k.geride = time.time(), geride
            if k.en_dusuk is None or geride < k.en_dusuk:
                k.en_dusuk = geride
            atla = geride > k.en_dusuk + ATLAMA_PAYI_SN
            alt = k.en_dusuk
        return {"gecerli": True, "oynatilan_pdt": pdt, "canli_geride_sn": round(geride, 2), "en_dusuk_geride_sn": round(alt, 2),
                "atla": atla, "geride_ham_sn": round(ham, 1), "chat_kaymasi_sn": self.chat_kaymasi(k, geride), "chat_gecikmesi_sn": self.chat_gecikmesi(k)}

    @staticmethod
    def chat_gecikmesi(k):
        return round(statistics.median(k.chat_gecikme), 2) if len(k.chat_gecikme) >= 3 else 1.5   # ölçüm: ~1,5 sn

    def chat_kaymasi(self, k, geride):
        """Video ile hizalı gösterilen chat'in kalan kayması (sn). 0 = hizalı. >0 = chat videodan GEÇ kalıyor
        (webhook gecikmesi, videonun geriliğinden büyük). Hizalama arayüzde: mesaj created_at <= oynatılan PDT iken gösterilir."""
        return round(max(0.0, self.chat_gecikmesi(k) - geride), 2)


class _Engel(Exception):
    pass


# ------------------------------------------------------------------------------------------------ tekil yönetici ve genel API
_y = None
_yk = threading.Lock()


def _yon(olustur=True):
    global _y
    with _yk:
        if _y is None and olustur:
            _y = Yonetici(sahte=os.environ.get("ONIZLEME_SAHTE") == "1")
        return _y


def baslat(sahte=None, **ozel):
    """İş parçacıklarını başlatır (arayüz açılışında bir kez). sahte=True: ağsız taklit mod. ozel: test için
    kare_klasoru, kullanim_yolu, sahte_canli."""
    global _y
    with _yk:
        if _y is not None:
            return _y
        sc = ozel.pop("sahte_canli", None)
        _y = Yonetici(sahte=(os.environ.get("ONIZLEME_SAHTE") == "1") if sahte is None else bool(sahte), **ozel)
        _y.sahte_canli = sc
    _y.baslat()
    return _y


def durdur():
    global _y
    with _yk:
        y, _y = _y, None
    if y:
        y.durdur()
        log.info("önizleme durdu")


def calisiyor_mu():
    y = _yon(False)
    return bool(y and y._is and any(t.is_alive() for t in y._is))


def kullanim():
    y = _yon()
    y._ayar_yenile()
    return y.sayac.ozet()


def tahmin(canli_sayisi, kart_sn=None):
    """-> {kart_mb_saat, detay_mb_saat, sinirla_kalan_sn}. Ölçülen ortalama kare baytı kullanılır."""
    y = _yon()
    ort = [b for k in y.kanallar.values() for b in k.kart_bayt]
    bayt = statistics.mean(ort) if len(ort) >= 5 else KART_BAYT_ORTALAMA
    sn = kart_sn or y.ayar["kart_sikligi_sn"]
    kart = max(0, int(canli_sayisi)) * (3600 / sn) * bayt / 1e6
    detay = DETAY_MB_SAAT
    kalan = 0
    if y.sayac.sinir_bayt:
        hiz = (kart + detay) / 3600 * 1e6            # bayt/sn: kartlar + bir detay videosu
        kalan = int(max(0, y.sayac.sinir_bayt - (y.sayac.kart + y.sayac.video)) / hiz) if hiz else 0
    return {"kart_mb_saat": round(kart, 1), "detay_mb_saat": detay, "sinirla_kalan_sn": kalan}


def gorunur(acik):
    _yon().gorunur = bool(acik)


def detay_acik(kanal):
    """Yayıncı Detay açılınca kanal adı, kapanınca "" ver. Açılınca: kart durur, chat akışı başlar, adres ön-hazırlanır."""
    y = _yon()
    kanal = (kanal or "").lower()
    onceki = y.detay_kanal
    if kanal and not slug_gecerli(kanal):
        raise ValueError("geçersiz yayıncı adı")
    y.detay_kanal = kanal
    y._uyan.set()
    if onceki and onceki != kanal:
        k = y.kanallar.get(onceki)
        if k:
            k.chat_imlec, k.en_dusuk = None, None
            k.chat_kuyruk.clear()
    if kanal:
        k = y.kanal(kanal)
        k.chat_imlec, k.en_dusuk = None, None
        if y.ayar["detay_video"] and not y.ayar["kapali"]:
            threading.Thread(target=lambda: _sessiz(y.adres_hazirla, kanal), daemon=True).start()
    return {"detay_kanal": y.detay_kanal}


def _sessiz(f, *a):
    try:
        f(*a)
    except Exception as e:
        log.info("ön-hazırlık: %s", metni_temizle(e))


def kart_kare(kanal):
    """-> {yol, zaman, yeni, canli, son_kapak_yol, son_yayin_bitis}; kare yoksa yol "" ve zaman 0."""
    y = _yon()
    k = y.kanal(kanal)
    yol = y.kare_yolu(k.slug)
    var = k.kart_son and yol.exists()
    yeni = bool(var and k.kart_son > k.kart_goruldu)
    if var:
        k.kart_goruldu = k.kart_son
    kapak, bitis = "", 0.0
    try:
        from . import yayin_bilgisi
        b, _ = yayin_bilgisi.oku()
        kapak = (b.get(k.slug) or {}).get("thumbnail_yol") or ""
        bitis = float((b.get(k.slug) or {}).get("son_canli_zamani") or 0.0)
    except Exception:
        pass
    return {"yol": str(yol) if var else "", "zaman": float(k.kart_son) if var else 0.0, "yeni": yeni,
            "canli": y.canli_mi(k.slug), "son_kapak_yol": kapak, "son_yayin_bitis": bitis}


def adresi(kanal, zorla=False, kalite=1080):
    """Video oturumu bilgisi (ENGELLEYEBİLİR: ilk çağrıda yt-dlp ~2-30 sn; arayüz iş parçacığından çağırsın).
    Hata: RuntimeError(Türkçe mesaj). -> {url, gecerli_bitis, pdt_ilk, pts_pdt_farki, saat_farki_sn, hedef_sn, sahte, mpv}."""
    y = _yon()
    a = y.ayar
    if a["kapali"] or (not a["detay_video"] and not zorla):     # zorla: tek seferlik [Videoyu aç]; tam kapalıyı aşmaz
        raise RuntimeError("Canlı video kapalı (ayarlardan açılabilir).")
    if y.bekci["durdu"]:
        raise RuntimeError("Uygulama çok bellek kullandığı için önizleme durduruldu.")
    if y.sayac.doldu():
        raise RuntimeError("Günlük veri sınırı doldu.")
    k = y.adres_hazirla(kanal)
    if y.sahte:
        pdt0 = time.time() - 6.0
        k.pts_pdt_farki, k.pdt_ilk = pdt0, pdt0
        url = f"av://lavfi:testsrc2=size=640x360:rate=30,format=yuv420p"
    else:
        kalite = int(kalite) if str(kalite).isdigit() else 1080
        if kalite not in (720, 1080): kalite = 1080
        url = k.url720 if kalite == 720 else k.url1080
        if not url: url = k.url720
        if not url: raise RuntimeError("Bu yayında 720p veya 1080p HD akış bulunmuyor.")
        r = y._al(y.video_vekil, url, k)
        _kontrol(r)
        pl = playlist_coz(r.text)
        if pl["pts_pdt_farki"] is None or not pl["segmentler"]:
            raise RuntimeError("Yayın zamanı çözülemedi (playlist biçimi değişmiş olabilir).")
        k.pts_pdt_farki = pl["pts_pdt_farki"]
        s = pl["segmentler"]
        k.pdt_ilk = s[max(0, len(s) - 1)]["pdt"]
    k.en_dusuk = None
    return {"url": url, "kaliteler": [1080, 720] if y.sahte or k.url1080 else [720], "gecerli_bitis": k.alinma + ADRES_OMUR_SN, "pdt_ilk": float(k.pdt_ilk),
            "pts_pdt_farki": float(k.pts_pdt_farki), "saat_farki_sn": round(y.saat.deger, 2),
            "hedef_sn": 2.0, "sahte": y.sahte, "mpv": mpv_secenekleri()}


# mpv için ÖNERİLEN seçenekler (python-mpv: mpv.MPV(**secenekler) / mpv_set_option_string; '-' yerine '_' python-mpv'de otomatik)
_BEYAZ = "protocol_whitelist=%{}%{}".format(len("https,tls,tcp,crypto,http"), "https,tls,tcp,crypto,http")   # file/data/pipe YOK
MPV_SECENEKLERI = {
    "config": "no", "load-unsafe-playlists": "no", "input-ipc-server": "", "input-default-bindings": "no",
    "input-conf": "/dev/null", "osc": "no", "osd-level": "0", "load-scripts": "no", "ytdl": "no",
    "profile": "low-latency", "cache": "yes", "demuxer-max-bytes": "32MiB", "demuxer-readahead-secs": "10",
    "demuxer-lavf-o": "live_start_index=-1," + _BEYAZ, "stream-lavf-o": _BEYAZ,
    "rebase-start-time": "no", "network-timeout": "15", "audio": "no", "mute": "yes",
    # Donanım çözme (ölçüldü, libmpv OpenGL render API + Wayland): sıfır-kopya vaapi/nvdec BU bağlamda çalışmaz (hwdec-current=no),
    # "-copy" olanlar çalışır. Önce Intel iGPU (vaapi-copy: düşük güç, dGPU'yu uyandırmaz, ~-30 MB RSS), sonra NVIDIA (nvdec-copy,
    # CUDA bağlamı +~170 MB RSS), en sonda yazılım. Hangisi seçildiyse mpv "hwdec-current" ile söyler -> hwdec_bildir().
    "hwdec": "vaapi-copy,nvdec-copy,no", "vd-lavc-threads": "2", "video-sync": "audio",
}


def mpv_secenekleri():
    """mpv'ye verilecek seçenekler (sözlük, sertleştirilmiş). http-proxy = yerel bayt sayan vekil. Sahte modda
    (av://lavfi) ağ protokolü beyaz listesi eklenmez."""
    y = _yon()
    s = dict(MPV_SECENEKLERI)
    if y.sahte:
        s["demuxer-lavf-o"], s["stream-lavf-o"] = "live_start_index=-1", ""
        s.pop("stream-lavf-o")
        s.pop("hwdec", None)
    else:
        s["http-proxy"] = y.video_vekil.baslat()
    return s


def bekci_durumu():
    """-> {durdu: bool, rss_mb, esik_mb, zaman}. Bekçi 10 sn'de bir uygulama sürecinin RSS'ini ölçer."""
    return dict(_yon().bekci)


def bekci_yeniden_ac():
    """Kullanıcı "Önizlemeyi aç" dediğinde: bekçi bayrağını kaldırır (ayar dosyası değişmez). RSS hâlâ eşiğin üstündeyse
    bekçi bir sonraki ölçümde (<=10 sn) yeniden durdurur. -> bekci_durumu() sözlüğü."""
    return _yon().bekci_ac()


def hwdec_bildir(hwdec_current, codec=""):
    """Arayüz: mpv oynamaya başlayınca m.hwdec_current değerini bir kez bildirir -> logs/onizleme.log'a yazılır.
    Dönüş: "donanim" ya da "yazilim"."""
    d = str(hwdec_current or "no")
    log.info("mpv çözme: hwdec-current=%s%s", metni_temizle(d, 40), (" codec=" + metni_temizle(codec, 40)) if codec else "")
    return "yazilim" if d in ("no", "", "None") else "donanim"


def konum(kanal, time_pos, chat_zamani=None):
    return _yon().konum(kanal, time_pos, chat_zamani)


def canli_geride_sn(kanal):
    k = _yon().kanal(kanal)
    return round(k.geride, 2) if time.time() - k.konum_t < 10 else 0.0


def chat_kaymasi_sn(kanal):
    y = _yon()
    k = y.kanal(kanal)
    return y.chat_kaymasi(k, canli_geride_sn(kanal))


def canliya_atlandi(kanal):
    """Arayüz loadfile ile canlıya atlayınca bildirir: en düşük gecikme sıfırlanır, olay kuyruğuna canliya_atlandi düşer."""
    k = _yon().kanal(kanal)
    k.en_dusuk, k.atlama = None, k.atlama + 1
    olay("canliya_atlandi", kanal=k.slug, sayi=k.atlama)


def chat_al(kanal, en_fazla=500):
    """Son çağrıdan beri gelen canlı chat mesajları (tek tek, eskiden yeniye) -> list[chat.ChatMesaj] (zaman = Kick created_at,
    sunucu saati). Yalnız detay_acik(kanal) ile açılan kanal için akar."""
    k = _yon().kanal(kanal)
    cikan = []
    while k.chat_kuyruk and len(cikan) < en_fazla:
        cikan.append(k.chat_kuyruk.popleft())
    return cikan


def durumu(kanal):
    return _yon().durum(kanal)


def sahte_canli_ayarla(sluglar):
    _yon().sahte_canli = None if sluglar is None else {s.lower() for s in sluglar}
