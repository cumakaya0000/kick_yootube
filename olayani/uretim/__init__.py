"""Olay klasörünü doldurma (Faz 3 bildirim/yönerge + Faz 4 rapor kısmı).

Giriş noktaları:
  olay_klasorunu_doldur(klasor) -> dict       chat_tam.pdf, en_cok_yazilanlar.pdf, yorumlar/*.png, kesit_bekliyor.txt, uretim_durumu.json
  yorumlari_yeniden_sec(klasor) -> list[Path] yorum görsellerini yeniden (farklı) seçer
İstisna fırlatmaz; hatalar dönen dict'te ve logs/uretim.log'da.
"""
import json
import os
import shutil
import time
import traceback
from datetime import datetime
from pathlib import Path

from .. import saglam
from ..kick_api import KOK
from ..tespit import sure_yaz
from . import bekliyor, gorsel, grup, hassas, pdf, veri

LOG = KOK / "logs" / "uretim.log"
DURUM = "uretim_durumu.json"


def _log(s):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {s}\n")
    except OSError:
        pass


def _simdi():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _atomik_yaz(yol, yazici):
    gecici = saglam.gecici_ad(yol)
    yazici(gecici)
    os.replace(gecici, yol)


def _durum_oku(klasor):
    try:
        return json.loads((klasor / DURUM).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _durum_yaz(klasor, d):
    d["guncelleme"] = _simdi()
    _atomik_yaz(klasor / DURUM, lambda p: p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8"))


def _kayit(durum, yol=None, hata=None):
    return {"durum": durum, "yol": str(yol) if yol else None, "hata": hata, "zaman": _simdi()}


def nick_maske_acik():
    """config.yaml 'gorsel.nick_maske' (yoksa True = maskeli)."""
    return bool(veri.ayar("gorsel", "nick_maske", True))


def _baslik_bilgisi(meta, once, sonra, bas, bit, n, an):
    return {"yayinci": meta["yayinci"], "no": meta.get("sira_no", 0),
            "saat": datetime.fromisoformat(meta["kick_saati"]).strftime("%Y-%m-%d %H:%M:%S"),
            "guc": meta.get("guc_puani") or 0,
            "vod": sure_yaz(meta["vod_sn"]) if meta.get("vod_sn") is not None else "bilinmiyor",
            "pencere": f"-{once} sn / +{sonra} sn", "mesaj_sayisi": n, "an": an, "bas": bas, "bit": bit}


def _isaretle(mesajlar):
    for m in mesajlar:
        ham = " ".join(p for k, p in veri.parcala(m["icerik"]) if k == "m")
        m["isaret"] = hassas.isaretler(ham) if ham.strip() else []


def _yorumlari_uret(klasor, gruplar, durum):
    maske = nick_maske_acik()
    ydir = klasor / "yorumlar"
    ydir.mkdir(exist_ok=True)
    for eski in ydir.glob("*.png"):
        eski.unlink()
    secim = grup.yorum_sec(gruplar)
    kayitlar, yollar = [], []
    for i, (g, m) in enumerate(secim, 1):
        goster = grup.nick_maskele(m["nick"]) if maske else m["nick"]
        im = gorsel.render(dict(m, icerik=grup.mesaj_maskele(m["icerik"], maske)), goster)
        yol = ydir / f"{i:02d}.png"
        im.save(yol)
        yollar.append(yol)
        kayitlar.append({"dosya": yol.name, "mesaj": m["icerik"], "nick": m["nick"], "gorunen_nick": goster,
                         "nick_maskeli": maske, "grup": g["etiket"], "grup_adedi": g["adet"], "saat": m["saat"]})
    durum["yorumlar"] = kayitlar
    return yollar


def _hazirla(klasor):
    klasor = Path(klasor)
    meta = veri.meta_oku(klasor)
    bas, bit, once, sonra, an = veri.pencere(meta)
    mesajlar = veri.pencere_mesajlari(meta["yayinci"], bas, bit)
    _isaretle(mesajlar)
    return klasor, meta, bas, bit, once, sonra, mesajlar, an


def olay_klasorunu_doldur(klasor):
    t0 = time.time()
    klasor = Path(klasor)
    sonuc = {"klasor": str(klasor), "ciktilar": {}, "hata": None, "sure_sn": 0.0}
    try:
        klasor, meta, bas, bit, once, sonra, mesajlar, an = _hazirla(klasor)
    except Exception as ex:  # meta yok/bozuk, chat kaydı okunamadı
        sonuc["hata"] = f"{type(ex).__name__}: {ex}"
        _log(f"{klasor}: hazırlık hatası\n{traceback.format_exc()}")
        sonuc["sure_sn"] = round(time.time() - t0, 2)
        return sonuc
    durum = _durum_oku(klasor)
    durum["surum"] = 1
    durum["pencere"] = {"baslangic": datetime.fromtimestamp(bas).astimezone().isoformat(timespec="seconds"),
                        "bitis": datetime.fromtimestamp(bit).astimezone().isoformat(timespec="seconds"),
                        "once_sn": once, "sonra_sn": sonra, "mesaj_sayisi": len(mesajlar),
                        "hassas_mesaj_sayisi": sum(1 for m in mesajlar if m["isaret"])}
    cikti = durum.setdefault("ciktilar", {})
    b = _baslik_bilgisi(meta, once, sonra, bas, bit, len(mesajlar), an)
    gruplar = grup.gruplari_kur(mesajlar)
    b["_mesajlar"] = mesajlar

    def adim(ad, fonk):
        t = time.time()
        try:
            yol = fonk()
            cikti[ad] = _kayit("tamam", yol)
            cikti[ad]["sure_sn"] = round(time.time() - t, 2)
        except Exception as ex:
            cikti[ad] = _kayit("hata", None, f"{type(ex).__name__}: {ex}")
            _log(f"{klasor.name}: {ad} hatası\n{traceback.format_exc()}")

    def pdf_tam():
        _atomik_yaz(klasor / "chat_tam.pdf", lambda p: pdf.chat_tam(b, mesajlar, p))
        return klasor / "chat_tam.pdf"

    def pdf_en_cok():
        _atomik_yaz(klasor / "en_cok_yazilanlar.pdf", lambda p: pdf.en_cok(b, gruplar, p))
        return klasor / "en_cok_yazilanlar.pdf"

    def yorumlar():
        var = sorted((klasor / "yorumlar").glob("*.png")) if (klasor / "yorumlar").is_dir() else []
        if var and durum.get("yorumlar"):
            return klasor / "yorumlar"  # mevcut seçim korunur
        if not mesajlar:
            raise RuntimeError("pencerede mesaj yok")
        _yorumlari_uret(klasor, gruplar, durum)
        return klasor / "yorumlar"

    adim("chat_tam.pdf", pdf_tam)
    adim("en_cok_yazilanlar.pdf", pdf_en_cok)
    adim("yorumlar", yorumlar)
    adim("kesit_bekliyor.txt", lambda: (bekliyor.yaz(klasor, meta, once, sonra), klasor / "kesit_bekliyor.txt")[1])
    sonuc["sure_sn"] = round(time.time() - t0, 2)
    durum["sure_sn"] = sonuc["sure_sn"]
    try:
        _durum_yaz(klasor, durum)
    except OSError as ex:
        sonuc["hata"] = f"uretim_durumu.json yazılamadı: {ex}"
    sonuc["ciktilar"] = cikti
    sonuc["yorumlar"] = durum.get("yorumlar", [])
    _log(f"{klasor.name}: {len(mesajlar)} mesaj, {sonuc['sure_sn']} sn, " +
         ", ".join(f"{k}={v['durum']}" for k, v in cikti.items()))
    return sonuc


def yorumlari_yeniden_sec(klasor):
    """Yorum görsellerini yeniden (farklı) seç. Dönüş: yeni PNG yolları (hata olursa [])."""
    try:
        klasor, meta, bas, bit, once, sonra, mesajlar, an = _hazirla(klasor)
        durum = _durum_oku(klasor)
        durum.setdefault("ciktilar", {})
        yollar = _yorumlari_uret(klasor, grup.gruplari_kur(mesajlar), durum)
        durum["ciktilar"]["yorumlar"] = _kayit("tamam", klasor / "yorumlar")
        _durum_yaz(klasor, durum)
        return yollar
    except Exception:
        _log(f"{klasor}: yorumları yeniden seçme hatası\n{traceback.format_exc()}")
        return []
