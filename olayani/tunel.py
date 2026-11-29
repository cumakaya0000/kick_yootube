"""Cloudflare geçici tünel (trycloudflare.com, ücretsiz, hesap gerektirmez).

Proxy açıksa: tünel adresi proxy üzerinden alınır, cloudflared'ın kenar bağlantısı yerel
aktarıcı (tunel_aktarici.py) üzerinden proxy'ye yönlendirilir. Proxy kapalıysa doğrudan çalışır.
Tünel kimliği data/durum/tunel.json'da saklanır; yeniden açılışta aynı adres denenir.
Cloudflare tüneli silmişse yeni adres alınır (kullanıcı Kick ayarına yeniden girmeli).
"""
import json
import os
import shutil
import signal
import logging
import subprocess
import sys
import time
from pathlib import Path

import requests

from . import ag as _ag
from .kick_api import KOD, KOK, ayar_oku

log = logging.getLogger("tunel")
KENAR = "region1.v2.argotunnel.com:7844"
AKTARICI_PORT = 17844
DURUM = KOK / "data" / "durum"          # .gitignore'da (data/)
KAYIT = DURUM / "tunel.json"            # geçici tünelin kimliği → yeniden açılışta aynı adres
PID_DOSYASI = DURUM / "tunel_pid.json"


def _cloudflared_komutu():
    """PATH'teki cloudflared veya projeyle birlikte gelen Windows binary'si."""
    bulunan = shutil.which("cloudflared")
    if bulunan:
        return bulunan
    yerel = KOK / "paket" / "cloudflared.exe"
    if os.name == "nt" and yerel.is_file():
        return str(yerel)
    return "cloudflared"


def gizli_yaz(yol, metin):
    fd = os.open(yol, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(metin)


def _pid_kaydi():
    """tunel_pid.json'u çöz. Yeni biçim {"owner": pid, "pids": [...]}, eski biçim [pid, ...].
    Dönüş: (owner ya da None, [pid, ...])."""
    try:
        veri = json.loads(PID_DOSYASI.read_text() or "null")
    except (OSError, ValueError):
        return None, []
    if isinstance(veri, dict):
        ham = veri.get("pids") or []
        sahip = veri.get("owner")
    elif isinstance(veri, list):
        ham, sahip = veri, None
    else:
        return None, []
    pids = []
    for p in ham:
        try:
            pids.append(int(p))
        except (TypeError, ValueError):
            pass
    try:
        sahip = int(sahip) if sahip is not None else None
    except (TypeError, ValueError):
        sahip = None
    return sahip, pids


def _surec_yasiyor(pid):
    """pid gerçekten tünel süreci mi (PID yeniden kullanılmış olabilir)?"""
    if not pid:
        return False
    if os.name == "nt":
        try:
            import psutil
            p = psutil.Process(int(pid))
            if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE:
                return False
            komut = " ".join(p.cmdline()).lower()
            return any(a in komut for a in ("cloudflared", "olayani.tunel_aktarici", "olayani.tunel_servisi"))
        except Exception:
            return False
    return Path(f"/proc/{pid}").exists()


def _surec_bekle(pid, sn=5):
    if os.name == "nt":
        try:
            import psutil
            p = psutil.Process(int(pid))
            p.wait(timeout=sn)
            return
        except Exception:
            try:
                import psutil
                psutil.Process(int(pid)).kill()
            except Exception:
                pass
            return
    bitis = time.time() + sn
    while time.time() < bitis:
        if not Path(f"/proc/{pid}").exists():
            return
        time.sleep(0.2)
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass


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
                r = self._oturum().get(self.adres + yol, timeout=15)
                if r.status_code == 200 and r.text == "ok":
                    return True
                if not self.alici_gerekli and r.status_code in (502, 503, 504):
                    return True
            except requests.RequestException:
                pass
            if i < deneme - 1:
                time.sleep(3)
        return False

    def _eski_surecleri_oldur(self):
        """Önceki (çökmüş) çalıştırmadan kalan cloudflared/aktarıcı süreçlerini kapat.

        Koruma: PID dosyasındaki süreçler BAŞKA canlı bir tutucuya aitse dokunma. Aksi hâlde ikinci bir
        `Tunel.ac()` çağrısı (ör. arayüzden 'tüneli yeniden aç') servisin cloudflared'ını öldürüp
        aç/kapa döngüsüne yol açıyordu."""
        if not PID_DOSYASI.exists():
            return
        sahip, pids = _pid_kaydi()
        if sahip and sahip != os.getpid() and _surec_yasiyor(sahip):
            log.info("tünel süreçleri başka bir tutucu (pid %s) tarafından yönetiliyor; dokunulmadı", sahip)
            return
        for pid in pids:
            if os.name == "nt":
                try:
                    import psutil
                    p = psutil.Process(int(pid))
                    komut = " ".join(p.cmdline()).lower()
                    if "cloudflared" in komut or "olayani.tunel_aktarici" in komut:
                        log.info("eski süreç kapatılıyor: %s", pid)
                        p.terminate()
                        _surec_bekle(pid)
                except Exception:
                    pass
                continue
            try:
                komut = Path(f"/proc/{pid}/cmdline").read_bytes()
            except OSError:
                continue
            if b"cloudflared" in komut or b"tunel_aktarici" in komut:
                log.info("eski süreç kapatılıyor: %s", pid)
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    continue
                _surec_bekle(pid)
        PID_DOSYASI.unlink(missing_ok=True)

    def _calistir(self, sonuc, bekle):
        kimlik = DURUM / "tunel_kimlik.json"
        gizli_yaz(kimlik, json.dumps({"AccountTag": sonuc["account_tag"],
                                      "TunnelSecret": sonuc["secret"], "TunnelID": sonuc["id"]}))
        komut = [_cloudflared_komutu(), "tunnel", "--no-autoupdate", "--protocol", "http2",
                 "--credentials-file", str(kimlik), "--url", f"http://127.0.0.1:{self.yerel_port}"]
        if self.proxy:
            ph, pp = _ag.host_port(self.proxy)
            self.surecler.append(subprocess.Popen(
                [sys.executable, "-m", "olayani.tunel_aktarici", str(AKTARICI_PORT), ph, str(pp), KENAR],
                cwd=KOD, stdout=subprocess.DEVNULL, stderr=self._aktarici_log))
            time.sleep(1)
            komut += ["--edge", f"127.0.0.1:{AKTARICI_PORT}"]
        komut += ["run", sonuc["id"]]
        lf = open(self.log_dosyasi, "a")
        lf.write(f"\n===== {time.strftime('%F %T')} başlatılıyor =====\n")
        lf.flush()
        self.surecler.append(subprocess.Popen(komut, stdout=lf, stderr=subprocess.STDOUT))
        lf.close()  # Popen kendi kopyasını tutar
        PID_DOSYASI.write_text(json.dumps({"owner": os.getpid(), "pids": [p.pid for p in self.surecler]}))
        bas_boyut = self.log_dosyasi.stat().st_size
        bitis = time.time() + bekle
        while time.time() < bitis:
            with open(self.log_dosyasi, errors="ignore") as f:
                f.seek(bas_boyut)
                icerik = f.read()
                if "Registered tunnel connection" in icerik or "Connection established" in icerik:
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
            try:
                sonuc = json.loads(KAYIT.read_text())
                self.adres = f"https://{sonuc['hostname']}"
                # Adres değişmesin diye kayıtlı tüneli 3 kez dene
                for deneme in (1, 2, 3):
                    if self._calistir(sonuc, bekle) and self.saglikli(deneme=6):
                        log.info("tünel aynı adresle açıldı: %s", self.adres)
                        return self.adres, False
                    self.kapat()
                    log.warning("kayıtlı tünel açılamadı (deneme %d/3)", deneme)
                    if deneme < 3:
                        time.sleep(10)
                log.warning("kayıtlı tünel artık çalışmıyor, yeni adres alınacak")
            except Exception as e:
                log.warning("kayıtlı tünel dosyası okunamadı: %s", e)
        sonuc = self._gecici_tunel_al()
        gizli_yaz(KAYIT, json.dumps(sonuc))
        self.adres = f"https://{sonuc['hostname']}"
        if self._calistir(sonuc, bekle):
            log.info("YENİ tünel hazır: %s", self.adres)
            return self.adres, True
        self.kapat()
        raise RuntimeError(f"tünel açılamadı, ayrıntı: {self.log_dosyasi}")

    def _loglari_dondur(self, sinir=5_000_000):
        for dosya in (self.log_dosyasi, self.log_dosyasi.with_name("aktarici.log")):
            if dosya.exists() and dosya.stat().st_size > sinir:
                dosya.replace(dosya.with_suffix(".log.1"))
        if self._aktarici_log:
            self._aktarici_log.close()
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
