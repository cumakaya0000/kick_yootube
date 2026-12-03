"""Canlı yayın kaydı: ffmpeg -c copy, fMP4 (frag_keyframe+empty_moov), 1800 sn'lik segmentler, her denemede BENZERSİZ dosya adı
(a<deneme>_<NNN>.mp4; referanstaki aynı adı ezme hatası yok), yeniden bağlanma 5/10/20/30/60 sn, disk < 5 GB -> dur, durdurma "q" + 5 sn + öldür,
manifest.json, ffprobe doğrulama, açılışta yarım kayıt kurtarma (fMP4 remux + manifest).
Bu, CLAUDE.md "sürekli video kaydı yok" kuralının kullanıcı onaylı İSTEĞE BAĞLI istisnasıdır: config `kayit.yayincilar.<ad>: true` olmadıkça kayıt başlamaz.
Düzen: output/kayit/<yayinci>/<YYYY-AA-GG_SS-DD-ss>/{a01_001.mp4, ..., manifest.json}   (yol: ortak kok= ile değişebilir)"""
import json
import logging
import os
import shutil
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

from .. import durum as dr, sistem
from ..gecmis import ortak
from ..gecmis.liste import SLUG_RE as liste_SLUG
from ..kick_api import KOK

log = logging.getLogger("olayani.kayit")
KOK_KAYIT = KOK / "output" / "kayit"
GECIKMELER = [5, 10, 20, 30, 60]
VARSAYILAN = {"yayincilar": {}, "segment_sn": 1800, "min_bos_gb": 5, "kalite": "en_yuksek", "max_deneme": 8, "izle_sn": 30}


def ayar():
    a = dict(VARSAYILAN)
    try:
        from ..kick_api import ayar_oku
        ham = ayar_oku().get("kayit") or {}
        for k in VARSAYILAN:
            if k in ham and ham[k] is not None:
                a[k] = ham[k]
    except Exception:
        pass
    if not isinstance(a["yayincilar"], dict):
        a["yayincilar"] = {}
    for k in ("segment_sn", "min_bos_gb", "max_deneme", "izle_sn"):
        try:
            a[k] = max(1, int(a[k]))
        except (TypeError, ValueError):
            a[k] = VARSAYILAN[k]
    return a


def acik_mi(slug):
    return bool(ayar()["yayincilar"].get(slug))


def ffprobe_sure(yol):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(yol)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        return float((r.stdout or "").strip() or 0)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return 0.0


def canli_akis_url(slug, kalite="en_yuksek"):
    """Mevcut canlı kaynak bulma kodu (kesit/kaynak.py): en yüksek (ya da tavanlı) HLS varyantının medya playlist adresi."""
    from ..kesit import kaynak
    fl = kaynak.formatlar(f"https://kick.com/{slug}", "hepsi")
    tavan = {"1080": 1080, "720": 720, "480": 480, "360": 360}.get(str(kalite), 99999)
    return ([f for f in fl if f[0] <= tavan] or fl[-1:])[0][3]


class Kayit:
    """Tek yayıncı için tek kayıt oturumu (arka plan iş parçacığı)."""

    def __init__(self, slug, url_fn=None, kok=None, ayar_=None, gecikmeler=None, ffmpeg_ek=None):
        self.slug = slug
        a = ayar_ or ayar()
        self.a = a
        self.url_fn = url_fn or (lambda: canli_akis_url(slug, a["kalite"]))
        self.gecikmeler = gecikmeler or GECIKMELER
        self.ffmpeg_ek = ffmpeg_ek or []        # testte: ek ffmpeg girdi bayrakları
        self.oturum = datetime.now(ortak.TR).strftime("%Y-%m-%d_%H-%M-%S")
        self.klasor = Path(kok or KOK_KAYIT) / slug / self.oturum
        self.dur = threading.Event()
        self.t = None
        self.p = None
        self.deneme = 0
        self.m = {"yayinci": slug, "oturum": self.oturum, "baslangic": time.time(), "durum": "baslatiliyor", "pid": os.getpid(),
                  "parcalar": [], "denemeler": [], "hata": ""}

    # ------------------------------------------------------------ manifest
    def manifest_yaz(self, final=False):
        """Klasördeki mp4'leri tarar; bitmiş (yazılmayan) segmentleri ffprobe ile doğrular."""
        yazilan = self.p.poll() is None if self.p else False
        dosyalar = sorted(self.klasor.glob("a*_*.mp4"))
        parcalar = []
        for i, f in enumerate(dosyalar):
            aktif = yazilan and i == len(dosyalar) - 1 and not final
            onceki = next((x for x in self.m["parcalar"] if x["dosya"] == f.name and x.get("gecerli") is not None), None)
            sure = onceki["sure"] if onceki else (0.0 if aktif else ffprobe_sure(f))
            parcalar.append({"dosya": f.name, "bayt": f.stat().st_size, "sure": round(sure, 1), "aktif": aktif,
                             "gecerli": None if aktif else sure > 0.5})
        self.m["parcalar"] = parcalar
        self.m["guncelleme"] = time.time()
        dr.atomik_yaz(self.klasor / "manifest.json", self.m)

    def bos_alan_ok(self):
        return shutil.disk_usage(self.klasor).free >= self.a["min_bos_gb"] * 1024 ** 3

    # ------------------------------------------------------------ ffmpeg
    def komut(self, url, deneme):
        return (["ffmpeg", "-hide_banner", "-loglevel", "error", "-rw_timeout", "20000000"] + self.ffmpeg_ek +
                ["-i", url, "-map", "0:v:0?", "-map", "0:a:0?", "-c", "copy", "-bsf:a", "aac_adtstoasc", "-f", "segment",
                 "-segment_time", str(self.a["segment_sn"]), "-segment_format", "mp4",
                 "-segment_format_options", "movflags=+frag_keyframe+empty_moov", "-reset_timestamps", "1",
                 "-break_non_keyframes", "1", "-segment_start_number", "1", str(self.klasor / f"a{deneme:02d}_%03d.mp4")])

    def _durdur_ffmpeg(self):
        """Referans mantığı: stdin'e 'q' -> 5 sn bekle -> öldür."""
        p = self.p
        if not p or p.poll() is not None:
            return
        try:
            p.stdin.write(b"q\n")
            p.stdin.flush()
        except (OSError, ValueError):
            pass
        try:
            p.wait(5)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()

    def calis(self):
        self.klasor.mkdir(parents=True, exist_ok=True)
        ardisik_hata = 0
        self.m["durum"] = "kaydediyor"
        self.manifest_yaz()
        while not self.dur.is_set():
            if not self.bos_alan_ok():
                self.m.update(durum="disk_dolu", hata=f"Boş yer {self.a['min_bos_gb']} GB'ın altına düştü; kayıt durduruldu.")
                ortak.bildirim("kayit_degisti", yayinci=self.slug, durum="disk_dolu")
                break
            self.deneme += 1
            bas = time.time()
            try:
                url = self.url_fn()
                cmd = self.komut(url, self.deneme)
                self.p = subprocess.Popen(sistem.dusuk_oncelik_oneki() + cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.PIPE, creationflags=sistem.dusuk_oncelik_bayragi() if sistem.WINDOWS else 0)
            except Exception as e:
                self.p = None
                kod, hata = -1, str(e)[:150]
            else:
                son_disk = son_man = time.time()
                disk_yok = False
                while self.p.poll() is None:
                    if self.dur.wait(1):
                        self._durdur_ffmpeg()
                        break
                    if time.time() - son_disk > 20:
                        son_disk = time.time()
                        if not self.bos_alan_ok():
                            disk_yok = True
                            self._durdur_ffmpeg()
                            break
                    if time.time() - son_man > 15:
                        son_man = time.time()
                        self.manifest_yaz()
                kod = self.p.returncode
                try:
                    hata = (self.p.stderr.read() or b"").decode("utf-8", "replace").strip().splitlines()[-1][:150]
                except Exception:
                    hata = ""
                if disk_yok:
                    self.m.update(durum="disk_dolu", hata="Disk doldu; kayıt durduruldu.")
                    self.m["denemeler"].append({"deneme": self.deneme, "bas": bas, "bit": time.time(), "kod": kod})
                    break
            sure = time.time() - bas
            self.m["denemeler"].append({"deneme": self.deneme, "bas": bas, "bit": time.time(), "kod": kod, "hata": hata})
            self.manifest_yaz()
            if self.dur.is_set():
                break
            if kod == 0 and sure > 15:       # yayın kendiliğinden bitti (ENDLIST)
                self.m["durum"] = "bitti"
                break
            ardisik_hata = 0 if sure > 60 else ardisik_hata + 1
            if ardisik_hata > self.a["max_deneme"]:
                self.m.update(durum="kesildi", hata="Yeniden bağlanma başarısız: " + hata)
                ortak.bildirim("kayit_degisti", yayinci=self.slug, durum="kesildi")
                break
            gec = self.gecikmeler[min(max(ardisik_hata - 1, 0), len(self.gecikmeler) - 1)]
            self.m.update(durum="yeniden_baglaniyor", hata=hata, sonraki=time.time() + gec)
            self.manifest_yaz()
            if self.dur.wait(gec):
                break
            self.m["durum"] = "kaydediyor"
        if self.m["durum"] in ("kaydediyor", "yeniden_baglaniyor", "baslatiliyor"):
            self.m["durum"] = "durduruldu"
        self.m["bitis"] = time.time()
        self.manifest_yaz(final=True)

    def baslat(self):
        self.t = threading.Thread(target=self.calis, daemon=True, name=f"kayit-{self.slug}")
        self.t.start()

    def durdur(self, bekle=15):
        self.dur.set()
        if self.t:
            self.t.join(bekle)

    def durum(self):
        m = dict(self.m)
        m["klasor"] = str(self.klasor)
        m["calisiyor"] = bool(self.t and self.t.is_alive())
        m["toplam_bayt"] = sum(p["bayt"] for p in m["parcalar"])
        m["toplam_sure"] = round(sum(p["sure"] for p in m["parcalar"]), 1)
        return m


# ---------------------------------------------------------------- yönetici
_kayitlar = {}
_k = threading.RLock()


def baslat(slug, url_fn=None, kok=None, **kw):
    """-> {'ok': bool, 'neden': str}. Yayıncı için `kayit.yayincilar.<slug>` açık değilse (test için url_fn verilmedikçe) başlamaz."""
    if not liste_SLUG.match(slug):
        return {"ok": False, "neden": "Geçersiz yayıncı adı."}
    if url_fn is None and not acik_mi(slug):
        return {"ok": False, "neden": "Bu yayıncı için canlı kayıt kapalı (Ayarlar)."}
    with _k:
        k = _kayitlar.get(slug)
        if k and k.t and k.t.is_alive():
            return {"ok": False, "neden": "Zaten kaydediyor."}
        k = Kayit(slug, url_fn=url_fn, kok=kok, **kw)
        k.klasor.mkdir(parents=True, exist_ok=True)
        if not k.bos_alan_ok():
            return {"ok": False, "neden": f"Boş yer {k.a['min_bos_gb']} GB'ın altında."}
        _kayitlar[slug] = k
        k.baslat()
    return {"ok": True, "neden": "", "klasor": str(k.klasor)}


def durdur(slug, bekle=15):
    with _k:
        k = _kayitlar.get(slug)
    if not k:
        return False
    k.durdur(bekle)
    return True


def durum(slug=None):
    """slug verilirse o yayıncının durumu (yoksa {}), yoksa {slug: durum} (yalnız bu süreçte başlatılanlar + diskteki son oturum özeti)."""
    with _k:
        canli = {s: k.durum() for s, k in _kayitlar.items()}
    return canli.get(slug, {}) if slug else canli


# ---------------------------------------------------------------- kurtarma
def _kurtar_dosya(f):
    """Yarım fMP4'ü oynatılabilir, normal bir mp4'e (faststart) çevirir. -> (ok, sure)"""
    if ffprobe_sure(f) > 0.5 and not os.environ.get("OLAYANI_KAYIT_ZORLA_REMUX"):
        # fMP4 zaten okunuyor; yine de normal mp4'e çevir (atlama çubuğu için); hata olursa mevcut dosya kalır
        pass
    gecici = f.with_name(f.stem + ".duzelt.mp4")
    r = subprocess.run(sistem.dusuk_oncelik_oneki() + ["ffmpeg", "-nostdin", "-v", "error", "-i", str(f), "-c", "copy",
                       "-movflags", "+faststart", "-y", str(gecici)], capture_output=True, timeout=1800)
    sure = ffprobe_sure(gecici) if gecici.is_file() else 0.0
    if r.returncode == 0 and sure > 0.5:
        os.replace(gecici, f)
        return True, sure
    gecici.unlink(missing_ok=True)
    return False, ffprobe_sure(f)


def kurtar(kok=None, hepsi=False):
    """Açılışta çağır: manifest'i 'kaydediyor / yeniden_baglaniyor / baslatiliyor' kalmış ve sahibi ölmüş oturumları onarır.
    Dosyaları remux eder, boş/bozuk parçaları 'bozuk' işaretler (silmez), manifest'i günceller. -> [{klasor, onarilan, bozuk, sure}]"""
    ana = Path(kok or KOK_KAYIT)
    sonuc = []
    for mp in sorted(ana.glob("*/*/manifest.json")):
        m = dr.json_oku(mp) or {}
        with _k:
            canli = any(str(k.klasor) == str(mp.parent) and k.t and k.t.is_alive() for k in _kayitlar.values())
        if canli:
            continue
        if not hepsi and (m.get("durum") not in ("kaydediyor", "yeniden_baglaniyor", "baslatiliyor") or sistem.surec_canli_mi(int(m.get("pid") or 0))
                          and m.get("pid") != os.getpid()):
            continue
        onarilan, bozuk, toplam = 0, 0, 0.0
        for f in sorted(mp.parent.glob("a*_*.mp4")):
            ok, sure = _kurtar_dosya(f)
            if ok:
                onarilan += 1
                toplam += sure
            else:
                bozuk += 1
        m["durum"] = "kurtarildi"
        m["kurtarma"] = {"zaman": time.time(), "onarilan": onarilan, "bozuk": bozuk}
        parcalar = []
        for f in sorted(mp.parent.glob("a*_*.mp4")):
            s = ffprobe_sure(f)
            parcalar.append({"dosya": f.name, "bayt": f.stat().st_size, "sure": round(s, 1), "aktif": False, "gecerli": s > 0.5})
        m["parcalar"] = parcalar
        dr.atomik_yaz(mp, m)
        sonuc.append({"klasor": str(mp.parent), "onarilan": onarilan, "bozuk": bozuk, "sure": round(toplam, 1)})
    return sonuc


# ---------------------------------------------------------------- izleyici: canlı başlayınca açık yayıncıyı kaydet
class Izleyici:
    def __init__(self, canli_fn=None):
        from ..kesit import ortak as ko
        self.canli_fn = canli_fn or ko.yayin_canli
        self.dur = threading.Event()
        self.t = None

    def baslat(self):
        kurtar()
        self.t = threading.Thread(target=self.dongu, daemon=True, name="kayit-izleyici")
        self.t.start()

    def durdur(self):
        self.dur.set()
        for s in list(_kayitlar):
            durdur(s)

    def dongu(self):
        while not self.dur.is_set():
            a = ayar()
            for s, acik in a["yayincilar"].items():
                if acik and self.canli_fn(s):
                    with _k:
                        k = _kayitlar.get(s)
                    if not (k and k.t and k.t.is_alive()):
                        baslat(s)
            self.dur.wait(a["izle_sn"])
