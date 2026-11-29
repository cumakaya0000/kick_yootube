"""İndirme klasörü izleyicisi: yeni video dosyalarını bulur ve hangi olayın klibi olabileceğini önerir.

Dosyayı TAŞIMAZ (taşıma servis.kesit_ekle'de). Ek paket gerekmez (polling).

    iz = IndirmeIzleyici()          # klasörler: config 'indirme.klasorler' ya da varsayılanlar
    for aday in iz.tara():          # 5 sn'de bir çağır; tamamlanmış + eşleşen + sorulmamış dosyalar
        ...                         # kullanıcıya sor
        iz.isaretle(aday.dosya, "kabul" | "red")
"""
import json
import os
import subprocess
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .kick_api import KOK

UZANTILAR = {".mp4", ".mkv", ".webm", ".mov"}
YARIM = {".part", ".crdownload", ".tmp", ".download", ".partial", ".opdownload"}
DURUM_DOSYASI = KOK / "data" / "durum" / "indirme_izleyici.json"
TARAMA_SN = 5
ESLESME_PENCERE_SN = 30 * 60
KARARLAR = ("kabul", "red")


@dataclass
class Aday:
    olay_klasoru: str
    no: int
    yayinci: str
    kick_saati: str       # ISO, Türkiye saati
    fark_dk: float        # dosya zamanı - olay zamanı (dakika)
    kesit_var: bool       # klasörde zaten kesit.mp4 var mı


@dataclass
class KlipAdayi:
    dosya: str
    boyut: int
    zaman: str            # dosyanın değişim zamanı (ISO)
    adaylar: list = field(default_factory=list)   # [Aday...] en olası önce

    def sozluk(self):
        return asdict(self)


def varsayilan_klasorler():
    """config 'indirme.klasorler' (varsa) yoksa: xdg-user-dir DOWNLOAD, ~/Downloads, ~/İndirilenler (var olanlar)."""
    try:
        from .kick_api import ayar_oku
        c = (ayar_oku().get("indirme") or {}).get("klasorler")
        if c:
            return [Path(x).expanduser() for x in c if Path(x).expanduser().is_dir()]
    except Exception:
        pass
    adaylar = []
    try:
        r = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True, timeout=3)
        if r.returncode == 0 and r.stdout.strip():
            adaylar.append(Path(r.stdout.strip()))
    except (OSError, subprocess.SubprocessError):
        pass
    h = Path.home()
    adaylar += [h / "Downloads", h / "İndirilenler"]
    gorulen, sonuc = set(), []
    for a in adaylar:
        if a.is_dir() and a.resolve() not in gorulen:
            gorulen.add(a.resolve())
            sonuc.append(a)
    return sonuc


def _gecerli_mi(yol, mod):
    """mod: None (kontrol yok) | 'hizli' (ffprobe) | 'tam' (medya.mp4_mu_gecerli). Medya modülü yoksa atlanır (True)."""
    if not mod:
        return True
    try:
        if mod == "tam":
            from .medya import mp4_mu_gecerli
            return bool(mp4_mu_gecerli(yol))
        from .medya import kesit_bilgisi
        b = kesit_bilgisi(yol)
        return bool(b["video"]) and b["sure_sn"] >= 0.2
    except ImportError:
        return True
    except Exception:
        return False


def _log(satir):
    try:
        yol = KOK / "logs" / "indirme.log"
        yol.parent.mkdir(parents=True, exist_ok=True)
        with open(yol, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {satir}\n")
    except OSError:
        pass


class IndirmeIzleyici:
    def __init__(self, klasorler=None, durum_dosyasi=None, cikti=None, max_yas_sn=3 * 86400, dogrula="hizli"):
        self.klasorler = [Path(k).expanduser() for k in (klasorler if klasorler is not None else varsayilan_klasorler())]
        self.durum_dosyasi = Path(durum_dosyasi or DURUM_DOSYASI)
        self.cikti = Path(cikti or (KOK / "output"))
        self.max_yas_sn = max_yas_sn
        self.dogrula = dogrula
        self._boyutlar = {}     # yol -> (boyut, ilk_gorulme_monotonic) : boyut değişmediği süreyi ölçer
        self._gecerli = {}      # (yol, boyut, mtime) -> bool
        self._meta = {}         # meta yolu -> (mtime, dict)
        self._kilit = threading.Lock()
        self._durum = self._oku()

    # --- durum dosyası ---
    def _oku(self):
        try:
            d = json.loads(self.durum_dosyasi.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("dosyalar"), dict):
                return d
        except (OSError, ValueError, AttributeError):
            pass
        return {"dosyalar": {}}

    def _yaz(self):
        try:
            self.durum_dosyasi.parent.mkdir(parents=True, exist_ok=True)
            gec = self.durum_dosyasi.with_suffix(".tmp")
            gec.write_text(json.dumps(self._durum, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(gec, self.durum_dosyasi)
        except OSError as ex:
            _log(f"durum dosyası yazılamadı: {ex}")

    def isaretle(self, dosya, karar):
        """karar: 'kabul' (kullanıcı ekledi/ekleyecek) | 'red' (bu dosya bir daha sorulmasın)."""
        if karar not in KARARLAR:
            raise ValueError(f"karar {KARARLAR} olmalı")
        with self._kilit:
            self._durum["dosyalar"][str(Path(dosya))] = {"karar": karar, "zaman": datetime.now().astimezone().isoformat(timespec="seconds")}
            self._yaz()

    def sorulmus_mu(self, dosya):
        return str(Path(dosya)) in self._durum["dosyalar"]

    # --- olaylar ---
    def _olaylar(self):
        sonuc = []
        if len(self._meta) > 5000:
            self._meta.clear()
        for mp in self.cikti.glob("*/*/meta.json"):
            try:
                mt = mp.stat().st_mtime
                eski = self._meta.get(mp)
                if not eski or eski[0] != mt:
                    eski = (mt, json.loads(mp.read_text(encoding="utf-8")))
                    self._meta[mp] = eski
                m = eski[1]
                sonuc.append((mp.parent, m, datetime.fromisoformat(m["kick_saati"]).timestamp()))
            except (OSError, ValueError, KeyError):
                continue
        return sonuc

    def _kararli_mi(self, yol, st, simdi):
        """Boyut ardışık taramalarda değişmediyse (ya da dosya zaten eskiyse) tamam."""
        boyut = st.st_size
        eski = self._boyutlar.get(str(yol))
        if eski is None or eski[0] != boyut:
            self._boyutlar[str(yol)] = (boyut, simdi)
            return boyut > 0 and time.time() - st.st_mtime > 20  # yeni değişmemiş eski dosya ilk taramada hazır
        return simdi - eski[1] >= 3 and boyut > 0

    def tara(self):
        """Yeni, tamamlanmış, bir olayla eşleşen ve daha önce sorulmamış video dosyaları -> [KlipAdayi]."""
        with self._kilit:
            simdi, su = time.monotonic(), time.time()
            olaylar = None
            sonuc = []
            # önbellekleri sınırla (uzun çalışmada bellek)
            if len(self._boyutlar) > 2000:
                self._boyutlar.clear()
            if len(self._gecerli) > 500:
                self._gecerli.clear()
            for kl in self.klasorler:
                try:
                    girdiler = list(os.scandir(kl))
                except OSError:
                    continue
                for g in girdiler:
                    yol = Path(g.path)
                    if yol.suffix.lower() not in UZANTILAR or g.is_symlink() or not g.is_file():
                        continue
                    if str(yol) in self._durum["dosyalar"]:
                        continue
                    if any((yol.parent / (yol.name + e)).exists() for e in YARIM) or \
                            any(yol.with_suffix(e).exists() for e in YARIM):
                        continue  # yanında .part/.crdownload var: iniyor
                    try:
                        st = g.stat()
                    except OSError:
                        continue
                    if su - st.st_mtime > self.max_yas_sn:
                        continue
                    if not self._kararli_mi(yol, st, simdi):
                        continue
                    if olaylar is None:
                        olaylar = self._olaylar()
                    adaylar = []
                    for klasor, m, an in olaylar:
                        fark = st.st_mtime - an
                        if 0 <= fark <= ESLESME_PENCERE_SN:
                            adaylar.append(Aday(str(klasor), int(m.get("sira_no") or 0), m["yayinci"], m["kick_saati"],
                                                round(fark / 60, 1), (klasor / "kesit.mp4").exists()))
                    if not adaylar:
                        continue
                    anahtar = (str(yol), st.st_size, st.st_mtime)
                    if anahtar not in self._gecerli:
                        self._gecerli[anahtar] = _gecerli_mi(yol, self.dogrula)
                    if not self._gecerli[anahtar]:
                        continue
                    adaylar.sort(key=lambda a: (a.kesit_var, a.fark_dk))
                    sonuc.append(KlipAdayi(str(yol), st.st_size,
                                           datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds"),
                                           adaylar))
            sonuc.sort(key=lambda k: k.zaman)
            return sonuc

    def dongu(self, geri_cagri, durdur=None, aralik_sn=TARAMA_SN):
        """Bloklayan döngü (iş parçacığında çalıştır): her yeni KlipAdayi için geri_cagri(aday). durdur: threading.Event."""
        durdur = durdur or threading.Event()
        bildirilen = set()
        while not durdur.is_set():
            for k in self.tara():
                anahtar = (k.dosya, k.boyut)
                if anahtar not in bildirilen:
                    bildirilen.add(anahtar)
                    try:
                        geri_cagri(k)
                    except Exception:
                        pass
            durdur.wait(aralik_sn)


def izleyici_baslat(geri_cagri, klasorler=None):
    """Arka plan iş parçacığı başlatır. Dönüş: (IndirmeIzleyici, durdur_olayi)."""
    iz = IndirmeIzleyici(klasorler)
    ev = threading.Event()
    threading.Thread(target=iz.dongu, args=(geri_cagri, ev), daemon=True, name="indirme-izleyici").start()
    return iz, ev
