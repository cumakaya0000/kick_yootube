"""Olay klasörleri, günlük ortak sıra numarası ve etiketler.

Klasör: output/<YYYY-MM-DD>/<sıra no>_<yayıncı>_<SS-DD-ss>_puan<X>/   (ör. 001_rraenee_00-48-12_puan8)
- Tarih ve saat Kick saatine (Türkiye) göre. Sıra numarası o günün bütün yayıncıları için ortak, 3 hane.
- Numara ilk bulunuşta verilir ve değişmez (output/<tarih>/sira.json). Eşikler değişip olay anı birkaç saniye
  kayarsa aynı olay sayılır (aynı yayıncı, `sogume_sn` içinde) ve klasör yeniden adlandırılır, içi korunur.
Etiketler: data/etiketler.jsonl (her satır bir etiket; aynı olaya sonra verilen etiket öncekini geçersiz kılar).
"""
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path

from . import saglam
from .kick_api import KOK
from .tespit import kick_saati

CIKTI = KOK / "output"
ETIKETLER = KOK / "data" / "etiketler.jsonl"


def olay_id(c):
    return f"{c['yayinci']}_{kick_saati(c['an']).strftime('%Y-%m-%d_%H-%M-%S')}"


def klasor_adi(no, c):
    return f"{no:03d}_{c['yayinci']}_{kick_saati(c['an']).strftime('%H-%M-%S')}_puan{int(c['guc'] + 0.5)}"


def _sira_oku(gun):
    p = CIKTI / gun / "sira.json"
    return json.loads(p.read_text()) if p.exists() else {"son_no": 0, "olaylar": []}


def _sira_yaz(gun, sira):
    (CIKTI / gun).mkdir(parents=True, exist_ok=True)
    (CIKTI / gun / "sira.json").write_text(json.dumps(sira, ensure_ascii=False, indent=1))


def guncel_klasor(klasor):
    """Olay klasörü puan/saat değişince yeniden adlandırılmış olabilir: aynı gün + numara + yayıncının meta.json'lu klasörü (en yenisi).
    Bulunamazsa verilen yol döner. Salt okur."""
    k = Path(klasor)
    if (k / "meta.json").exists():
        return k
    m = re.match(r"(\d{3}_.+)_\d\d-\d\d-\d\d_puan\d+$", k.name)
    ad = [p for p in k.parent.glob(f"{m[1]}_*_puan*") if (p / "meta.json").exists()] if m else []
    return max(ad, key=lambda p: (p / "meta.json").stat().st_mtime) if ad else k


def _mesgul(k):
    """Klasöre şu an başka süreç/iş parçacığı yazıyor mu (kesit iniyor, rapor/medya üretiliyor)? Meşgulken yeniden adlandırılmaz."""
    if (k / ".kesit_gecici").exists():
        return True
    try:
        d = json.loads((k / "uretim_kanca.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(d, dict) and any(isinstance(a, dict) and a.get("durum") in ("calisiyor", "bekliyor") and
                                       time.time() - max(a.get("baslangic") or 0, (k / "uretim_kanca.json").stat().st_mtime) < 1800
                                       for a in d.values())


def numara_ver(c, tolerans):
    """Olaya günlük sıra numarası ver (varsa eskisini bul). Dönüş: (gün, no, klasör yolu)."""
    gun = kick_saati(c["an"]).strftime("%Y-%m-%d")
    sira = _sira_oku(gun)
    for o in sira["olaylar"]:
        if o["yayinci"] == c["yayinci"] and abs(o["an"] - c["an"]) <= tolerans:
            no = o["no"]
            o["an"] = c["an"]
            break
    else:
        sira["son_no"] += 1
        no = sira["son_no"]
        sira["olaylar"].append({"no": no, "yayinci": c["yayinci"], "an": c["an"]})
    _sira_yaz(gun, sira)
    yeni = CIKTI / gun / klasor_adi(no, c)
    eskiler = [p for p in (CIKTI / gun).glob(f"{no:03d}_*") if p.is_dir() and p != yeni]
    eskiler.sort(key=lambda p: (p / "meta.json").stat().st_mtime if (p / "meta.json").exists() else 0, reverse=True)
    if eskiler and not (yeni / "meta.json").exists():
        if _mesgul(eskiler[0]) or (yeni.exists() and (eskiler[0] / "meta.json").exists()):
            return gun, no, eskiler[0]      # ad sonra güncellenir; gerçek puan meta.json'da
        if not yeni.exists():
            eskiler[0].rename(yeni)  # puan/saat değişti: içindekilerle birlikte yeniden adlandır
    yeni.mkdir(parents=True, exist_ok=True)
    return gun, no, yeni


def etiketleri_oku():
    if not ETIKETLER.exists():
        return []
    return saglam.jsonl_oku(ETIKETLER)


def etiket_bul(c, tolerans, etiketler=None):
    """Bu olaya ait en son etiket (aynı yayıncı, olay anı tolerans içinde)."""
    uyan = [e for e in (etiketler if etiketler is not None else etiketleri_oku())
            if e["yayinci"] == c["yayinci"] and abs(e["an"] - c["an"]) <= tolerans]
    return uyan[-1] if uyan else None


def etiket_yaz(c, etiket, sebep=""):
    kayit = {
        "etiket_zamani": datetime.now().astimezone().isoformat(timespec="seconds"),
        "olay_id": olay_id(c),
        "yayinci": c["yayinci"],
        "kick_saati": kick_saati(c["an"]).isoformat(timespec="seconds"),
        "an": c["an"],
        "etiket": etiket,
        "sebep": sebep,
        # İleride filtreyi öğrenmek için olayın o anki özellikleri
        "ozellikler": {k: c.get(k) for k in ("tur", "guc", "z", "normal", "tepe_hiz", "pencere_mesaj",
                                             "klip_sayisi", "en_cok", "vod_sn")},
    }
    ETIKETLER.parent.mkdir(parents=True, exist_ok=True)
    with open(ETIKETLER, "a", encoding="utf-8") as f:
        saglam.satir_sonu_duzelt(f)
        f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
    return kayit


def meta_yaz(klasor, gun, no, c, etiket):
    meta = {
        "sira_no": no, "olay_id": olay_id(c), "yayinci": c["yayinci"], "tur": c["tur"],
        "kick_saati": kick_saati(c["an"]).isoformat(timespec="seconds"),
        "tepe_saati": kick_saati(c["tepe_an"]).isoformat(timespec="seconds"),
        "bitis_saati": kick_saati(c["bitis"]).isoformat(timespec="seconds"),
        "guc_puani": round(c["guc"], 2), "z_puani": round(c["z"], 2) if c.get("z") is not None else None,
        "normal_hiz_msj_sn": round(c["normal"], 3) if c.get("normal") else None,
        "tepe_hiz_msj_sn": round(c["tepe_hiz"], 2),
        "pencere_mesaj_sayisi": c["pencere_mesaj"],
        "en_cok_yazilanlar": [{"mesaj": m, "adet": n} for m, n in c["en_cok"]],
        "klip_linki_sayisi": c["klip_sayisi"], "klip_linkleri": c["klip_linkleri"],
        "yayin_baslangic": c["yayin_baslangic"], "vod_sn": round(c["vod_sn"], 1) if c["vod_sn"] is not None else None,
        "etiket": {"etiket": etiket["etiket"], "sebep": etiket["sebep"]} if etiket else None,
    }
    yol = klasor / "meta.json"
    try:  # başka modüllerin eklediği anahtarlar korunur (birleştirerek yaz)
        eski = json.loads(yol.read_text(encoding="utf-8"))
        if isinstance(eski, dict):
            meta = {**{k: v for k, v in eski.items() if k not in meta}, **meta}
    except (OSError, ValueError):
        pass
    gecici = saglam.gecici_ad(yol)
    gecici.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(gecici, yol)


def bilinen_mi(c, tolerans):
    """Bu sıçrama daha önce numaralandırılmış mı (sira.json'da aynı yayıncı, tolerans içinde)?"""
    gun = kick_saati(c["an"]).strftime("%Y-%m-%d")
    return any(o["yayinci"] == c["yayinci"] and abs(o["an"] - c["an"]) <= tolerans
               for o in _sira_oku(gun)["olaylar"])


def bilinen_klasor(c, tolerans):
    """Tolerans içindeki numaralı olayın klasörü (Path) ya da None. Salt okur: numara/ad/an DEĞİŞTİRMEZ."""
    gun = kick_saati(c["an"]).strftime("%Y-%m-%d")
    for o in _sira_oku(gun)["olaylar"]:
        if o["yayinci"] == c["yayinci"] and abs(o["an"] - c["an"]) <= tolerans:
            return next((p for p in sorted((CIKTI / gun).glob(f"{o['no']:03d}_{c['yayinci']}_*")) if p.is_dir()), None)
    return None
