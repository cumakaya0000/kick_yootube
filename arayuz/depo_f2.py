"""Frontend-2 servis adaptörü: Olaylar, Olay Detay, Ayarlar, bant, bildirim, klip eşleştirme için.

Kural: ağ/yavaş çağrılar `arka()` ile thread'de çalışır, sonuç ana thread'de geri çağrılır (donma yok).
Servis (olayani.servis) doğrudan çağrılır; eksik işler (ek ayar bölümleri, yorum yenileme, klip kararları)
burada tamamlanır ve raporda backend'e bildirilir.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from olayani import servis as sv


# --------------------------------------------------------------------------- thread yardımcısı
class _Dagitici(QObject):
    """Ana thread'de yaşar; işçi thread'den gelen sonucu ana thread'e (kuyruklu) taşır."""
    _sonuc = Signal(object, object)

    def __init__(self):
        super().__init__()
        self._sonuc.connect(self._cagir)

    def _cagir(self, fn, arg):
        try:
            fn(arg)
        except Exception:       # noqa — arayüz geri çağrısı hatası uygulamayı düşürmesin
            traceback.print_exc()

    def ver(self, fn, arg):
        try:
            self._sonuc.emit(fn, arg)
        except RuntimeError:       # uygulama kapanırken nesne silinmiş olabilir
            pass


_dagitici_nesnesi: _Dagitici | None = None


def _dagitici():
    global _dagitici_nesnesi
    if _dagitici_nesnesi is None:
        _dagitici_nesnesi = _Dagitici()
    return _dagitici_nesnesi


class _Is(QRunnable):
    def __init__(self, fn, args, ok, hata, dag):
        super().__init__()
        self.fn, self.args, self.ok, self.hata, self.dag = fn, args, ok, hata, dag

    def run(self):
        try:
            sonuc = self.fn(*self.args)
        except Exception as e:      # noqa
            if self.hata:
                self.dag.ver(self.hata, e)
            return
        if self.ok:
            self.dag.ver(self.ok, sonuc)


def arka(fn, *args, ok=None, hata=None):
    """fn(*args)'ı thread havuzunda çalıştırır. ok(sonuc) / hata(istisna) ANA thread'de çağrılır."""
    _dagitici()
    QThreadPool.globalInstance().start(_Is(fn, args, ok, hata, _dagitici()))


def hata_metni(e) -> str:
    """Kullanıcıya gösterilecek Türkçe tek cümle."""
    if isinstance(e, sv.ServisHatasi):
        return e.mesaj
    return "Beklenmeyen bir sorun oldu. Tekrar dene; sürerse ayrıntıya bak."


def hata_ayrinti(e) -> str:
    if isinstance(e, sv.ServisHatasi):
        return (getattr(e, "ayrinti", "") or "") or e.mesaj
    return "".join(traceback.format_exception(type(e), e, e.__traceback__))[-1500:]


# --------------------------------------------------------------------------- olaylar
def gun_listesi() -> list[str]:
    return sv.gunleri_listele()


def olaylari_yukle(gunler: list[str]) -> list:
    """Verilen günlerin bütün olayları (yeniden eskiye). Hızlı ama diskten; thread'de çağır."""
    sonuc = []
    for g in gunler:
        sonuc.extend(sv.olaylari_getir(g))
    sonuc.sort(key=lambda o: o.an, reverse=True)
    return sonuc


def degerleri_yukle(gunler: list[str]) -> dict:
    """v3: olay_id -> {video_puani, videoluk, gerekce, saniye, degerlendirildi} (servis.olaylari_puana_gore; iş parçacığında)."""
    cik = {}
    for g in gunler:
        try:
            for d in sv.olaylari_puana_gore(g):
                cik[d["olay"].olay_id] = {k: v for k, v in d.items() if k != "olay"}
        except Exception:       # noqa
            continue
    return cik


def olay_ozet_dosyalar(olay) -> dict:
    """Tablo/kart için hafif dosya özeti: {ad: durum} (durum: var|yok|uretiliyor|hata)."""
    try:
        d = sv.olay_dosya_durumu(olay)
    except Exception:       # noqa
        return {}
    return {k.ad: k.durum for k in d.kalemler}


def olay_ozet_dosyalar_toplu(olaylar) -> tuple[dict, int]:
    """{olay_id: {ad: durum}}, toplam boyut (bayt)."""
    cikti, toplam = {}, 0
    for o in olaylar:
        try:
            d = sv.olay_dosya_durumu(o)
        except Exception:   # noqa
            cikti[o.olay_id] = {}
            continue
        cikti[o.olay_id] = {k.ad: k.durum for k in d.kalemler}
        toplam += sum(k.boyut or 0 for k in d.kalemler if k.ad != "yorumlar")
        yk = Path(o.klasor_yolu) / "yorumlar"
        if yk.is_dir():
            toplam += sum(p.stat().st_size for p in yk.glob("*.png"))
    return cikti, toplam


_chat_metin_onbellek: dict[str, str] = {}


def olay_metni(olay) -> str:
    """Arama için: en çok yazılanlar + pencere chat'i (küçük harf). Olay başına önbellekli."""
    if olay.olay_id in _chat_metin_onbellek:
        return _chat_metin_onbellek[olay.olay_id]
    parca = [e.metin for e in olay.en_cok_yazilanlar]
    try:
        oc = sv.olay_chat(olay, once=30, sonra=15)
        parca += [f"{m.nick} {m.icerik}" for m in oc.mesajlar]
    except Exception:       # noqa
        pass
    metin = "\n".join(parca).lower()
    _chat_metin_onbellek[olay.olay_id] = metin
    return metin


def olay_ara(olaylar, metin: str) -> set:
    """metin geçen olayların olay_id kümesi (thread'de çağır)."""
    m = (metin or "").strip().lower()
    return {o.olay_id for o in olaylar if m in olay_metni(o)}


@dataclass
class OlayPaketi:
    olay: object
    chat: object | None = None              # servis.olay_chat sonucu (OlayChat) ya da None
    chat_hata: str = ""
    ayrinti: object | None = None           # servis.OlayAyrinti (en çok yazılanlar, hız serisi, dosyalar)
    dosya: object | None = None             # servis.olay_dosya_durumu
    yorumlar: list = field(default_factory=list)
    kick: object | None = None              # KickBaglanti
    normal_dk: float = 0.0                  # normal hız (msj/dk)
    isaretli: dict = field(default_factory=dict)  # mesaj_id -> "küfür" | "kişisel bilgi"
    kardesler: list = field(default_factory=list)  # aynı günün olayları (önceki/sonraki için)


def olay_paketi(olay) -> OlayPaketi:
    """Olay Detay'ın ihtiyacı olan her şey (thread'de çağır)."""
    p = OlayPaketi(olay=olay)
    try:
        p.chat = sv.olay_chat(olay, once=60, sonra=60, kova_sn=1)
        for m in p.chat.mesajlar:
            ia = getattr(m, "isaret", None) or {}
            if ia.get("kisisel"):
                p.isaretli[m.mesaj_id] = "kişisel bilgi"
            elif ia.get("kufur"):
                p.isaretli[m.mesaj_id] = "küfür"
    except Exception as e:          # noqa
        p.chat_hata = hata_metni(e)
    try:
        p.ayrinti = sv.olay_ayrinti(olay, chat_dahil=True)
    except Exception:               # noqa
        p.ayrinti = None
    p.dosya = dosya_durumu(olay)
    p.yorumlar = yorum_yollari(olay)
    try:
        p.kick = sv.olay_kick_url(olay)
    except Exception:               # noqa
        p.kick = None
    try:
        import json
        meta = json.loads((Path(olay.klasor_yolu) / "meta.json").read_text(encoding="utf-8"))
        p.normal_dk = float(meta.get("normal_hiz_msj_sn") or 0) * 60
    except Exception:               # noqa
        pass
    try:
        p.kardesler = sorted(sv.olaylari_getir(olay.tarih), key=lambda o: o.no)
    except Exception:               # noqa
        pass
    return p


def dosya_durumu(olay):
    try:
        return sv.olay_dosya_durumu(olay)
    except Exception:       # noqa
        return None


def yorum_yollari(olay) -> list[str]:
    k = Path(olay.klasor_yolu) / "yorumlar"
    return sorted(str(p) for p in k.glob("*.png")) if k.is_dir() else []


def olay_klasoru_var(olay) -> bool:
    return Path(olay.klasor_yolu).is_dir()


def yorumlari_yenile(olay, sadece=None) -> list[str]:
    """Aynı havuzdan yeniden seçer (eskiler yorumlar_onceki/'ye yedeklenir). sadece=[1,3]: yalnız bu görseller. Thread'de çağır."""
    yollar = sv.yorumlari_yenile(olay, sadece=sadece)
    if not yollar:
        raise sv.ServisHatasi("Yorumlar yeniden seçilemedi. Biraz sonra tekrar dene.")
    return [str(p) for p in yollar]


def yorumlari_geri_al(olay) -> list[str]:
    if not sv.yorumlari_geri_al(olay):
        raise sv.ServisHatasi("Geri alınacak eski yorum yok.")
    return yorum_yollari(olay)


def olay_ayrinti(olay):
    return sv.olay_ayrinti(olay, chat_dahil=False)


def olay_ilerleme(olay):
    return sv.olay_ilerleme(olay)


def etiketle(olay, etiket: str, sebep: str = ""):
    return sv.etiketle(olay.tarih, olay.no, etiket, sebep)


def etiketi_kaldir(olay):
    return sv.etiketi_kaldir(olay.tarih, olay.no)


def onceki_sebepler() -> list[str]:
    try:
        return sv.onceki_sebepler()
    except Exception:       # noqa
        return ["Yayına giriş/selamlaşma", "Raid", "Abone yağmuru", "Çekiliş/komut", "Bot/spam", "Emote spamı"]


def kesit_ekle(olay, yol: str, degistir=False):
    """Servis, kesit varken degistir=True ile eskisini kesit_onceki.mp4'e yedekler."""
    return sv.kesit_ekle(olay, yol, degistir=degistir)


def kesit_tekrar(olay):
    return sv.kesit_isle_yeniden(olay)


def olayi_yeniden_uret(olay):
    return sv.uretimi_yenile(olay)


def kick_baglanti(olay):
    return sv.olay_kick_url(olay)


def klasoru_ac(olay_veya_yol):
    yol = olay_veya_yol if isinstance(olay_veya_yol, (str, Path)) else olay_veya_yol.klasor_yolu
    return sv.klasoru_ac(str(yol))


def dosya_ac(yol):
    """Dosya/klasörü sistemin varsayılan uygulamasıyla açar (platforma özgü kısım olayani.sistem'de)."""
    try:
        from olayani import sistem
        return bool(sistem.klasoru_ac(str(yol)))
    except Exception:       # noqa
        return False


def toplam_boyut_metni(bayt: int) -> str:
    if bayt >= 1 << 30:
        return f"{bayt / (1 << 30):.1f} GB".replace(".", ",")
    if bayt >= 1 << 20:
        return f"{bayt / (1 << 20):.0f} MB"
    return f"{max(bayt, 0) // 1024} KB"


# --------------------------------------------------------------------------- durum / bant / bildirim
def durum():
    return sv.durum_oku()


def baglanti_durumu() -> dict:
    """v3: sağlayıcı, tam webhook adresi, sabit mi, panelde_guncelle, uyarı (hızlı, ağ yok)."""
    return sv.baglanti_durumu()


def adres_durumu():
    return sv.adres_durumu()


def adres_onayla():
    return sv.adres_onaylandi()


def adres_testi():
    return sv.adres_kontrol()


def ag_testi():
    return sv.ag_testi()


def ag_gecidi_algila():
    return sv.ag_gecidi_algila()


def tunel_durum():
    return sv.tunel_durum()


def tunel_yeniden_ac():
    return sv.tunel_yeniden_ac()


def webhook_yeniden_ac():
    return sv.webhook_yeniden_ac()


def bildirim_akisi(son=50):
    return sv.bildirim_akisi(son)


def olay_akisi_oku(konum=0):
    return sv.olay_akisi_oku(konum)


def olay_akisi_son_konum() -> int:
    """Akışın sonu (açılışta eski kayıtlar toast olmasın)."""
    try:
        return sv.olay_akisi_oku(0)[1]
    except Exception:       # noqa
        return 0


# --------------------------------------------------------------------------- ayarlar
def ayarlari_oku():
    return sv.ayarlari_oku()


def esik_bilgileri(bolum=None):
    return sv.esik_bilgileri(bolum)


def esikleri_dogrula(bolum, degerler):
    return sv.esikleri_dogrula(bolum, degerler)


def ayarlari_kaydet(**kw):
    return sv.ayarlari_kaydet(**kw)


def yayinci_dogrula(ad):
    return sv.yayinci_dogrula(ad)


def yayinci_ekle(ad):
    return sv.yayinci_ekle(ad)


def yayinci_cikar(ad):
    return sv.yayinci_cikar(ad)


def yayin_bilgisi():
    try:
        return sv.yayin_bilgisi_oku()
    except Exception:       # noqa
        return {}


def tespit_onizleme(esikler: dict):
    """{'toplam': n, 'yayincilar': {...}} (kaydetmeden; thread'de çağır)."""
    return sv.tespit_onizleme(esikler)


def varsayilan_indirme_klasorleri() -> list[Path]:
    try:
        from olayani import indirme
        return [Path(p) for p in indirme.varsayilan_klasorler()]
    except Exception:       # noqa
        return [p for p in (Path.home() / "Downloads", Path.home() / "İndirilenler") if p.is_dir()]


# --- oturum açılışında başlatma: Linux ~/.config/autostart/olay-ani.desktop (kur.py ile aynı içerik, kur.py ÇALIŞTIRILMAZ),
#     Windows Başlangıç klasörüne olay-ani.cmd; macOS desteklenmez.
def otomatik_baslat_destekli() -> bool:
    return sys.platform.startswith("linux") or sys.platform == "win32"


def _kur():
    kok = Path(__file__).resolve().parent.parent
    if str(kok) not in sys.path:
        sys.path.insert(0, str(kok))
    import kur
    return kur


def _win_baslangic_dosyasi() -> Path:
    ap = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(ap) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup" / "olay-ani.cmd"


def otomatik_baslat_acik() -> bool:
    try:
        if sys.platform == "win32":
            return _win_baslangic_dosyasi().exists()
        return _kur().OTOMATIK.exists()
    except Exception:       # noqa
        return False


def otomatik_baslat_ayarla(ac: bool):
    """Oturum açılışında tepside başlatmayı açar/kapatır."""
    if sys.platform == "win32":
        dosya = _win_baslangic_dosyasi()
        if ac:
            kok = Path(__file__).resolve().parent.parent
            py = Path(sys.executable)
            pyw = py.with_name("pythonw.exe")
            dosya.parent.mkdir(parents=True, exist_ok=True)
            if getattr(sys, "frozen", False):
                dosya.write_text(f'@echo off\r\nstart "" "{py}" --tepside\r\n', encoding="utf-8")
                return
            dosya.write_text(f'@echo off\r\nstart "" "{pyw if pyw.exists() else py}" "{kok / "uygulama.py"}" --tepside\r\n', encoding="utf-8")
        elif dosya.exists():
            dosya.unlink()
        return
    kur = _kur()
    if ac:
        kur.yaz(kur.OTOMATIK, kur.desktop_metni(tepside=True))
    elif kur.OTOMATIK.exists():
        kur.OTOMATIK.unlink()


# --------------------------------------------------------------------------- klip eşleştirme
def klip_tara():
    return sv.klip_tara()


def klip_eslestir(dosya, tarih, no, degistir=False):
    return sv.klip_eslestir(dosya, tarih, no, degistir=degistir)


def klip_yoksay(dosya):
    return sv.klip_yoksay(dosya)


def klip_sonra(dosya):
    return sv.klip_sonra(dosya)


def klip_bilgisi(dosya: str) -> dict:
    """{'sure','cozunurluk','boyut','resim'} — servis.klip_bilgisi'nden (thread'de çağır)."""
    try:
        b = sv.klip_bilgisi(dosya)
    except Exception:       # noqa
        p = Path(dosya)
        return {"sure": None, "cozunurluk": "", "boyut": p.stat().st_size if p.exists() else 0, "resim": None}
    fps = int(round(b.get("fps") or 0))
    coz = f"{b['yukseklik']}p" + (str(fps) if fps > 30 else "") if b.get("yukseklik") else ""
    return {"sure": b.get("sure_sn"), "cozunurluk": coz, "boyut": b.get("boyut") or 0, "resim": b.get("kucuk_resim_yolu")}


def kopya_metin(metin: str):
    from PySide6.QtGui import QGuiApplication
    QGuiApplication.clipboard().setText(metin)


def simdi() -> float:
    return time.time()
