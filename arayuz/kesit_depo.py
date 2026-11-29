"""Otomatik kesit servis adaptörü (tasarım §16.10) + yoklama (KesitDeposu).

Gerçek servis `olayani.servis` içinde §13 işlevleri varsa (kesit_durumu, kuyruk_ozeti, motor_durumu, kesit_al, ...) onlar kullanılır;
yoksa durum diskten türetilir (kesit.mp4 var mı). `--taklit` ile geliştirme için çeşitli durumlar üretilir (TAKLIT).
Ağ/yavaş çağrılar thread'de yapılır (depo_f2.arka)."""
from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import time
from dataclasses import dataclass, field, fields
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal

from arayuz import depo_f2 as D

sv = D.sv
TAKLIT = False
VARSAYILAN_PENCERE = {"kesit": {"once_sn": 25, "sonra_sn": 5}, "genis": {"once_sn": 60, "sonra_sn": 30}}   # kesit.sonra_sn: bitiş payı (gerçek bitiş chat/tepkiye göre)
DURUMLAR = ("yok", "kuyrukta", "iniyor", "isleniyor", "hazir", "basarisiz", "engel", "duraklatildi", "vod_bekleniyor", "kapali")


def taklit_ata(v: bool):
    global TAKLIT
    TAKLIT = bool(v)


# --------------------------------------------------------------------------- veri sınıfları
@dataclass
class KesitDurumu:
    tarih: str = ""
    no: int = 0
    durum: str = "yok"
    yuzde: int = 0
    hiz_bps: float = 0.0
    kalan_sn: int = 0
    sira: int = 0
    asama: str = ""
    kaynak: str = ""
    kalite: str = ""
    alt_kalite: bool = False
    boyut_bayt: int = 0
    sure_sn: float = 0.0
    deneme: int = 0
    hata_kodu: str = ""
    hata_kisa: str = ""
    hata: str = ""
    sonraki_deneme: float = 0.0
    engel_bitis: float = 0.0
    pencere: dict = field(default_factory=lambda: json.loads(json.dumps(VARSAYILAN_PENCERE)))
    pencere_sonuc: dict = field(default_factory=dict)
    isaretler: dict = field(default_factory=dict)
    kapak_yol: str = ""
    kapak_kucuk_yol: str = ""
    klip_sayisi: int = 0
    klipler: list = field(default_factory=list)
    dosyalar: dict = field(default_factory=dict)


@dataclass
class KlipKaydi:
    dosya: str = ""
    yol: str = ""
    kucuk_resim_yol: str = ""
    sure_sn: float = 0.0
    paylasan: str = ""
    paylasan_renk: str = ""
    paylasim_zamani: float = 0.0
    cozunurluk: str = ""
    boyut_bayt: int = 0
    durum: str = "kuyrukta"
    yuzde: int = 0
    hata_kisa: str = ""
    kick_url: str = ""


@dataclass
class KuyrukOzeti:
    aktif: dict = field(default_factory=dict)
    siradakiler: list = field(default_factory=list)
    bekleyen_sayi: int = 0
    bugun_inen: int = 0
    bugun_basarisiz: int = 0
    bugun_boyut_bayt: int = 0
    saat_kullanim: int = 0
    saat_sinir: int = 20


@dataclass
class MotorDurumu:
    durum: str = "kapali"          # calisiyor|iniyor|bekliyor_engel|duraklatildi|kapali|hata
    neden: str = ""                # engel3|kullanici|disk|ayar|arac_yok|ag|""
    neden_metni: str = ""
    engel_bitis: float = 0.0
    ardisik_engel: int = 0
    bekleyen_sayi: int = 0
    bos_alan_bayt: int = 0
    internet_var: bool = True


def _cevir(sinif, x):
    """dict/nesne -> dataclass (olmayan alanlar varsayılan, None atlanır)."""
    if x is None:
        return sinif()
    if isinstance(x, sinif):
        return x
    kw = {}
    for f in fields(sinif):
        v = x.get(f.name) if isinstance(x, dict) else getattr(x, f.name, None)
        if v is not None:
            kw[f.name] = v
    try:
        return sinif(**kw)
    except TypeError:
        return sinif()


def _var(ad):
    return getattr(sv, ad, None)


def _hata_yok(ad):
    return sv.ServisHatasi(f"Bu özellik henüz hazır değil ({ad}). Uygulamayı güncelleyip tekrar dene.")


# --------------------------------------------------------------------------- yardımcılar
def kalite_kisa(k: str) -> str:
    """'720p30' -> '720p'."""
    m = re.match(r"\s*(\d+p)", k or "")
    return m.group(1) if m else (k or "")


def varsayilan_pencere(d: KesitDurumu | None = None, ayar: dict | None = None) -> dict:
    """{kesit:{once_sn,sonra_sn,son_pay_sn,min_sure_sn,max_sure_sn}, genis:{once_sn,sonra_sn}}.
    Kaynak sırası: gerçekleşen (pencere_sonuc) > olayın istenen penceresi > ayarlar > varsayılan. Kesitin "sonra" kısmı
    yalnız gerçekleşen değerden bilinir; yoksa en az süreden türetilir."""
    sonuc = json.loads(json.dumps(VARSAYILAN_PENCERE))
    a = dict(VARSAYILAN_KESIT_AYAR)
    a.update({k: v for k, v in (ayar or {}).items() if v})
    k, g = sonuc["kesit"], sonuc["genis"]
    k.update(once_sn=int(a["on_pay_sn"]), son_pay_sn=int(a["son_pay_sn"]), min_sure_sn=int(a["min_sure_sn"]), max_sure_sn=int(a["max_sure_sn"]))
    k["sonra_sn"] = max(k["son_pay_sn"], k["min_sure_sn"] - k["once_sn"])
    g.update(once_sn=int(a["genis_on_sn"]), sonra_sn=int(a["genis_son_sn"]))
    if d is not None:
        for ad in ("kesit", "genis"):
            p = (d.pencere or {}).get(ad) or {}
            if p.get("once_sn") and p.get("sonra_sn"):
                sonuc[ad].update(once_sn=int(p["once_sn"]), sonra_sn=int(p["sonra_sn"]))
        ps = d.pencere_sonuc or {}
        if ps.get("kesit_baslangic_sn") is not None and ps.get("kesit_bitis_sn") is not None:
            k["once_sn"] = int(round(abs(float(ps["kesit_baslangic_sn"]))))
            k["sonra_sn"] = int(round(float(ps["kesit_bitis_sn"])))
    return sonuc


def _diskten(olay) -> KesitDurumu:
    """Servis kesit işlevi yoksa: klasördeki dosyalara bakarak durum."""
    k = Path(olay.klasor_yolu)
    d = KesitDurumu(tarih=olay.tarih, no=olay.no)
    f = k / "kesit.mp4"
    if f.is_file():
        try:
            d.boyut_bayt = f.stat().st_size
        except OSError:
            pass
        d.durum, d.kaynak = "hazir", "elle"
    else:
        d.durum = "yok"
    for ad in ("kesit.mp4", "kesit_genis.mp4", "kapak.jpg", "tepki.mp4", "taslak.mp4"):
        if (k / ad).is_file():
            d.dosyalar[ad] = {"durum": "hazir", "yol": str(k / ad), "boyut": (k / ad).stat().st_size}
    kk = k / "kapak_kucuk.jpg"
    d.kapak_kucuk_yol = str(kk) if kk.is_file() else ""
    d.kapak_yol = str(k / "kapak.jpg") if (k / "kapak.jpg").is_file() else ""
    return d


def dosya_yolu(olay, ad: str) -> str:
    """Olay klasöründeki dosya (varsa) yolu, yoksa ''."""
    p = Path(olay.klasor_yolu) / ad
    return str(p) if p.is_file() else ""


# --------------------------------------------------------------------------- taklit (yalnız geliştirme)
_TAKLIT_ONBELLEK = Path(tempfile.gettempdir()) / "olayani_taklit_kesit"
_TAKLIT_T0 = time.time()


def _taklit_durum(olay) -> KesitDurumu:
    n = olay.no % 9
    sim = (time.time() - _TAKLIT_T0)
    d = _diskten(olay)
    d.tarih, d.no = olay.tarih, olay.no
    d.dosyalar = dict(d.dosyalar)
    ad = ["hazir", "iniyor", "kuyrukta", "basarisiz", "hazir", "isleniyor", "vod_bekleniyor", "kapali", "engel"][n]
    d.durum = ad
    d.deneme = 1
    if ad == "hazir":
        d.kaynak, d.kalite, d.boyut_bayt, d.sure_sn = "dvr", "1080p60", 38_000_000, 35
        if olay.no % 18 == 4:
            d.alt_kalite, d.kalite, d.deneme = True, "720p30", 3
        d.isaretler = {"kesit": {"olay_sn": 25, "tepki_sn": 27}, "genis": {"olay_sn": 45, "tepki_sn": 47},
                       "taslak": {"olay_sn": 8, "tepki_sn": 24, "bolumler": [{"ad": "tepki", "baslangic_sn": 0, "bitis_sn": 2},
                                                                       {"ad": "olay", "baslangic_sn": 2, "bitis_sn": 22},
                                                                       {"ad": "tepki_tekrar", "baslangic_sn": 22, "bitis_sn": 30}]}}
        d.klip_sayisi = 2
    elif ad == "iniyor":
        d.yuzde = int(sim * 7) % 100
        d.hiz_bps, d.kalan_sn, d.kaynak = 3.2e6, max(1, int((100 - d.yuzde) * 0.2)), "dvr"
    elif ad == "kuyrukta":
        d.sira = 1 + olay.no % 3
    elif ad == "isleniyor":
        d.asama = ("dogrulaniyor", "kapak", "taslak")[int(sim // 3) % 3]
    elif ad == "basarisiz":
        d.hata_kodu, d.hata_kisa = "vod_yok", "Yayın kaydı yok"
        d.hata, d.deneme = "Bu yayının kaydı Kick'te bulunamadı. Yayın bittikten sonra kayıt birkaç dakika içinde hazır olabilir.", 2
        d.sonraki_deneme = time.time() + 720
    elif ad == "vod_bekleniyor":
        d.sonraki_deneme = time.time() + 600
    elif ad == "engel":
        d.engel_bitis = time.time() + 28 * 60
    return d


def _taklit_kapak(olay) -> str:
    """Hazır yer tutucu kapak: renkli degrade + numara (JPEG 144x256)."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter
    _TAKLIT_ONBELLEK.mkdir(parents=True, exist_ok=True)
    yol = _TAKLIT_ONBELLEK / f"kapak_{olay.no}.jpg"
    if not yol.exists():
        im = QImage(144, 256, QImage.Format_RGB32)
        p = QPainter(im)
        g = QLinearGradient(0, 0, 144, 256)
        h = (olay.no * 47) % 360
        g.setColorAt(0, QColor.fromHsl(h, 120, 90)); g.setColorAt(1, QColor.fromHsl((h + 60) % 360, 140, 40))
        p.fillRect(0, 0, 144, 256, g)
        p.setPen(QColor("white")); f = QFont(); f.setPixelSize(34); f.setBold(True); p.setFont(f)
        p.drawText(QRectF(0, 0, 144, 256), Qt.AlignCenter, f"#{olay.no:03d}")
        p.end()
        im.save(str(yol), "JPG", 85)
    return str(yol)


def _taklit_mp4(ad: str) -> str:
    """Sentetik örnek video (ffmpeg varsa), yoksa ''. Yalnız taklit."""
    import shutil
    import subprocess
    _TAKLIT_ONBELLEK.mkdir(parents=True, exist_ok=True)
    yol = _TAKLIT_ONBELLEK / ad
    if yol.exists() or not shutil.which("ffmpeg"):
        return str(yol) if yol.exists() else ""
    boy, sure = ("1080x1920", 32) if ad.startswith("taslak") else ("1280x720", 40)
    try:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=size={boy}:rate=30:duration={sure}",
                        "-f", "lavfi", "-i", f"sine=frequency=440:duration={sure}", "-c:v", "libx264", "-preset", "veryfast",
                        "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(yol)], check=True, timeout=60)
    except Exception:       # noqa
        return ""
    return str(yol)


_taklit_motor_durumu = {"duraklat": False}


def _taklit_ozet(durumlar: dict, olaylar: list) -> tuple[KuyrukOzeti, MotorDurumu]:
    env = os.environ.get("OLAYANI_TAKLIT_MOTOR", "")
    aktif, sirada = {}, []
    for o in olaylar:
        d = durumlar.get(o.olay_id)
        if d is None:
            continue
        if d.durum == "iniyor" and not aktif:
            aktif = {"tarih": o.tarih, "no": o.no, "yayinci": o.yayinci, "puan": o.puan, "durum": "iniyor", "yuzde": d.yuzde,
                     "hiz_bps": d.hiz_bps, "kalan_sn": d.kalan_sn, "asama": ""}
        elif d.durum == "kuyrukta":
            sirada.append({"tarih": o.tarih, "no": o.no, "yayinci": o.yayinci, "puan": o.puan, "sira": d.sira})
    sirada.sort(key=lambda x: x["sira"])
    k = KuyrukOzeti(aktif=aktif, siradakiler=sirada[:3], bekleyen_sayi=len(sirada), bugun_inen=7, bugun_basarisiz=1,
                    bugun_boyut_bayt=412_000_000, saat_kullanim=6, saat_sinir=20)
    m = MotorDurumu(durum="iniyor" if aktif else "calisiyor", bekleyen_sayi=len(sirada), bos_alan_bayt=148 * 10 ** 9)
    if env == "engel":
        m.durum, m.neden, m.engel_bitis, m.ardisik_engel = "bekliyor_engel", "engel3", time.time() + 28 * 60, 1
        m.neden_metni = "Kick indirmeyi engelledi."
    elif env == "duraklatildi" or _taklit_motor_durumu["duraklat"]:
        m.durum, m.neden, m.ardisik_engel = "duraklatildi", ("engel3" if env == "duraklatildi" else "kullanici"), 3 if env else 0
        m.neden_metni = "Kick 3 kez engelledi." if env == "duraklatildi" else "Sen duraklattın."
    elif env == "disk":
        m.durum, m.neden, m.bos_alan_bayt = "duraklatildi", "disk", int(1.4e9)
        m.neden_metni = "Diskte yer azaldı."
    elif env == "arac_yok":
        m.durum, m.neden, m.neden_metni = "hata", "arac_yok", "yt-dlp bulunamadı"
    elif env == "kapali":
        m.durum, m.neden = "kapali", "ayar"
    return k, m


# --------------------------------------------------------------------------- okuma
def kesit_durumu(olay) -> KesitDurumu:
    """Tek olay için (thread'de çağır)."""
    if TAKLIT:
        d = _taklit_durum(olay)
        if d.durum in ("hazir", "isleniyor") or olay.no % 9 in (1, 3):
            if not d.kapak_kucuk_yol:
                d.kapak_kucuk_yol = _taklit_kapak(olay)
        if d.durum == "hazir":
            for ad in ("kesit.mp4", "kesit_genis.mp4", "tepki.mp4", "taslak.mp4"):
                if not d.dosyalar.get(ad):
                    yol = _taklit_mp4(ad if ad != "kesit_genis.mp4" else "kesit.mp4")
                    if yol:
                        d.dosyalar[ad] = {"durum": "hazir", "yol": yol, "boyut": os.path.getsize(yol)}
            if not d.kapak_yol:
                d.kapak_yol = d.kapak_kucuk_yol
        return d
    f = _var("kesit_durumu")
    if f is None:
        return _diskten(olay)
    try:
        d = _cevir(KesitDurumu, f(olay.tarih, olay.no))
    except Exception:       # noqa
        return _diskten(olay)
    d.tarih, d.no = olay.tarih, olay.no
    if not d.dosyalar:
        d.dosyalar = _diskten(olay).dosyalar
    return d


_HAZIR_OMRU = 20.0          # "hazir" durumu bu kadar sn diskten yeniden okunmaz (400 olay x 2 sn okuma ekonomisi)
_hazir_onbellek: dict = {}  # olay_id -> (zaman, KesitDurumu)


def onbellek_temizle():
    _hazir_onbellek.clear()


def kesit_durumlari(olaylar) -> dict:
    """{olay_id: KesitDurumu} (thread'de). Yalnız "hazir" olanlar kısa süre önbellekten gelir; işlenen/bekleyen her seferinde okunur."""
    sonuc = {}
    simdi = time.monotonic()
    canli = set()
    for o in olaylar:
        canli.add(o.olay_id)
        e = None if TAKLIT else _hazir_onbellek.get(o.olay_id)
        if e is not None and simdi - e[0] < _HAZIR_OMRU:
            sonuc[o.olay_id] = e[1]
            continue
        try:
            d = kesit_durumu(o)
        except Exception:       # noqa
            continue
        sonuc[o.olay_id] = d
        if d.durum == "hazir" and not TAKLIT:
            _hazir_onbellek[o.olay_id] = (simdi, d)
        else:
            _hazir_onbellek.pop(o.olay_id, None)
    for k in [k for k in _hazir_onbellek if k not in canli]:      # listeden düşenleri bırak (sınırsız büyümesin)
        _hazir_onbellek.pop(k, None)
    return sonuc


def kuyruk_ozeti() -> KuyrukOzeti:
    f = _var("kuyruk_ozeti")
    if f is None:
        return KuyrukOzeti()
    try:
        return _cevir(KuyrukOzeti, f())
    except Exception:       # noqa
        return KuyrukOzeti()


def motor_durumu() -> MotorDurumu:
    f = _var("motor_durumu")
    if f is None:
        return MotorDurumu(durum="kapali", neden="ayar")
    try:
        return _cevir(MotorDurumu, f())
    except Exception:       # noqa
        return MotorDurumu(durum="hata", neden_metni="Durum okunamadı.")


def izleyici_klipleri(olay) -> list[KlipKaydi]:
    if TAKLIT:
        k = [KlipKaydi(dosya="izleyici_01.mp4", yol=_taklit_mp4("kesit.mp4"), sure_sn=30, paylasan="ali_54", paylasan_renk="#4DA3FF",
                       paylasim_zamani=time.time() - 600, cozunurluk="1080p", boyut_bayt=12_000_000, durum="hazir", kick_url="https://kick.com/clip/x"),
             KlipKaydi(dosya="izleyici_02.mp4", sure_sn=24, paylasan="zeynep_tr", paylasan_renk="#C77DFF", paylasim_zamani=time.time() - 560,
                       durum="iniyor", yuzde=60),
             KlipKaydi(dosya="izleyici_03.mp4", paylasan="mehmet61", paylasim_zamani=time.time() - 500, durum="basarisiz", hata_kisa="Klip açılamadı")]
        return k if olay.no % 2 == 0 else []
    f = _var("izleyici_klipleri")
    if f is None:
        k = Path(olay.klasor_yolu) / "klipler"
        return [KlipKaydi(dosya=p.name, yol=str(p), boyut_bayt=p.stat().st_size, durum="hazir", paylasan="")
                for p in sorted(k.glob("*.mp4"))] if k.is_dir() else []
    return [_cevir(KlipKaydi, x) for x in f(olay.tarih, olay.no)]


# --------------------------------------------------------------------------- ayarlar / disk
ESKI_PENCERE_ANAHTARLARI = ("kesit_once_sn", "kesit_sonra_sn", "genis_once_sn", "genis_sonra_sn")
VARSAYILAN_KESIT_AYAR = {"acik": True, "yayincilar": {}, "on_pay_sn": 25, "son_pay_sn": 5, "min_sure_sn": 20, "max_sure_sn": 45,
                         "genis_on_sn": 60, "genis_son_sn": 30, "isaret_esigi": 20, "kalite": "en_yuksek", "saatlik_sinir": 20, "hiz_siniri_kbps": 0, "izleyici_klipleri": True}
_taklit_ayar = {}


def kesit_ayarlari() -> dict:
    """Ayarlar.kesit (dict) + 'bildirim_kesit_hazir'. Servis desteklemiyorsa varsayılanlar."""
    sonuc = dict(VARSAYILAN_KESIT_AYAR)
    if TAKLIT and _taklit_ayar:
        return dict(_taklit_ayar)
    a = D.ayarlari_oku()
    f = _var("kesit_ayarlari_oku")
    k = f() if f is not None else getattr(a, "kesit", None)
    if isinstance(k, dict):
        sonuc.update({x: v for x, v in k.items() if v is not None})
        # eski sunucu: kesit_once_sn / genis_once_sn → yeni alanlara düş
        if "on_pay_sn" not in k and k.get("kesit_once_sn"):
            sonuc["on_pay_sn"] = int(k["kesit_once_sn"])
        if "genis_on_sn" not in k and k.get("genis_once_sn"):
            sonuc["genis_on_sn"] = int(k["genis_once_sn"])
        if "genis_son_sn" not in k and k.get("genis_sonra_sn"):
            sonuc["genis_son_sn"] = int(k["genis_sonra_sn"])
    b = getattr(a, "bildirim", None) or {}
    sonuc["bildirim_kesit_hazir"] = bool(b.get("kesit_hazir", True)) if isinstance(b, dict) else True
    sonuc["yayincilar"] = dict(sonuc.get("yayincilar") or {})
    for y in a.yayincilar:
        sonuc["yayincilar"].setdefault(y, True)
    return sonuc


def kesit_ayarlari_kaydet(ayar: dict):
    kesit = {k: v for k, v in ayar.items() if k != "bildirim_kesit_hazir"}
    if TAKLIT:
        _taklit_ayar.clear(); _taklit_ayar.update(ayar)
        return
    f = _var("kesit_ayarlari_kaydet")
    if f is None:
        raise _hata_yok("kesit_ayarlari_kaydet")
    f(**kesit)
    if "bildirim_kesit_hazir" in ayar:
        D.ayarlari_kaydet(bildirim={"kesit_hazir": bool(ayar["bildirim_kesit_hazir"])})


def kesit_ayar_dogrula(ayar: dict) -> dict:
    """{alan: hata metni}; servis işlevi varsa o, yoksa §16.6 kurallarıyla yerel."""
    f = _var("kesit_ayar_dogrula")
    if f is not None:
        try:
            r = f(ayar)
            return dict(r or {})
        except Exception:       # noqa
            pass
    h = {}
    g = lambda ad: int(ayar.get(ad, VARSAYILAN_KESIT_AYAR[ad]))
    if not 5 <= g("on_pay_sn") <= 120:
        h["on_pay_sn"] = "Başlangıç payı 5 ile 120 sn arasında olmalı."
    if not 0 <= g("son_pay_sn") <= 60:
        h["son_pay_sn"] = "Bitiş payı 0 ile 60 sn arasında olmalı."
    if not 5 <= g("min_sure_sn") <= 180:
        h["min_sure_sn"] = "En az süre 5 ile 180 sn arasında olmalı."
    elif not g("min_sure_sn") <= g("max_sure_sn") <= 300:
        h["max_sure_sn"] = "En çok süre, en az süreden kısa olamaz (en fazla 300 sn)."
    if not 5 <= g("genis_on_sn") <= 180:
        h["genis_on_sn"] = "Önce 5 ile 180 sn arasında olmalı."
    elif g("genis_on_sn") < g("on_pay_sn"):
        h["genis_on_sn"] = "Geniş kesit, kesitten kısa olamaz."
    if not 3 <= g("genis_son_sn") <= 120:
        h["genis_son_sn"] = "Sonra 3 ile 120 sn arasında olmalı."
    elif g("genis_son_sn") < g("son_pay_sn"):
        h["genis_son_sn"] = "Geniş kesit, kesitten kısa olamaz."
    if not 5 <= g("isaret_esigi") <= 500:
        h["isaret_esigi"] = "İşaret eşiği 5 ile 500 arasında olmalı."
    if not 1 <= int(ayar.get("saatlik_sinir", 20)) <= 60:
        h["saatlik_sinir"] = "1 ile 60 arasında olmalı."
    if ayar.get("hiz_siniri_kbps") and not 100 <= int(ayar["hiz_siniri_kbps"]) <= 5000:
        h["hiz_siniri_kbps"] = "100 ile 5000 arasında olmalı."
    return h


# --------------------------------------------------------------------------- "Asıl an" işareti + önerilen başlangıç payı
_taklit_isaret: dict = {}


def olay_kimligi(olay) -> str:
    return getattr(olay, "olay_id", "") or f"{getattr(olay, 'tarih', '')}/{getattr(olay, 'no', '')}"


def isaret_destegi() -> bool:
    return TAKLIT or all(_var(a) is not None for a in ("an_isaretle", "an_isareti_sil", "an_isaretleri"))


def an_isaretle(olay, dosya: str, video_sn: float) -> dict:
    """{olay_id, dosya, video_sn, ...}: oynatıcının konumunu "asıl an" olarak kaydeder (dosya: kesit | kesit_genis)."""
    oid = olay_kimligi(olay)
    if TAKLIT:
        _taklit_isaret[oid] = {"olay_id": oid, "dosya": dosya, "video_sn": float(video_sn)}
        return dict(_taklit_isaret[oid])
    f = _var("an_isaretle")
    if f is None:
        raise _hata_yok("an_isaretle")
    r = f(oid, dosya, float(video_sn))
    return dict(r) if isinstance(r, dict) else {"olay_id": oid, "dosya": dosya, "video_sn": float(video_sn)}


def an_isareti_sil(olay) -> None:
    oid = olay_kimligi(olay)
    if TAKLIT:
        _taklit_isaret.pop(oid, None)
        return
    f = _var("an_isareti_sil")
    if f is None:
        raise _hata_yok("an_isareti_sil")
    f(oid)


def an_isareti(olay) -> dict | None:
    """Bu olayın işareti ({dosya, video_sn, ...}) ya da None. Servis yoksa/hata verirse None (sessiz)."""
    oid = olay_kimligi(olay)
    if TAKLIT:
        return dict(_taklit_isaret[oid]) if oid in _taklit_isaret else None
    f = _var("an_isaretleri")
    if f is None:
        return None
    try:
        r = f(olay_id=oid)
    except Exception:       # noqa
        return None
    if isinstance(r, dict):
        r = [r] if r.get("video_sn") is not None else list(r.values())
    for x in (r or []):
        d = x if isinstance(x, dict) else {k: getattr(x, k, None) for k in ("olay_id", "dosya", "video_sn")}
        if d.get("video_sn") is not None and (not d.get("olay_id") or d.get("olay_id") == oid):
            return d
    return None


def onerilen_on_pay(yayinci: str) -> dict:
    """{isaret_sayisi, esik, onerilen_sn|None, medyan_fark_sn|None}. Servis yoksa sayaç 0 / eşik ayardaki değer (hata atmaz)."""
    f = _var("onerilen_on_pay")
    if f is not None:
        r = f(yayinci)
        d = dict(r) if isinstance(r, dict) else {k: getattr(r, k, None) for k in ("isaret_sayisi", "esik", "onerilen_sn", "medyan_fark_sn")}
        d["isaret_sayisi"] = int(d.get("isaret_sayisi") or 0)
        d["esik"] = int(d.get("esik") or 20)
        return d
    return {"isaret_sayisi": 0, "esik": int(kesit_ayarlari().get("isaret_esigi", 20)), "onerilen_sn": None, "medyan_fark_sn": None}


def disk_kullanimi() -> dict:
    f = _var("disk_kullanimi")
    if f is not None:
        try:
            return dict(f())
        except Exception:       # noqa
            pass
    if TAKLIT:
        return {"kesit_bayt": int(3.8e9), "genis_bayt": int(2.1e9), "klip_bayt": int(.4e9), "diger_bayt": int(.5e9), "bos_bayt": int(148e9),
                "eski_genis_sayisi": 14, "eski_genis_bayt": int(2.1e9)}
    import shutil
    kok = Path(os.environ.get("OLAYANI_KOK") or Path(__file__).resolve().parent.parent) / "output"
    t = {"kesit": 0, "genis": 0, "klip": 0, "diger": 0}
    if kok.is_dir():
        for p in kok.rglob("*"):
            try:
                if not p.is_file():
                    continue
                b = p.stat().st_size
            except OSError:
                continue
            ad = p.name
            t["genis" if ad == "kesit_genis.mp4" else "kesit" if ad == "kesit.mp4" else "klip" if p.parent.name == "klipler" else "diger"] += b
    try:
        bos = shutil.disk_usage(kok if kok.is_dir() else kok.parent).free
    except OSError:
        bos = 0
    return {"kesit_bayt": t["kesit"], "genis_bayt": t["genis"], "klip_bayt": t["klip"], "diger_bayt": t["diger"], "bos_bayt": bos,
            "eski_genis_sayisi": 0, "eski_genis_bayt": 0}


# --------------------------------------------------------------------------- komutlar
def kesit_al(olay, yeniden=False, **pencere) -> dict:
    """{eklendi: bool, reddedildi_nedeni: str}. Thread'de çağır."""
    onbellek_temizle()
    if TAKLIT:
        return {"eklendi": True, "reddedildi_nedeni": ""}
    f = _var("kesit_al")
    if f is None:
        raise _hata_yok("kesit_al")
    if not yeniden and not pencere and getattr(olay, "kesit_durumu", None) and olay.kesit_durumu.get("durum") in ("basarisiz", "vod_bekleniyor"):
        f = _var("kesit_tekrar_dene") or f
        if f is not _var("kesit_al"):
            f(olay.tarih, olay.no)
            return {"eklendi": True, "reddedildi_nedeni": ""}
    r = f(olay.tarih, olay.no, yeniden=yeniden, **{k: v for k, v in pencere.items() if v is not None})
    ned = (r.get("reddedildi_nedeni") if isinstance(r, dict) else getattr(r, "reddedildi_nedeni", "")) or ""
    return {"eklendi": not ned, "reddedildi_nedeni": ned}


def kesit_toplu_al(olaylar) -> dict:
    onbellek_temizle()
    if TAKLIT:
        return {"eklenen": len(olaylar), "atlanan": 0}
    f = _var("kesit_toplu_al")
    if f is None:
        raise _hata_yok("kesit_toplu_al")
    r = f([(o.tarih, o.no) for o in olaylar])
    return dict(r) if isinstance(r, dict) else {"eklenen": getattr(r, "eklenen", len(olaylar)), "atlanan": getattr(r, "atlanan", 0)}


def motor_devam():
    if TAKLIT:
        _taklit_motor_durumu["duraklat"] = False
        os.environ.pop("OLAYANI_TAKLIT_MOTOR", None)
        return
    f = _var("motor_devam")
    if f is None:
        raise _hata_yok("motor_devam")
    return f()


def motor_duraklat():
    if TAKLIT:
        _taklit_motor_durumu["duraklat"] = True
        return
    f = _var("motor_duraklat")
    if f is None:
        raise _hata_yok("motor_duraklat")
    return f()


def izleyici_klibi_tekrar(olay, dosya):
    onbellek_temizle()
    f = _var("izleyici_klibi_tekrar")
    if f is None:
        if TAKLIT:
            return
        raise _hata_yok("izleyici_klibi_tekrar")
    return f(olay.tarih, olay.no, dosya)


def eski_genis_sil() -> dict:
    if TAKLIT:
        return {"silinen": 14, "bayt": int(2.1e9)}
    f = _var("eski_genis_sil")
    if f is None:
        raise _hata_yok("eski_genis_sil")
    r = f(gun=30, onay=True)
    return dict(r) if isinstance(r, dict) else {"silinen": getattr(r, "silinen", 0), "bayt": getattr(r, "bayt", 0)}


def kesit_motoru_baslat():
    """Uygulama açılışında (thread'de). Servis işlevi yoksa sessizce geçer."""
    if TAKLIT:
        return
    if (os.environ.get("OLAYANI_GERCEK_ACILIS") != "1" or os.environ.get("QT_QPA_PLATFORM") == "offscreen"
            or os.environ.get("PYTEST_CURRENT_TEST")):
        logging.getLogger("olayani.arayuz.kesit").info("motor başlatılmadı: deneme ortamı")
        return
    f = _var("motor_baslat") or _var("kesit_motoru_baslat")
    if f is not None:
        f()


def kesit_motoru_devam():
    """Kullanıcının duraklattığı otomatik kesit motorunu sürdürür."""
    if TAKLIT:
        return
    f = _var("motor_devam") or _var("kesit_motoru_devam")
    if f is None:
        raise _hata_yok("motor_devam")
    return f()


def detay_logu() -> str:
    """Motor ayrıntısı: son 20 log satırı."""
    f = _var("kesit_log_oku") or _var("kesit_motoru_log")
    if f is not None:
        try:
            r = f(20)
            return "\n".join(r) if isinstance(r, (list, tuple)) else str(r)
        except Exception:       # noqa
            pass
    kok = Path(os.environ.get("OLAYANI_KOK") or Path(__file__).resolve().parent.parent)
    for ad in ("kesit.log", "kesit_motoru.log", "dinleyici.log"):
        for yol in (kok / "data" / "kayit" / ad, kok / "logs" / ad, kok / "data" / "kesit" / ad):
            if yol.is_file():
                return "\n".join(yol.read_text(errors="replace").splitlines()[-20:])
    return "Kayıt dosyası bulunamadı."


# --------------------------------------------------------------------------- bildirim akışı
def _bildirim_dosyasi() -> Path:
    kok = Path(os.environ.get("OLAYANI_KOK") or Path(__file__).resolve().parent.parent)
    return kok / "data" / "kesit" / "bildirimler.jsonl"


def bildirim_oku(konum: int | None) -> tuple[list[dict], int]:
    """Yeni kesit bildirimleri. konum=None: şu anki sondan başla (eski bildirimler toast olmaz)."""
    if konum is None:                   # ilk okuma: eski bildirimler toast olmasın, sondan başla
        try:
            return [], _bildirim_dosyasi().stat().st_size
        except OSError:
            return [], 0
    f = _var("kesit_bildirimleri")
    if f is not None:
        try:
            r = f(konum or 0)
            return [dict(x) if isinstance(x, dict) else vars(x) for x in r[0]], r[1]
        except Exception:       # noqa
            pass
    yol = _bildirim_dosyasi()
    try:
        boy = yol.stat().st_size
    except OSError:
        return [], konum or 0
    if konum is None or konum > boy:
        return [], boy
    if konum == boy:
        return [], boy
    sonuc = []
    with open(yol, "rb") as fp:
        fp.seek(konum)
        veri = fp.read(boy - konum)
    son_n = veri.rfind(b"\n")
    if son_n < 0:
        return [], konum
    for satir in veri[:son_n + 1].splitlines():
        try:
            sonuc.append(json.loads(satir.decode("utf-8")))
        except ValueError:
            continue
    return sonuc, konum + son_n + 1


# --------------------------------------------------------------------------- yoklama
class KesitDeposu(QObject):
    """Bütün ekranların ortak kesit durumu. 2 sn'de bir arka planda yeniler; değişince sinyal."""
    durumlar_degisti = Signal()
    motor_degisti = Signal()
    kuyruk_degisti = Signal()
    bildirim = Signal(dict)

    def __init__(self, depo, parent=None):
        super().__init__(parent)
        self.depo = depo
        self.durumlar: dict[str, KesitDurumu] = {}
        self.motor = MotorDurumu(durum="kapali", neden="ayar")
        self.kuyruk = KuyrukOzeti()
        self.hazir_mi = False               # ilk okuma tamam mı (iskelet göstermek için)
        self._izlenen: dict = {}
        self._konum: int | None = None
        self._calisiyor = False
        self._imza = {}
        self._taklit_bildirildi = False
        self.t = QTimer(self)
        self.t.setInterval(10000)
        self.hizli = 0                      # Olaylar / Olay Detay göründükçe artar (hizli_ata): 2 sn; aksi 10 sn
        self.t.timeout.connect(self._tik)
        self.t.start()
        QTimer.singleShot(300, self.yenile)

    def hizli_ata(self, acik: bool):
        """Hızlı yoklama isteyen sayfa (Olaylar, Olay Detay) göründü/gizlendi."""
        self.hizli = max(0, self.hizli + (1 if acik else -1))
        self.t.setInterval(2000 if self.hizli else 10000)

    def _tik(self):
        # pencere küçültülmüş/gizliyse yoklama atlanır (ilerleme göstermenin anlamı yok)
        try:
            from PySide6.QtWidgets import QApplication, QMainWindow
            ws = [w for w in QApplication.topLevelWidgets() if isinstance(w, QMainWindow) and w.isVisible()]
            if ws and all(w.isMinimized() for w in ws):
                return
        except Exception:       # noqa
            pass
        self.yenile()

    def izle(self, olaylar):
        for o in olaylar:
            self._izlenen[o.olay_id] = o
        if len(self._izlenen) > 600:        # en eski olayları bırak
            for k in sorted(self._izlenen, key=lambda x: self._izlenen[x].an)[:len(self._izlenen) - 600]:
                self._izlenen.pop(k, None)

    def durum(self, olay) -> KesitDurumu:
        return self.durumlar.get(olay.olay_id) or KesitDurumu(tarih=olay.tarih, no=olay.no, durum="yok")

    def yenile(self, *_):
        if self._calisiyor:
            return
        try:
            for o in list(self.depo.olaylar or []):
                self._izlenen.setdefault(o.olay_id, o)
        except Exception:       # noqa
            pass
        self._calisiyor = True
        olaylar = sorted(self._izlenen.values(), key=lambda o: o.an, reverse=True)[:400]
        konum = self._konum

        def is_():
            dur = kesit_durumlari(olaylar)
            if TAKLIT:
                k, m = _taklit_ozet(dur, olaylar)
            else:
                k, m = kuyruk_ozeti(), motor_durumu()
            yeni, kn = bildirim_oku(konum)
            return dur, k, m, yeni, kn

        def ok(r):
            self._calisiyor = False
            dur, k, m, yeni, kn = r
            self._konum = kn
            self.hazir_mi = True
            imza = {i: (d.durum, d.yuzde // 5, d.sira, d.asama, d.kalite, d.alt_kalite, d.boyut_bayt, d.hata_kisa, d.klip_sayisi,
                        d.kapak_kucuk_yol, d.engel_bitis > 0) for i, d in dur.items()}
            degisti = imza != self._imza
            self._imza = imza
            self.durumlar = dur
            if degisti:
                self.durumlar_degisti.emit()
            if m != self.motor:
                self.motor = m
                self.motor_degisti.emit()
            if k != self.kuyruk:
                self.kuyruk = k
                self.kuyruk_degisti.emit()
            for b in yeni:
                self.bildirim.emit(b)
            if TAKLIT and not self._taklit_bildirildi and olaylar:
                self._taklit_bildirildi = True
                o = next((x for x in olaylar if dur.get(x.olay_id) and dur[x.olay_id].durum == "hazir"), None)
                if o:
                    QTimer.singleShot(2500, lambda o=o: self.bildirim.emit(
                        {"tur": "kesit_hazir", "tarih": o.tarih, "no": o.no, "yayinci": o.yayinci, "puan": o.puan, "kalite": "1080p60",
                         "boyut_bayt": 38_000_000, "taslak": True}))

        D.arka(is_, ok=ok, hata=lambda e: setattr(self, "_calisiyor", False))


def al(depo) -> KesitDeposu:
    """depo başına tek KesitDeposu."""
    k = getattr(depo, "_kesit_deposu", None)
    if k is None:
        k = KesitDeposu(depo, depo)
        depo._kesit_deposu = k
    return k
