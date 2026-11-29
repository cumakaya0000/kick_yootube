"""Tünel tutucu: dinleyiciden BAĞIMSIZ, uzun yaşayan süreç. Tüneli (cloudflared + aktarıcı) sürekli açık tutar.

Neden: trycloudflare geçici tüneli, bağlayıcı bağlı değilken Cloudflare tarafından silinir (45 dk boşta → "Tunnel not found"
→ yeni adres). Tutucu dinleyici kapalıyken de bağlı kalır; 8787'de alıcı yoksa Kick 502 alır, tünel silinmez.

Başlatma:  python -m olayani.tunel_servisi        (servis.tunel_baslat() bunu setsid ile açar)
Durum:     data/durum/tunel_durum.json (atomik; şema docs/servis_api.md → TunelDurumu)
Kilit:     data/durum/tunel_tutucu.kilit (flock) + tunel_tutucu_pid.json
Sinyal:    SIGTERM = temiz kapan (tüneli kapatır), SIGUSR1 = tüneli şimdi yeniden aç.

Sağlayıcı soyutlaması: `Saglayici` arayüzü + SAGLAYICILAR sözlüğü. Yeni sağlayıcı (ör. Tailscale Funnel, hesaplı kalıcı
Cloudflare tüneli) = bu arayüzü uygulayan sınıf + config.yaml → tunel.saglayici.
"""
import json
import logging
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import ag as _ag
from . import durum as dr
from .kick_api import KOD, KOK, ayar_oku
from .kilit import Kilit, tutan_pid, tutuluyor

log = logging.getLogger("tunel_servisi")
DURUM_DOSYASI = dr.DURUM_KLASORU / "tunel_durum.json"
KILIT_DOSYASI = dr.DURUM_KLASORU / "tunel_tutucu.kilit"
PID_DOSYASI = dr.DURUM_KLASORU / "tunel_tutucu_pid.json"
YENILE_ISTEK = dr.DURUM_KLASORU / "tunel_yenile.istek"
DURDUR_ISTEK = dr.DURUM_KLASORU / "tunel_durdur.istek"
YOL = "/kick/webhook"
PORT = 8787
SEMA = 1


# ------------------------------------------------------------------ sağlayıcılar
class Saglayici:
    """Tünel sağlayıcı arayüzü. Alt sınıf: ad, ac(), kapat(), calisiyor_mu(), saglik(), kesilen_istekler(), proxy_calisiyor_mu()."""
    ad = "?"

    def ac(self):
        """(taban_adres 'https://...', degisti: bool) döner; açılamazsa istisna."""
        raise NotImplementedError

    def kapat(self):
        raise NotImplementedError

    def calisiyor_mu(self):
        raise NotImplementedError

    def saglik(self):
        """'alici_var' (alıcı ok döndü) | 'tunel_var' (tünel ayakta, alıcı yok) | 'bozuk'."""
        raise NotImplementedError

    def kesilen_istekler(self):
        return 0

    def son_cikis_kodu(self):
        """Son alt sürecin çıkış kodu (tanı için); bilinmiyorsa None."""
        return None

    def proxy_calisiyor_mu(self):
        return True


class CloudflareGecici(Saglayici):
    """trycloudflare.com geçici tüneli (olayani/tunel.py Tunel sınıfı)."""
    ad = "trycloudflare"

    def __init__(self, port=PORT):
        from .tunel import Tunel
        self.t = Tunel(port)
        self.t.alici_gerekli = False

    def ac(self):
        return self.t.ac()

    def kapat(self):
        self.t.kapat()

    def calisiyor_mu(self):
        return self.t.calisiyor_mu()

    def saglik(self):
        import requests
        try:
            r = self.t._oturum().get(self.t.adres + YOL, timeout=20)
        except requests.RequestException:
            return "bozuk"
        if r.status_code == 200 and r.text == "ok":
            return "alici_var"
        return "tunel_var" if r.status_code in (502, 503, 504) else "bozuk"

    def kesilen_istekler(self):
        return self.t.kesilen_istekler()

    def son_cikis_kodu(self):
        try:
            return self.t.surecler[-1].returncode
        except (AttributeError, IndexError):
            return None

    def proxy_calisiyor_mu(self):
        return self.t.proxy_calisiyor_mu()


class TailscaleFunnel(Saglayici):
    """Tailscale'in sabit cihaz DNS adı üzerinden HTTPS Funnel."""
    ad = "tailscale-funnel"

    def __init__(self, port=PORT, adres=None):
        self.port = int(port)
        self.adres = (adres or "").strip().rstrip("/") or None
        self._son_kod = None

    def ac(self):
        # Funnel is configured once through the Tailscale service with --bg.
        # Do not call the privileged Tailscale CLI from the app (which normally
        # runs unelevated), and do not tear down the device-level route on exit.
        if not self.adres or not self.adres.startswith("https://"):
            raise RuntimeError("tunel.adres içinde sabit HTTPS Tailscale Funnel adresi gerekli.")
        return self.adres, False

    def kapat(self):
        # Tailscale Funnel is a persistent device setting, managed separately.
        return None

    def calisiyor_mu(self):
        # The periodic external health request below detects device/network loss.
        return bool(self.adres)

    def saglik(self):
        import requests
        if not self.adres:
            return "bozuk"
        try:
            r = _ag.oturum().get(self.adres + YOL, timeout=15)
        except requests.RequestException:
            return "bozuk"
        if r.status_code == 200 and r.text == "ok":
            return "alici_var"
        return "tunel_var" if r.status_code in (502, 503, 504) else "bozuk"

    def son_cikis_kodu(self):
        return self._son_kod


SAGLAYICILAR = {"trycloudflare": CloudflareGecici, "tailscale-funnel": TailscaleFunnel}


# ------------------------------------------------------------------ durum
def _bugun():
    from .tespit import TR
    return datetime.now(TR).strftime("%Y-%m-%d")


class Tutucu:
    def __init__(self):
        ayar = (ayar_oku().get("tunel") or {})
        self.ayar = {"saglayici": "trycloudflare", "saglik_sn": 60, "hata_esigi": 2, "durum_sn": 5, **ayar}
        saglayici_sinifi = SAGLAYICILAR.get(self.ayar["saglayici"], CloudflareGecici)
        if saglayici_sinifi is TailscaleFunnel:
            self.saglayici = saglayici_sinifi(PORT, self.ayar.get("adres"))
        else:
            self.saglayici = saglayici_sinifi(PORT)
        self.dur = False
        self.yenile = False
        onceki = dr.json_oku(DURUM_DOSYASI)
        onceki = onceki if isinstance(onceki, dict) else {}
        self.d = {
            "sema": SEMA, "saglayici": self.saglayici.ad, "durum": "aciliyor", "adres": None, "webhook_url": None,
            "acik": False, "son_saglik": None, "alici_hazir": False,
            "adres_degisti_zamani": onceki.get("adres_degisti_zamani"), "eski_adres": onceki.get("eski_adres"),
            "son_adres": onceki.get("adres") or onceki.get("son_adres"),
            "acilis_zamani": None, "yeniden_acma_sayisi": 0, "kayip_toplam": int(onceki.get("kayip_toplam") or 0),
            "kayip_gunluk": onceki.get("kayip_gunluk") or {}, "hata_mesaji": None,
            "baslangic_zamani": time.time(), "pid": os.getpid(),
        }
        self.sonraki_yaz = 0

    def yaz(self):
        self.d["yazildi"] = time.time()
        self.d["acik"] = bool(self.d["adres"] and self.saglayici.calisiyor_mu() and self.d["durum"] == "calisiyor")
        try:
            dr.atomik_yaz(DURUM_DOSYASI, self.d)
        except OSError as e:
            log.warning("tünel durumu yazılamadı: %s", e)

    def uyku(self, sn):
        bitis = time.time() + sn
        while time.time() < bitis and not self.dur and not self.yenile:
            if os.name == "nt":
                if DURDUR_ISTEK.exists():
                    DURDUR_ISTEK.unlink(missing_ok=True)
                    self.dur = True
                if YENILE_ISTEK.exists():
                    YENILE_ISTEK.unlink(missing_ok=True)
                    self.yenile = True
                if self.dur or self.yenile:
                    break
            if time.time() >= self.sonraki_yaz:
                self.yaz()
                self.sonraki_yaz = time.time() + self.ayar["durum_sn"]
            time.sleep(1.0)

    def ac(self, yeniden=False):
        self.d["durum"] = "yeniden_aciliyor" if yeniden else "aciliyor"
        self.d["hata_mesaji"] = None
        self.yaz()
        try:
            adres, degisti = self.saglayici.ac()
        except Exception as e:
            self.d["durum"], self.d["hata_mesaji"] = "hata", f"Tünel açılamadı: {e}"
            self.d["acik"] = False
            log.exception("tünel açılamadı: %s", e)
            self.yaz()
            return False
        onceki = self.d.get("son_adres")
        if degisti or (onceki and onceki != adres):
            self.d["eski_adres"] = (onceki + YOL) if onceki else self.d.get("eski_adres")
            self.d["adres_degisti_zamani"] = time.time()
            log.warning("TÜNEL ADRESİ DEĞİŞTİ: %s → %s", onceki, adres)
        self.d.update(adres=adres, son_adres=adres, webhook_url=adres + YOL, durum="calisiyor",
                      acilis_zamani=time.time(), hata_mesaji=None)
        if yeniden:
            self.d["yeniden_acma_sayisi"] += 1
        (KOK / "logs").mkdir(exist_ok=True)
        (KOK / "logs" / "webhook_adresi.txt").write_text(adres + YOL + "\n")
        self.yaz()
        return True

    def kayip_say(self):
        n = self.saglayici.kesilen_istekler()
        if n:
            g = _bugun()
            self.d["kayip_toplam"] += n
            self.d["kayip_gunluk"][g] = self.d["kayip_gunluk"].get(g, 0) + n
            for k in sorted(self.d["kayip_gunluk"])[:-3]:
                del self.d["kayip_gunluk"][k]
            log.warning("yarıda kesilen webhook isteği: %d (olası kayıp mesaj)", n)

    def calis(self):
        bekleme = 10
        while not self.dur:
            if self.ac():
                bekleme = 10
                self.dongu()
                if self.dur:
                    break
            else:
                self.uyku(bekleme)
                bekleme = min(bekleme * 2, 300)

    def dongu(self):
        """Sağlıklı kaldığı sürece döner; yeniden açma gerekince çıkar (calis() yeniden açar)."""
        hata = 0
        son = time.time()
        while not self.dur:
            self.uyku(1)
            if self.yenile:
                self.yenile = False
                log.info("tünel istek üzerine yeniden açılıyor")
                self.ac_yeniden()
                hata = 0
                continue
            if time.time() - son < self.ayar["saglik_sn"]:
                continue
            son = time.time()
            self.kayip_say()
            if not self.saglayici.calisiyor_mu():
                omur = time.time() - float(self.d.get("acilis_zamani") or 0)
                kod = self.saglayici.son_cikis_kodu()
                log.warning("tünel süreci durmuş (ömür %.0f sn, çıkış kodu %s), yeniden açılıyor", omur, kod)
                if omur < 20:      # kısa ömürlü çökme: aç/kapa döngüsünü yavaşlat
                    log.warning("tünel kısa sürede tekrar durdu; 20 sn bekleniyor")
                    self.uyku(20)
                    if self.dur:
                        break
                self.ac_yeniden()
                hata = 0
                continue
            s = self.saglayici.saglik()
            self.d["son_saglik"] = {"zaman": time.time(), "basarili": s != "bozuk"}
            self.d["alici_hazir"] = s == "alici_var"
            if s != "bozuk":
                hata = 0
                continue
            hata += 1
            log.warning("tünel sağlık testi başarısız (%d/%d)", hata, self.ayar["hata_esigi"])
            if hata >= self.ayar["hata_esigi"]:
                if self.saglayici.proxy_calisiyor_mu():
                    self.ac_yeniden()
                else:  # internet/proxy yok: yeniden açmak işe yaramaz, bekle
                    self.d["hata_mesaji"] = "İnternet/proxy erişilemiyor; bağlantı gelince devam edilecek."
                    log.warning("internet/proxy erişilemiyor; tünel yeniden açılmadı")
                hata = 0

    def ac_yeniden(self):
        if not self.ac(yeniden=True):
            self.uyku(15)
            # açılamadıysa bir sonraki sağlık turunda yeniden denenir (süreç çalışmıyor sayılır)

    def kapat(self):
        self.d["durum"], self.d["acik"] = "kapali", False
        try:
            self.saglayici.kapat()
        finally:
            self.yaz()


def main():
    os.umask(0o077)
    from .izin import duzelt
    duzelt(olustur=True)
    from logging.handlers import RotatingFileHandler
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s",
                        handlers=[RotatingFileHandler(KOK / "logs" / "tunel_servisi.log", maxBytes=3_000_000,
                                                      backupCount=3, encoding="utf-8")])
    kilit = Kilit(KILIT_DOSYASI)
    if not kilit.al():
        print("Tünel tutucu zaten çalışıyor.", file=sys.stderr)
        raise SystemExit(0)
    YENILE_ISTEK.unlink(missing_ok=True)
    DURDUR_ISTEK.unlink(missing_ok=True)
    t = Tutucu()
    dr.atomik_yaz(PID_DOSYASI, {"pid": os.getpid(), "baslangic": t.d["baslangic_zamani"]})
    signal.signal(signal.SIGTERM, lambda *_: setattr(t, "dur", True))
    signal.signal(signal.SIGINT, lambda *_: setattr(t, "dur", True))
    if hasattr(signal, "SIGUSR1"):
        signal.signal(signal.SIGUSR1, lambda *_: setattr(t, "yenile", True))
    log.info("tünel tutucu başladı (pid %d, sağlayıcı %s)", os.getpid(), t.saglayici.ad)
    try:
        t.calis()
    except Exception:
        log.exception("tünel tutucu çöktü")
        t.d["durum"], t.d["hata_mesaji"] = "hata", "Tünel tutucu beklenmeyen hatayla durdu (logs/tunel_servisi.log)."
    finally:
        t.kapat()
        PID_DOSYASI.unlink(missing_ok=True)
        kilit.birak()
        log.info("tünel tutucu kapandı")


# ------------------------------------------------------------------ dışarıdan yönetim (servis.py ve dinle.py kullanır)
def tutucu_pid():
    """Çalışan tutucunun pid'i (kilit tutuluyor + /proc doğrulaması) ya da None."""
    kilitli = tutuluyor(KILIT_DOSYASI)
    pid = tutan_pid(KILIT_DOSYASI) or (dr.json_oku(PID_DOSYASI) or {}).get("pid")
    if os.name == "nt":
        if pid:
            try:
                import psutil
                proc = psutil.Process(int(pid))
                if proc.is_running():
                    komut = proc.cmdline()
                    if any("tunel_servisi" in str(a) for a in komut):
                        return int(pid)
            except Exception:
                pass
        if not kilitli:
            d, p = dr.json_oku(DURUM_DOSYASI) or {}, dr.json_oku(PID_DOSYASI) or {}
            try:
                if int(d.get("pid", -1)) == int(pid) and int(p.get("pid", -2)) == int(pid):
                    if 0 <= time.time() - float(d.get("yazildi", 0)) <= 60:
                        return int(pid)
            except (TypeError, ValueError):
                pass
            return None
        return int(pid) if pid else None
    try:
        komut = Path(f"/proc/{pid}/cmdline").read_bytes()
    except (OSError, TypeError):
        return None
    args = komut.split(b"\0")
    return pid if any(a == b"-m" and b == b"olayani.tunel_servisi" for a, b in zip(args, args[1:])) else None


def tutucu_baslat():
    """Tutucu çalışmıyorsa ayrı oturumda (setsid) başlatır. Dönüş: pid. Hızlı; adresin hazır olmasını BEKLEMEZ."""
    pid = tutucu_pid()
    if pid:
        return pid
    py = (KOD / ".venv" / "Scripts" / "python.exe" if os.name == "nt"
          else KOD / ".venv" / "bin" / "python")
    (KOK / "logs").mkdir(exist_ok=True)
    cikti = open(KOK / "logs" / "tunel_servisi_cikti.log", "ab")
    try:
        pr = subprocess.Popen([str(py if py.exists() else sys.executable), "-m", "olayani.tunel_servisi"], cwd=KOD,
                              stdout=cikti, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                              start_new_session=True, env={**os.environ, "OLAYANI_KOK": str(KOK)})
    finally:
        cikti.close()
    time.sleep(1.0)
    return tutucu_pid() or pr.pid


def tutucu_durdur(zaman_asimi=30):
    """SIGTERM → tutucu cloudflared'ı kapatır. Dönüş: bool (durdu mu)."""
    pid = tutucu_pid()
    if not pid:
        return True
    try:
        if os.name == "nt":
            DURDUR_ISTEK.parent.mkdir(parents=True, exist_ok=True)
            DURDUR_ISTEK.write_text("durdur", encoding="utf-8")
        else:
            os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    bitis = time.time() + zaman_asimi
    while time.time() < bitis:
        if tutucu_pid() is None:
            return True
        time.sleep(0.4)
    return False


def tutucu_yeniden_ac():
    pid = tutucu_pid()
    if not pid:
        return False
    if os.name == "nt":
        YENILE_ISTEK.parent.mkdir(parents=True, exist_ok=True)
        YENILE_ISTEK.write_text("yenile", encoding="utf-8")
    elif hasattr(signal, "SIGUSR1"):
        os.kill(pid, signal.SIGUSR1)
    else:
        return False
    return True


def durum_oku():
    """tunel_durum.json (sözlük) ya da None. Dosya taze değilse tutucu ölmüş olabilir → çağıran tutucu_pid() ile bakar."""
    d = dr.json_oku(DURUM_DOSYASI)
    return d if isinstance(d, dict) else None


def hazir_bekle(sn=120, dur=lambda: False):
    """Tutucunun durum dosyasında açık adres görünene kadar bekler. Dönüş: durum sözlüğü ya da None."""
    bitis = time.time() + sn
    while time.time() < bitis and not dur():
        d = durum_oku()
        if d and d.get("acik") and d.get("webhook_url") and d.get("pid") == tutucu_pid():
            return d
        time.sleep(1)
    return None


if __name__ == "__main__":
    main()
