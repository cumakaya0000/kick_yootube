"""Üretim kancaları: olay klasörünü dolduran (olayani.uretim) ve kesiti işleyen (olayani.medya) modülleri güvenle çağırır.

Sözleşme (başkaları yazar, burası sadece çağırır; modül yoksa/hata verirse loglar ve devam eder):
  olayani.uretim.olay_klasorunu_doldur(klasor: Path) -> dict   (PDF'ler, yorumlar, kesit_bekliyor.txt; idempotent)
  olayani.medya.kesit_isle(klasor: Path) -> dict               (tepki.mp4, ses_ham.m4a, ses_kurgu.wav, taslak.mp4)
Durum dosyaları (olay klasöründe):
  uretim_durumu.json  → backend-2 (PDF/yorum/kesit_bekliyor)     uretim_medya.json → medya (tepki/ses/taslak)
  uretim_kanca.json   → BU modül: kancanın başladı/bitti/hata/modül-yok kaydı (şema servis_api.md)
CLI (kesit işi arayüzden bağımsız yaşasın diye): python -m olayani.uretim_kancasi kesit <klasor>
"""
import importlib
import json
import logging
import os
import queue
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

from . import durum as dr
from . import sistem
from .kick_api import KOD, KOK

log = logging.getLogger("uretim_kancasi")
KANCA_DOSYASI = "uretim_kanca.json"
_kuyruk = queue.Queue()
_bekleyen = set()
_kilit = threading.Lock()
_isci = None


def _durum_yaz(klasor, asama, **alanlar):
    yol = Path(klasor) / KANCA_DOSYASI
    d = dr.json_oku(yol)
    d = d if isinstance(d, dict) else {}
    d[asama] = {**(d.get(asama) or {}), **alanlar}
    try:
        dr.atomik_yaz(yol, d)
    except OSError as e:
        log.warning("kanca durumu yazılamadı: %s", e)


def kanca_durumu(klasor):
    d = dr.json_oku(Path(klasor) / KANCA_DOSYASI)
    return d if isinstance(d, dict) else {}


def _cagir(modul, fonksiyon, klasor, asama):
    from .olaylar import guncel_klasor
    klasor = guncel_klasor(klasor)      # sırada beklerken yeniden adlandırılmış olabilir
    _durum_yaz(klasor, asama, durum="calisiyor", baslangic=time.time(), bitis=None, mesaj="", pid=os.getpid())
    try:
        m = importlib.import_module(modul)
        f = getattr(m, fonksiyon)
    except (ImportError, AttributeError) as e:
        log.warning("%s.%s yok (%s); atlandı", modul, fonksiyon, e)
        _durum_yaz(klasor, asama, durum="modul_yok", bitis=time.time(), mesaj=f"{modul} henüz yok.")
        return None
    try:
        sonuc = f(klasor)
        _durum_yaz(klasor, asama, durum="bitti", bitis=time.time(), mesaj="",
                   sonuc=sonuc if isinstance(sonuc, (dict, list, str, int, float, bool, type(None))) else str(sonuc))
        return sonuc
    except Exception as e:
        log.error("%s.%s hata verdi (%s): %s", modul, fonksiyon, klasor.name, e)
        _durum_yaz(klasor, asama, durum="hata", bitis=time.time(), mesaj=f"{type(e).__name__}: {e}"[:300],
                   ayrinti=traceback.format_exc()[-1500:])
        return None


def _isci_dongusu():
    from .oncelik import is_parcacigi_dusur
    is_parcacigi_dusur(10)      # PDF/yorum PNG: yalnız bu iş parçacığı düşük öncelik (chat iş parçacıkları etkilenmez)
    while True:
        klasor = _kuyruk.get()
        try:
            _cagir("olayani.uretim", "olay_klasorunu_doldur", klasor, "doldur")
        except Exception:
            log.exception("üretim işçisi hatası")
        finally:
            with _kilit:
                _bekleyen.discard(str(klasor))


def doldur_siraya_ekle(klasor):
    """olay_klasorunu_doldur'u arka plan thread'inde (tek işçi, sırayla) çağırır. Zaten sırada/çalışıyorsa tekrar eklemez.
    Hemen döner. Dönüş: True (eklendi) / False (zaten sırada)."""
    global _isci
    klasor = str(klasor)
    with _kilit:
        if klasor in _bekleyen:
            return False
        _bekleyen.add(klasor)
        if _isci is None or not _isci.is_alive():
            _isci = threading.Thread(target=_isci_dongusu, daemon=True, name="uretim")
            _isci.start()
    _durum_yaz(klasor, "doldur", durum="bekliyor", mesaj="Sırada.")
    _kuyruk.put(klasor)
    return True


def doldur_gerekli_mi(klasor):
    """Daha önce başarıyla (bitti) çalışmadıysa True."""
    return kanca_durumu(klasor).get("doldur", {}).get("durum") != "bitti"


def kesit_baslat(klasor):
    """kesit_isle'yi ayrı süreçte (setsid; arayüz kapansa da biter) başlatır. Dönüş: pid. Hemen döner."""
    klasor = Path(klasor)
    k = kanca_durumu(klasor).get("kesit", {})
    if k.get("durum") == "calisiyor" and k.get("pid") and sistem.surec_canli_mi(k["pid"]):
        return k["pid"]
    _durum_yaz(klasor, "kesit", durum="bekliyor", baslangic=time.time(), bitis=None, mesaj="Başlatılıyor.")
    (KOK / "logs").mkdir(exist_ok=True)
    cikti = open(KOK / "logs" / "kesit_isle.log", "ab")
    try:
        pr = subprocess.Popen([sistem.python_yolu(KOD), "-m", "olayani.uretim_kancasi", "kesit",
                               str(klasor)], cwd=KOD, stdout=cikti, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                              **sistem.yeni_oturum_ayari(), env={**os.environ, "OLAYANI_KOK": str(KOK)})
    finally:
        cikti.close()
    return pr.pid


def kesit_hazir(klasor):
    """Kesit + medya zinciri bitince çağrılır (kesit/motor.py): (1) video değeri değerlendirmesini ayrı süreçte başlatır
    (servis.video_degeri_hesapla, zaten çalışıyorsa yenisini açmaz; olayın günü), (2) config oto_edit.otomatik true ise
    medya.oto_edit.kuyruk_girisi(klasor). Hiçbir hata çağıranı bozmaz. -> {'degerlendirme': pid|None, 'oto_edit': durum|None}"""
    klasor = Path(klasor)
    sonuc = {"degerlendirme": None, "oto_edit": None}
    try:
        from . import servis
        a = (servis.ayar_oku().get("analiz") or {})
        if a.get("llm_kullan", True) is not None and (klasor / "kesit.mp4").is_file():
            sonuc["degerlendirme"] = servis.video_degeri_hesapla(klasor.parent.name)
    except Exception as e:
        log.warning("video değeri başlatılamadı (%s): %s", klasor.name, e)
    try:
        from .kick_api import ayar_oku
        if (ayar_oku().get("oto_edit") or {}).get("otomatik"):
            from .medya import oto_edit
            sonuc["oto_edit"] = (oto_edit.kuyruk_girisi(klasor) or {}).get("durum")
    except Exception as e:
        log.warning("oto edit başlatılamadı (%s): %s", klasor.name, e)
    _durum_yaz(klasor, "kesit_hazir", durum="bitti", bitis=time.time(), sonuc=sonuc)
    return sonuc


def _taze(klasor, ad, sn=600):
    try:
        return time.time() - (Path(klasor) / ad).stat().st_mtime < sn
    except OSError:
        return False


def calisiyor_mu(klasor, asama):
    k = kanca_durumu(klasor).get(asama, {})
    if k.get("durum") == "calisiyor":
        return bool(k.get("pid")) and sistem.surec_canli_mi(k["pid"])
    if k.get("durum") == "bekliyor":
        return str(klasor) in _bekleyen or _taze(klasor, KANCA_DOSYASI)
    return False


# ------------------------------------------------------------------ dosya kontrol listesi
KALEMLER = [  # (ad, hangi aşama üretir)
    ("chat_tam.pdf", "doldur"), ("en_cok_yazilanlar.pdf", "doldur"), ("yorumlar", "doldur"), ("meta.json", None),
    ("kesit_bekliyor.txt", "doldur"), ("kesit.mp4", None), ("tepki.mp4", "kesit"), ("ses_ham.m4a", "kesit"),
    ("ses_kurgu.wav", "kesit"), ("taslak.mp4", "kesit"),
]


def _durum_oku(klasor, ad):
    d = dr.json_oku(Path(klasor) / ad)
    return d if isinstance(d, dict) else {}


def dosya_durumu(klasor):
    """[{ad, durum: var|yok|uretiliyor|hata, yol, adet, boyut, mesaj}] KALEMLER sırasıyla."""
    klasor = Path(klasor)
    kanca = kanca_durumu(klasor)
    backend2 = _durum_oku(klasor, "uretim_durumu.json")
    medya = _durum_oku(klasor, "uretim_medya.json")
    sonuc = []
    for ad, asama in KALEMLER:
        yol = klasor / ad
        adet = None
        if ad == "yorumlar":
            adet = len(list(yol.glob("*.png"))) if yol.is_dir() else 0
            var = adet > 0
        else:
            var = yol.exists()
        durum, mesaj = ("var" if var else "yok"), ""
        if not var and asama:
            k = kanca.get(asama, {})
            ozel, ozel_ad = (backend2, "uretim_durumu.json") if asama == "doldur" else (medya, "uretim_medya.json")
            d = ozel.get("durum") or ""
            if calisiyor_mu(klasor, asama) or (d in ("calisiyor", "uretiliyor") and _taze(klasor, ozel_ad)):
                durum = "uretiliyor"
            elif k.get("durum") == "hata" or d == "hata":
                durum, mesaj = "hata", k.get("mesaj") or ozel.get("mesaj") or "Üretim hatası."
            elif ad in (ozel.get("hatalar") or {}):
                durum, mesaj = "hata", str(ozel["hatalar"][ad])
        sonuc.append({"ad": ad, "durum": durum, "yol": str(yol) if var else None, "adet": adet,
                      "boyut": yol.stat().st_size if var and yol.is_file() else None, "mesaj": mesaj})
    return sonuc


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    if len(sys.argv) == 3 and sys.argv[1] == "kesit":
        from .oncelik import surec_dusur
        surec_dusur(10)         # ayrı süreç: ffmpeg çocukları da miras alır
        _cagir("olayani.medya", "kesit_isle", sys.argv[2], "kesit")
    else:
        raise SystemExit("kullanım: python -m olayani.uretim_kancasi kesit <klasor>")
