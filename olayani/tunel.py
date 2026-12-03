"""Cloudflare geçici tünel (trycloudflare.com, ücretsiz, hesap gerektirmez).

Proxy açıksa: tünel adresi proxy üzerinden alınır, cloudflared'ın kenar bağlantısı yerel
aktarıcı (tunel_aktarici.py) üzerinden proxy'ye yönlendirilir. Proxy kapalıysa doğrudan çalışır.
Tünel kimliği data/durum/tunel.json'da saklanır; yeniden açılışta aynı adres denenir.
Cloudflare tüneli silmişse yeni adres alınır (kullanıcı Kick ayarına yeniden girmeli).
"""
import json
import os
import logging
import subprocess
import sys
import time
from pathlib import Path

import requests

from . import ag as _ag
from . import sistem
from .kick_api import KOD, KOK, ayar_oku

log = logging.getLogger("tunel")
KENAR = "region1.v2.argotunnel.com:7844"
AKTARICI_PORT = 17844
DURUM = KOK / "data" / "durum"          # .gitignore'da (data/)
KAYIT = DURUM / "tunel.json"            # geçici tünelin kimliği → yeniden açılışta aynı adres
PID_DOSYASI = DURUM / "tunel_pid.json"


def gizli_yaz(yol, metin):
    fd = os.open(yol, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(metin)


def _surec_bekle(pid, sn=5):
    bitis = time.time() + sn
    while time.time() < bitis:
        if not sistem.surec_canli_mi(pid):
            return
        time.sleep(0.2)
    sistem.surec_sonlandir(pid, zorla=True)


class Tunel:
    def __init__(self, yerel_port):
        self.yerel_port = yerel_port
        ag = ayar_oku().get("ag", {})
        self.surecler = []
        self.adres = None
        self.log_dosyasi = KOK / "logs" / "cloudflared.log"
        self._log_konum = self.log_dosyasi.stat().st_size if self.log_dosyasi.exists() else 0
        self.olasi_kayip = 0
        self._aktarici_log = None
        # True: sağlık testi alıcıdan "ok" bekler (dinleyici açıkken). False (tünel tutucu): Cloudflare'in 502 dönmesi
        # (tünel ayakta, 8787'de alıcı yok) de sağlıklı sayılır.
        self.alici_gerekli = True
        self.aktarici_port = AKTARICI_PORT
        self.baslangic_proxy = None       # tünelin açıldığı andaki proxy (None = doğrudan)
        self._eski_grup = []

    @property
    def proxy(self):
        """Güncel proxy adresi (config + ağ geçidi; her erişimde tazelenir) ya da None."""
        return _ag.proxy_adresi()

    def _gecici_tunel_al(self):
        s = _ag.oturum()
        r = s.post("https://api.trycloudflare.com/tunnel", timeout=60)
        r.raise_for_status()
        return r.json()["result"]

    def _oturum(self):
        return _ag.oturum()

    def saglikli(self, yol="/kick/webhook", deneme=1):
        """Tünel adresine dışarıdan (proxy → Cloudflare → tünel → bizim alıcı) GET at, 'ok' bekle."""
        for i in range(deneme):
            try:
                r = self._oturum().get(self.adres + yol, timeout=20)
                if r.status_code == 200 and r.text == "ok":
                    return True
                if not self.alici_gerekli and r.status_code in (502, 503, 504):
                    return True
            except requests.RequestException:
                pass
            if i < deneme - 1:
                time.sleep(5)
        return False

    def _eski_surecleri_oldur(self):
        """Önceki (çökmüş) çalıştırmadan kalan cloudflared/aktarıcı süreçlerini kapat."""
        if not PID_DOSYASI.exists():
            return
        for pid in json.loads(PID_DOSYASI.read_text() or "[]"):
            komut = " ".join(sistem.surec_komut(pid))
            if "cloudflared" in komut or "tunel_aktarici" in komut:
                log.info("eski süreç kapatılıyor: %s", pid)
                if not sistem.surec_sonlandir(pid):
                    continue
                _surec_bekle(pid)
        PID_DOSYASI.unlink(missing_ok=True)

    def _calistir(self, sonuc, bekle, aktarici_port=AKTARICI_PORT):
        kimlik = DURUM / "tunel_kimlik.json"
        gizli_yaz(kimlik, json.dumps({"AccountTag": sonuc["account_tag"],
                                      "TunnelSecret": sonuc["secret"], "TunnelID": sonuc["id"]}))
        komut = [sistem.arac_bul("cloudflared") or "cloudflared", "tunnel", "--no-autoupdate", "--protocol", "http2",
                 "--credentials-file", str(kimlik), "--url", f"http://localhost:{self.yerel_port}"]
        if self.proxy:
            ph, pp = _ag.host_port(self.proxy)
            self.surecler.append(subprocess.Popen(
                [sys.executable, "-m", "olayani.tunel_aktarici", str(aktarici_port), ph, str(pp), KENAR],
                cwd=KOD, stdout=subprocess.DEVNULL, stderr=self._aktarici_log))
            time.sleep(1)
            komut += ["--edge", f"127.0.0.1:{aktarici_port}"]
            self.aktarici_port = aktarici_port
        komut += ["run", sonuc["id"]]
        self.log_dosyasi.parent.mkdir(parents=True, exist_ok=True)
        lf = open(self.log_dosyasi, "a")
        lf.write(f"\n===== {time.strftime('%F %T')} başlatılıyor =====\n")
        lf.flush()
        self.surecler.append(subprocess.Popen(komut, stdout=lf, stderr=subprocess.STDOUT))
        lf.close()  # Popen kendi kopyasını tutar
        PID_DOSYASI.write_text(json.dumps([p.pid for p in self.surecler] + [p.pid for p in getattr(self, "_eski_grup", [])]))
        bas_boyut = self.log_dosyasi.stat().st_size
        bitis = time.time() + bekle
        while time.time() < bitis:
            with open(self.log_dosyasi, errors="ignore") as f:
                f.seek(bas_boyut)
                if "Registered tunnel connection" in f.read():
                    return True
            if self.surecler[-1].poll() is not None:
                break
            time.sleep(1)
        return False

    def ac(self, bekle=60):
        """Önce kayıtlı tünelle (aynı adres) açmayı dener; olmazsa yeni geçici tünel alır.
        Dönüş: (adres, adres_degisti_mi)"""
        DURUM.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.log_dosyasi.parent.mkdir(exist_ok=True)
        self.kapat()
        self._eski_surecleri_oldur()
        self._loglari_dondur()
        if KAYIT.exists():
            sonuc = json.loads(KAYIT.read_text())
            self.adres = f"https://{sonuc['hostname']}"
            # 6) adres değişmesin diye kayıtlı tüneli 2 kez dene (geçici proxy aksaklığı olabilir)
            for deneme in (1, 2):
                if self._calistir(sonuc, bekle) and self.saglikli(deneme=6):
                    self.baslangic_proxy = self.proxy
                    log.info("tünel aynı adresle açıldı: %s", self.adres)
                    return self.adres, False
                self.kapat()
                log.warning("kayıtlı tünel açılamadı (deneme %d/2)", deneme)
                if deneme == 1:
                    time.sleep(15)
            log.warning("kayıtlı tünel artık çalışmıyor, yeni adres alınacak")
        sonuc = self._gecici_tunel_al()
        gizli_yaz(KAYIT, json.dumps(sonuc))
        self.adres = f"https://{sonuc['hostname']}"
        if self._calistir(sonuc, bekle):
            self.baslangic_proxy = self.proxy
            log.info("YENİ tünel hazır: %s", self.adres)
            return self.adres, True
        self.kapat()
        raise RuntimeError(f"tünel açılamadı, ayrıntı: {self.log_dosyasi}")

    def proxy_degisimi_gerekli(self, yeni_proxy):
        """Aktarıcı proxy→proxy değişimini kendisi izler (her bağlantıda güncel proxy). Yeniden başlatma yalnız
        doğrudan ↔ proxy geçişinde gerekir (aktarıcı yok/var)."""
        return (yeni_proxy is None) != (self.baslangic_proxy is None)

    def yeniden_proxy(self, bekle=60):
        """KESİNTİSİZ geçiş: aynı kayıtlı tünel kimliğiyle ikinci bir cloudflared (+ aktarıcı, yan port) başlatılır; YENİ
        'Registered tunnel connection' verip adres sağlıklı olunca ESKİ kapatılır. Yeni açılamazsa eski AYAKTA KALIR.
        Dönüş True/False."""
        if not KAYIT.exists() or not self.surecler:
            return False
        sonuc = json.loads(KAYIT.read_text())
        eski = list(self.surecler)
        eski_port = self.aktarici_port
        yeni_port = AKTARICI_PORT + 1 if eski_port == AKTARICI_PORT else AKTARICI_PORT
        self._eski_grup = eski
        self.surecler = []
        ok = self._calistir(sonuc, bekle, yeni_port) and self.saglikli(deneme=6)
        if ok:
            for p in reversed(eski):
                p.terminate()
            for p in eski:
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()
            self._eski_grup = []
            self.baslangic_proxy = self.proxy
            PID_DOSYASI.write_text(json.dumps([p.pid for p in self.surecler]))
            log.info("tünel yeni proxy ile kesintisiz yeniden başlatıldı (%s)", self.adres)
            return True
        for p in reversed(self.surecler):          # yeni grup başarısız → kapat, eskiyi geri koy
            p.terminate()
        self.surecler, self._eski_grup, self.aktarici_port = eski, [], eski_port
        PID_DOSYASI.write_text(json.dumps([p.pid for p in self.surecler]))
        log.warning("yeni proxy ile tünel açılamadı; eski tünel bırakıldı")
        return False

    def _loglari_dondur(self, sinir=5_000_000):
        for dosya in (self.log_dosyasi, self.log_dosyasi.with_name("aktarici.log")):
            if dosya.exists() and dosya.stat().st_size > sinir:
                dosya.replace(dosya.with_suffix(".log.1"))
        if self._aktarici_log:
            self._aktarici_log.close()
        self.log_dosyasi.parent.mkdir(parents=True, exist_ok=True)
        self._aktarici_log = open(self.log_dosyasi.with_name("aktarici.log"), "a")
        self._log_konum = self.log_dosyasi.stat().st_size if self.log_dosyasi.exists() else 0

    def proxy_calisiyor_mu(self):
        """İnternet/proxy ayakta mı? (tünel sorunu ile internet kesintisini ayırmak için)"""
        try:
            self._oturum().head("https://api.kick.com", timeout=15)
            return True
        except requests.RequestException:
            return False

    def kesilen_istekler(self):
        """cloudflared logunda yarıda kesilen gelen istek sayısı (son çağrıdan beri) = olası kayıp mesaj."""
        try:
            with open(self.log_dosyasi, errors="ignore") as f:
                f.seek(self._log_konum if self._log_konum <= self.log_dosyasi.stat().st_size else 0)
                yeni = f.read()
                self._log_konum = f.tell()
        except OSError:
            return 0
        return yeni.count("Incoming request ended abruptly")

    def calisiyor_mu(self):
        return bool(self.surecler) and all(p.poll() is None for p in self.surecler)

    def kapat(self):
        if not self.surecler:   # kendi sürecimiz yok: önceki çalıştırmanın pid dosyasına dokunma (_eski_surecleri_oldur okur)
            return
        for p in reversed(self.surecler):
            p.terminate()
        for p in self.surecler:
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
        self.surecler = []
        PID_DOSYASI.unlink(missing_ok=True)
