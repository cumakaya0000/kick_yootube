"""HEDEF B servis API'si (arayüz bunları çağırır; docs/servis_api.md sonundaki bölüm). Hepsi hızlı döner; ağ/ağır işler arka plan iş parçacığında.
servis.py bunları `from .gecmis import api as gecmis_api` ile yeniden dışa açabilir."""
import threading
import time

from . import bosta as _bosta, indir, liste, ortak, tarama
from ..kayit import motor as _kayit

_isci = None
_bosta_nesne = None
_k = threading.RLock()


# ---------------------------------------------------------------- liste
def liste_getir(yayinci, taze=False):
    """Bkz. liste.liste_getir. Ağ isteği yapabilir (önbellek 1 saat) -> iş parçacığında çağır."""
    return liste.liste_getir(yayinci, taze)


# ---------------------------------------------------------------- indirme
def indir_baslat():
    """İndirme işçisini (tek iş parçacığı) başlatır. -> True"""
    global _isci
    with _k:
        if _isci is None:
            _isci = indir.Isci()
        _isci.baslat()
    return True


def indir_durdur():
    with _k:
        if _isci:
            _isci.durdur()
    return True


def indir_ekle(yayinci, vod_uuid, bas_sn=None, bit_sn=None):
    """Kuyruğa ekler (işçi yoksa başlatır). bas_sn/bit_sn ikisi birden verilirse yalnız o aralık. -> iş dict (içinde 'id' var) ya da yalnız {'hata': str} (id yok)"""
    j = indir.ekle(yayinci, vod_uuid, bas_sn, bit_sn)
    if "id" in j:
        indir_baslat()
    return j


def indir_iptal(is_id):
    return indir.iptal(is_id)


def indir_liste():
    """-> [iş dict] (eskiden yeniye): id, yayinci, uuid, baslik, bas_sn, bit_sn, durum (kuyrukta|iniyor|hazir|hata|iptal), neden
    ('' | kesit_oncelik | engel_bekle | saatlik | engel3), yuzde, bayt, hiz_bps, hata, hedef (mp4 yolu), kalite."""
    return indir.liste_isler()


def indir_sirayi_surdur():
    """3 üst üste engelle duraklayan kibar kullanımı elle sürdürür."""
    ortak.Kibar().surdur()
    return True


# ---------------------------------------------------------------- tarama + boşta
def bosta_baslat():
    global _bosta_nesne
    with _k:
        if _bosta_nesne is None:
            _bosta_nesne = _bosta.Bosta()
        _bosta_nesne.baslat()
    return True


def bosta_durdur():
    with _k:
        if _bosta_nesne:
            _bosta_nesne.durdur()
    return True


IZINLI_AYAR = {"bosta_acik": bool, "gunluk_mb": int, "tarama_gun": int, "en_iyi_an": int, "aday_sayisi": int, "saatlik_indirme": int}


def bosta_ayar(**alan):
    """Okuma: bosta_ayar() -> {bosta_acik, gunluk_mb, tarama_gun, en_iyi_an, aday_sayisi, saatlik_indirme, elle_duraklat}.
    Yazma: bosta_ayar(bosta_acik=False, gunluk_mb=2000, elle_duraklat=True, ...) -> config.yaml `gecmis:` (yorumlar korunur) + güncel ayar."""
    if "elle_duraklat" in alan:        # kalıcı istek dosyası: servis süreci AYRI olsa da çalışır
        ortak.bosta_istek_yaz(bool(alan.pop("elle_duraklat")))
    if alan:
        ortak.ayar_kaydet("gecmis", IZINLI_AYAR, **alan)
    a = ortak.ayar()
    return {**{k: a[k] for k in IZINLI_AYAR}, "elle_duraklat": ortak.bosta_istek_oku()["elle_duraklat"]}


def tarama_durum():
    """-> {'durum': kapali|bosta|taraniyor|duraklatildi_canli|duraklatildi|limit|bekliyor_engel, 'neden', 'mesaj', 'yayinci', 'vod', 'baslik',
    'parca', 'toplam_parca', 'asama': ses|degerlendirme|kesit|'', 'veri': {gun, tarama_mb, indirme_mb, kayit_mb, sinir_mb},
    'taranan_vod': int, 'kibar': {...}, 'guncelleme': unix}. Üst çubuk: veri.tarama_mb ('bugün tarama X MB')."""
    d = ortak.oku(ortak.TARAMA_DURUM, {}) or {}
    d.setdefault("durum", "kapali" if not ortak.ayar()["bosta_acik"] else "bosta")
    d["veri"] = ortak.veri_bugun()
    d["taranan_vod"] = len(tarama.taranan())
    d["kibar"] = ortak.Kibar().durum()
    d["calisiyor"] = bool(_bosta_nesne and _bosta_nesne.t and _bosta_nesne.t.is_alive())
    return d


def veri_bugun():
    return ortak.veri_bugun()


def tarama_simdi(sluglar=None):
    """Boşta modu beklemeden, canlı yayıncı yoksa hemen bir tur tarama (arka plan). -> bool (başladı mı)"""
    b = _bosta_nesne or _bosta.Bosta()
    if b.neden_bekliyor():
        return False
    threading.Thread(target=tarama.tara, args=(b.iptal_mi, sluglar), daemon=True, name="gecmis-tarama").start()
    return True


# ---------------------------------------------------------------- canlı kayıt (varsayılan KAPALI)
def kayit_ayar(yayinci, acik):
    """Yayıncı için canlı kayıt aç/kapa (config `kayit.yayincilar`). -> {'ok', 'yayincilar': {...}}"""
    from ..kick_api import ayar_oku
    mevcut = dict((ayar_oku().get("kayit") or {}).get("yayincilar") or {})
    mevcut[str(yayinci)] = bool(acik)
    ortak.ayar_kaydet("kayit", {"yayincilar": dict}, yayincilar=mevcut)
    return {"ok": True, "yayincilar": mevcut}


KAYIT_KALITELER = {"kaynak": "en_yuksek", "en_yuksek": "en_yuksek", "1080": "1080", "720": "720", "480": "480", "360": "360"}


def kayit_kalite(kalite):
    """Canlı kayıt kalitesi (config `kayit.kalite`): 'kaynak' | '720' | '480' | '360' (ayrıca en_yuksek/1080 kabul). -> {'ok', 'kalite', 'neden'}."""
    k = KAYIT_KALITELER.get(str(kalite).strip().lower())
    if not k:
        return {"ok": False, "kalite": None, "neden": "Geçersiz kalite (kaynak/720/480/360)."}
    ortak.ayar_kaydet("kayit", {"kalite": str}, kalite=k)
    return {"ok": True, "kalite": k, "neden": ""}


def kayit_baslat(yayinci):
    """-> {'ok', 'neden', 'klasor'}. Yayıncı için kayıt açık değilse başlamaz. İzleyici (kayit_izle_baslat) canlıya geçince bunu kendisi çağırır."""
    return _kayit.baslat(yayinci)


def kayit_durdur(yayinci):
    return _kayit.durdur(yayinci)


def kayit_durum(yayinci=None):
    """-> tek yayıncı için {durum: baslatiliyor|kaydediyor|yeniden_baglaniyor|bitti|durduruldu|disk_dolu|kesildi|kurtarildi, klasor, calisiyor,
    parcalar[{dosya, bayt, sure, aktif, gecerli}], toplam_bayt, toplam_sure, denemeler[], hata}; yayinci verilmezse {yayinci: durum}."""
    return _kayit.durum(yayinci)


_izleyici = None


def kayit_izle_baslat():
    """Açık yayıncılar canlıya geçince otomatik kaydı başlatan izleyici; önce yarım kayıtları kurtarır."""
    global _izleyici
    with _k:
        if _izleyici is None:
            _izleyici = _kayit.Izleyici()
            _izleyici.baslat()
    return True


def kurtar(kok=None):
    """Yarım kalan kayıt oturumlarını onarır (fMP4 remux + manifest). -> [{klasor, onarilan, bozuk, sure}]"""
    return _kayit.kurtar(kok)
