"""Posta kutusuna bağlanır, mesajları yerel alıcıya (127.0.0.1:8787) aynen iletir, iletileni onaylar. Kopunca artan beklemeyle yeniden bağlanır."""
import json
import logging
import secrets
import threading
import time
from urllib.parse import urlsplit

import requests
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from .. import ag
from .. import durum as dr

log = logging.getLogger("posta")
YOL = "/kick/webhook"
YEREL_ANAHTAR = dr.DURUM_KLASORU / "posta_yerel"      # yerel alıcı, gecikmeli mesajı yalnız bu parolayla kabul eder (0600)


def yerel_anahtar(olustur=True):
    import os
    try:
        v = YEREL_ANAHTAR.read_text().strip()
        if v:
            return v
    except OSError:
        pass
    if not olustur:
        return None
    v = secrets.token_urlsafe(24)
    YEREL_ANAHTAR.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(YEREL_ANAHTAR, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(v)
    return v


def kota_sifirlanma(simdi=None):
    """Cloudflare ücretsiz planın günlük hakkı 00:00 UTC'de (Türkiye 03:00) yenilenir → o anın unix zamanı."""
    simdi = time.time() if simdi is None else simdi
    return (int(simdi) // 86400 + 1) * 86400


class Istemci:
    PING_SN, SESSIZ_SN, ONAY_SN = 25, 60, 2.0
    KOTA_BEKLE_SN = 300          # günlük hak doluyken yeniden deneme aralığı (her deneme de istek sayılır)

    def __init__(self, adres, gizli, yerel="http://127.0.0.1:8787", proxy_fn=None):
        self.adres, self.gizli, self.yerel = adres.rstrip("/"), gizli, yerel.rstrip("/")
        self.proxy_fn = proxy_fn or (lambda: ag.proxy_adresi())
        self.dur = threading.Event()
        self.bagli = False
        self.son_pong = 0.0
        self.iletilen = self.birikimden = self.yeniden = 0
        self.hata = None
        self.kota = False            # günlük ücretsiz istek hakkı doldu (HTTP 429 / hata 1027)
        self.ws = None
        self.t = None
        self._yerel = requests.Session()
        self._yerel.trust_env = False          # yerel istek asla proxy'den geçmesin

    def baslat(self):
        if not (self.t and self.t.is_alive()):
            self.dur.clear()
            self.t = threading.Thread(target=self._dongu, daemon=True, name="posta")
            self.t.start()

    def kapat(self):
        self.dur.set()
        if self.t and self.t is not threading.current_thread():
            self.t.join(4)          # döngü son onayı gönderip kendisi kapatır
        ws = self.ws
        if ws:
            try:
                ws.close()
            except Exception:      # noqa
                pass

    def yeniden_baglan(self):
        ws = self.ws
        if ws:
            try:
                ws.close()
            except Exception:      # noqa
                pass

    def calisiyor_mu(self):
        return bool(self.t and self.t.is_alive())

    # ---- yerel teslim
    def _teslim(self, m):
        """True = teslim edildi. Alıcı kapalıysa açılana kadar bekler (onay gitmez → kutu saklar)."""
        bekle = 1.0
        while not self.dur.is_set():
            try:
                r = self._yerel.post(self.yerel + YOL, data=m["g"].encode("utf-8"), timeout=15,
                                     headers={**m["b"], "Content-Type": "application/json", "X-Olayani-Posta": yerel_anahtar()})
                if r.status_code == 200:
                    self.iletilen += 1
                    return True
                if r.status_code == 413:       # alıcı bu mesajı hiçbir zaman almayacak: kuyruğu tıkama
                    log.warning("mesaj çok büyük, atlandı")
                    return True
            except requests.RequestException:
                pass
            if time.time() - self._son_okuma > 20:      # uzun bekleyişte bağlantı canlı kalsın
                try:
                    self.ws.send("ping")
                except Exception:      # noqa
                    return False
                self._son_okuma = time.time()
            self.dur.wait(bekle)
            bekle = min(bekle * 2, 10)
        return False

    def _bir_baglanti(self):
        u = urlsplit(self.adres)
        url = f"{'wss' if u.scheme == 'https' else 'ws'}://{u.netloc}/baglan"
        # proxy'yi ag.py seçer; ortamdaki HTTP_PROXY kendiliğinden kullanılmaz. ping/pong uygulama düzeyinde (kutu uyanmadan yanıtlar).
        p = None if u.hostname in ("127.0.0.1", "localhost") else self.proxy_fn()
        ws = connect(url, additional_headers={"Authorization": f"Bearer {self.gizli}"}, proxy=p or None, open_timeout=25,
                     ping_interval=None, close_timeout=3, max_size=8 * 1024 * 1024)
        self.ws = ws
        self.bagli, self.hata, self.kota, self.son_pong = True, None, False, time.time()
        self._son_okuma = time.time()
        log.info("posta kutusuna bağlanıldı")
        son_ping, son_onay, onay, onaylanan, birikim = time.time(), time.time(), 0, 0, True
        try:
            while not self.dur.is_set():
                simdi = time.time()
                if simdi - son_ping >= self.PING_SN:
                    ws.send("ping")
                    son_ping = simdi
                if simdi - self.son_pong > self.SESSIZ_SN:
                    raise ConnectionError("kutudan yanıt yok")
                if onay > onaylanan and simdi - son_onay >= self.ONAY_SN:
                    ws.send(json.dumps({"onay": onay}))
                    onaylanan, son_onay = onay, simdi
                try:
                    v = ws.recv(timeout=1.0)
                except TimeoutError:
                    continue
                self.son_pong = self._son_okuma = time.time()
                if v == "pong":
                    continue
                j = json.loads(v)
                if j["t"] == "m":
                    for m in j["l"]:
                        if not self._teslim(m):
                            return
                        onay = max(onay, m["s"])
                        self.birikimden += birikim
                elif j["t"] == "sayfa":
                    ws.send(json.dumps({"onay": onay, "sayfa": True}))
                    onaylanan, son_onay = onay, time.time()
                elif j["t"] == "hazir":
                    birikim = False
        finally:
            self.bagli = False
            try:
                if onay > onaylanan:
                    ws.send(json.dumps({"onay": onay}))
            except Exception:      # noqa
                pass
            try:
                ws.close()
            except Exception:      # noqa
                pass
            self.ws = None

    def _dongu(self):
        bekle = 2
        while not self.dur.is_set():
            bas = time.time()
            try:
                self._bir_baglanti()
            except Exception as e:      # noqa
                self.hata = f"{type(e).__name__}: {str(e)[:120]}"
                self.kota = isinstance(e, InvalidStatus) and e.response.status_code == 429
                log.warning("posta kutusu bağlantısı: %s", self.hata)
            if self.dur.is_set():
                break
            self.yeniden += 1
            bekle = 2 if time.time() - bas > 60 else min(bekle * 2, 60)
            self.dur.wait(min(self.KOTA_BEKLE_SN, max(5.0, kota_sifirlanma() - time.time() + 5)) if self.kota else bekle)
