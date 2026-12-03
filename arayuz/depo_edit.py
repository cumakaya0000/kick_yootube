"""Oto Edit ekranları için ince servis katmanı (Qt'siz iş fonksiyonları). Arayüz yalnız bu modülü kullanır; ağ/diske dokunanlar
iş parçacığında (`depo_f2.arka`) çağrılır. Servis modülleri (edit_kuyrugu, hazir, hesaplar, yayin_metni, uretim.yorum_havuz, medya.yagmur)
TEMBEL içe aktarılır: modül yoksa `EditHatasi` (sade Türkçe) fırlar, arayüz kırılmaz. Sözleşme: docs/oto_edit_v2.md.
Taklit modu: OLAYANI_EDIT_TAKLIT=1 → bellekte sahte veri (dosya yazmaz, ağa gitmez)."""
from __future__ import annotations

import os
import random
import time
from pathlib import Path

from arayuz import depo_f2 as D

YORUM_MODLARI = [("yok", "Boş bırak"), ("yagmur", "Yağmur"), ("secim", "Ben seçeceğim"), ("sirali", "Alt alta")]
YORUM_ACIKLAMA = {"yok": "Son alanda yorum olmaz; tepki anı tekrar eder.",
                  "yagmur": "En çok yazılan ve en komik yorumlar ekrana rastgele düşer.",
                  "secim": "Hangi yorumların çıkacağını sen seçersin.",
                  "sirali": "Yorumlar eski usul alt alta gelir."}
BASTA = [("1 sn", [1.0, 1.0]), ("1-2 sn", [1.0, 2.0]), ("2 sn", [2.0, 2.0])]
SON_ALAN = [("Yok", 0.0), ("2 sn", 2.0), ("2,5 sn", 2.5), ("3 sn", 3.0), ("4 sn", 4.0)]
VARSAYILAN = {"basta": "1-2 sn", "altyazi": True, "zoom": True, "bosluk": True, "son_alan": 2.5, "yorum": "yagmur", "tak": True}


class EditHatasi(Exception):
    def __init__(self, mesaj):
        super().__init__(mesaj)
        self.mesaj = mesaj


def hata_metni(e) -> str:
    if isinstance(e, EditHatasi):
        return e.mesaj
    return D.hata_metni(e)


def taklit_mi() -> bool:
    return os.environ.get("OLAYANI_EDIT_TAKLIT", "").strip().lower() in ("1", "true", "evet", "yes")


def _mod(ad):
    """Servis modülünü tembel yükler; yoksa anlaşılır hata."""
    import importlib
    try:
        return importlib.import_module(ad)
    except Exception:       # noqa
        raise EditHatasi("Bu özellik bu sürümde henüz hazır değil. Programı güncelleyince çalışır.")


def ayar_kur(sec: dict) -> dict:
    """Ekrandaki seçimlerden servise giden `oto_edit` ayarı."""
    s = {**VARSAYILAN, **(sec or {})}
    mod = {"secim": "yagmur"}.get(s["yorum"], s["yorum"])          # seçimde mod yine yağmur; hangi yorumların çıkacağı yorum_secimi.json'dadır
    return {"altyazi": {"aktif": bool(s["altyazi"])}, "zoom": {"aktif": bool(s["zoom"])}, "bosluk": {"aktif": bool(s["bosluk"])},
            "kanca_sn": dict(BASTA).get(s["basta"], [1.0, 2.0]), "son_alan_sn": float(s["son_alan"]),
            "yorum": {"aktif": mod != "yok", "mod": mod, "ses": bool(s["tak"]) and mod != "yok", "dolsun": True, "secili": s["yorum"] == "secim"}}


def varsayilanlar() -> dict:
    """Ayarlar → Oto edit (config oto_edit:) ile birleşik varsayılanlar."""
    v = dict(VARSAYILAN)
    try:
        from arayuz import depo_youtube as Y
        c = Y.config_oku("oto_edit") or {}
        for k in ("altyazi", "zoom", "bosluk"):
            if k in c:
                v[k] = bool(c[k])
        if c.get("kanca") in dict(BASTA):
            v["basta"] = c["kanca"]
        if c.get("son_alan_sn") is not None:
            v["son_alan"] = float(c["son_alan_sn"])
        y = c.get("yorum")
        if isinstance(y, dict) and y.get("mod") in dict(YORUM_MODLARI):
            v["yorum"] = y["mod"]
    except Exception:       # noqa
        pass
    return v


# ============================================================== TAKLİT VERİSİ (bellekte)
_T = {"olaylar": None, "isler": [], "hazir": [], "metin": {}, "hesap": {}, "secim": {}, "t0": 0.0}
_YAYINCILAR = ["rraenee", "elraenn", "burakoyunda", "pintipanda"]
_YORUM_METIN = ["oha", "OHAAAA", "sjsjsjs", "KEKW", "bu ne la", "abi nasıl yaptı", "😂😂😂", "yok artık", "sustum", "ağlıyorum", "kesin kurgu", "ahahah",
                "çok iyiydi", "bir daha izle", "efsane", "gerçek mi bu", "yayıncı kaçtı", "klavye mi bu", "asdfghj", "tebrikler"]
_NICK = ["kerem23", "ayse_x", "mehmet06", "gamer_tr", "sevgi99", "yildiz", "bora1", "nisan_k"]


def _taklit_olaylar():
    if _T["olaylar"] is None:
        r = random.Random(7)
        _T["olaylar"] = [{"klasor": f"/taklit/olay/{i:03d}", "tarih": "2026-12-03", "no": i, "yayinci": _YAYINCILAR[i % 4], "saat": f"{(21 - i) % 24:02d}:{(10 * i) % 60:02d}:12",
                          "puan": 92 - i * 7 + r.randint(0, 4), "videoluk": 80 - i * 6, "etiket": "", "edit": False, "hazir": False, "kapak": "", "sure_sn": 28.0 + i}
                         for i in range(1, 8)]
    return _T["olaylar"]


def _taklit_isler_ilerlet():
    simdi = time.time()
    for i in _T["isler"]:
        if i["durum"] in ("tamam", "hata", "iptal"):
            continue
        gecen = simdi - i["_t"]
        if gecen < 0:
            continue
        i["durum"] = "calisiyor"
        i["yuzde"] = min(100, int(gecen / 5 * 100))
        i["adim"] = "yorum" if gecen < 1.5 else ("oto_edit" if gecen < 4 else "hazir")
        if gecen >= 5:
            i["durum"], i["yuzde"] = "tamam", 100
            o = next((o for o in _taklit_olaylar() if o["klasor"] == i["klasor"]), None)
            if o:
                o["edit"] = o["hazir"] = True
                ad = f"{o['tarih']}_{o['no']:03d}_{o['yayinci']}"
                if not any(h["ad"] == ad for h in _T["hazir"]):
                    m = _T["metin"].get(o["klasor"], {})
                    _T["hazir"].insert(0, {"ad": ad, "yol": f"/taklit/hazir/{ad}", "video": "", "kapak": "", "yayinci": o["yayinci"], "sure_sn": 27.5,
                                           "baslik": m.get("baslik") or f"{o['yayinci']} yayında bunu yaptı!", "aciklama": m.get("aciklama") or "",
                                           "boyut": 18_000_000, "olay_klasoru": o["klasor"], "yuklendi": False, "zaman": simdi, "guncel": True})
    # sırayla: yalnız biri çalışır
    calisan = [i for i in _T["isler"] if i["durum"] == "calisiyor"]
    if not calisan:
        sira = [i for i in _T["isler"] if i["durum"] == "bekliyor"]
        if sira:
            sira[0]["_t"] = simdi


# ============================================================== kuyruk / olaylar
def olaylar(gun_sayisi=3) -> list:
    if taklit_mi():
        return [dict(o) for o in _taklit_olaylar()]
    return _mod("olayani.edit_kuyrugu").olaylar_listesi(gun_sayisi)


def kuyruk_durum() -> dict:
    if taklit_mi():
        _taklit_isler_ilerlet()
        isler = [{k: v for k, v in i.items() if not k.startswith("_")} for i in _T["isler"]]
        return {"calisiyor": any(i["durum"] == "calisiyor" for i in isler), "isler": isler}
    return _mod("olayani.edit_kuyrugu").durum()


def ekle(klasorler, sec: dict, metin=True):
    ayar = ayar_kur(sec)
    if taklit_mi():
        simdi = time.time()
        for k in klasorler:
            if not any(i["klasor"] == k and i["durum"] in ("bekliyor", "calisiyor") for i in _T["isler"]):
                _T["isler"].append({"klasor": k, "durum": "bekliyor", "adim": "", "yuzde": 0, "hata": "", "_t": simdi + 9999})
        _taklit_isler_ilerlet()
        return True
    return _mod("olayani.edit_kuyrugu").ekle(list(klasorler), ayar=ayar, metin=metin)


def iptal(klasor):
    if taklit_mi():
        for i in _T["isler"]:
            if i["klasor"] == klasor and i["durum"] in ("bekliyor", "calisiyor"):
                i["durum"] = "iptal"
        return True
    return _mod("olayani.edit_kuyrugu").iptal(klasor)


def iptal_hepsi():
    if taklit_mi():
        for i in _T["isler"]:
            if i["durum"] in ("bekliyor", "calisiyor"):
                i["durum"] = "iptal"
        return True
    return _mod("olayani.edit_kuyrugu").iptal_hepsi()


def kuyruk_temizle():
    if taklit_mi():
        _T["isler"] = [i for i in _T["isler"] if i["durum"] in ("bekliyor", "calisiyor")]
        return True
    return _mod("olayani.edit_kuyrugu").temizle()


# ============================================================== yorumlar
def _taklit_havuz(klasor):
    r = random.Random(sum(map(ord, klasor)))
    hepsi = []
    for n in range(60):
        m = _YORUM_METIN[n % len(_YORUM_METIN)] + ("" if n < len(_YORUM_METIN) else f" {n}")
        hepsi.append({"id": f"y{n:03d}", "nick": r.choice(_NICK), "renk": r.choice(["#FF6B8A", "#4DA3FF", "#53FC18", "#FFD166", "#C792EA"]), "metin": m,
                      "saat": f"21:{r.randint(10, 59)}:{r.randint(10, 59)}", "sayi": max(1, 40 - n + r.randint(0, 3)), "komik": r.random() < .3,
                      "neden": "çok yazıldı" if n < 12 else ("komik" if n % 3 == 0 else "")})
    onerilen = [y for y in hepsi if y["sayi"] >= 20 or y["komik"]][:40]
    return {"onerilen": onerilen, "hepsi": hepsi}


def havuz(klasor) -> dict:
    if taklit_mi():
        return _taklit_havuz(klasor)
    return _mod("olayani.uretim.yorum_havuz").havuz(klasor)


def otomatik_sec(klasor, adet=16, tohum=None) -> list:
    if taklit_mi():
        h = _taklit_havuz(klasor)["onerilen"]
        r = random.Random(tohum if tohum is not None else None)
        return [y["id"] for y in r.sample(h, min(adet, len(h)))]
    return _mod("olayani.uretim.yorum_havuz").otomatik_sec(klasor, adet, tohum)


def secim_oku(klasor) -> dict:
    if taklit_mi():
        return dict(_T["secim"].get(klasor) or {"mod": "yagmur", "idler": [], "tohum": None})
    try:
        s = dict(_mod("olayani.uretim.yorum_havuz").secim_oku(klasor) or {"mod": "yagmur", "idler": [], "tohum": None})
        s["mod"] = {"elle": "secim"}.get(s["mod"], s["mod"])          # serviste "elle", ekranda "secim"
        return s
    except EditHatasi:
        return {"mod": "yagmur", "idler": [], "tohum": None}


def secim_yaz(klasor, **alan):
    if taklit_mi():
        _T["secim"].setdefault(klasor, {"mod": "yagmur", "idler": [], "tohum": None}).update(alan)
        return True
    if alan.get("mod") == "secim":
        alan["mod"] = "elle"
    return _mod("olayani.uretim.yorum_havuz").secim_yaz(klasor, **alan)


def gercek_onizleme(klasor, idler, tohum):
    """Videodaki gibi dolu ekran önizlemesi (PNG yolu) ya da None (taklit/servis yok → arayüz kendi çizimini kullanır)."""
    if taklit_mi():
        return None
    try:
        hv = _mod("olayani.uretim.yorum_havuz")
        yg = _mod("olayani.medya.yagmur")
        pngler = hv.gorseller(klasor, list(idler))
        hedef = Path(klasor) / "yorum_onizleme.png"          # yorumlar/ içine konmaz: oradaki her PNG yorum sayılır
        yg.onizleme(pngler, str(hedef), tohum)
        return str(hedef) if hedef.is_file() else None
    except Exception:       # noqa
        return None


# ============================================================== hesaplar / metin
def hesaplar_al(slug) -> list:
    if taklit_mi():
        if slug not in _T["hesap"]:
            _T["hesap"][slug] = [{"tur": "YouTube", "ad": slug, "url": f"https://youtube.com/@{slug}", "kaynak": "baslangic", "acik": True},
                                 {"tur": "Kick", "ad": slug, "url": f"https://kick.com/{slug}", "kaynak": "kick", "acik": True},
                                 {"tur": "Instagram", "ad": slug, "url": f"https://instagram.com/{slug}", "kaynak": "elle", "acik": True},
                                 {"tur": "TikTok", "ad": slug, "url": "", "kaynak": "baslangic", "acik": False},
                                 {"tur": "X", "ad": slug, "url": f"https://x.com/{slug}", "kaynak": "kick", "acik": False}]
        return [dict(h) for h in _T["hesap"][slug]]
    return _mod("olayani.hesaplar").al(slug)


def hesaplar_kaydet(slug, liste):
    if taklit_mi():
        _T["hesap"][slug] = [dict(h) for h in liste]
        return True
    return _mod("olayani.hesaplar").kaydet(slug, liste)


def hesaplar_tara(slug) -> list:
    if taklit_mi():
        return hesaplar_al(slug)
    h = _mod("olayani.hesaplar")
    h.tara(slug)
    return h.al(slug)


def tesekkur_basligi(slug) -> str:
    try:
        if taklit_mi():
            return f"Teşekkürler {slug}!"
        ilk = (_mod("olayani.hesaplar").tesekkur_metni(slug) or "").splitlines()
        if ilk and ilk[0].strip():
            return ilk[0].strip()
    except Exception:       # noqa
        pass
    return f"Teşekkürler {slug}!"


def tesekkur_olustur(slug, hesaplar) -> str:
    """Tikli hesaplardan 'Teşekkürler <Ad>!' + satır satır linkler (yerel; kaydedilmeden önizleme için)."""
    satir = [f"{h['tur']}: {h['url']}" for h in hesaplar if h.get("acik") and h.get("url")]
    return "\n".join([tesekkur_basligi(slug)] + satir) if satir else ""


def metin_oku(klasor) -> dict:
    if taklit_mi():
        return dict(_T["metin"].get(klasor) or {"baslik": "", "aciklama": "", "tesekkur": "", "kaynak": "", "elle_duzenlendi": False})
    try:
        return _mod("olayani.yayin_metni").oku(klasor) or {}
    except EditHatasi:
        return {}


def metin_yaz(klasor, **alan):
    if taklit_mi():
        _T["metin"].setdefault(klasor, {"baslik": "", "aciklama": "", "tesekkur": "", "kaynak": "elle", "elle_duzenlendi": True}).update(alan)
        return True
    return _mod("olayani.yayin_metni").yaz(klasor, **alan)


def metin_uret(klasor, not_metni="", uzerine_yaz=False) -> dict:
    if taklit_mi():
        time.sleep(0.4)
        o = next((o for o in _taklit_olaylar() if o["klasor"] == klasor), {"yayinci": "yayıncı"})
        m = {"baslik": f"{o['yayinci']} bunu görünce tepkisi tuttu!", "aciklama": "Chat bir anda patladı. (Örnek yapay zekâ metni.)", "kaynak": "llm"}
        _T["metin"].setdefault(klasor, {"tesekkur": "", "elle_duzenlendi": False}).update(m)
        return dict(_T["metin"][klasor])
    return _mod("olayani.yayin_metni").uret(klasor, not_metni=not_metni, uzerine_yaz=uzerine_yaz)


# ============================================================== hazır klasörü
def hazir_liste() -> list:
    if taklit_mi():
        _taklit_isler_ilerlet()
        return [dict(h) for h in _T["hazir"]]
    return _mod("olayani.hazir").liste()


def hazir_metin_guncelle(ad, baslik, aciklama):
    if taklit_mi():
        for h in _T["hazir"]:
            if h["ad"] == ad:
                h["baslik"], h["aciklama"] = baslik, aciklama
        return True
    return _mod("olayani.hazir").metin_guncelle(ad, baslik, aciklama)


def hazir_yuklendi(ad, deger):
    if taklit_mi():
        for h in _T["hazir"]:
            if h["ad"] == ad:
                h["yuklendi"] = bool(deger)
        return True
    return _mod("olayani.hazir").yuklendi(ad, bool(deger))


def hazir_kaldir(ad):
    if taklit_mi():
        _T["hazir"] = [h for h in _T["hazir"] if h["ad"] != ad]
        return True
    return _mod("olayani.hazir").kaldir(ad)


def taklit_sifirla():
    """Testler için: taklit durumunu başa alır."""
    _T.update({"olaylar": None, "isler": [], "hazir": [], "metin": {}, "hesap": {}, "secim": {}})
