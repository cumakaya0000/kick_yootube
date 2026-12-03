"""Tünel sağlayıcıları (HEDEF E). tunel_servisi.Tutucu bunları kullanır; Qt'ye ve Kick'e bağlı değildir.

  Ngrok       ana yol: ücretsiz hesabın SABİT "dev domain" adresi (yeniden başlatınca değişmez → Kick paneline bir kez girilir).
              authtoken: sistem.gizli_oku("NGROK_AUTHTOKEN") (anahtar deposu) ya da NGROK_AUTHTOKEN ortam değişkeni / .env.
              İkili yoksa resmi arşivden kullanıcı klasörüne (data/araclar/ngrok) indirilir; sudo yok.
              Proxy: ag.py'nin seçtiği HTTP proxy ngrok yapılandırmasına (proxy_url) + ortam değişkenine yazılır.
  Cloudflared yedek: tunel_servisi.CloudflareGecici (trycloudflare geçici tüneli; adres değişebilir).
  Taklit      OLAYANI_TUNEL_TAKLIT=1|ngrok|cloudflared: sahte sağlayıcı + sahte süreç (olayani/tunel_taklit.py); ağ/hesap yok.

Sağlayıcı arayüzü (Saglayici): ac() -> (adres, degisti) · kapat() · calisiyor_mu() · saglik() -> 'alici_var'|'tunel_var'|'bozuk'
  proxy_yeniden_gerekli(yeni_proxy) -> bool · proxy_ile_yeniden_ac(yeni_proxy) -> (adres, degisti, kesintisiz)
  Kesintisiz geçiş = YENİ tünel sağlıklı olmadan ESKİ kapatılmaz.
"""
import json
import logging
import os
import re
import subprocess
import sys
import tarfile
import time
import zipfile
from pathlib import Path

from . import ag as _ag
from . import sistem
from .kick_api import KOD, KOK, ayar_oku

log = logging.getLogger("tunel_saglayici")
YOL = "/kick/webhook"
PORT = 8787
ANAHTAR_ADI = "NGROK_AUTHTOKEN"
ARSIV_ADRESLERI = {   # resmi indirme adresleri (ngrok.com/download)
    ("linux", "x86_64"): "https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-amd64.tgz",
    ("linux", "aarch64"): "https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-linux-arm64.tgz",
    ("windows", "amd64"): "https://bin.equinox.io/c/bNyj1mQVY4c/ngrok-v3-stable-windows-amd64.zip",
}


class AnahtarYok(RuntimeError):
    """ngrok authtoken'ı yok → arayüz 'sabit adres için ngrok anahtarı gir' gösterir; Tutucu cloudflared'e düşer."""


class Saglayici:
    """Tünel sağlayıcı arayüzü. Alt sınıf: ad, sabit, ac(), kapat(), calisiyor_mu(), saglik() (+ isteğe bağlı diğerleri)."""
    ad = "?"
    sabit = False           # True: adres yeniden başlatmada değişmez
    proxy_url = None        # tünelin başlatıldığı proxy (None = doğrudan)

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

    def proxy_calisiyor_mu(self):
        return True

    def proxy_yeniden_gerekli(self, yeni_proxy):
        """Proxy değişti; bu sağlayıcı yeniden başlamalı mı?"""
        return (yeni_proxy or None) != (self.proxy_url or None)

    def proxy_ile_yeniden_ac(self, yeni_proxy):
        """Varsayılan: kapat + yeniden aç (KESİNTİLİ). Dönüş (adres, degisti, kesintisiz=False)."""
        self.kapat()
        adres, degisti = self.ac()
        return adres, degisti, False


# ---------------------------------------------------------------- yardımcılar
def ngrok_anahtari():
    """authtoken: anahtar deposu → ortam değişkeni → .env. Yoksa None. (Değer ASLA loga/duruma yazılmaz.)"""
    v = sistem.gizli_oku(ANAHTAR_ADI) or os.environ.get(ANAHTAR_ADI)
    if not v:
        try:
            from .kick_api import env_oku
            v = env_oku().get(ANAHTAR_ADI)
        except OSError:
            v = None
    return (v or "").strip() or None


def ngrok_anahtari_kaydet(deger):
    """Arayüzdeki 'ngrok anahtarı gir' alanı. Anahtar deposuna yazar. Dönüş: depo adı."""
    deger = (deger or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-]{20,200}", deger):
        raise ValueError("ngrok anahtarı geçersiz görünüyor (dashboard.ngrok.com → Your Authtoken'dan kopyala).")
    return sistem.gizli_yaz(ANAHTAR_ADI, deger)


def ngrok_ikili():
    """Kurulu ngrok yolu ya da None (PATH + araç klasörleri)."""
    return sistem.arac_bul("ngrok")


def _arsiv_adresi():
    import platform
    m = platform.machine().lower()
    m = {"amd64": "amd64", "x86_64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64"}.get(m, m)
    anahtar = ("windows" if sistem.WINDOWS else "linux", "amd64" if sistem.WINDOWS else m)
    return ARSIV_ADRESLERI.get(anahtar)


def ngrok_indir(oturum=None):
    """ngrok ikilisini resmi arşivden data/araclar/ngrok/ altına indirir (sudo yok, proxy: ag.py). Dönüş: ikili yolu. Hata: RuntimeError."""
    url = _arsiv_adresi()
    if not url:
        raise RuntimeError("Bu sistem için ngrok indirme adresi bilinmiyor; ngrok'u elle kurup PATH'e koy.")
    hedef = sistem.veri_klasoru() / "data" / "araclar" / "ngrok"
    hedef.mkdir(parents=True, exist_ok=True)
    arsiv = hedef / ("ngrok-arsiv" + (".zip" if url.endswith(".zip") else ".tgz"))
    ad = "ngrok.exe" if sistem.WINDOWS else "ngrok"
    s = oturum or _ag.oturum()
    try:
        with s.get(url, stream=True, timeout=(20, 60)) as r:
            r.raise_for_status()
            with open(arsiv, "wb") as f:
                for parca in r.iter_content(1 << 16):
                    f.write(parca)
    except Exception as e:      # noqa
        arsiv.unlink(missing_ok=True)
        raise RuntimeError(f"ngrok indirilemedi: {e}") from e
    try:
        if arsiv.suffix == ".zip":
            with zipfile.ZipFile(arsiv) as z:
                uye = next((n for n in z.namelist() if Path(n).name == ad), None)
                if not uye:
                    raise RuntimeError("Arşivde ngrok bulunamadı.")
                (hedef / ad).write_bytes(z.read(uye))
        else:
            with tarfile.open(arsiv) as t:
                uye = next((m for m in t.getmembers() if m.isfile() and Path(m.name).name == ad), None)
                if not uye:
                    raise RuntimeError("Arşivde ngrok bulunamadı.")
                (hedef / ad).write_bytes(t.extractfile(uye).read())      # yalnız ikili; arşivin yol bilgisi KULLANILMAZ
        if not sistem.WINDOWS:
            (hedef / ad).chmod(0o755)
    finally:
        arsiv.unlink(missing_ok=True)
    log.info("ngrok indirildi: %s", hedef / ad)
    return str(hedef / ad)


_ADRES_RE = re.compile(r"url=(https://[^\s\"]+)")
_HATA_RE = re.compile(r"(ERR_NGROK_\d+)")


def log_adresi(metin):
    """ngrok günlüğünden (logfmt) tünel adresi: 'url=https://xxx.ngrok-free.dev' → 'https://xxx.ngrok-free.dev' ya da None."""
    bulunan = None
    for m in _ADRES_RE.finditer(metin or ""):
        bulunan = m.group(1).rstrip("/")
    return bulunan


def _proxy_ortami(env, proxy):
    env = {k: v for k, v in env.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy", "no_proxy")}
    if proxy:
        env.update(HTTPS_PROXY=proxy, HTTP_PROXY=proxy, https_proxy=proxy, http_proxy=proxy)
    return env


# ---------------------------------------------------------------- ngrok
class Ngrok(Saglayici):
    """ngrok ajanı (ücretsiz dev domain). Sabit adres: ilk açılışta öğrenilip data/durum/ngrok_adres.json'a yazılır, sonra --url ile istenir."""
    ad = "ngrok"
    sabit = True

    def __init__(self, port=PORT, anahtar=None):
        self.port = port
        self.anahtar = anahtar or ngrok_anahtari()
        self.surec = None
        self.eski = None            # geçiş sırasında kapatılmayı bekleyen eski süreç
        self.adres = None
        self.proxy_url = None
        self.hata = None
        self.log_dosyasi = KOK / "logs" / "ngrok.log"
        self.durum_dosyasi = KOK / "data" / "durum" / "ngrok_adres.json"
        self._bayraklar = None

    # -- hazırlık
    def _ikili(self):
        yol = ngrok_ikili()
        return yol or ngrok_indir()

    def _bayrak_var(self, ikili, ad):
        if self._bayraklar is None:
            try:
                r = subprocess.run([ikili, "http", "--help"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
                                   **({"creationflags": sistem.alt_surec_bayraklari()} if sistem.WINDOWS else {}))
                self._bayraklar = (r.stdout or "") + (r.stderr or "")
            except (OSError, subprocess.SubprocessError):
                self._bayraklar = ""
        return ad in self._bayraklar

    def _kayitli_adres(self):
        try:
            return json.loads(self.durum_dosyasi.read_text(encoding="utf-8")).get("adres")
        except (OSError, ValueError):
            return None

    def _ayar_dosyasi(self, proxy):
        """Gizli yapılandırma (0600): authtoken + proxy_url. Dosya data/durum/ altında, git'e girmez."""
        yol = KOK / "data" / "durum" / "ngrok.yml"
        yol.parent.mkdir(parents=True, exist_ok=True)
        satirlar = ['version: "3"', "agent:", f"  authtoken: {self.anahtar}"]
        if proxy:
            satirlar.append(f"  proxy_url: {proxy}")
        fd = os.open(yol, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write("\n".join(satirlar) + "\n")
        return yol

    def _baslat(self, proxy):
        ikili = self._ikili()
        ayar = self._ayar_dosyasi(proxy)
        komut = [ikili, "http", f"127.0.0.1:{self.port}", "--config", str(ayar), "--log", "stdout", "--log-format", "logfmt"]
        if self._bayrak_var(ikili, "--pooling-enabled"):
            komut.append("--pooling-enabled")          # geçişte eski+yeni aynı adreste birlikte durabilsin
        kayitli = self._kayitli_adres()
        if kayitli and self._bayrak_var(ikili, "--url"):
            komut += ["--url", kayitli]
        elif kayitli and self._bayrak_var(ikili, "--domain"):
            komut += ["--domain", kayitli.split("://", 1)[-1]]
        (KOK / "logs").mkdir(exist_ok=True)
        lf = open(self.log_dosyasi, "ab")
        lf.write(f"\n===== {time.strftime('%F %T')} başlatılıyor (proxy: {'var' if proxy else 'yok'}) =====\n".encode())
        lf.flush()
        try:
            pr = subprocess.Popen(komut, stdout=lf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                  env=_proxy_ortami(os.environ, proxy),
                                  **({"creationflags": sistem.alt_surec_bayraklari()} if sistem.WINDOWS else {}))
        finally:
            lf.close()
        pr._log_konum = self.log_dosyasi.stat().st_size
        return pr

    def _adres_bekle(self, pr, bekle=60):
        bitis = time.time() + bekle
        while time.time() < bitis:
            try:
                with open(self.log_dosyasi, "rb") as f:
                    f.seek(pr._log_konum)
                    yeni = f.read().decode("utf-8", "ignore")
            except OSError:
                yeni = ""
            a = log_adresi(yeni)
            if a:
                return a
            h = _HATA_RE.findall(yeni)
            if h:
                self.hata = h[-1]
            if pr.poll() is not None:
                break
            time.sleep(0.5)
        return None

    def _durdur(self, pr):
        if pr is None or pr.poll() is not None:
            return
        pr.terminate()
        try:
            pr.wait(10)
        except subprocess.TimeoutExpired:
            pr.kill()

    # -- arayüz
    def ac(self):
        if not self.anahtar:
            raise AnahtarYok("ngrok anahtarı yok")
        self.kapat()
        proxy = _ag.proxy_adresi()
        pr = self._baslat(proxy)
        adres = self._adres_bekle(pr)
        if not adres:
            self._durdur(pr)
            raise RuntimeError(f"ngrok tüneli açılamadı ({self.hata or 'adres alınamadı'}); ayrıntı: {self.log_dosyasi}")
        onceki = self._kayitli_adres()
        self.surec, self.adres, self.proxy_url = pr, adres, proxy
        try:
            self.durum_dosyasi.parent.mkdir(parents=True, exist_ok=True)
            self.durum_dosyasi.write_text(json.dumps({"adres": adres, "zaman": time.time()}), encoding="utf-8")
        except OSError:
            pass
        return adres, bool(onceki and onceki != adres)

    def proxy_ile_yeniden_ac(self, yeni_proxy):
        """YENİ ajan (yeni proxy) başlar; adres alınıp sağlık doğrulanınca ESKİ kapatılır. Havuz (pooling) desteklenmiyorsa
        yeni ajan 'endpoint already online' ile düşer → eski kapatılıp yeni açılır (kısa, kesintili)."""
        eski, eski_proxy = self.surec, self.proxy_url
        pr = self._baslat(yeni_proxy)
        adres = self._adres_bekle(pr, 45)
        if adres and adres == self.adres:
            self.surec, self.proxy_url = pr, yeni_proxy      # yeni ajan aynı adreste ayakta → eskiyi şimdi kapat
            self._durdur(eski)
            return adres, False, True
        self._durdur(pr)
        # kesintili yol
        self._durdur(eski)
        self.surec = None
        a, d = self.ac()
        return a, d, False

    def kapat(self):
        for p in (self.surec, self.eski):
            self._durdur(p)
        self.surec = self.eski = None

    def calisiyor_mu(self):
        return self.surec is not None and self.surec.poll() is None

    def saglik(self):
        import requests
        try:
            r = _ag.oturum().get(self.adres + YOL, timeout=20)
        except requests.RequestException:
            return "bozuk"
        if r.status_code == 200 and r.text == "ok":
            return "alici_var"
        return "tunel_var" if r.status_code in (502, 503, 504) and "ERR_NGROK_3200" not in (r.text or "") else "bozuk"

    def proxy_calisiyor_mu(self):
        import requests
        try:
            _ag.oturum().head("https://api.kick.com", timeout=15)
            return True
        except requests.RequestException:
            return False


# ---------------------------------------------------------------- seçim
def taklit_modu():
    """OLAYANI_TUNEL_TAKLIT: '1'/'ngrok' → sabit adresli sahte ngrok; 'cloudflared' → her açılışta yeni adresli sahte tünel; yoksa None."""
    v = (os.environ.get("OLAYANI_TUNEL_TAKLIT") or "").strip().lower()
    if v in ("", "0", "hayir", "false"):
        return None
    return "cloudflared" if v.startswith("cloud") else "ngrok"


def posta_kurulu():
    try:
        from .posta import kur
        return kur.kurulu()
    except Exception:      # noqa
        return False


def sec(ayar, cloudflare_sinifi, port=PORT):
    """Ayardaki tunel.saglayici (otomatik | ngrok | cloudflared/trycloudflare) → (saglayici, bilgi).
    bilgi = {"ngrok_anahtar_gerekli": bool, "yedek_neden": str|None}.  Otomatik: taklit → sahte; ngrok anahtarı varsa ngrok; yoksa cloudflared."""
    istenen = str(ayar.get("saglayici") or "otomatik").lower()
    t = taklit_modu()
    if t:
        from .tunel_taklit import TaklitSaglayici
        return TaklitSaglayici(t, port), {"ngrok_anahtar_gerekli": False, "yedek_neden": None}
    if istenen in ("cloudflared", "trycloudflare", "cloudflare"):
        return cloudflare_sinifi(port), {"ngrok_anahtar_gerekli": not ngrok_anahtari(), "yedek_neden": None}
    if istenen == "tailscale":
        from .tailscale import kur as _tk
        if _tk.kurulu_mu():
            from .tailscale.yonetici import TailscaleFunnel
            return TailscaleFunnel(port), {"ngrok_anahtar_gerekli": False, "yedek_neden": None}
    if posta_kurulu():            # sabit adres (Cloudflare posta kutusu): ana yol
        from .posta.saglayici import PostaKutusu
        return PostaKutusu(port), {"ngrok_anahtar_gerekli": False, "yedek_neden": None}
    if istenen == "ngrok" and ngrok_anahtari():      # ücretsiz ngrok ayda 20.000 istek: yoğun chat'e yetmez → yalnız açıkça seçilirse
        return Ngrok(port), {"ngrok_anahtar_gerekli": False, "yedek_neden": None}
    return cloudflare_sinifi(port), {"ngrok_anahtar_gerekli": True, "yedek_neden": "sabit adres kurulmadı"}
