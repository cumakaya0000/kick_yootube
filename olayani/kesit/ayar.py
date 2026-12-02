"""config.yaml → kesit: bölümü (okuma + ruamel ile yorum koruyarak yazma + doğrulama)."""
import os

import yaml

from ..kick_api import KOK
from .yayin_puani import VARSAYILAN_AGIRLIKLAR

CONFIG = KOK / "config.yaml"
VARSAYILAN = {"acik": True, "yayincilar": {}, "on_pay_sn": 25, "son_pay_sn": 5, "min_sure_sn": 20, "max_sure_sn": 45,
              "genis_on_sn": 60, "genis_son_sn": 30, "isaret_esigi": 20, "kalite": "en_yuksek", "saatlik_sinir": 20,
              "hiz_siniri_kbps": 0, "izleyici_klipleri": True, "baslama_gecikmesi_sn": 10, "gunluk_sinir_mb": 3000,
              "hedef_sure_sn": 30, "mantikli_sinirlar": True, "whisper_sinirlar": True,
              "yayin_puani_agirlik": VARSAYILAN_AGIRLIKLAR.copy(), "yayin_a_esik": 75, "yayin_b_esik": 52,
              "kanca_yazisi": False}
# Eski (2026-11-23) ad -> yeni ad. Eski config.yaml okunabilir kalır; kesit_sonra_sn / genis_sonra_sn'nin anlamı değiştiği
# için yalnız genis_sonra_sn taşınır (kesit_sonra_sn sabit bitişti, artık yok → yok sayılır).
ESKI_AD = {"kesit_once_sn": "on_pay_sn", "genis_once_sn": "genis_on_sn", "genis_sonra_sn": "genis_son_sn"}
ESKI_YOK_SAY = ("kesit_sonra_sn",)


def eski_adlari_cevir(alan):
    """{eski_ad: değer, ...} → yeni adlarla (yeni ad de verilmişse yeni kazanır; eski kesit_sonra_sn atılır)."""
    c = {k: v for k, v in alan.items() if k not in ESKI_AD and k not in ESKI_YOK_SAY}
    for eski, yeni in ESKI_AD.items():
        if eski in alan and yeni not in alan:
            c[yeni] = alan[eski]
    return c


def _ham():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except OSError:
        return {}


def oku():
    c = _ham()
    a = {**VARSAYILAN, **{k: v for k, v in eski_adlari_cevir(c.get("kesit") or {}).items() if k in VARSAYILAN}}
    yc = dict(a.get("yayincilar") or {})
    for ad in c.get("yayincilar") or []:
        yc.setdefault(str(ad).lower(), True)
    a["yayincilar"] = {str(k): bool(v) for k, v in yc.items()}
    return a


def bildirim_acik():
    return bool(((_ham().get("bildirim") or {}).get("kesit_hazir", True)))


def dogrula(a):
    a = eski_adlari_cevir(a)
    h = {}

    def say(alan, mn, mx, ad):
        v = a.get(alan)
        if v is None:
            return
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not mn <= v <= mx:
            h[alan] = f"{ad} {mn} ile {mx} arasında bir sayı olmalı."
    say("on_pay_sn", 5, 120, "Başlangıç payı (sn)")
    say("son_pay_sn", 0, 30, "Bitiş payı (sn)")
    say("min_sure_sn", 5, 60, "En kısa süre (sn)")
    say("max_sure_sn", 10, 120, "En uzun süre (sn)")
    say("genis_on_sn", 5, 180, "Geniş kesit öncesi (sn)")
    say("genis_son_sn", 3, 120, "Geniş kesit sonrası (sn)")
    say("isaret_esigi", 1, 1000, "İşaret eşiği")
    say("saatlik_sinir", 1, 120, "Saatlik sınır")
    say("hiz_siniri_kbps", 0, 100000, "Hız sınırı (KB/s)")
    say("baslama_gecikmesi_sn", 0, 120, "Başlama gecikmesi (sn)")
    say("gunluk_sinir_mb", 100, 1000000, "Günlük indirme sınırı (MB)")
    say("hedef_sure_sn", 15, 40, "Hedef kesit süresi (sn)")
    say("yayin_a_esik", 0, 100, "Yayın A sınıfı eşiği")
    say("yayin_b_esik", 0, 100, "Yayın B sınıfı eşiği")
    if "yayin_a_esik" not in h and "yayin_b_esik" not in h and a.get("yayin_a_esik", 75) < a.get("yayin_b_esik", 52):
        h["yayin_a_esik"] = "A sınıfı eşiği, B sınıfı eşiğinden düşük olamaz."
    if "kalite" in a and a["kalite"] not in ("en_yuksek", "1080", "720", "480"):
        h["kalite"] = "Kalite en yüksek, 1080, 720 ya da 480 olmalı."
    for alan in ("acik", "izleyici_klipleri", "mantikli_sinirlar", "whisper_sinirlar", "kanca_yazisi"):
        if alan in a and not isinstance(a[alan], bool):
            h[alan] = "Açık ya da kapalı olmalı."
    if "yayincilar" in a:
        y = a["yayincilar"]
        if not isinstance(y, dict) or any(not isinstance(v, bool) for v in y.values()):
            h["yayincilar"] = "Yayıncı listesi {ad: açık/kapalı} olmalı."
    if "yayin_puani_agirlik" in a:
        w = a["yayin_puani_agirlik"]
        if not isinstance(w, dict) or any(k not in VARSAYILAN_AGIRLIKLAR or isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 for k, v in w.items()):
            h["yayin_puani_agirlik"] = "Yayın puanı ağırlıkları bilinen alanlar için sıfır veya pozitif sayı olmalı."
    tam = {**oku(), **{k: v for k, v in a.items() if k in VARSAYILAN}}

    def hata(alan, ileti):
        if alan not in h:
            h[alan] = ileti

    def temiz(*alanlar):     # tür/aralık hatası olan alanlar çapraz kurala girmez
        return all(x not in h for x in alanlar)
    if temiz("min_sure_sn", "max_sure_sn") and tam["min_sure_sn"] > tam["max_sure_sn"]:
        hata("min_sure_sn", "En kısa süre, en uzun süreden büyük olamaz.")
    if temiz("on_pay_sn", "son_pay_sn", "max_sure_sn") and tam["max_sure_sn"] < tam["on_pay_sn"] + tam["son_pay_sn"]:
        hata("max_sure_sn", "En uzun süre, başlangıç payı + bitiş payından kısa olamaz.")
    if temiz("genis_on_sn", "on_pay_sn") and tam["genis_on_sn"] < tam["on_pay_sn"]:
        hata("genis_on_sn", "Geniş kesit öncesi, kesit başlangıç payından kısa olamaz.")
    if temiz("genis_on_sn", "genis_son_sn", "max_sure_sn") and tam["genis_on_sn"] + tam["genis_son_sn"] < tam["max_sure_sn"]:
        hata("genis_son_sn", "Geniş kesit, en uzun kesitten kısa olamaz.")
    return h


def kaydet(**alan):
    from ruamel.yaml import YAML
    alan = eski_adlari_cevir(alan)
    h = dogrula(alan)
    if h:
        from ..servis import AyarHatasi
        raise AyarHatasi("Kesit ayarları geçersiz: " + "; ".join(h.values()), h)
    y = YAML(typ="rt")
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=2, sequence=4, offset=2)
    with open(CONFIG, encoding="utf-8") as f:
        veri = y.load(f)
    if "kesit" not in veri or veri["kesit"] is None:
        veri["kesit"] = {}
    for k, v in alan.items():
        if k in VARSAYILAN:
            veri["kesit"][k] = v
    gecici = CONFIG.with_name(CONFIG.name + ".tmp")
    with open(gecici, "w", encoding="utf-8") as f:
        y.dump(veri, f)
    os.replace(gecici, CONFIG)
    return oku()
