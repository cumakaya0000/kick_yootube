"""Dinleyici durum dosyası, olay akışı dosyası ve ortak yardımcılar (Qt'den ve ağdan bağımsız).

Dosyalar (hepsi KOK/data/durum/ altında):
  dinleyici_durum.json  dinle.py her ~5 sn'de atomik yazar (şema: docs/servis_api.md)
  dinleyici_pid.json    {"pid", "baslangic"}; dinle.py açılışta yazar, kapanışta siler
  olay_akisi.jsonl      canlı tespitin bulduğu olaylar, her satır bir JSON
Gizli bilgi (token, anahtar) bu dosyalara YAZILMAZ.
"""
import json
import os
import threading
import time
from collections import deque
from pathlib import Path

from .kick_api import KOK

DURUM_KLASORU = KOK / "data" / "durum"
DURUM_DOSYASI = DURUM_KLASORU / "dinleyici_durum.json"
PID_DOSYASI = DURUM_KLASORU / "dinleyici_pid.json"
OLAY_AKISI = DURUM_KLASORU / "olay_akisi.jsonl"
KOMUT_DOSYASI = DURUM_KLASORU / "dinleyici_komut.json"
SEMA_SURUMU = 1


def atomik_yaz(yol, veri):
    """JSON'u geçici dosyaya yazıp yerine taşır (okuyan yarım dosya görmez)."""
    yol = Path(yol)
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_name(f"{yol.name}.{os.getpid()}_{time.time_ns()}.tmp")
    gecici.write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
    if os.name != "nt":
        try:
            os.chmod(gecici, 0o600)
        except OSError:
            pass
    # Windows'ta başka bir süreç okuma amacıyla dosyayı tutuyorsa os.replace WinError 5 verebilir.
    son_hata = None
    for deneme in range(10):
        try:
            os.replace(gecici, yol)
            return
        except (PermissionError, OSError) as e:
            son_hata = e
            time.sleep(0.04 * (deneme + 1))
    try:
        yol.write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
        gecici.unlink(missing_ok=True)
    except Exception:
        if son_hata:
            raise son_hata


def komut_yaz(komut):
    atomik_yaz(KOMUT_DOSYASI, {"komut": komut, "zaman": time.time()})


def komut_al():
    komut = json_oku(KOMUT_DOSYASI)
    if not isinstance(komut, dict):
        return None
    try:
        KOMUT_DOSYASI.unlink(missing_ok=True)
    except OSError:
        pass
    return komut.get("komut")


def json_oku(yol):
    try:
        return json.loads(Path(yol).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def olay_akisina_ekle(kayit):
    OLAY_AKISI.parent.mkdir(parents=True, exist_ok=True)
    with open(OLAY_AKISI, "a", encoding="utf-8") as f:
        f.write(json.dumps(kayit, ensure_ascii=False) + "\n")


class HizSayac:
    """Yayıncı başına saniyelik mesaj sayaçları (son ~11 dk). Webhook thread'inden ekle(), durum yazıcıdan seri()."""

    def __init__(self, saklama_sn=660):
        self.kilit = threading.Lock()
        self.saklama = saklama_sn
        self.veri = {}
        self.dakika = {}

    def ekle(self, slug, t=None):
        s = int(t or time.time())
        with self.kilit:
            d = self.veri.setdefault(slug, {})
            d[s] = d.get(s, 0) + 1
            m = self.dakika.setdefault(slug, {})
            m[s // 60] = m.get(s // 60, 0) + 1
            if len(m) > 75:
                for k in [k for k in m if k < s // 60 - 70]:
                    del m[k]
            if len(d) > self.saklama + 60:
                for k in [k for k in d if k < s - self.saklama]:
                    del d[k]

    def seri(self, slug, kova_sn=10, adet=60, simdi=None):
        """Son kova_sn*adet saniyenin kovalardaki mesaj SAYISI (eskiden yeniye; sonuncu kova yarım olabilir)."""
        simdi = int(simdi or time.time())
        with self.kilit:
            d = dict(self.veri.get(slug, {}))
        sonuc = [0] * adet
        for s, n in d.items():
            yas = simdi - s
            if 0 <= yas < kova_sn * adet:
                sonuc[adet - 1 - yas // kova_sn] += n
        return sonuc

    def dakika_seri(self, slug, adet=60, simdi=None):
        """Son `adet` dakikanın dakikalık mesaj sayısı (eskiden yeniye; sonuncu = içinde bulunulan dakika)."""
        dk = int(simdi or time.time()) // 60
        with self.kilit:
            m = dict(self.dakika.get(slug, {}))
        return [m.get(dk - adet + 1 + i, 0) for i in range(adet)]

    def son_dakika(self, slug, simdi=None):
        simdi = int(simdi or time.time())
        with self.kilit:
            return sum(n for s, n in self.veri.get(slug, {}).items() if 0 <= simdi - s < 60)


class UyariListesi:
    """Son N uyarı; aynı türden uyarı `tekrar_sn` içinde yeniden eklenmez."""

    def __init__(self, n=20, tekrar_sn=600):
        self.liste = deque(maxlen=n)
        self.tekrar_sn = tekrar_sn
        self.kilit = threading.Lock()

    def ekle(self, tur, baslik, metin=""):
        simdi = time.time()
        with self.kilit:
            for u in self.liste:
                if u["tur"] == tur and u["metin"] == metin and simdi - u["zaman"] < self.tekrar_sn:
                    return False
            self.liste.append({"zaman": simdi, "tur": tur, "baslik": baslik, "metin": metin})
            return True

    def hepsi(self):
        with self.kilit:
            return list(self.liste)
