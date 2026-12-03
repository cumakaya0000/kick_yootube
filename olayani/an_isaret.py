"""'Asıl an burada' işaretleri: kullanıcı oynatıcıda asıl anı gösterir, fark biriktirilir, yayıncı başına
önerilen başlangıç payı hesaplanır (otomatik uygulanmaz). Dosya: data/an_isaretleri.jsonl (satır başına bir kayıt)."""
import json
import re
import time
from datetime import datetime
from pathlib import Path

from . import sistem
from .kick_api import KOK
from .kesit import ayar as ayarlar
from .kesit import ortak as o

DOSYA = KOK / "data" / "an_isaretleri.jsonl"
DOSYALAR = ("kesit", "kesit_genis")
TARIH_NO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}/\d{1,3}$")
ID_RE = re.compile(r"^([a-z0-9_-]{1,40})_(\d{4}-\d{2}-\d{2})_(\d\d-\d\d-\d\d)$")


def _hata(mesaj):
    from .servis import ServisHatasi
    return ServisHatasi(mesaj)


def _klasor(olay):
    """olay_id (str: 'rraenee_2026-11-23_21-30-44'), Olay nesnesi ya da (tarih, no) → olay klasörü Path."""
    if hasattr(olay, "olay_id") and not hasattr(olay, "klasor_yolu"):
        olay = olay.olay_id
    if isinstance(olay, str) and TARIH_NO_RE.match(olay):      # "2026-11-23/14" (arayüz boş olay_id'de bunu gönderir)
        t, n = olay.split("/")
        olay = (t, int(n))
    if isinstance(olay, str):
        m = ID_RE.match(olay)
        if not m:
            raise _hata("Olay kimliği geçersiz.")
        yayinci, gun, saat = m.groups()
        d = o.CIKTI / gun
        for k in sorted(d.glob(f"???_{yayinci}_{saat}_puan*")) if d.is_dir() else []:
            b = o.klasor_bilgisi(k)
            if b and b["yayinci"] == yayinci:
                return k
        raise _hata("Olay klasörü bulunamadı.")
    k = o.olay_klasoru(olay, None) if not isinstance(olay, tuple) else o.olay_klasoru(*olay)
    if not k:
        raise _hata("Olay klasörü bulunamadı.")
    return k


def _olay_id(kl, b):
    meta = o.json_oku(kl / "meta.json", {}) or {}
    return meta.get("olay_id") or f"{b['yayinci']}_{kl.parent.name}_{kl.name.split('_')[2]}"


def dosya_baslangic_epoch(kl, dosya, b=None):
    """kesit.mp4 / kesit_genis.mp4'ün İLK karesinin unix zamanı (keyframe payı dahil, motor gerçek değeri kaydeder)."""
    b = b or o.klasor_bilgisi(kl)
    d = o.json_oku(kl / "kesit_durumu.json", None)
    if not d or not d.get("kaynak") or d.get("kaynak") == "elle":
        raise _hata("Bu kesitin başlangıç zamanı bilinmiyor (elle konmuş ya da otomatik kayıt yok); asıl an işaretlenemez.")
    g = float(d.get("gercek_bas_kesit" if dosya == "kesit" else "gercek_bas_genis") or 0)
    if g > 1e9:
        return g
    once = ((d.get("pencere") or {}).get("kesit" if dosya == "kesit" else "genis") or {}).get("once_sn")
    if once:
        return b["an"] - float(once) + (float(d.get("gercek_baslangic_ofseti") or 0) if dosya == "kesit" else 0.0)
    raise _hata("Bu kesitin başlangıç zamanı kayıtlı değil; asıl an işaretlenemez.")


def _satirlar():
    out = []
    try:
        with open(DOSYA, encoding="utf-8") as f:
            for s in f:
                try:
                    r = json.loads(s)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("olay_id"):
                    out.append(r)
    except OSError:
        pass
    return out


def _ekle(kayit):
    DOSYA.parent.mkdir(parents=True, exist_ok=True)
    with open(DOSYA, "a", encoding="utf-8") as f:
        sistem.dosya_kilitle(f)
        try:
            f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
            f.flush()
        finally:
            sistem.dosya_kilidi_birak(f)


def _gecerli():
    """{olay_id: kayıt}: olay başına son işaret; sonradan silindi kaydı gelmişse yok."""
    son = {}
    for r in _satirlar():
        if r.get("silindi"):
            son.pop(r["olay_id"], None)
        elif isinstance(r.get("fark_sn"), (int, float)):
            son[r["olay_id"]] = r
    return son


def an_isaretle(olay_id, dosya, video_sn):
    """Asıl anı işaretler. dosya 'kesit'|'kesit_genis'; video_sn = o videonun oynatıcı konumu (sn).
    → {zaman, olay_id, yayinci, sicrama_an, isaret_an, fark_sn, dosya, video_sn} (fark_sn > 0: asıl an sıçramadan ÖNCE)."""
    if dosya not in DOSYALAR:
        raise _hata("Dosya 'kesit' ya da 'kesit_genis' olmalı.")
    try:
        v = float(video_sn)
    except (TypeError, ValueError):
        raise _hata("Video konumu sayı olmalı.")
    if not 0 <= v <= 3600 or v != v:
        raise _hata("Video konumu 0 ile 3600 sn arasında olmalı.")
    kl = _klasor(olay_id)
    b = o.klasor_bilgisi(kl)
    bas = dosya_baslangic_epoch(kl, dosya, b)
    r = {"zaman": datetime.now(o.TR).isoformat(timespec="seconds"), "olay_id": _olay_id(kl, b), "yayinci": b["yayinci"],
         "sicrama_an": round(b["an"], 2), "isaret_an": round(bas + v, 2), "fark_sn": round(b["an"] - (bas + v), 2),
         "dosya": dosya, "video_sn": round(v, 2)}
    _ekle(r)
    return r


def an_isareti_sil(olay_id):
    """Olayın işaretini geri alır (silindi kaydı eklenir; eski satırlar dosyada kalır). → bool (geçerli işaret vardı mı)."""
    kl = _klasor(olay_id)
    oid = _olay_id(kl, o.klasor_bilgisi(kl))
    var = oid in _gecerli()
    if var:
        _ekle({"zaman": datetime.now(o.TR).isoformat(timespec="seconds"), "olay_id": oid, "silindi": True})
    return var


def an_isaretleri(olay_id=None, yayinci=None):
    """Geçerli (olay başına son) işaretler, eskiden yeniye. olay_id (str) / yayinci (slug) ile süzülür. Yoksa []."""
    out = list(_gecerli().values())
    if olay_id is not None:
        oid = olay_id if isinstance(olay_id, str) else getattr(olay_id, "olay_id", "")
        out = [r for r in out if r["olay_id"] == oid]
    if yayinci:
        out = [r for r in out if r.get("yayinci") == str(yayinci).lower()]
    return sorted(out, key=lambda r: r.get("zaman", ""))


def _yuzdelik(v, q):
    v = sorted(v)
    k = (len(v) - 1) * q
    a, c = int(k), min(int(k) + 1, len(v) - 1)
    return v[a] + (v[c] - v[a]) * (k - a)


def onerilen_on_pay(yayinci):
    """→ {isaret_sayisi, esik, onerilen_sn (esik altındaysa None), medyan_fark_sn (işaret yoksa 0.0)}.
    Öneri = yuvarla(P80(fark_sn) + 5), 10-60 sn arası. Otomatik uygulanmaz."""
    esik = int(ayarlar.oku()["isaret_esigi"])
    fark = [float(r["fark_sn"]) for r in an_isaretleri(yayinci=yayinci)]
    onerilen = None
    if fark and len(fark) >= esik:
        onerilen = int(min(60, max(10, round(_yuzdelik(fark, 0.8) + 5))))
    return {"isaret_sayisi": len(fark), "esik": esik, "onerilen_sn": onerilen,
            "medyan_fark_sn": round(_yuzdelik(fark, 0.5), 2) if fark else 0.0}
