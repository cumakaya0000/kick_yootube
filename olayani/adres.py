"""Webhook adres onayı ve doğrulama durumu (arayüzdeki "Güncelledim" akışı). Ağ kullanmaz, sadece diskten okur.

data/durum/adres_onay.json:
  {"adres": <kullanıcının Kick'e girdiğini onayladığı webhook adresi>, "onay_zamani": ts,
   "dogrulama": {"durum", "mesaj", "baslangic", "bitis"}}
Doğrulama durumları: dogrulaniyor | dogrulandi | dogrulanamiyor (canlı yayıncı yok / dinleyici kapalı) | mesaj_gelmedi
"""
import time

from . import durum as dr
from . import tunel_servisi as ts

DOSYA = dr.DURUM_KLASORU / "adres_onay.json"
ZAMAN_ASIMI_SN = 180


def _oku():
    d = dr.json_oku(DOSYA)
    return d if isinstance(d, dict) else {}


def mevcut_adres():
    """Şu anki webhook adresi: tünel tutucudan, yoksa son bilinen (tutucu durum dosyası / dinleyici durumu)."""
    t = ts.durum_oku() or {}
    if t.get("acik") and t.get("webhook_url"):
        return t["webhook_url"]
    return None


def son_bilinen_adres():
    t = ts.durum_oku() or {}
    if t.get("webhook_url"):
        return t["webhook_url"]
    d = dr.json_oku(dr.DURUM_DOSYASI)
    return d.get("webhook_url") if isinstance(d, dict) else None


def onayla(adres=None, simdi=None):
    """Kullanıcı adresi Kick'e girdi. adres verilmezse şu anki adres onaylanır. Doğrulama 'dogrulaniyor' başlar."""
    adres = adres or mevcut_adres() or son_bilinen_adres()
    if not adres:
        return None
    simdi = simdi or time.time()
    kayit = {"adres": adres, "onay_zamani": simdi,
             "dogrulama": {"durum": "dogrulaniyor", "mesaj": "İlk mesaj bekleniyor...", "baslangic": simdi, "bitis": None}}
    dr.atomik_yaz(DOSYA, kayit)
    return kayit


def degerlendir(dinleyici_calisiyor, canli_var, son_mesaj_zamani, dinleyici_baslangic=None, simdi=None):
    """Doğrulama durumunu hesaplar, değiştiyse dosyaya yazar. Dönüş: dogrulama sözlüğü ya da None (onay yok)."""
    k = _oku()
    if not k.get("adres"):
        return None
    simdi = simdi or time.time()
    dg = dict(k.get("dogrulama") or {})
    if dg.get("durum") == "dogrulandi":
        return dg
    onay = k.get("onay_zamani") or 0
    if son_mesaj_zamani and son_mesaj_zamani > onay:
        yeni = {"durum": "dogrulandi", "mesaj": "Adres doğrulandı: mesajlar geliyor.", "baslangic": dg.get("baslangic", onay),
                "bitis": simdi}
    elif not dinleyici_calisiyor:
        yeni = {"durum": "dogrulanamiyor", "mesaj": "Doğrulanamıyor: dinleyici kapalı. Dinleyiciyi başlat.",
                "baslangic": onay, "bitis": None}
    elif not canli_var:
        yeni = {"durum": "dogrulanamiyor", "mesaj": "Doğrulanamıyor: canlı yayıncı yok.", "baslangic": onay, "bitis": None}
    else:
        bas = max(onay, dinleyici_baslangic or 0)
        if simdi - bas > ZAMAN_ASIMI_SN:
            yeni = {"durum": "mesaj_gelmedi", "mesaj": "Mesaj gelmedi — adresi kontrol et.", "baslangic": onay,
                    "bitis": simdi}
        else:
            yeni = {"durum": "dogrulaniyor", "mesaj": "İlk mesaj bekleniyor...", "baslangic": onay, "bitis": None}
    if yeni["durum"] != dg.get("durum") or yeni["mesaj"] != dg.get("mesaj"):
        k["dogrulama"] = yeni
        try:
            dr.atomik_yaz(DOSYA, k)
        except OSError:
            pass
    return yeni


def ozet(dinleyici_calisiyor=False, canli_var=False, son_mesaj_zamani=None, dinleyici_baslangic=None):
    """Arayüz bandı için sözlük: mevcut, onayli, degisti, onay_zamani, dogrulama{durum,mesaj}."""
    mevcut = mevcut_adres() or son_bilinen_adres()
    k = _oku()
    onayli = k.get("adres")
    dg = degerlendir(dinleyici_calisiyor, canli_var, son_mesaj_zamani, dinleyici_baslangic)
    t = ts.durum_oku() or {}
    return {"mevcut": mevcut, "onayli": onayli, "onay_zamani": k.get("onay_zamani"),
            # onay yoksa da (ilk kurulum) kullanıcının adresi girmesi gerekir → bant açık
            "degisti": bool(mevcut and mevcut != onayli), "onaylandi_mi": bool(onayli),
            "adres_degisti_zamani": t.get("adres_degisti_zamani"),
            "dogrulama": dg}
