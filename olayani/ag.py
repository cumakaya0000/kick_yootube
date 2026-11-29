"""Ağ çıkışının TEK kaynağı (config.yaml -> ag). Hangi internet olursa olsun çalışır.

ag.mod: "otomatik" (varsayılan) | "dogrudan" | "proxy:<adres>". Eski anahtar (mod yoksa): proxy_kullan=false -> dogrudan, true -> otomatik.
Otomatik: adaylar sırayla gerçek bir HTTPS isteğiyle (kısa zaman aşımı, ortam proxy değişkenleri YOK SAYILARAK) denenir:
  [doğrudan, Clash 127.0.0.1:7897, ağ geçidi:proxy_port(1080), eski 10.29.255.240:1080, ag.ek_adresler...]
Çalışan ilk aday seçilir ve önbelleğe alınır. Bağlantı hatasında (tazele()) ya da ağ geçidi/arayüz değişince yeniden seçilir
(en fazla 30 sn'de bir). Seçim değişince log'a tek satır. Geçit /proc/net/route'tan okunur (sudo yok)."""
import logging
import os
import socket
import subprocess
import threading
import time

import requests

log = logging.getLogger("olayani.ag")
ROTA_DOSYASI = "/proc/net/route"
ONBELLEK_SN = 30
YENIDEN_SECIM_SN = 30
DENEME_URL = "https://api.kick.com/"
CLASH = "http://127.0.0.1:7897"
ESKI_TELEFON = "http://10.29.255.240:1080"
_kilit = threading.Lock()
_secim_kilit = threading.Lock()
_onbellek = {"zaman": 0.0, "gecit": None}
_sec = {"url": None, "ad": None, "zaman": 0.0, "imza": None, "zorla": False, "var": False}


def gecit_oku(yol=None):
    """Varsayılan ağ geçidi IPv4 (en düşük metrikli 0.0.0.0/0 rotası) ya da None. Önbelleksiz."""
    if os.name == "nt" and yol is None:
        try:
            r = subprocess.run(["route", "print", "-4"], capture_output=True, text=True,
                               errors="ignore", timeout=5, check=False)
        except (OSError, subprocess.SubprocessError):
            return None
        adaylar = []
        for satir in r.stdout.splitlines():
            k = satir.split()
            if len(k) >= 5 and k[0] == "0.0.0.0" and k[1] == "0.0.0.0":
                try:
                    ag = socket.inet_aton(k[2])
                    metric = int(k[4])
                    adaylar.append((metric, socket.inet_ntoa(ag)))
                except (OSError, ValueError):
                    continue
        return min(adaylar)[1] if adaylar else None
    try:
        with open(yol or ROTA_DOSYASI, encoding="ascii", errors="ignore") as f:
            satirlar = f.read().splitlines()[1:]
    except OSError:
        return None
    adaylar = []
    for s in satirlar:
        k = s.split()
        try:
            if len(k) >= 8 and int(k[1], 16) == 0 and int(k[7], 16) == 0 and int(k[3], 16) & 2:
                adaylar.append((int(k[6]), int(k[2], 16)))
        except ValueError:
            continue
    if not adaylar:
        return None
    ham = min(adaylar)[1]
    if ham == 0:
        return None
    return socket.inet_ntoa(ham.to_bytes(4, "little"))


def gecit(taze=False):
    """Önbellekli varsayılan ağ geçidi (~30 sn)."""
    with _kilit:
        if taze or time.time() - _onbellek["zaman"] > ONBELLEK_SN:
            _onbellek["gecit"] = gecit_oku()
            _onbellek["zaman"] = time.time()
        return _onbellek["gecit"]


def tazele():
    """Önbelleği at: bir sonraki çözümleme geçidi yeniden okur (bağlantı hatasından sonra çağır)."""
    with _kilit:
        _onbellek["zaman"] = 0.0
    _sec["zorla"] = True            # bir sonraki çağrıda (en fazla 30 sn'de bir) yeniden seç


def _ayar(ayar=None):
    if ayar is None:
        from olayani.kick_api import ayar_oku
        ayar = ayar_oku()
    return (ayar or {}).get("ag") or {}


def _imza():
    """(varsayılan rota arayüzü, ağ geçidi): değişirse yeniden seçim."""
    if os.name == "nt":
        return ("windows-route", gecit())
    try:
        with open(ROTA_DOSYASI, encoding="ascii", errors="ignore") as f:
            for satir in f.read().splitlines()[1:]:
                k = satir.split()
                if len(k) >= 8 and int(k[1], 16) == 0 and int(k[7], 16) == 0:
                    return (k[0], gecit())
    except (OSError, ValueError):
        pass
    return (None, gecit())


def _ag_ayari(ayar=None):
    return _ayar(ayar)


def mod(ayar=None):
    """-> ('otomatik' | 'dogrudan' | 'proxy', elle_adres|None). Eski proxy_kullan anahtarı geriye uyumlu."""
    a = _ag_ayari(ayar)
    m = a.get("mod")
    if m is None:
        if not a.get("proxy_kullan"):
            return "dogrudan", None
        if a.get("proxy_otomatik", True) is False and a.get("proxy"):      # eski "elle proxy" = sabit adres
            return "proxy", str(a["proxy"])
        return "otomatik", None
    m = str(m).strip()
    if m.startswith("proxy:"):
        adres = m[6:].strip()
        return "proxy", (adres if "://" in adres else "http://" + adres)
    return ("dogrudan" if m == "dogrudan" else "otomatik"), None


def adaylar(ayar=None):
    """[(ad, url|None)] deneme sırası: dogrudan, clash, telefon (ağ geçidi), eski_telefon, ek..."""
    a = _ag_ayari(ayar)
    out = [("dogrudan", None), ("clash", CLASH)]
    g = gecit(True)
    if g:
        out.append(("telefon", f"http://{g}:{int(a.get('proxy_port') or 1080)}"))
    out.append(("eski_telefon", ESKI_TELEFON))
    for e in (a.get("ek_adresler") or []):
        if e:
            out.append(("ek", str(e) if "://" in str(e) else "http://" + str(e)))
    gor, sirali = set(), []
    for ad, u in out:                       # aynı adres iki kez denenmesin
        if u not in gor:
            gor.add(u)
            sirali.append((ad, u))
    return sirali


def dene(url, sure=4.0):
    """Adayı gerçek HTTPS isteğiyle dener (herhangi bir HTTP yanıtı = çalışıyor). Ortam proxy'si yok sayılır."""
    s = requests.Session()
    s.trust_env = False
    if url:
        s.proxies = {"http": url, "https": url}
    try:
        s.get(DENEME_URL, timeout=(sure, sure))
        return True
    except requests.RequestException:
        return False
    finally:
        s.close()


def _sec_yap(ayar=None):
    for ad, u in adaylar(ayar):
        if dene(u):
            return ad, u
    return "yok", None


def _yenilenmeli(imza):
    if not _sec["var"]:
        return True
    return (_sec["zorla"] or imza != _sec["imza"]) and time.time() - _sec["zaman"] >= YENIDEN_SECIM_SN


def _gunle(ayar):
    """Seçimi gerektiğinde yeniler (en fazla YENIDEN_SECIM_SN'de bir). -> (ad, url)."""
    imza = _imza()
    if _yenilenmeli(imza):
        with _secim_kilit:
            if _yenilenmeli(imza):
                ad, u = _sec_yap(ayar)
                if (ad, u) != (_sec["ad"], _sec["url"]):
                    log.info("ağ çıkışı: %s (%s)", ad, u or "doğrudan")
                _sec.update(ad=ad, url=u, zaman=time.time(), imza=imza, zorla=False, var=True)
    return _sec["ad"], _sec["url"]


def secili(ayar=None):
    """-> (ad, url|None): ad = dogrudan | clash | telefon | eski_telefon | ek | proxy (elle) | yok."""
    m, adres = mod(ayar)
    if m == "dogrudan":
        return "dogrudan", None
    if m == "proxy":
        return "proxy", adres
    return _gunle(ayar)


def durum(ayar=None):
    """Arayüz için: {'mod','secili','adres','etiket'}; etiket = 'Ağ: doğrudan' | 'Ağ: Clash' | 'Ağ: telefon' | 'Ağ: yok'."""
    m, _ = mod(ayar)
    ad, u = secili(ayar)
    et = {"dogrudan": "doğrudan", "clash": "Clash", "telefon": "telefon", "eski_telefon": "telefon", "ek": "proxy",
          "proxy": "proxy", "yok": "yok"}[ad]
    return {"mod": m, "secili": ad, "adres": u, "etiket": "Ağ: " + et}


def proxy_cozumle(ayar=None, taze=False):
    """(proxy_url | None, kaynak "otomatik" | "elle" | None, gecit | None)."""
    ag = _ayar(ayar)
    if not ag.get("proxy_kullan"):
        return None, None, None
    g = None
    if ag.get("proxy_otomatik", True):
        g = gecit(taze)
        if g:
            return f"http://{g}:{int(ag.get('proxy_port') or 1080)}", "otomatik", g
    return (ag.get("proxy") or None), ("elle" if ag.get("proxy") else None), g


def proxy_adresi(ayar=None):
    """Kullanılacak proxy 'http://host:port' ya da None (doğrudan). ayar verilirse ve içinde `mod` yoksa eski (statik) çözümleme."""
    if ayar is not None and "mod" not in (ayar.get("ag") or {}):
        return proxy_cozumle(ayar)[0]
    return secili(ayar)[1]


def host_port(adres):
    h, _, p = adres.split("://", 1)[-1].rpartition(":")
    return h, int(p)


def port_acik(adres, sure=1.5):
    """Proxy portuna kısa TCP denemesi."""
    if not adres:
        return False
    try:
        with socket.create_connection(host_port(adres), timeout=sure):
            return True
    except (OSError, ValueError):
        return False


class ProxyYok(requests.ConnectionError):
    """Eski ad (geriye uyum). Artık yalnız `mod: proxy:<adres>` kullanılıp adres bozuksa anlamlıdır."""


class ProxyOturum(requests.Session):
    """Her istekte seçili çıkışı kullanır; bağlantı hatasında (ProxyError/ConnectError/timeout) yeniden seçip bir kez daha dener."""

    def __init__(self, ayar_ver=None):
        super().__init__()
        self.trust_env = False
        self._ayar_ver = ayar_ver

    def _guncelle(self):
        ayar = self._ayar_ver() if self._ayar_ver else None
        p = proxy_adresi(ayar)
        self.proxies = {"http": p, "https": p} if p else {}
        return p

    def request(self, *a, **k):
        onceki = self._guncelle()
        try:
            return super().request(*a, **k)
        except (requests.ConnectionError, requests.Timeout) as ilk_hata:
            tazele()
            yeni = self._guncelle()
            if yeni != onceki:
                try:
                    return super().request(*a, **k)
                except (requests.ConnectionError, requests.Timeout):
                    pass
            ayar = self._ayar_ver() if self._ayar_ver else None
            if mod(ayar)[0] == "otomatik":
                secili_ad, secili_url = secili(ayar)
                for ad, url in adaylar(ayar):
                    if (ad, url) == (secili_ad, secili_url):
                        continue
                    self.proxies = {"http": url, "https": url} if url else {}
                    try:
                        yanit = super().request(*a, **k)
                        log.warning("hedefe özel ağ rotası kullanıldı: %s", ad)
                        return yanit
                    except (requests.ConnectionError, requests.Timeout):
                        continue
            self._guncelle()
            raise ilk_hata


def oturum():
    return ProxyOturum()
