"""Yerel model/araç kurulumu: kaldığı yerden devam eden (HTTP Range), hız sınırlı, kesit indirirken duraklayan indirici.
Hedef: data/modeller/ (git dışı). İki kez çalıştırınca hiçbir şey yeniden inmez (.tamam işareti, ağ yok).
Proxy: olayani.ag.proxy_adresi() (config.yaml ag:). Düşük öncelik: düşük öncelik (dusuk_oncelik)."""
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import requests

from .. import ag, sistem
from ..kick_api import KOK, ayar_oku

HF = "https://huggingface.co"
LLAMA_SURUM = "b12738"
_LLAMA_TABAN = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_SURUM}/"
LLAMA_WIN = (_LLAMA_TABAN + f"llama-{LLAMA_SURUM}-bin-win-vulkan-x64.zip", 39109411,
             "63db8a875d2e15114255061e4d758a27d706ef8c1449f9780d9f52495cd52405")
LLAMA_LINUX = (_LLAMA_TABAN + f"llama-{LLAMA_SURUM}-bin-ubuntu-vulkan-x64.tar.gz", 37116706,
               "9f1903a47cad278ed1d52c601ce781ac75dcbea3a85de2fa1453561f6449e082")
LLAMA_URL = (LLAMA_WIN if sys.platform.startswith("win") else LLAMA_LINUX)[0]
LLAMA_ARSIV_UZANTI = ".zip" if sys.platform.startswith("win") else ".tar.gz"

# ad -> [(url, hedef_göreli, boyut|None, sha256|None)]
_WH = "deepdml/faster-whisper-large-v3-turbo-ct2"
KAYNAKLAR = {
    "whisper": [(f"{HF}/{_WH}/resolve/main/{ad}", f"whisper-large-v3-turbo/{ad}", b, s) for ad, b, s in [
        ("config.json", 2263, None), ("preprocessor_config.json", 340, None), ("tokenizer.json", 2710337, None),
        ("vocabulary.json", 1068114, None),
        ("model.bin", 1617884929, "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da")]],
    "gemma": [(f"{HF}/bartowski/google_gemma-3-4b-it-GGUF/resolve/main/google_gemma-3-4b-it-Q4_K_M.gguf",
               "gemma-3-4b-it/google_gemma-3-4b-it-Q4_K_M.gguf", 2489758112,
               "4996030242583a40aa151ff93f49ed787ac8c25e4120c3ae4588b2e2a7d1ae94")],
    "gemma_gorsel": [(f"{HF}/ggml-org/gemma-3-4b-it-GGUF/resolve/main/mmproj-model-f16.gguf",
                      "gemma-3-4b-it/mmproj-model-f16.gguf", 851251104,
                      "8c0fb064b019a6972856aaae2c7e4792858af3ca4561be2dbf649123ba6c40cb")],
    "llama_cpp": [((LLAMA_WIN if sys.platform.startswith("win") else LLAMA_LINUX)[0], f"llama.cpp/llama-{LLAMA_SURUM}-vulkan{LLAMA_ARSIV_UZANTI}",
                   (LLAMA_WIN if sys.platform.startswith("win") else LLAMA_LINUX)[1], (LLAMA_WIN if sys.platform.startswith("win") else LLAMA_LINUX)[2])],
}
PIP_PAKETLER = ["faster-whisper", "nvidia-cublas-cu12", "nvidia-cudnn-cu12"]
VARSAYILAN = {"dizin": "data/modeller", "indirme_hiz_kbs": 600, "kesitte_duraklat": True}


class IndirmeHatasi(Exception):
    pass


def ayar():
    a = dict(VARSAYILAN)
    try:
        a.update((ayar_oku().get("analiz") or {}).get("modeller") or {})
    except Exception:
        pass
    return a


def dizin():
    d = Path(ayar()["dizin"])
    return d if d.is_absolute() else KOK / d


def dusuk_oncelik():
    """Bu süreci düşük öncelikli (nice 19 + disk idle; Windows BELOW_NORMAL) yapar."""
    from .. import sistem
    sistem.surec_dusur(19)


def kesit_indiriyor_mu():
    """Kesit motorunda aktif indirme var mı (motor durum dosyası; okunamazsa False)."""
    try:
        from ..kesit.api import motor_durumu
        a = motor_durumu().aktif_is or {}
        return a.get("tur") == "kesit" and bool(a)
    except Exception:
        return False


def _oturum():
    s = requests.Session()
    s.trust_env = False
    p = ag.proxy_adresi()
    if p:
        s.proxies = {"http": p, "https": p}
    return s


def sha256_dosya(yol, blok=1 << 20):
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        while b := f.read(blok):
            h.update(b)
            time.sleep(0)   # düşük öncelikli süreç; ayrıca bekleme gerekmez
    return h.hexdigest()


def _isaret(hedef):
    return Path(str(hedef) + ".tamam")


def tamam_mi(hedef, boyut=None):
    hedef = Path(hedef)
    try:
        d = json.loads(_isaret(hedef).read_text())
        return hedef.stat().st_size == d["boyut"] and (boyut is None or d["boyut"] == boyut)
    except (OSError, ValueError, KeyError):
        return False


def indir(url, hedef, boyut=None, sha256=None, hiz_bps=None, duraklat=None, log=lambda m: None, deneme=60, oturum=None):
    """Kaldığı yerden indirir. -> 'atlandi' (zaten tamdı) | 'indi'. duraklat() True iken bağlantı kapatılıp beklenir, sonra Range ile sürer."""
    hedef = Path(hedef)
    if tamam_mi(hedef, boyut):
        return "atlandi"
    hedef.parent.mkdir(parents=True, exist_ok=True)
    part = Path(str(hedef) + ".part")
    hiz = hiz_bps or ayar()["indirme_hiz_kbs"] * 1024
    toplam = boyut
    hata = None
    n = -1
    temiz_dongu = 0                       # hatasız ama bitmeyen turlar (ağ hataları sayılmaz: bağlantı gelene dek sürer)
    while True:
        n += 1
        if temiz_dongu > deneme:
            raise IndirmeHatasi(f"{hedef.name}: indirme tamamlanamadı ({hata})")
        s = oturum or _oturum()           # her denemede ağ çıkışı yeniden seçilir (olayani.ag)
        ofset = part.stat().st_size if part.exists() else 0
        if toplam and ofset > toplam:                                  # bozuk artık: baştan
            part.unlink()
            ofset = 0
        if not (toplam and ofset == toplam):
            while duraklat and duraklat():
                time.sleep(3)
            try:
                with s.get(url, headers={"Range": f"bytes={ofset}-"} if ofset else {}, stream=True, timeout=(20, 40)) as r:
                    if r.status_code == 416:                           # istenen başlangıç dosya sonunu aşıyor
                        if toplam is None:
                            part.unlink(missing_ok=True)
                            continue
                    else:
                        r.raise_for_status()
                        if ofset and r.status_code == 200:             # sunucu Range'i yok saydı: baştan
                            ofset = 0
                        cr = r.headers.get("Content-Range", "")
                        if "/" in cr and cr.rsplit("/", 1)[1].isdigit():
                            toplam = int(cr.rsplit("/", 1)[1])
                        elif r.status_code == 200 and r.headers.get("Content-Length", "").isdigit():
                            toplam = int(r.headers["Content-Length"])
                        t0, gonderilen, son_kontrol = time.monotonic(), 0, time.monotonic()
                        with open(part, "r+b" if ofset and part.exists() else "wb") as f:
                            f.seek(ofset)
                            f.truncate(ofset)
                            for parca in r.iter_content(65536):
                                f.write(parca)
                                gonderilen += len(parca)
                                bekle = gonderilen / hiz - (time.monotonic() - t0)
                                if bekle > 0:
                                    time.sleep(bekle)
                                if duraklat and time.monotonic() - son_kontrol > 2:
                                    son_kontrol = time.monotonic()
                                    if duraklat():
                                        log(f"duraklatıldı (kesit indiriliyor): {hedef.name} @ {f.tell()}")
                                        break
            except (requests.RequestException, OSError) as e:
                hata = e
                ag.tazele()
                log(f"bağlantı hatası ({type(e).__name__}); {min(30, 2 * (n + 1))} sn sonra devam: {hedef.name}")
                time.sleep(min(30, 2 * (n + 1)))
                continue
        temiz_dongu += 1
        if toplam and part.exists() and part.stat().st_size == toplam:
            break
    if boyut and part.stat().st_size != boyut:
        part.unlink()
        raise IndirmeHatasi(f"{hedef.name}: boyut uyuşmuyor ({boyut} bekleniyordu)")
    sha = sha256_dosya(part) if sha256 else None
    if sha256 and sha != sha256:
        part.unlink()
        raise IndirmeHatasi(f"{hedef.name}: sha256 uyuşmuyor")
    part.replace(hedef)
    _isaret(hedef).write_text(json.dumps({"boyut": hedef.stat().st_size, "sha256": sha, "zaman": time.time()}))
    return "indi"


def kaynak_indir(ad, log=print, **kw):
    """KAYNAKLAR[ad] dosyalarını data/modeller altına indirir. -> {dosya: 'indi'|'atlandi'}"""
    d = dizin()
    dur = kw.pop("duraklat", None) or (kesit_indiriyor_mu if ayar()["kesitte_duraklat"] else None)
    return {rel: indir(url, d / rel, b, s, duraklat=dur, log=log, **kw) for url, rel, b, s in KAYNAKLAR[ad]}


def yol(ad):
    """Hazır modelin yolu: whisper -> klasör; gemma -> .gguf; llama_cpp -> llama-cli/llama-server klasörü. Yoksa None."""
    d = dizin()
    if ad == "whisper":
        p = d / "whisper-large-v3-turbo"
        return p if tamam_mi(p / "model.bin") else None
    if ad == "gemma":
        p = d / "gemma-3-4b-it" / "google_gemma-3-4b-it-Q4_K_M.gguf"
        return p if tamam_mi(p) else None
    if ad == "gemma_gorsel":
        p = d / "gemma-3-4b-it" / "mmproj-model-f16.gguf"
        return p if tamam_mi(p) else None
    if ad == "llama_cpp":
        for p in (d / "llama.cpp" / "bin").glob("**/llama-server.exe" if sys.platform.startswith("win") else "**/llama-server"):
            return p.parent
        return None


def _zip_guvenli_ac(arsiv, hedef):
    """Yol kaçağı denetimli zip açma: mutlak yol, '..' ya da sürücü harfi içeren üye varsa hiçbir şey açılmaz."""
    import zipfile
    hedef = Path(hedef).resolve()
    with zipfile.ZipFile(arsiv) as z:
        for ad in z.namelist():
            if ad.startswith(("/", "\\")) or ".." in Path(ad.replace("\\", "/")).parts or (len(ad) > 1 and ad[1] == ":"):
                raise IndirmeHatasi("Arşiv güvenli değil (yol kaçağı).")
            if hedef not in (hedef / ad).resolve().parents and (hedef / ad).resolve() != hedef:
                raise IndirmeHatasi("Arşiv güvenli değil (yol kaçağı).")
        z.extractall(hedef)


def llama_ac():
    """llama.cpp arşivi (Linux tar.gz / Windows zip) -> data/modeller/llama.cpp/bin (bir kez)."""
    d = dizin() / "llama.cpp"
    arsiv = d / f"llama-{LLAMA_SURUM}-vulkan{LLAMA_ARSIV_UZANTI}"
    hedef = d / "bin"
    if yol("llama_cpp") or not arsiv.exists():
        return
    hedef.mkdir(exist_ok=True)
    if arsiv.suffix == ".zip":
        _zip_guvenli_ac(arsiv, hedef)
    else:
        subprocess.run(["tar", "-xzf", str(arsiv), "-C", str(hedef)], check=True)


def pip_ortami():
    """pip/alt süreçler için ortam: eski proxy değişkenleri temizlenir, seçili çıkış (olayani.ag) varsa eklenir."""
    env = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy", "all_proxy", "no_proxy")}
    p = ag.proxy_adresi()
    if p:
        env["https_proxy"] = env["http_proxy"] = p
    return env


def pip_kur(log=print):
    """PIP_PAKETLER'i .venv'e: tekerlekler önce kendi indiricimizle (devam+hız sınırı), sonra pip --no-index. Kuruluysa atlar."""
    if sistem.paketli_mi():                 # Windows exe: paketler exe'nin içinde, pip yok
        return "atlandi"
    py = sys.executable
    kontrol = subprocess.run([py, "-c", "import faster_whisper, ctranslate2, nvidia.cudnn, nvidia.cublas"], capture_output=True)
    if kontrol.returncode == 0:
        return "atlandi"
    tk = dizin() / "tekerlekler"
    tk.mkdir(parents=True, exist_ok=True)
    rapor = tk / "rapor.json"
    env = pip_ortami()
    if not rapor.exists():
        r = subprocess.run([py, "-m", "pip", "install", "--dry-run", "--quiet", "--report", str(rapor), "--only-binary=:all:", *PIP_PAKETLER],
                           env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if not rapor.exists():
            raise IndirmeHatasi("pip çözümlemesi başarısız: " + r.stderr[-300:])
    duraklat = kesit_indiriyor_mu if ayar()["kesitte_duraklat"] else None
    for i in json.loads(rapor.read_text())["install"]:
        di = i["download_info"]
        indir(di["url"], tk / di["url"].rsplit("/", 1)[1], None, di["archive_info"]["hashes"]["sha256"], duraklat=duraklat, log=log)
    r = subprocess.run([py, "-m", "pip", "install", "--quiet", "--no-index", "--find-links", str(tk), *PIP_PAKETLER], env=env,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise IndirmeHatasi("pip kurulumu başarısız: " + r.stderr[-300:])
    return "kuruldu"


def hepsini_kur(log=print, pip=True, ogeler=("llama_cpp", "whisper", "gemma", "gemma_gorsel")):
    dusuk_oncelik()
    sonuc = {}
    if pip:
        sonuc["pip"] = pip_kur(log)
    for ad in ogeler:
        sonuc[ad] = kaynak_indir(ad, log=log)
    llama_ac()
    return sonuc


def durum():
    """-> {'pip': bool, 'whisper': bool, 'gemma': bool, 'llama_cpp': bool, 'dizin': str} (ağ yok)."""
    if sistem.paketli_mi():
        import importlib.util
        k = all(importlib.util.find_spec(a) for a in ("faster_whisper", "ctranslate2"))
    else:
        k = subprocess.run([sys.executable, "-c", "import faster_whisper, ctranslate2"], capture_output=True).returncode == 0
    return {"pip": k, "whisper": bool(yol("whisper")), "gemma": bool(yol("gemma")), "gemma_gorsel": bool(yol("gemma_gorsel")), "llama_cpp": bool(yol("llama_cpp")),
            "dizin": str(dizin())}
