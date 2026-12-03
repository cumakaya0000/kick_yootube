"""Oto Edit kuyruğu: tek iş, arka iş parçacığı, düşük öncelik, kalıcı (data/edit_kuyrugu.json), boş bellek az iken bekler.
Adımlar: yorum görselleri -> oto_edit -> metin (yapay zekâ BİR kez açılır, kuyruk bitince kapanır) -> hazir/.
Arayüz iş parçacığında ağır iş yapılmaz: ekle() hemen döner, ilerleme durum()/dinle() ile izlenir."""
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path

from . import sistem

DURUMLAR = ("bekliyor", "calisiyor", "tamam", "hata", "iptal")
BELLEK_ALT_MB = 1200
_KILIT = threading.RLock()
_IS = []                    # [{"klasor","ayar","metin","durum","adim","yuzde","hata"}]
_YUKLENDI = [False]
_ISCI = [None]
_DINLEYICI = []
_IPTAL = threading.Event()  # çalışan işi iptal eder
_BELLEK_BEKLE = [True]


def _yol():
    return sistem.veri_klasoru() / "data" / "edit_kuyrugu.json"


def _kaydet():
    yol = _yol()
    yol.parent.mkdir(parents=True, exist_ok=True)
    fd, g = tempfile.mkstemp(dir=str(yol.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"isler": _IS}, f, ensure_ascii=False)
        os.replace(g, yol)
    except OSError:
        pass
    finally:
        if os.path.exists(g):
            os.unlink(g)


def _yukle():
    if _YUKLENDI[0]:
        return
    _YUKLENDI[0] = True
    try:
        d = json.loads(_yol().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for i in d.get("isler", []) if isinstance(d, dict) else []:
        if isinstance(i, dict) and isinstance(i.get("klasor"), str) and i.get("durum") in DURUMLAR:
            if i["durum"] == "calisiyor":       # uygulama kapanırken yarım kalan iş yeniden başlar
                i["durum"], i["adim"], i["yuzde"] = "bekliyor", "", 0
            _IS.append({"klasor": i["klasor"], "ayar": i.get("ayar") if isinstance(i.get("ayar"), dict) else None, "metin": bool(i.get("metin", True)),
                        "durum": i["durum"], "adim": str(i.get("adim") or ""), "yuzde": int(i.get("yuzde") or 0), "hata": str(i.get("hata") or "")})


BELLEK_DENEME = 4               # üretim sırasında bellek biterse toplam deneme
BELLEK_ARA_SN = [20]            # yeniden denemeden önce en az bu kadar beklenir (testte küçültülür)


def _haber():
    d = durum()
    for cb in list(_DINLEYICI):
        try:
            cb(d)
        except Exception:       # noqa
            pass


def _guncelle(is_, **alan):
    with _KILIT:
        is_.update(alan)
        _kaydet()
    _haber()


# ---------------------------------------------------------------- genel işlevler
def ekle(klasorler, ayar=None, metin=True):
    """İşleri kuyruğa ekler (zaten bekleyen/çalışan olay atlanır) ve işçiyi başlatır. ayar: oto_edit ayarı (yorum.mod dahil), metin: başlık/açıklama da yazılsın. -> eklenen sayısı"""
    if isinstance(klasorler, (str, Path)):
        klasorler = [klasorler]
    n = 0
    with _KILIT:
        _yukle()
        for k in klasorler or []:
            k = str(k)
            if any(i["klasor"] == k and i["durum"] in ("bekliyor", "calisiyor") for i in _IS):
                continue
            _IS[:] = [i for i in _IS if i["klasor"] != k]       # eski sonuç satırı yenilenir
            _IS.append({"klasor": k, "ayar": ayar if isinstance(ayar, dict) else None, "metin": bool(metin), "durum": "bekliyor", "adim": "", "yuzde": 0, "hata": ""})
            n += 1
        _kaydet()
    if n:
        _haber()
        baslat()
    return n


def durum():
    """-> {"calisiyor": bool, "isler": [{"klasor","durum":"bekliyor|calisiyor|tamam|hata|iptal","adim","yuzde","hata"}]}"""
    with _KILIT:
        _yukle()
        return {"calisiyor": _METIN_AKTIF[0] or any(i["durum"] == "calisiyor" for i in _IS) or bool(_ISCI[0] and _ISCI[0].is_alive() and any(i["durum"] == "bekliyor" for i in _IS)),
                "isler": [{k: i[k] for k in ("klasor", "durum", "adim", "yuzde", "hata")} for i in _IS]}


def iptal(klasor):
    """Bekleyen işi iptal eder; çalışansa ffmpeg/whisper durdurulur. -> bulundu mu"""
    klasor = str(klasor)
    with _KILIT:
        _yukle()
        for i in _IS:
            if i["klasor"] == klasor and i["durum"] in ("bekliyor", "calisiyor"):
                if i["durum"] == "calisiyor":
                    _IPTAL.set()
                else:
                    i.update(durum="iptal", adim="", yuzde=0)
                _kaydet()
                break
        else:
            if any(i["klasor"] == klasor for i in _METIN):          # video hazır, yalnız yapay zekâ metni bekliyor: şablon metin kalır
                _METIN[:] = [i for i in _METIN if i["klasor"] != klasor]
                return True
            return False
    _haber()
    return True


def iptal_hepsi():
    """Bütün bekleyen ve çalışan işleri iptal eder. -> iptal edilen sayısı"""
    with _KILIT:
        _yukle()
        n = len(_METIN)
        _METIN.clear()
        for i in _IS:
            if i["durum"] == "bekliyor":
                i.update(durum="iptal", adim="", yuzde=0)
                n += 1
            elif i["durum"] == "calisiyor":
                _IPTAL.set()
                n += 1
        _kaydet()
    if n:
        _haber()
    return n


def temizle():
    """Biten (tamam/hata/iptal) satırları listeden kaldırır. -> kaldırılan sayısı"""
    with _KILIT:
        _yukle()
        once = len(_IS)
        _IS[:] = [i for i in _IS if i["durum"] in ("bekliyor", "calisiyor")]
        _kaydet()
        n = once - len(_IS)
    if n:
        _haber()
    return n


def dinle(cb):
    """cb(durum_sozlugu) her değişiklikte KUYRUK İŞ PARÇACIĞINDAN çağrılır (arayüz Qt sinyaline çevirmeli). -> dinlemeyi bırakan işlev"""
    _DINLEYICI.append(cb)
    return lambda: _DINLEYICI.remove(cb) if cb in _DINLEYICI else None


def baslat():
    """Bekleyen iş varsa işçiyi başlatır (uygulama açılışında çağrılırsa yarım kalanlar devam eder)."""
    with _KILIT:
        _yukle()
        if _ISCI[0] is not None and _ISCI[0].is_alive():       # işçi çıkarken kilit altında son kez bekleyenlere bakar (yarış yok)
            return False
        if not any(i["durum"] == "bekliyor" for i in _IS):
            return False
        t = threading.Thread(target=_isci, name="edit-kuyrugu", daemon=True)
        _ISCI[0] = t
        t.start()
        return True


# ---------------------------------------------------------------- işçi
_METIN = []                 # videosu hazır, yapay zekâ metni bekleyen işler (şablon metin zaten yazıldı; yapay zekâ en sonda, tek açılışta)
_METIN_AKTIF = [False]


def _bellek_bekle(is_):
    while _BELLEK_BEKLE[0] and not _IPTAL.is_set() and is_["durum"] == "calisiyor":
        bos = sistem.bos_bellek_mb()
        if bos is None or bos >= BELLEK_ALT_MB:
            return
        _guncelle(is_, adim="bellek bekleniyor")
        time.sleep(5)


def _sonraki():
    with _KILIT:
        for i in _IS:
            if i["durum"] == "bekliyor":
                i["durum"], i["adim"], i["yuzde"], i["hata"] = "calisiyor", "", 0, ""
                _IPTAL.clear()
                _kaydet()
                return i
    return None


def _bekleyen_var():
    with _KILIT:
        return any(i["durum"] == "bekliyor" for i in _IS)


def _isci():
    """Önce kuyruktaki bütün videolar (whisper/ffmpeg), yapay zekâ metinleri EN SONDA (model tek kez açılır, yeni video gelirse kapanır)."""
    try:
        sistem.is_parcacigi_dusur(10)
    except Exception:       # noqa
        pass
    while True:
        is_ = _sonraki()
        if is_ is not None:
            _haber()
            try:
                from . import bellek
                with bellek.agir_is("oto edit"):       # ağır işler (değerlendirme/medya/oto edit) süreçler arası sırayla
                    _calistir(is_)
                bellek.buda()
            except Exception as e:      # noqa
                _guncelle(is_, durum="hata", hata="%s: %s" % (type(e).__name__, str(e)[:200]))
            continue
        if _METIN:
            try:
                _metin_gecisi()
            except Exception:       # noqa
                pass
            continue
        with _KILIT:                # çıkmadan önce kilit altında son kontrol: bu sırada ekle() gelmişse sürdür
            if any(i["durum"] == "bekliyor" for i in _IS):
                continue
            _ISCI[0] = None
            return


def _metin_gecisi():
    """Bekleyen metinleri yapay zekâyla yazar: bellek >= başlama eşiği ise; yeni video gelirse ya da bellek < durdurma eşiği ise model kapatılır."""
    from . import hazir, yayin_metni
    basla, durdur = yayin_metni.esikler()
    bos = sistem.bos_bellek_mb()
    if not yayin_metni.llm_hazir_mi() or (bos is not None and bos < basla):
        _METIN.clear()              # şablon metin kalır; kullanıcı sonra "Yapay zekâ yazsın" diyebilir
        return
    sunucu = None
    _METIN_AKTIF[0] = True
    _haber()
    try:
        sunucu = yayin_metni.sunucu_ac()
        while _METIN and not _bekleyen_var():
            bos = sistem.bos_bellek_mb()
            if bos is not None and bos < durdur:
                _METIN.clear()
                break
            is_ = _METIN.pop(0)
            if is_["durum"] != "tamam":
                continue
            k = Path(is_["klasor"])
            _guncelle(is_, adim="metin", yuzde=97)
            try:
                if yayin_metni.uret(k, sunucu=sunucu, llm=True)["durum"] == "yazildi":
                    hazir.hazirla(k)
            except Exception:       # noqa
                pass
            _guncelle(is_, adim="", yuzde=100)
    except Exception:       # noqa
        _METIN.clear()
    finally:
        if sunucu is not None:
            sunucu.durdur()
        _METIN_AKTIF[0] = False
        _haber()


def _iptal_mi():
    return _IPTAL.is_set()


def yorum_hazirla(klasor, ayar=None):
    """Son alanın yorum görsellerini üretir. -> oto_edit ayarı (kopya; yorum.mod + yağmur yerleşim tohumu).
    ayar.yorum.secili: True = kullanıcının tiklediği yorumlar, False = otomatik (en çok yazılan + en komik), yoksa yorum_secimi.json.
    Kullanıcının seçimi (idler) hiç değiştirilmez; hiç yorum tiklenmemişse otomatik seçim kullanılır."""
    from .uretim import yorum_havuz
    secim = yorum_havuz.secim_oku(klasor)
    a = {k: (dict(v) if isinstance(v, dict) else v) for k, v in (ayar or {}).items()}
    y = a.setdefault("yorum", {})
    if "mod" not in y:
        y["mod"] = "yok" if secim["mod"] == "yok" else ("sirali" if secim["mod"] == "sirali" else "yagmur")
    secili = y.pop("secili", None)
    if secili is None:
        secili = secim["mod"] == "elle"
    if y["mod"] == "yagmur":
        elle = bool(secili and secim["idler"])
        idler = secim["idler"] if elle else yorum_havuz.otomatik_sec(klasor, 16, secim["tohum"])
        yollar = yorum_havuz.gorseller(klasor, idler) if idler else []
        if not yollar and elle:         # seçilenler artık bulunamıyor (chat kaydı silinmiş vb.)
            yorum_havuz.gorseller(klasor, yorum_havuz.otomatik_sec(klasor, 16, secim["tohum"]))
        if secim["tohum"] is not None and y.get("tohum") is None:
            y["tohum"] = secim["tohum"]
    return a


def _calistir(is_):
    from . import hazir, yayin_metni
    from .medya import oto_edit
    k = Path(is_["klasor"])
    if not (k / "kesit.mp4").is_file():
        raise FileNotFoundError("kesit.mp4 yok")
    _bellek_bekle(is_)
    # 1) yorum görselleri
    _guncelle(is_, adim="yorumlar", yuzde=2)
    try:
        ayar = yorum_hazirla(k, is_["ayar"])
    except Exception as e:      # noqa
        _guncelle(is_, hata="yorumlar atlandı: %s" % type(e).__name__)
        ayar = {a: (dict(v) if isinstance(v, dict) else v) for a, v in (is_["ayar"] or {}).items()}
        if isinstance(ayar.get("yorum"), dict):
            ayar["yorum"].pop("secili", None)
    if _iptal_mi():
        return _guncelle(is_, durum="iptal", adim="", yuzde=0)

    def ilerleme(adim, yuzde):
        _guncelle(is_, adim=str(adim), yuzde=max(0, min(95, 5 + int(yuzde * 0.8))))

    # 2) oto edit ("atlandi" = zaten güncel: başarı sayılır, mevcut oto_edit.mp4 kullanılır)
    for deneme in range(BELLEK_DENEME):
        r = oto_edit.oto_edit_uret(k, ayar, ilerleme, _IPTAL)
        # bilgisayarın belleği üretim sırasında bitti: hata verme, bellek açılınca baştan dene
        if r.get("durum") != "hata" or not any("bellek" in str(h) for h in r.get("hatalar") or []) or deneme == BELLEK_DENEME - 1 or _iptal_mi():
            break
        _guncelle(is_, adim="bellek bekleniyor", yuzde=2)
        for _ in range(int(BELLEK_ARA_SN[0] * 2)):
            if _iptal_mi():
                break
            time.sleep(0.5)
        _bellek_bekle(is_)
    if r.get("durum") == "iptal" or _iptal_mi():
        return _guncelle(is_, durum="iptal", adim="", yuzde=0)
    if r.get("durum") not in ("tamam", "atlandi") or not (k / "oto_edit.mp4").is_file():
        raise RuntimeError(("; ".join(r.get("hatalar") or []) or r.get("durum_not") or str(r.get("durum")))[:200])
    # 3) hazir/ (başlık yoksa şablon metin yazılır; yapay zekâ metni en sonda)
    _guncelle(is_, adim="hazir", yuzde=96)
    hazir.hazirla(k)
    _guncelle(is_, durum="tamam", adim="", yuzde=100)
    if is_["metin"]:
        m = yayin_metni.oku(k)
        if not m["elle_duzenlendi"] and is_ not in _METIN:
            _METIN.append(is_)


# ---------------------------------------------------------------- olay listesi
def _json(p):
    try:
        v = json.loads(Path(p).read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def olaylar_listesi(gun_sayisi=None):
    """output/<YYYY-MM-DD>/ altındaki kesiti (kesit.mp4) olan olaylar, video puanına göre (puansızlar sonda).
    -> [{"klasor","tarih","no","yayinci","saat","puan","videoluk","etiket","edit","hazir","kapak","sure_sn"}]"""
    from . import hazir, olaylar
    kok = Path(olaylar.CIKTI)
    gunler = sorted((d for d in kok.glob("*") if d.is_dir() and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.name)), key=lambda d: d.name, reverse=True) if kok.is_dir() else []
    if isinstance(gun_sayisi, int) and not isinstance(gun_sayisi, bool) and gun_sayisi >= 0:
        gunler = gunler[:gun_sayisi]
    out = []
    for g in gunler:
        for d in g.iterdir():
            if not d.is_dir() or not (d / "kesit.mp4").is_file() or not (d / "meta.json").is_file():
                continue
            meta, nedn, ed = _json(d / "meta.json"), _json(d / "neden_olay.json"), _json(d / "oto_edit.json")
            et = meta.get("etiket")
            et = et.get("etiket") if isinstance(et, dict) else et
            puan = nedn.get("puan", meta.get("video_puani"))
            try:
                no = int(meta.get("sira_no") or d.name.split("_")[0])
            except ValueError:
                no = 0
            try:
                hazir_var = (hazir.kok() / hazir._olay_adi(d)).is_dir()
            except ValueError:
                hazir_var = False
            sure = ed.get("sure_sn") or (meta.get("kesit") or {}).get("sure") or 0.0
            out.append({"klasor": str(d), "tarih": g.name, "no": no, "yayinci": str(meta.get("yayinci") or ""), "saat": str(meta.get("kick_saati") or "")[11:19],
                        "puan": puan if isinstance(puan, (int, float)) else None, "videoluk": bool(nedn.get("videoluk", (meta.get("video_degeri") or {}).get("videoluk", False))),
                        "etiket": et if isinstance(et, str) else None,
                        "edit": ed.get("durum") == "tamam" and (d / "oto_edit.mp4").is_file(), "hazir": hazir_var,
                        "kapak": str(d / "kapak.jpg") if (d / "kapak.jpg").is_file() else "", "sure_sn": float(sure)})
    out.sort(key=lambda x: (x["puan"] is None, -(x["puan"] or 0), x["tarih"], x["no"]))
    return out
