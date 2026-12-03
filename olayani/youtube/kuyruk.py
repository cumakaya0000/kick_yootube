# Mantık cumakaya0000/kick (Apache-2.0) YouTube servislerinden uyarlanmıştır; kod yeniden yazılmıştır.
"""Kalıcı yükleme kuyruğu (data/youtube/kuyruk.json). OTOMATİK YÜKLEME YOK: iş yalnız kullanıcı 'Yükle' derse
(yukleme.yukle_baslat) ya da kullanıcının AÇIKÇA verdiği yerel saatte (zamanlayici_tik) başlar.
Zamanlama YouTube'a (zamanlı yayın alanı olarak) GÖNDERİLMEZ; saat bu bilgisayarda bekler. Gizlilik varsayılan 'private'."""
import threading
import uuid
from datetime import datetime

from . import _ortak as o

DURUMLAR = ("taslak", "zamanli", "yukleniyor", "durdu", "kesildi", "tamam", "hata")
DUZENLENEBILIR = ("baslik", "aciklama", "etiketler", "kucuk_resim", "kategori")


def _yol():
    return o.klasor() / "kuyruk.json"


def _oku():
    return o.json_oku(_yol(), {"surum": 1, "isler": []})


def _yaz(d):
    o.json_yaz(_yol(), d)


def _yerel_zaman(deger):
    """ISO metin / datetime -> saat dilimli datetime (yerel). None -> None."""
    if deger in (None, ""):
        return None
    d = deger if isinstance(deger, datetime) else datetime.fromisoformat(str(deger))
    return d.astimezone() if d.tzinfo is None else d


def gizlilik_normalle(deger, onay=False):
    """'private' dışındaki bir değer YALNIZ kullanıcı açıkça seçtiyse (onay=True) kabul edilir; yoksa 'private'."""
    d = str(deger or o.VARSAYILAN_GIZLILIK).lower()
    return d if (onay and d in o.GIZLILIKLER) else o.VARSAYILAN_GIZLILIK


def _yeni(video, baslik, aciklama, etiketler, kucuk_resim, gizlilik, onay):
    return {"id": uuid.uuid4().hex[:10], "video": str(video), "baslik": baslik, "aciklama": aciklama or "",
            "etiketler": list(etiketler or []), "kucuk_resim": str(kucuk_resim) if kucuk_resim else None,
            "gizlilik": gizlilik_normalle(gizlilik, onay), "gizlilik_onay": bool(onay and gizlilik in ("unlisted", "public")),
            "kategori": "20", "durum": "taslak", "zamanlanmis_saat": None, "kullanici_zamanladi": False, "gecikti": False,
            "olusturma": o.simdi().isoformat(timespec="seconds"),
            "ilerleme": {"bayt": 0, "toplam": 0, "yuzde": 0.0}, "oturum_uri": None,
            "video_id": None, "video_url": None, "kucuk_resim_durumu": None, "hata": None, "deneme": 0, "taklit": False}


def is_ekle(video, baslik, aciklama="", etiketler=None, kucuk_resim=None, gizlilik="private", gizlilik_onay=False,
            zamanlanmis_saat=None, oneri_meta=None):
    """Kuyruğa TASLAK ekler (yüklemeyi BAŞLATMAZ). zamanlanmis_saat verilirse kullanıcı saati olarak durum 'zamanli' olur.
    oneri_meta (oneri.taslak_uret çıktısındaki 'kalip' bilgisi) verilirse son_metinler.jsonl'e kullanıldı diye yazılır. -> iş dict"""
    with o.KIL:
        d = _oku()
        is_ = _yeni(video, baslik, aciklama, etiketler, kucuk_resim, gizlilik, gizlilik_onay)
        if zamanlanmis_saat:
            _zamanla_uygula(is_, zamanlanmis_saat)
        d["isler"].append(is_)
        _yaz(d)
    if oneri_meta:
        try:
            from . import oneri
            oneri.kullanildi_kaydet(oneri_meta, baslik)
        except Exception as e:      # noqa
            o.log.warning("son_metinler yazılamadı: %s", e)
    return is_


def liste():
    """Bütün işler (eskiden yeniye). Süreç dışı kalmış 'yukleniyor' işler 'kesildi' görünür."""
    from . import yukleme
    with o.KIL:
        d = _oku()
        degisti = False
        for i in d["isler"]:
            if i["durum"] == "yukleniyor" and not yukleme.calisiyor_mu(i["id"]):
                i["durum"], degisti = "kesildi", True
        if degisti:
            _yaz(d)
        return d["isler"]


def getir(is_id):
    return next((i for i in liste() if i["id"] == is_id), None)


def guncelle(is_id, **alan):
    """Yüklemeden önce düzenleme (baslik, aciklama, etiketler, kucuk_resim, kategori). Yüklenmiş/yükleniyor işte reddedilir. -> iş | None"""
    with o.KIL:
        d = _oku()
        for i in d["isler"]:
            if i["id"] == is_id:
                if i["durum"] in ("yukleniyor", "tamam"):
                    return None
                for k, v in alan.items():
                    if k in DUZENLENEBILIR:
                        i[k] = v
                _yaz(d)
                return i
    return None


def gizlilik_ayarla(is_id, deger, kullanici_secti=False):
    """'private' dışına çıkış YALNIZ kullanici_secti=True ile (arayüz açık seçimi + uyarı onayı). -> iş | None"""
    with o.KIL:
        d = _oku()
        for i in d["isler"]:
            if i["id"] == is_id and i["durum"] not in ("yukleniyor", "tamam"):
                i["gizlilik"] = gizlilik_normalle(deger, kullanici_secti)
                i["gizlilik_onay"] = i["gizlilik"] != "private"
                _yaz(d)
                return i
    return None


def _zamanla_uygula(is_, saat):
    z = _yerel_zaman(saat)
    is_["zamanlanmis_saat"] = z.isoformat(timespec="minutes")
    is_["kullanici_zamanladi"], is_["gecikti"] = True, False
    if is_["durum"] in ("taslak", "zamanli", "durdu", "kesildi", "hata"):
        is_["durum"] = "zamanli"


def zamanla(is_id, saat):
    """Kullanıcının verdiği YEREL saat. YouTube'a gönderilmez. -> iş | None"""
    with o.KIL:
        d = _oku()
        for i in d["isler"]:
            if i["id"] == is_id and i["durum"] not in ("yukleniyor", "tamam"):
                _zamanla_uygula(i, saat)
                _yaz(d)
                return i
    return None


def zamani_kaldir(is_id):
    with o.KIL:
        d = _oku()
        for i in d["isler"]:
            if i["id"] == is_id and i["durum"] == "zamanli":
                i.update(durum="taslak", zamanlanmis_saat=None, kullanici_zamanladi=False, gecikti=False)
                _yaz(d)
                return i
    return None


def iptal(is_id):
    """Her an: zamanlamayı iptal eder / yüklemeyi durdurur ve işi kuyruktan ÇIKARIR. Yüklenmiş bir video varsa YouTube'da kalır
    (hiçbir şey silinmez). -> bool"""
    from . import yukleme
    yukleme.durdur_iste(is_id, tur="iptal")
    with o.KIL:
        d = _oku()
        n = len(d["isler"])
        d["isler"] = [i for i in d["isler"] if i["id"] != is_id]
        if len(d["isler"]) != n:
            _yaz(d)
            o.jsonl_ekle(o.klasor() / "gecmis.jsonl", {"t": o.simdi().isoformat(timespec="seconds"), "olay": "iptal", "is_id": is_id})
            return True
    return False


def temizle_biten():
    """Tamamlanmış işleri listeden kaldırır (kayıt gecmis.jsonl'de kalır). YouTube'a dokunmaz."""
    with o.KIL:
        d = _oku()
        d["isler"] = [i for i in d["isler"] if i["durum"] != "tamam"]
        _yaz(d)


# ---------------------------------------------------------------- zamanlayıcı (yalnız kullanıcının verdiği saatlerde)
def zamanlayici_tik(simdi=None):
    """Saati gelmiş 'zamanli' işleri başlatır; kullanıcının saati 'gecikme_tolerans_dk' (config youtube:, varsayılan 30) kadar
    geçmişse BAŞLATMAZ ('gecikti' işaretlenir; kullanıcı elle Yükle der). -> başlatılan iş kimlikleri"""
    from . import yukleme
    simdi = _yerel_zaman(simdi) or o.simdi()
    tol = float(o.ayar().get("gecikme_tolerans_dk", 30)) * 60
    baslayan = []
    for i in list(liste()):
        if i["durum"] != "zamanli" or not i.get("kullanici_zamanladi") or not i.get("zamanlanmis_saat"):
            continue
        fark = (simdi - _yerel_zaman(i["zamanlanmis_saat"])).total_seconds()
        if fark < 0:
            continue
        if fark > tol:
            with o.KIL:
                d = _oku()
                for j in d["isler"]:
                    if j["id"] == i["id"] and not j.get("gecikti"):
                        j["gecikti"] = True
                        _yaz(d)
            continue
        if yukleme.yukle_baslat(i["id"], kaynak="zamanlayici")["ok"]:
            baslayan.append(i["id"])
    return baslayan


_zaman = {"thread": None, "dur": threading.Event()}


def zamanlayici_baslat(aralik_sn=20):
    if _zaman["thread"] and _zaman["thread"].is_alive():
        return False
    _zaman["dur"].clear()

    def _dongu():
        while not _zaman["dur"].wait(aralik_sn):
            try:
                zamanlayici_tik()
            except Exception as e:      # noqa
                o.log.warning("zamanlayici: %s", e)
    _zaman["thread"] = threading.Thread(target=_dongu, daemon=True, name="youtube-zamanlayici")
    _zaman["thread"].start()
    return True


def zamanlayici_durdur():
    _zaman["dur"].set()
