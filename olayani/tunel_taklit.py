"""Tünel taklidi (ağsız, hesapsız deneme): sahte ngrok/cloudflared SÜRECİ + sahte sağlayıcı + sahte Kick abonelik API'si.

Kullanım: OLAYANI_TUNEL_TAKLIT=1 (sabit adresli sahte ngrok) | cloudflared (her açılışta yeni adresli sahte tünel).
Kontrol dosyası (testin/denemenin elinde): KOK/data/durum/taklit_kontrol.json
  {"saglik": "alici_var"|"tunel_var"|"bozuk", "acilis_hata": N (ilk N açılış başarısız), "havuz": true|false (false: ikinci ajan
   aynı adreste ERR_NGROK_334 ile düşer), "proxy": "http://..."|null (ag seçimi taklidi: tunel_servisi bunu okur), "adres_no": N}
Süreç:  python -m olayani.tunel_taklit surec --ad ngrok --adres https://x --havuz 1
Gerçek Kick'e, gerçek tünel adresine, 8787'ye ve gerçek data/durum/'a DOKUNMAZ (OLAYANI_KOK geçici klasör olmalı)."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from . import sistem
from .kick_api import KOD, KOK
from .tunel_saglayici import Saglayici, log_adresi

KLASOR = KOK / "data" / "durum"
KONTROL = KLASOR / "taklit_kontrol.json"
SURECLER = KLASOR / "taklit_surecler"
LOG = KOK / "logs" / "taklit_tunel.log"


def kontrol_oku():
    try:
        return json.loads(KONTROL.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def kontrol_yaz(**alan):
    d = kontrol_oku()
    d.update(alan)
    KLASOR.mkdir(parents=True, exist_ok=True)
    KONTROL.write_text(json.dumps(d), encoding="utf-8")
    return d


def taklit_proxy(taze=False):
    """ag.secili() yerine (taklit modunda): kontrol dosyasındaki proxy. -> (ad, url|None)"""
    p = kontrol_oku().get("proxy")
    return ("taklit_proxy" if p else "dogrudan"), (p or None)


# ---------------------------------------------------------------- sahte süreç
def _surec(ad, adres, havuz):
    SURECLER.mkdir(parents=True, exist_ok=True)
    benim = SURECLER / f"{os.getpid()}.json"
    for d in SURECLER.glob("*.json"):
        try:
            k = json.loads(d.read_text())
            if k["adres"] == adres and k["pid"] != os.getpid() and sistem.surec_canli_mi(k["pid"]) and not havuz:
                print('lvl=eror msg="failed to start tunnel" err=ERR_NGROK_334', flush=True)
                raise SystemExit(1)
        except (OSError, ValueError, KeyError):
            continue
    time.sleep(float(os.environ.get("OLAYANI_TAKLIT_ACILIS_SN") or 0.4))
    if int(kontrol_oku().get("acilis_hata") or 0) > 0:
        kontrol_yaz(acilis_hata=int(kontrol_oku()["acilis_hata"]) - 1)
        print('lvl=eror msg="failed to start tunnel" err=ERR_NGROK_105', flush=True)
        raise SystemExit(1)
    benim.write_text(json.dumps({"pid": os.getpid(), "adres": adres, "ad": ad}))
    print(f'lvl=info msg="started tunnel" obj=tunnels name=command_line addr=http://127.0.0.1:8787 url={adres}', flush=True)
    dur = []
    signal.signal(signal.SIGTERM, lambda *_: dur.append(1))
    try:
        while not dur:
            time.sleep(0.2)
    finally:
        benim.unlink(missing_ok=True)


# ---------------------------------------------------------------- sahte sağlayıcı
class TaklitSaglayici(Saglayici):
    """Ngrok/Cloudflare davranışını (sabit/değişken adres, kesintisiz proxy geçişi) sahte süreçle taklit eder."""

    def __init__(self, tur="ngrok", port=8787):
        self.tur = tur
        self.ad = tur
        self.sabit = tur == "ngrok"
        self.port = port
        self.taklit = True
        self.surec = None
        self.eski = None
        self.adres = None
        self.proxy_url = None
        self.acilis_sayisi = 0

    # adres
    def _yeni_adres(self):
        if self.sabit:
            return "https://taklit-sabit.ngrok-free.dev"
        k = kontrol_oku()
        n = int(k.get("adres_no") or 0) + 1
        kontrol_yaz(adres_no=n)
        return f"https://taklit-{n}.trycloudflare.com"

    def _proxy(self):
        return taklit_proxy()[1]

    def _baslat(self, adres, havuz):
        LOG.parent.mkdir(parents=True, exist_ok=True)
        lf = open(LOG, "ab")
        try:
            pr = subprocess.Popen([sys.executable, "-m", "olayani.tunel_taklit", "surec", "--ad", self.ad, "--adres", adres,
                                   "--havuz", "1" if havuz else "0"], cwd=KOD, stdout=subprocess.PIPE, stderr=lf,
                                  stdin=subprocess.DEVNULL, text=True, env={**os.environ, "OLAYANI_KOK": str(KOK)})
        finally:
            lf.close()
        return pr

    def _adres_bekle(self, pr, bekle=20):
        """Sahte sürecin ilk stdout satırlarından adres (gerçek ngrok günlüğü gibi)."""
        bitis = time.time() + bekle
        while time.time() < bitis:
            satir = pr.stdout.readline()
            if satir:
                a = log_adresi(satir)
                if a:
                    return a
            if pr.poll() is not None and not satir:
                return None
        return None

    def _durdur(self, pr):
        if pr is None or pr.poll() is not None:
            return
        pr.terminate()
        try:
            pr.wait(10)
        except subprocess.TimeoutExpired:
            pr.kill()

    def ac(self):
        self.kapat()
        onceki = self.adres
        adres = self.adres if (self.sabit and self.adres) else self._yeni_adres()
        havuz = bool(kontrol_oku().get("havuz", True))
        pr = self._baslat(adres, havuz)
        a = self._adres_bekle(pr)
        if not a:
            self._durdur(pr)
            raise RuntimeError("taklit tünel açılamadı")
        self.surec, self.adres, self.proxy_url = pr, a, self._proxy()
        self.acilis_sayisi += 1
        return a, bool(onceki and onceki != a)

    def proxy_yeniden_gerekli(self, yeni_proxy):
        if self.sabit:                      # ngrok: proxy_url yapılandırmada → her değişiklik yeniden başlatma
            return (yeni_proxy or None) != (self.proxy_url or None)
        return (yeni_proxy is None) != (self.proxy_url is None)       # cloudflared: yalnız doğrudan ↔ proxy

    def proxy_ile_yeniden_ac(self, yeni_proxy):
        havuz = bool(kontrol_oku().get("havuz", True))
        eski = self.surec
        pr = self._baslat(self.adres, havuz)         # aynı adres, yeni süreç
        a = self._adres_bekle(pr)
        if a == self.adres and pr.poll() is None and self.saglik() != "bozuk":
            self.surec, self.proxy_url = pr, yeni_proxy
            self._durdur(eski)                       # YENİ sağlıklı oldu → ESKİ şimdi kapanır
            self.acilis_sayisi += 1
            return a, False, True
        self._durdur(pr)                             # yeni açılamadı: eskiyi kapatıp yeniden aç (kesintili)
        self._durdur(eski)
        self.surec = None
        adres, degisti = self.ac()
        return adres, degisti, False

    def kapat(self):
        for p in (self.surec, self.eski):
            self._durdur(p)
        self.surec = self.eski = None

    def calisiyor_mu(self):
        return self.surec is not None and self.surec.poll() is None

    def saglik(self):
        return kontrol_oku().get("saglik") or "alici_var"


# ---------------------------------------------------------------- sahte Kick abonelik API'si
class SahteKick:
    """KickAPI'nin abonelik uçları (abonelikler / abone_ol / abonelik_sil). hata: sıradaki N çağrı RuntimeError('HTTP 429')."""

    def __init__(self, yayinci_idleri=(1, 2, 3)):
        self.liste = []
        self.sayac = 0
        self.cagri = {"GET": 0, "POST": 0, "DELETE": 0}
        self.hata = 0
        self.webhook_kapali = False
        for b in yayinci_idleri:
            self.abone_ol(b)
        self.cagri["POST"] = 0

    def _hata(self):
        if self.hata > 0:
            self.hata -= 1
            raise RuntimeError("GET /events/subscriptions → HTTP 429 slow down")

    def abonelikler(self):
        self.cagri["GET"] += 1
        self._hata()
        return [dict(a) for a in self.liste]

    def abone_ol(self, broadcaster_id, olaylar=("chat.message.sent",)):
        self.cagri["POST"] += 1
        if self.webhook_kapali:
            raise RuntimeError("POST → HTTP 400 webhook not enabled")
        self._hata()
        yeni = []
        for o in olaylar:
            self.sayac += 1
            a = {"id": f"sub{self.sayac}", "event": o, "broadcaster_user_id": int(broadcaster_id), "method": "webhook"}
            self.liste.append(a)
            yeni.append(a)
        return yeni

    def abonelik_sil(self, idler):
        self.cagri["DELETE"] += 1
        self.liste = [a for a in self.liste if a["id"] not in set(idler)]

    def dusur(self, broadcaster_id):
        """Kick'in 'uzun süre işlenemeyen olay' yüzünden aboneliği düşürmesi."""
        self.liste = [a for a in self.liste if a["broadcaster_user_id"] != int(broadcaster_id)]


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "surec":
        gec = dict(zip(a[1::2], a[2::2]))
        _surec(gec.get("--ad", "ngrok"), gec["--adres"], gec.get("--havuz", "1") == "1")
