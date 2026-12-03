"""Kick webhook alıcısı (resmi API). İmza doğrular, tekrarları ayıklar, ham chat'i JSONL'e yazar.

Kick her olayı POST ile gönderir. Başlıklar: Kick-Event-Message-Id, Kick-Event-Message-Timestamp,
Kick-Event-Signature, Kick-Event-Type, Kick-Event-Subscription-Id.
İmza: base64( RSA-SHA256-PKCS1v15( "<message_id>.<timestamp>.<gövde>" ) ), Kick public key ile doğrulanır.
"""
import base64
import hmac
import json
import logging
import os
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

from . import saglam
from .kick_api import KOK
from .durum import HizSayac, DURUM_KLASORU
from .izin import SLUG_RE
from .klip import KlipKaydedici
from . import bosluk as bosluk_mod

log = logging.getLogger("webhook")
YOL = "/kick/webhook"
AZAMI_GOVDE = 1_000_000  # 1 MB; chat mesajı ~1-2 KB
ZAMAN_TOLERANSI_SN = 600   # Kick zaman damgası yerel saatten en fazla bu kadar sapabilir (bilgisayar saati ~12 sn kayık)
GECIKMELI_AZAMI_SN = 48 * 3600   # posta kutusunda (bilgisayar kapalıyken) bekleyen mesaj en çok bu kadar eski olabilir
GECIKMELI_SN = 180               # bundan eski mesaj "gecikmeli": kaydedilir ama canlı hız/gecikme sayaçlarına katılmaz
GORULEN_DOSYA = DURUM_KLASORU / "gorulen_idler"


class JSONLYazici:
    """data/chat_logs/<yayinci>/<YYYY-MM-DD>.jsonl (tarih UTC değil yerel saate göre)."""

    def __init__(self, kok=KOK / "data" / "chat_logs"):
        self.kok = Path(kok)
        self.kilit = threading.Lock()
        self.sayac = {}
        self._duzeltilen = set()      # bu süreçte son baytı denetlenen dosyalar (çökme sonrası yarım satır)

    def yaz(self, slug, kayit, zaman=None):
        """zaman (unix): gecikmeli mesaj kendi gününün dosyasına yazılır."""
        tarih = (datetime.fromtimestamp(zaman) if zaman else datetime.now()).strftime("%Y-%m-%d")
        if not SLUG_RE.fullmatch(slug or ""):
            slug = "bilinmeyen"
        klasor = self.kok / slug
        with self.kilit:
            klasor.mkdir(parents=True, exist_ok=True)
            yol = klasor / f"{tarih}.jsonl"
            with open(yol, "a", encoding="utf-8") as f:
                if yol not in self._duzeltilen:
                    saglam.satir_sonu_duzelt(f)       # çökme sonrası yarım satıra yeni kayıt yapışmasın
                    self._duzeltilen.add(yol)
                f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
            self.sayac[slug] = self.sayac.get(slug, 0) + 1


class Alici:
    def __init__(self, public_key_pem, yazici, port=8787, tekrar_hafiza=20000):
        self.anahtar = serialization.load_pem_public_key(public_key_pem.encode())
        self.yazici = yazici
        self.port = port
        self.gorulen = OrderedDict()
        self.hafiza = tekrar_hafiza
        self.kilit = threading.Lock()
        self.istatistik = {"gecerli": 0, "imza_hatali": 0, "tekrar": 0, "klip": 0, "eski_zaman": 0}
        self._gorulen_dosya = None
        self._gorulen_satir = 0
        self._gorulenleri_yukle()
        self.sunucu = None
        self.gecikmeli_en_eski = None      # (en eski kick zamanı, son gecikmeli mesajın alındığı an)
        self._posta_anahtari = None
        self.klip = KlipKaydedici()
        self.hiz = HizSayac()
        # Kaçırma göstergeleri: yayıncı başına son mesaj zamanı ve Kick→bize gecikme (sn).
        # Bilgisayar saati kayık olduğu için gecikme, görülen en küçük gecikmeye göre (göreli) verilir.
        self.son_mesaj = {}
        self.bosluk = bosluk_mod.Izleyici()      # tünel kopması sırasında kaçan aralıklar → data/chat_bosluklari.jsonl
        self.gecikmeler = {}
        self.en_kucuk_gecikme = None

    def _gorulenleri_yukle(self):
        """Son N mesaj kimliğini diskten yükle (dinleyici yeniden başlayınca tekrarlar yine ayıklansın)."""
        try:
            GORULEN_DOSYA.parent.mkdir(parents=True, exist_ok=True)
            ids = GORULEN_DOSYA.read_text(encoding="utf-8").split() if GORULEN_DOSYA.exists() else []
        except OSError:
            ids = []
        for i in ids[-self.hafiza:]:
            self.gorulen[i] = None
        self._gorulen_satir = len(self.gorulen)
        try:
            fd = os.open(GORULEN_DOSYA, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:   # yüklenenlerle yeniden yaz (dosya hep ≤ 2N satır kalır)
                f.write("".join(i + "\n" for i in self.gorulen))
            self._gorulen_dosya = open(GORULEN_DOSYA, "a", encoding="utf-8")
        except OSError:
            self._gorulen_dosya = None

    def _gorulen_yaz(self, mid):
        if not self._gorulen_dosya or not mid or not mid.isalnum():
            return
        try:
            self._gorulen_dosya.write(mid + "\n")
            self._gorulen_dosya.flush()
            self._gorulen_satir += 1
            if self._gorulen_satir > 2 * self.hafiza:   # döngüsel: son N'e kısalt
                self._gorulen_dosya.close()
                self._gorulenleri_yukle()
        except (OSError, ValueError):
            pass

    @staticmethod
    def _ts_unix(ts):
        try:
            t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            return (t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t).timestamp()
        except (ValueError, AttributeError):
            try:
                return float(ts)
            except (TypeError, ValueError):
                return None

    def zaman_taze_mi(self, ts, posta=False):
        """posta=True: mesaj sabit adresin kutusunda beklemiş olabilir (geçmişe doğru tolerans geniş)."""
        t = self._ts_unix(ts)
        if t is None:
            return False
        fark = time.time() - t
        return -ZAMAN_TOLERANSI_SN <= fark <= (GECIKMELI_AZAMI_SN if posta else ZAMAN_TOLERANSI_SN)

    def posta_mi(self, basliklar):
        """İstek bu bilgisayardaki posta istemcisinden mi geldi (yerel parola)?"""
        v = basliklar.get("X-Olayani-Posta")
        if not v:
            return False
        if self._posta_anahtari is None:
            from .posta.istemci import yerel_anahtar
            self._posta_anahtari = yerel_anahtar(olustur=False)
        return bool(self._posta_anahtari) and hmac.compare_digest(v.encode(), self._posta_anahtari.encode())

    def gecikmeli_pencere(self):
        """Son 10 dk'da kutudan gecikmeli mesaj geldiyse: tespit kaç sn geriye bakmalı (yoksa 0)."""
        with self.kilit:
            g = self.gecikmeli_en_eski
        if not g or time.time() - g[1] > 600:
            return 0
        return time.time() - g[0] + 900

    def _say(self, anahtar):
        with self.kilit:
            self.istatistik[anahtar] += 1

    def _gecikme_kaydet(self, slug, created_at):
        try:
            t = datetime.fromisoformat(created_at[:26].rstrip("Z") + "+00:00")
        except (TypeError, ValueError):
            return
        g = (datetime.now(timezone.utc) - t).total_seconds()
        with self.kilit:
            if self.en_kucuk_gecikme is None or g < self.en_kucuk_gecikme:
                self.en_kucuk_gecikme = g
            lst = self.gecikmeler.setdefault(slug, [])
            if len(lst) < 5000:            # özet 60 sn'de bir sıfırlanır; sınır yalnız taşma koruması
                lst.append(g)

    def gecikme_ozeti(self):
        """Son özetten beri: yayıncı → (mesaj sayısı, medyan, en büyük) göreli gecikme. Listeyi sıfırlar."""
        with self.kilit:
            liste, self.gecikmeler = self.gecikmeler, {}
            taban = self.en_kucuk_gecikme or 0
        ozet = {}
        for slug, g in liste.items():
            g = sorted(x - taban for x in g)
            ozet[slug] = (len(g), round(g[len(g) // 2], 1), round(g[-1], 1))
        return ozet

    def imza_dogru(self, mid, ts, govde, imza):
        try:
            self.anahtar.verify(base64.b64decode(imza), f"{mid}.{ts}.".encode() + govde,
                                padding.PKCS1v15(), hashes.SHA256())
            return True
        except Exception:
            return False

    def tekrar_mi(self, mid):
        with self.kilit:
            if mid in self.gorulen:
                return True
            self.gorulen[mid] = None
            if len(self.gorulen) > self.hafiza:
                self.gorulen.popitem(last=False)
            return False

    def isle(self, basliklar, govde):
        mid = basliklar.get("Kick-Event-Message-Id", "")
        ts = basliklar.get("Kick-Event-Message-Timestamp", "")
        if not self.imza_dogru(mid, ts, govde, basliklar.get("Kick-Event-Signature", "")):
            self._say("imza_hatali")
            log.warning("imza doğrulanamadı, mesaj atıldı (id=%s)", mid)
            return
        if not self.zaman_taze_mi(ts, self.posta_mi(basliklar)):
            self._say("eski_zaman")
            log.warning("zaman damgası çok eski/ileri, mesaj atıldı (id=%s ts=%s)", mid, ts)
            return
        if self.tekrar_mi(mid):
            self._say("tekrar")
            return
        self._gorulen_yaz(mid)
        veri = json.loads(govde)
        slug = ((veri.get("broadcaster") or {}).get("channel_slug") or "bilinmeyen").lower()
        if not SLUG_RE.fullmatch(slug):
            slug = "bilinmeyen"
        simdi = time.time()
        t_kick = self._ts_unix(ts)
        gecikmeli = t_kick is not None and simdi - t_kick > GECIKMELI_SN
        alindi = datetime.fromtimestamp(t_kick, timezone.utc) if gecikmeli else datetime.now(timezone.utc)
        self.yazici.yaz(slug, {
            "alindi": alindi.isoformat(timespec="milliseconds"), **({"gecikmeli": True} if gecikmeli else {}),
            "olay": basliklar.get("Kick-Event-Type"),
            "mesaj_id": mid,
            "kick_zaman": ts,
            "veri": veri,
        }, **({"zaman": t_kick} if gecikmeli else {}))
        self._say("gecerli")
        if gecikmeli:
            with self.kilit:
                g = self.gecikmeli_en_eski
                eski = min(g[0], t_kick) if g and simdi - g[1] <= 600 else t_kick
                self.gecikmeli_en_eski = (eski, simdi)
            if veri.get("content") and self.klip.isle(slug, veri):
                self._say("klip")
            return
        try:
            self.bosluk.mesaj(slug, self.son_mesaj.get(slug), simdi)
        except Exception:      # noqa  (boşluk kaydı mesaj akışını asla bozmasın)
            log.exception("chat boşluğu kaydedilemedi")
        self.son_mesaj[slug] = simdi
        self.hiz.ekle(slug)
        if veri.get("content"):
            self._gecikme_kaydet(slug, veri.get("created_at"))
            if self.klip.isle(slug, veri):
                self._say("klip")

    def baslat(self):
        alici = self

        class Isleyici(BaseHTTPRequestHandler):
            timeout = 15  # takılan bağlantı thread'i sonsuza kadar tutmasın

            def do_POST(self):
                try:
                    uzunluk = int(self.headers.get("Content-Length", 0))
                except ValueError:
                    uzunluk = -1
                if not 0 <= uzunluk <= AZAMI_GOVDE:
                    self.send_response(413)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                govde = self.rfile.read(uzunluk)
                # Kick'e hemen 200 dön (yanıt tam ve kapalı), sonra işle
                self.send_response(200 if self.path == YOL else 404)
                self.send_header("Content-Length", "0")
                self.end_headers()
                self.wfile.flush()
                if self.path == YOL:
                    try:
                        alici.isle(self.headers, govde)
                    except Exception:
                        log.exception("webhook işlenemedi")

            def do_GET(self):  # sağlık kontrolü: sadece YOL'da "ok", başka yol 404
                if self.path != YOL:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

            def log_message(self, *a):
                pass

        self.sunucu = ThreadingHTTPServer(("127.0.0.1", self.port), Isleyici)
        threading.Thread(target=self.sunucu.serve_forever, daemon=True).start()
        log.info("webhook alıcısı 127.0.0.1:%s%s", self.port, YOL)

    def durdur(self):
        if self.sunucu:
            self.sunucu.shutdown()
