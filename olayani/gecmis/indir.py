"""Geçmiş yayın indirme: tamamı ya da seçilen aralık, en yüksek kalite (HLS segment seçimi + ffmpeg -c copy; keyframe payı).
Kalıcı kuyruk (data/gecmis/kuyruk.json), segment bazlı kaldığı yerden devam (parça klasörü data/gecmis/parca/<id>/).
Kibar kullanım: ortak.Kibar (saatlik sınır, 403/429 -> 30 dk bekle, 3 üst üste engel -> duraklat); kesit motoru indiriyorsa BEKLER.
Çıktı: output/gecmis/<yayinci>/<tarih>_<uuid8>[_<bas>-<bit>].mp4"""
import re
import shutil
import threading
import time
import uuid as _uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

from ..kesit import kaynak, ortak as kortak
from ..medya import arac
from . import liste as lst, ortak

PARCA = ortak.DIZIN / "parca"
SLUG_RE, UUID_RE = lst.SLUG_RE, lst.UUID_RE
_kilit = threading.RLock()
_iptal_isaretleri = set()


# ---------------------------------------------------------------- format / segment seçimi
def formatlar(vod_url, master_url=""):
    """[(yukseklik, fps, id, medya_playlist_url)] yüksekten alçağa. Önce listedeki master.m3u8 (yt-dlp'siz, tek küçük istek), olmazsa yt-dlp."""
    if master_url and kortak.url_gecerli(master_url):
        try:
            r = kaynak.al(kaynak.oturum(), master_url, izinli=kaynak.PL_TIP)
            metin = r.text[:kaynak.PLAYLIST_MAX_BAYT]
            r.close()
            out, bekleyen = [], None
            for s in metin.splitlines():
                s = s.strip()
                if s.startswith("#EXT-X-STREAM-INF:"):
                    m = re.search(r"RESOLUTION=\d+x(\d+)", s)
                    f = re.search(r"FRAME-RATE=([\d.]+)", s)
                    bekleyen = (int(m.group(1)) if m else 0, float(f.group(1)) if f else 30.0)
                elif s and not s.startswith("#") and bekleyen:
                    u = urljoin(master_url, s)
                    if kortak.url_gecerli(u):
                        out.append((bekleyen[0], bekleyen[1], f"{bekleyen[0]}p{int(bekleyen[1])}", u))
                    bekleyen = None
            if out:
                return sorted(out, key=lambda x: (x[0], x[1]), reverse=True)
        except (kaynak.Gecici, kaynak.VodYok):
            pass
    return kaynak.formatlar(vod_url, "hepsi")


def _sure(yol):
    r = arac.calistir(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(yol)], timeout=60)
    try:
        return float((r.stdout or "").strip())
    except ValueError:
        return 0.0


def aralik_indir(vod_url, master_url, bas_sn, bit_sn, hedef, parca_dizin, kalite_idx=0, ilerleme=None, iptal=lambda: False,
                 bekle=lambda: None, veri_tur="indirme", parca_sil=True):
    """VOD başından bas_sn..bit_sn (None = sonuna kadar) aralığını hedef .mp4'e yazar (yeniden kodlamadan; keyframe payıyla segment sınırı).
    -> {'hedef','bayt','sure','kalite','segment','vod_ofset_bas' (gerçek başlangıç, VOD sn), 'beklenen_sure'}.
    Hatalar: kaynak.Engel / Gecici / VodYok / Iptal."""
    if ortak.taklit():
        return _taklit_indir(bas_sn, bit_sn, hedef, ilerleme, veri_tur)
    fm = formatlar(vod_url, master_url)
    kal = fm[min(kalite_idx, len(fm) - 1)]
    sess = kaynak.oturum()
    segs, _ = kaynak.playlist_oku(sess, kal[3], vod=True)
    if not segs:
        raise kaynak.VodYok("Playlist boş.")
    t0 = segs[0].bas
    bit = t0 + (bit_sn if bit_sn is not None else 1e9)
    sec = kaynak.secim(segs, t0 + (bas_sn or 0), bit)
    if not sec:
        raise kaynak.VodYok("İstenen aralıkta segment yok.")
    parca_dizin = Path(parca_dizin)
    parca_dizin.mkdir(parents=True, exist_ok=True)
    hedef = Path(hedef)
    hedef.parent.mkdir(parents=True, exist_ok=True)
    toplam_sure = sum(s.sure for s in sec) or 1.0
    hiz, bayt, bitti = kaynak.Hiz(), 0, 0.0
    for s in sec:
        bekle()
        if iptal():
            raise kaynak.Iptal()
        yol = parca_dizin / f"{s.idx:06d}.ts"
        var = yol.is_file() and yol.stat().st_size > 0
        n = kaynak.segment_indir(sess, s, yol, 0, hiz, iptal)
        if not var:
            bayt += n
            ortak.veri_ekle(n, veri_tur)
        bitti += s.sure
        if ilerleme:
            ilerleme(min(99, int(bitti * 100 / toplam_sure)), bayt, hiz.bps())
    if shutil.disk_usage(hedef.parent).free < sum(p.stat().st_size for p in parca_dizin.glob("*.ts")) * 1.1 + kaynak.MIN_BOS_BAYT // 2:
        raise kaynak.Gecici("Birleştirmek için diskte yer yok.", "disk_dolu")
    liste = parca_dizin / "liste.txt"
    liste.write_text("".join(f"file '{(parca_dizin / f'{s.idx:06d}.ts').name}'\n" for s in sec))
    gecici = hedef.with_name(hedef.name + ".part.mp4")
    r = arac.calistir(["ffmpeg", "-nostdin", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(liste), "-c", "copy",
                      "-movflags", "+faststart", "-y", str(gecici)], timeout=7200, rss_mb=1500)
    sure = _sure(gecici) if gecici.is_file() else 0.0
    if r.returncode != 0 or sure < toplam_sure * 0.9:      # ffprobe doğrulaması: süre beklenenin >= %90'ı
        gecici.unlink(missing_ok=True)
        for p in parca_dizin.glob("*.ts"):      # bozuk parça şüphesi: bir sonraki denemede yeniden insin
            p.unlink(missing_ok=True)
        raise kaynak.Gecici("İndirilen video doğrulanamadı (ffprobe); yeniden denenecek.", "dosya_bozuk")
    gecici.replace(hedef)
    if parca_sil:
        shutil.rmtree(parca_dizin, ignore_errors=True)
    return {"hedef": str(hedef), "bayt": bayt, "sure": round(sure, 1), "kalite": kal[2], "segment": len(sec),
            "vod_ofset_bas": round(sec[0].bas - t0, 1), "beklenen_sure": round(toplam_sure, 1), "vod_t0": t0}


def _taklit_indir(bas_sn, bit_sn, hedef, ilerleme, veri_tur):
    """Ağsız: ffmpeg testsrc ile kısa sahte video (en çok 6 sn)."""
    hedef = Path(hedef)
    hedef.parent.mkdir(parents=True, exist_ok=True)
    sure = min(6.0, (bit_sn - bas_sn) if bit_sn is not None else 6.0)
    r = arac.calistir(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"testsrc=size=320x180:rate=15:duration={sure}",
                      "-f", "lavfi", "-i", f"sine=frequency=440:duration={sure}", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                      "-c:a", "aac", "-y", str(hedef)], timeout=120)
    if r.returncode != 0:
        raise kaynak.Gecici("taklit video üretilemedi")
    if ilerleme:
        ilerleme(99, hedef.stat().st_size, 0)
    ortak.veri_ekle(hedef.stat().st_size, veri_tur)
    return {"hedef": str(hedef), "bayt": hedef.stat().st_size, "sure": round(_sure(hedef), 1), "kalite": "taklit", "segment": 1,
            "vod_ofset_bas": float(bas_sn or 0), "beklenen_sure": sure, "vod_t0": 0.0}


# ---------------------------------------------------------------- kuyruk
def hedef_yolu(yayinci, baslangic_unix, vod_uuid, bas_sn=None, bit_sn=None):
    tarih = datetime.fromtimestamp(baslangic_unix or 0, ortak.TR).strftime("%Y-%m-%d")
    ek = f"_{int(bas_sn)}-{int(bit_sn)}" if bas_sn is not None and bit_sn is not None else ""
    return ortak.CIKTI / yayinci / f"{tarih}_{vod_uuid[:8]}{ek}.mp4"


def _oku():
    return (ortak.oku(ortak.KUYRUK, {}) or {}).get("isler", [])


def _yaz(isler):
    ortak.yaz(ortak.KUYRUK, {"isler": isler})


def _guncelle(id_, **alan):
    with _kilit:
        isler = _oku()
        for j in isler:
            if j["id"] == id_:
                j.update(alan)
        _yaz(isler)


def ekle(yayinci, vod_uuid, bas_sn=None, bit_sn=None):
    """Kuyruğa iş ekler (liste önbelleğinden VOD bilgisi). -> iş sözlüğü ya da {'hata': ...}. Aynı VOD+aralık zaten varsa onu döner."""
    yayinci = str(yayinci or "").lower()
    if not SLUG_RE.match(yayinci) or not UUID_RE.fullmatch(str(vod_uuid or "")):
        return {"hata": "Geçersiz yayıncı ya da yayın kimliği."}
    for a in (bas_sn, bit_sn):
        if a is not None and not (isinstance(a, (int, float)) and 0 <= a < 10 * 86400):
            return {"hata": "Geçersiz süre aralığı."}
    if (bas_sn is None) != (bit_sn is None) or (bas_sn is not None and bit_sn - bas_sn < 5):
        return {"hata": "Aralık için başlangıç ve bitiş ver (en az 5 sn)."}
    kayit = next((k for k in lst.liste_getir(yayinci)["kayitlar"] if k["uuid"] == vod_uuid), None)
    if not kayit:
        return {"hata": "Bu yayın listede yok; listeyi yenile."}
    with _kilit:
        isler = _oku()
        for j in isler:
            if j["yayinci"] == yayinci and j["uuid"] == vod_uuid and j.get("bas_sn") == bas_sn and j.get("bit_sn") == bit_sn \
                    and j["durum"] in ("kuyrukta", "iniyor", "bekliyor", "hazir"):
                return j
        hedef = hedef_yolu(yayinci, kayit["baslangic"], vod_uuid, bas_sn, bit_sn)
        j = {"id": _uuid.uuid4().hex[:10], "yayinci": yayinci, "uuid": vod_uuid, "baslik": kayit["baslik"], "baslangic": kayit["baslangic"],
             "sure": kayit["sure"], "master_url": kayit.get("master_url", ""), "vod_url": kayit["url"], "bas_sn": bas_sn, "bit_sn": bit_sn,
             "durum": "kuyrukta", "neden": "", "yuzde": 0, "bayt": 0, "hiz_bps": 0, "hata": "", "deneme": 0, "kalite_idx": 0,
             "sonraki": 0.0, "hedef": str(hedef), "olusturma": time.time(), "kalite": ""}
        isler.append(j)
        _yaz(isler)
    return j


def iptal(id_):
    """-> bool. Çalışan iş durdurulur, parça klasörü silinir (yarım dosya kalmaz)."""
    with _kilit:
        isler = _oku()
        j = next((x for x in isler if x["id"] == id_), None)
        if not j or j["durum"] in ("hazir", "iptal"):
            return False
        _iptal_isaretleri.add(id_)
        j["durum"], j["neden"] = "iptal", ""
        _yaz(isler)
    if j["durum"] != "iniyor":
        shutil.rmtree(PARCA / id_, ignore_errors=True)
    return True


def liste_isler():
    return _oku()


def temizle_biten():
    with _kilit:
        _yaz([j for j in _oku() if j["durum"] in ("kuyrukta", "iniyor", "bekliyor")])


def bekleyen_var():
    return any(j["durum"] in ("kuyrukta", "iniyor", "bekliyor") for j in _oku())


class Isci:
    """Tek iş parçacığı, tek indirme. Yarım kalan 'iniyor' işleri açılışta kuyruğa döner (parçalar durur, kaldığı yerden sürer)."""

    def __init__(self, kibar=None):
        self.kibar = kibar or ortak.Kibar()
        self.dur = threading.Event()
        self.t = None
        self.aktif = None
        with _kilit:
            isler = _oku()
            for j in isler:
                if j["durum"] in ("iniyor", "bekliyor"):
                    j["durum"] = "kuyrukta"
            _yaz(isler)

    def baslat(self):
        if self.t and self.t.is_alive():
            return
        self.dur.clear()
        self.t = threading.Thread(target=self.dongu, daemon=True, name="gecmis-indir")
        self.t.start()

    def durdur(self, bekle=5):
        self.dur.set()
        if self.t:
            self.t.join(bekle)

    def sec(self):
        now = time.time()
        for j in sorted((x for x in _oku() if x["durum"] == "kuyrukta"), key=lambda x: x["olusturma"]):
            if j.get("sonraki", 0) <= now:
                return j
        return None

    def dongu(self):
        from .. import sistem
        sistem.kendini_dusuk_oncelige_al()
        while not self.dur.is_set():
            j = self.sec()
            if not j:
                self.dur.wait(3)
                continue
            izin, neden = self.kibar.izin()
            if not izin:
                _guncelle(j["id"], neden=neden)
                self.dur.wait(10)
                continue
            self.calistir(j)

    def calistir(self, j):
        id_ = j["id"]
        self.kibar.baslat_say()
        _guncelle(id_, durum="iniyor", neden="", hata="")
        self.aktif = id_
        son = [0.0]

        def ilerleme(y, b, h):
            if time.time() - son[0] > 2:
                son[0] = time.time()
                _guncelle(id_, yuzde=y, bayt=j.get("bayt", 0) + b, hiz_bps=h)

        def iptal_mi():
            return self.dur.is_set() or id_ in _iptal_isaretleri

        def bekle():     # kesit motoru indiriyorsa ya da engel varsa dur
            while not iptal_mi() and (ortak.kesit_motoru_indiriyor() or time.time() < self.kibar.bitis):
                time.sleep(3)
        try:
            s = aralik_indir(j["vod_url"], j.get("master_url", ""), j.get("bas_sn"), j.get("bit_sn"), j["hedef"], PARCA / id_,
                             j.get("kalite_idx", 0), ilerleme, iptal_mi, bekle)
            self.kibar.basarili()
            _guncelle(id_, durum="hazir", yuzde=100, bayt=s["bayt"], kalite=s["kalite"], sure_indirilen=s["sure"], hiz_bps=0, tamam=time.time())
            ortak.bildirim("gecmis_indirme", id=id_, yayinci=j["yayinci"], durum="hazir")
        except kaynak.Iptal:
            if id_ in _iptal_isaretleri:
                shutil.rmtree(PARCA / id_, ignore_errors=True)
                _guncelle(id_, durum="iptal", hiz_bps=0)
            else:
                _guncelle(id_, durum="kuyrukta", hiz_bps=0)      # servis kapanıyor: sonra kaldığı yerden
        except kaynak.Engel as e:
            self.kibar.engel(str(e))
            _guncelle(id_, durum="kuyrukta", neden="engel_bekle", sonraki=self.kibar.bitis, hiz_bps=0)
        except kaynak.VodYok as e:
            _guncelle(id_, durum="hata", hata=str(e)[:150], hiz_bps=0)
        except Exception as e:       # Gecici ve beklenmeyenler
            d = j.get("deneme", 0) + 1
            kod = getattr(e, "kod", "")
            if d >= 5 or kod == "disk_dolu":
                _guncelle(id_, durum="hata", hata=str(e)[:150], deneme=d, hiz_bps=0)
            else:       # 2 başarısızlıktan sonra bir alt kalite
                _guncelle(id_, durum="kuyrukta", hata=str(e)[:150], deneme=d, kalite_idx=1 if d >= 2 else 0,
                          sonraki=time.time() + 30 * d, hiz_bps=0)
        finally:
            self.aktif = None
            _iptal_isaretleri.discard(id_)
