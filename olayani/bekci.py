"""Dinleyici bekçisi: program açılınca dinlemeyi başlatır, dinleme İSTENİYORKEN ölen dinleyiciyi yeniden başlatır.
Kullanıcı durdurduysa / "Tamamen kapat" dediyse (servis.durdur → istek=False) hiçbir şeyi kendiliğinden AÇMAZ.
Dinleyici açıkken tüneli ve kesit motorunu zaten kendisi denetler (dinle.tunel_izle / kesit_izle).
Komut satırı (hafif tepsi): python -m olayani.bekci acilis|tik"""
import sys
import time

from . import durum as dr

ISTEK = dr.DURUM_KLASORU / "dinleme_istegi.json"
DURUM = dr.DURUM_KLASORU / "bekci.json"
ILK_BEKLEME_SN, AZAMI_BEKLEME_SN = 60, 600


def istek_yaz(istek: bool):
    try:
        dr.DURUM_KLASORU.mkdir(parents=True, exist_ok=True)
        dr.atomik_yaz(ISTEK, {"istek": bool(istek), "zaman": time.time()})
    except OSError:
        pass


def istek_oku() -> bool:
    o = dr.json_oku(ISTEK)
    return bool(isinstance(o, dict) and o.get("istek"))


def _baslat(servis):
    try:
        servis.baslat()
        return {"eylem": "baslatildi", "mesaj": "Dinleyici kendiliğinden başlatıldı."}
    except servis.DinleyiciHatasi as e:
        return {"eylem": "bekliyor", "mesaj": str(e)}


def acilis():
    """Program açılışında bir kez. Ayar baslangic.dinlemeyi_baslat kapalıysa dokunmaz."""
    from . import servis
    if not (servis.ayarlari_oku().baslangic or {}).get("dinlemeyi_baslat", True) or servis.surec_bul():
        return {"eylem": None, "mesaj": ""}
    return _baslat(servis)


def tik():
    """30 sn'de bir: dinleme isteniyor ama süreç yoksa yeniden başlatır (başarısızlıkta 1, 2, 4 … en çok 10 dk aralıkla)."""
    if not istek_oku():
        return {"eylem": None, "mesaj": ""}
    from . import servis
    b = dr.json_oku(DURUM)
    b = b if isinstance(b, dict) else {}
    simdi = time.time()
    if servis.surec_bul():
        if b.get("deneme") and simdi - b.get("son", 0) > AZAMI_BEKLEME_SN:      # bir süredir ayakta → sayaç sıfırlanır
            dr.atomik_yaz(DURUM, {"deneme": 0, "son": b.get("son", 0)})
        return {"eylem": None, "mesaj": ""}
    n = int(b.get("deneme") or 0)
    if n and simdi - b.get("son", 0) < min(AZAMI_BEKLEME_SN, ILK_BEKLEME_SN * 2 ** (n - 1)):
        return {"eylem": "bekliyor", "mesaj": "Dinleyici kapandı; biraz sonra yeniden denenecek."}
    dr.atomik_yaz(DURUM, {"deneme": n + 1, "son": simdi})
    return _baslat(servis)


if __name__ == "__main__":
    import json
    print(json.dumps((acilis if sys.argv[1:] == ["acilis"] else tik)(), ensure_ascii=False))
