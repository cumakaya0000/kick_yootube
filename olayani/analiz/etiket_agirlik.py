"""Etiketlerden (data/etiketler.jsonl: gerçek/sahte) sinyal ağırlıklarını ayarlama — BASİT ve AÇIKLANABİLİR.
Her etiketli sıçrama için chat bileşenleri (hız, tepki, rutin) kayıtlı chat'ten yeniden hesaplanır. Sinyal başına:
    çarpan = 1 + işaret * (ortalama[gerçek] - ortalama[sahte]) * güven      (0,5 ile 1,5 arasına kırpılır)
    güven  = n / (n + min_etiket)    → az etikette güven ~0, çarpan ~1 (varsayılan ağırlıklara yakın)
Her iki sınıftan en az 1 etiket yoksa çarpan 1. Hiçbir an silinmez/gizlenmez; yalnız sıralamayı etkiler."""
import json
import re

from ..kick_api import KOK, ayar_oku

ONBELLEK = KOK / "data" / "analiz" / "etiket_agirlik.json"
ETIKETLER = KOK / "data" / "etiketler.jsonl"
ISARET = {"chat_hiz": 1, "chat_tepki": 1, "chat_rutin": -1}      # rutin: sahtede yüksekse cezası artsın


def _ayar():
    a = {"aktif": True, "min_etiket": 30}
    try:
        a.update((ayar_oku().get("analiz") or {}).get("etiketten_ogren") or {})
    except Exception:
        pass
    return a


# "video yok / indirilememiş / yüklenmemiş" → kullanıcı anı değil TEKNİK sorunu bildirmiş: içerik öğrenmesine katılmaz (etiket kaydı değişmez)
TEKNIK = re.compile(r"(video|kesit|klip|dosya|ses|görüntü|goruntu)\w*\s+(yok|gelme|açılm|acilm|yüklenme|yuklenme|bozuk|inme|eksik)|indiril(e)?me|inmemiş|inmemis|yüklenme|yuklenme|açılmıyor|acilmiyor", re.I)


def _kucult(s):
    return (s or "").replace("İ", "i").replace("I", "ı").lower()


def teknik_mi(sebep):
    return bool(TEKNIK.search(_kucult(sebep)) or TEKNIK.search((sebep or "").lower()))


def _etiketler():
    """olay_id başına son etiket (yok = kaldırıldı); -> [dict]"""
    son = {}
    try:
        for s in ETIKETLER.read_text(encoding="utf-8").splitlines():
            if s.strip():
                try:
                    e = json.loads(s)
                    son[e["olay_id"]] = e
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return [e for e in son.values() if e.get("etiket") == "gercek" or (e.get("etiket") == "sahte" and not teknik_mi(e.get("sebep")))]


def _ozellik(e, onbellek):
    from . import chat_sinyal, puan
    if e["olay_id"] in onbellek:
        return onbellek[e["olay_id"]]
    try:
        sn = chat_sinyal.pencere_sinyali(e["yayinci"], e["an"])
    except Exception:
        sn = None
    oz = None
    if sn:
        b = puan.bilesenler(chat=sn["bilesen"])
        oz = {k: b[k] for k in ISARET}
    onbellek[e["olay_id"]] = oz
    return oz


def hesapla(zorla=False):
    """-> {'n', 'n_gercek', 'n_sahte', 'guven', 'carpan': {sinyal: x}, 'ortalama': {...}}; sonuç önbelleklenir (etiket dosyası değişince yenilenir)."""
    try:
        mt = ETIKETLER.stat().st_mtime
    except OSError:
        mt = 0
    a = _ayar()
    try:
        c = json.loads(ONBELLEK.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        c = {}
    if not zorla and c.get("mtime") == mt and c.get("min_etiket") == a["min_etiket"] and c.get("surum") == 2 and "sonuc" in c:
        return c["sonuc"]
    onb = c.get("ozellik", {})
    gercek, sahte = [], []
    for e in _etiketler():
        oz = _ozellik(e, onb)
        if oz:
            (gercek if e["etiket"] == "gercek" else sahte).append(oz)
    n = len(gercek) + len(sahte)
    guven = n / (n + max(1, a["min_etiket"]))
    carpan, ort = {k: 1.0 for k in ISARET}, {}
    if gercek and sahte:
        for k, isr in ISARET.items():
            g, s = sum(o[k] for o in gercek) / len(gercek), sum(o[k] for o in sahte) / len(sahte)
            ort[k] = {"gercek": round(g, 3), "sahte": round(s, 3)}
            carpan[k] = round(max(0.5, min(1.5, 1 + isr * (g - s) * guven)), 3)
    sonuc = {"n": n, "n_gercek": len(gercek), "n_sahte": len(sahte), "guven": round(guven, 3), "carpan": carpan, "ortalama": ort}
    try:
        ONBELLEK.parent.mkdir(parents=True, exist_ok=True)
        ONBELLEK.write_text(json.dumps({"surum": 2, "mtime": mt, "min_etiket": a["min_etiket"], "ozellik": onb, "sonuc": sonuc}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return sonuc


def carpanlar():
    """Ağırlık çarpanları {sinyal: x}; kapalıysa ya da hata olursa {} (varsayılan ağırlıklar)."""
    if not _ayar()["aktif"]:
        return {}
    try:
        return hesapla()["carpan"]
    except Exception:
        return {}


def ozet_metin():
    h = hesapla()
    if not h["n"]:
        return "Etiket yok: varsayılan ağırlıklar."
    p = ", ".join(f"{k} x{v}" for k, v in h["carpan"].items())
    return f"{h['n']} etiket ({h['n_gercek']} gerçek, {h['n_sahte']} sahte), güven {h['guven']}: {p}."
