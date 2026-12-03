"""tailscaled (userspace) + CLI sarmalayıcı + Funnel. Funnel YALNIZ 127.0.0.1:8787/kick/webhook yolunu dışarı açar."""
import json
import logging
import os
import re
import subprocess
import time

from .. import ag, sistem
from ..tunel_saglayici import YOL, PORT, Saglayici, _proxy_ortami
from . import kur

log = logging.getLogger("tailscale")
URL_RE = re.compile(r"https://[^\s\"'<>]+")
HEDEF = f"http://127.0.0.1:{PORT}{YOL}"


def durum_klasoru():
    p = sistem.veri_klasoru() / "data" / "tailscale"
    p.mkdir(parents=True, exist_ok=True)
    return p


def soket():
    return str(durum_klasoru() / "tailscaled.sock")


def _bayrak():
    return {"creationflags": sistem.alt_surec_bayraklari()} if sistem.WINDOWS else {}


def cli_komut(*arg):
    k = [kur.ikili("tailscale") or "tailscale"]
    if not sistem.WINDOWS:
        k.append("--socket=" + soket())
    return k + list(arg)


def cli(*arg, zaman=30):
    """-> (kod, çıktı). İkili yoksa (127, '')."""
    try:
        r = subprocess.run(cli_komut(*arg), capture_output=True, text=True, timeout=zaman,
                           env=_proxy_ortami(os.environ, ag.proxy_adresi()), **_bayrak())
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError) as e:
        return 127, str(e)


def daemon_baslat():
    """Linux: tailscaled yoksa AYRI oturumda başlatır (arayüz/tutucu kapansa da sürer). Windows: servis zaten çalışır. -> bool hazır"""
    if sistem.WINDOWS:
        return bool(kur.ikili())
    if durum_json() is not None:
        return True
    d = kur.ikili("tailscaled")
    if not d:
        return False
    dk = durum_klasoru()
    cikti = open(dk / "tailscaled.log", "ab")
    try:
        subprocess.Popen(sistem.ayri_grup_oneki() + [d, "--tun=userspace-networking", "--socket=" + soket(),
                         "--statedir=" + str(dk), "--state=" + str(dk / "tailscaled.state")],
                         stdout=cikti, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **sistem.yeni_oturum_ayari(),
                         env=_proxy_ortami(os.environ, ag.proxy_adresi()))
    finally:
        cikti.close()
    for _ in range(20):
        time.sleep(0.5)
        if durum_json() is not None:
            return True
    return False


def durum_json():
    k, c = cli("status", "--json", zaman=10)
    try:
        return json.loads(c) if k in (0, 1) else None
    except ValueError:
        return None


def bilgi():
    """-> {'arka_uc','giris_url','dns','adres'} (durum yoksa arka_uc=None)."""
    j = durum_json()
    if j is None:
        return {"arka_uc": None, "giris_url": "", "dns": "", "adres": ""}
    dns = ((j.get("Self") or {}).get("DNSName") or "").rstrip(".")
    return {"arka_uc": j.get("BackendState"), "giris_url": j.get("AuthURL") or "", "dns": dns,
            "adres": ("https://" + dns) if dns else ""}


def giris_baslat(bekle=25):
    """`tailscale up`'ı arka planda başlatır, giriş bağlantısını döndürür (kullanıcı tarayıcıda/QR ile onaylar). -> {'ok','url','neden'}"""
    if not daemon_baslat():
        return {"ok": False, "url": "", "neden": "Tailscale hazır değil (kurulu mu?)."}
    b = bilgi()
    if b["arka_uc"] == "Running":
        return {"ok": True, "url": "", "neden": "Zaten giriş yapılmış."}
    if b["giris_url"]:
        return {"ok": True, "url": b["giris_url"], "neden": ""}
    try:
        p = subprocess.Popen(cli_komut("up", "--timeout=0s"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             stdin=subprocess.DEVNULL, env=_proxy_ortami(os.environ, ag.proxy_adresi()),
                             **(sistem.yeni_oturum_ayari() if not sistem.WINDOWS else _bayrak()))
    except OSError as e:
        return {"ok": False, "url": "", "neden": f"Başlatılamadı: {e}"}
    bitis = time.time() + bekle
    while time.time() < bitis:
        time.sleep(1)
        b = bilgi()
        if b["giris_url"]:
            return {"ok": True, "url": b["giris_url"], "neden": ""}
        if p.poll() is not None and b["arka_uc"] == "Running":
            return {"ok": True, "url": "", "neden": "Giriş tamam."}
    return {"ok": False, "url": "", "neden": "Giriş bağlantısı alınamadı; tekrar dene."}


def funnel_yollari():
    k, c = cli("funnel", "status", "--json", zaman=10)
    try:
        j = json.loads(c)
    except ValueError:
        return None
    yollar = []
    for web in (j.get("Web") or {}).values():
        yollar += list((web.get("Handlers") or {}).keys())
    return yollar if j.get("AllowFunnel") else []


def funnel_ac():
    """Yalnız /kick/webhook yolunu açar; başka yol varsa sıfırlayıp yeniden kurar. -> {'ok','neden','baglanti'}"""
    y = funnel_yollari()
    if y == [YOL]:
        return {"ok": True, "neden": "", "baglanti": ""}
    if y:
        cli("funnel", "reset")
    k, c = cli("funnel", "--bg", "--set-path=" + YOL, HEDEF, zaman=60)
    if k != 0:
        u = URL_RE.search(c or "")
        return {"ok": False, "neden": (c or "Funnel açılamadı").strip()[:300], "baglanti": u.group(0) if u else ""}
    return {"ok": True, "neden": "", "baglanti": ""}


def funnel_kapat():
    cli("funnel", "reset")


def disaridan_kontrol(adres, oturum=None):
    """GET <adres>/kick/webhook -> 'alici_var' (200 ok) | 'tunel_var' (502/503/504) | 'bozuk'."""
    import requests
    try:
        r = (oturum or ag.oturum()).get(adres + YOL, timeout=20)
    except requests.RequestException:
        return "bozuk"
    if r.status_code == 200 and r.text == "ok":
        return "alici_var"
    return "tunel_var" if r.status_code in (502, 503, 504) else "bozuk"


class TailscaleFunnel(Saglayici):
    ad = "tailscale"
    sabit = True

    def __init__(self, port=PORT):
        self.port = port
        self.adres = None
        self.proxy_url = None

    def ac(self):
        if not daemon_baslat():
            raise RuntimeError("Tailscale hazır değil.")
        b = bilgi()
        if b["arka_uc"] != "Running" or not b["adres"]:
            raise RuntimeError("Tailscale girişi yapılmamış.")
        f = funnel_ac()
        if not f["ok"]:
            raise RuntimeError("Funnel açılamadı: " + f["neden"])
        self.adres, self.proxy_url = b["adres"], ag.proxy_adresi()
        return self.adres, False

    def kapat(self):
        funnel_kapat()          # tailscaled sürer (başka bir işlem de kullanıyor olabilir)

    def calisiyor_mu(self):
        return bilgi()["arka_uc"] == "Running" and funnel_yollari() == [YOL]

    def saglik(self):
        return disaridan_kontrol(self.adres) if self.adres else "bozuk"
