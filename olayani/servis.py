"""Arayüz için servis katmanı (Qt'ye bağlı DEĞİL). Ayrıntılı belge: docs/servis_api.md

Kurallar:
- Ağ kullanan fonksiyonlar bloklayıcıdır (zaman aşımlı) → arayüz bunları thread'de çağırmalı.
- Hatalar ServisHatasi (ve alt sınıfları) olarak, Türkçe ve kullanıcıya gösterilebilir mesajla fırlatılır.
- Proje kökü OLAYANI_KOK ortam değişkeniyle değiştirilebilir (modülleri İÇE AKTARMADAN ÖNCE ayarla).
- Bu modül Tunel.ac()/kapat()'a, 8787 portuna ve Kick abonelik uç noktalarına DOKUNMAZ.
"""
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path

import requests

from . import adres as adres_mod
from . import ag as _ag
from . import saglam, sistem
from . import chat as chat_mod
from . import bekci as bekci_mod
from . import durum as dr
from . import istatistik as ist_mod
from . import tunel_servisi as tunel_mod
from . import config_yaz as config_yaz_mod
from . import uretim_kancasi as uretim_k
from .kesit import api as kesit_mod
from .an_isaret import an_isaretle, an_isareti_sil, an_isaretleri, onerilen_on_pay  # noqa: F401
from .kesit.api import (motor_baslat, motor_durdur, motor_devam, motor_duraklat, motor_durumu, kuyruk_ozeti, kesit_durumu,  # noqa: F401
                        kesit_ilerleme, kesit_al, kesit_toplu_al, kesit_tekrar_dene, izleyici_klipleri, izleyici_klibi_tekrar,
                        eski_genis_sil, disk_kullanimi, kesit_ayarlari_oku, kesit_ayarlari_kaydet, kesit_ayar_dogrula,
                        kesit_bildirimleri, kesit_motoru_baslat, kesit_motoru_durdur, kesit_motoru_durum, kesit_motoru_devam,
                        kesit_kuyrugu, kesit_disk_kullanimi, eski_genisleri_sil, MotorDurumu, KuyrukOzeti, KesitDurumu,
                        KlipKaydi, KesitSonucu2)
from . import yayin as _yayin_mod
from . import yayin_bilgisi as yb_mod
from . import avatar as avatar_mod
from .kilit import Kilit
from . import olaylar

log = logging.getLogger("servis")
from . import tespit as tespit_mod
from .kick_api import KOD, KOK, KickAPI, ayar_oku

from . import izin as _izin
_izin.duzelt()
CONFIG = KOK / "config.yaml"
CIKTI = KOK / "output"


# ---------------------------------------------------------------- hatalar
class ServisHatasi(Exception):
    """Kullanıcıya gösterilebilir Türkçe hata. .mesaj = kısa metin, .ayrinti = teknik not (olabilir boş)."""

    def __init__(self, mesaj, ayrinti=""):
        super().__init__(mesaj)
        self.mesaj, self.ayrinti = mesaj, ayrinti


class AgHatasi(ServisHatasi):
    """İnternet/proxy/Kick'e erişilemedi veya zaman aşımı."""


class AyarHatasi(ServisHatasi):
    """Ayar geçersiz. .hatalar = alan → mesaj sözlüğü."""

    def __init__(self, mesaj, hatalar=None):
        super().__init__(mesaj)
        self.hatalar = hatalar or {}


class DinleyiciHatasi(ServisHatasi):
    """Dinleyici başlatılamadı/durdurulamadı."""


# ---------------------------------------------------------------- veri sınıfları
@dataclass
class DinleyiciSurec:
    pid: int
    baslangic: float | None      # unix zamanı
    kaynak: str                  # "pid_dosyasi" | "tarama"
    komut: list = field(default_factory=list)


@dataclass
class SaglikTesti:
    zaman: float
    basarili: bool


@dataclass
class Sayac:
    gecerli: int = 0
    tekrar: int = 0
    imza_hatasi: int = 0
    kayip: int = 0               # olası kayıp (cloudflared'da yarıda kesilen istek)
    klip: int = 0
    mesaj_bugun: int = 0         # dinleyici açılışından beri geçerli mesaj
    olay: int = 0                # bu oturumda bildirilen olay


@dataclass
class Uyari:
    zaman: float
    tur: str                     # adres_degisti | webhook_kapali | baglanti | sessizlik | uyari
    baslik: str
    metin: str


@dataclass
class YayinciDurumu:
    ad: str
    canli: bool = False
    yayin_baslangic: float | None = None
    yayin_sn: int | None = None          # yayın kaç sn'dir sürüyor
    dinleme_baslangic: float | None = None
    dinlenen_sn: int = 0
    mesaj_dk_son60: list = field(default_factory=lambda: [0] * 60)    # dakikalık sayı, eski→yeni
    mesaj_10sn_son10dk: list = field(default_factory=lambda: [0] * 60)  # 10 sn'lik sayı, eski→yeni (sparkline)
    son_dk_mesaj: int = 0
    normal_hiz: float = 0.0              # son 10 dk ortalaması, msj/sn
    son_mesaj_zamani: float | None = None
    bugun_an_sayisi: int = 0
    sessiz: bool = False
    sessiz_dk: int | None = None         # canlı ve sessiz_bant_sn'dir mesaj yoksa kaç dk


@dataclass
class TunelDurumu:
    calisiyor: bool                      # tünel tutucu süreci var mı
    durum: str                           # kapali | aciliyor | calisiyor | yeniden_aciliyor | hata | yanit_vermiyor
    mesaj: str
    pid: int | None = None
    webhook_url: str | None = None       # tam webhook adresi (…/kick/webhook)
    acik: bool = False
    son_saglik: SaglikTesti | None = None
    alici_hazir: bool = False            # 8787'de dinleyici alıcısı "ok" dönüyor mu
    adres_degisti_zamani: float | None = None
    eski_adres: str | None = None
    acilis_zamani: float | None = None
    yeniden_acma_sayisi: int = 0
    kayip_bugun: int = 0                 # bugün yarıda kesilen webhook isteği (olası kayıp mesaj)
    kayip_toplam: int = 0
    hata_mesaji: str | None = None
    saglayici: str | None = None
    dosya_yasi_sn: float | None = None
    son_mesaj_sn_once: float = 0.0       # en son webhook mesajı (chat kayıt dosyalarına yazım) kaç sn önce; 0 = hiç


@dataclass
class AdresDurumu:
    mevcut: str | None                   # şu anki webhook adresi (tünel açıksa)
    onayli: str | None                   # kullanıcının "Kick'e girdim" dediği adres
    degisti: bool                        # mevcut != onayli  → kapatılamaz kırmızı bant
    onaylandi_mi: bool                   # hiç onay var mı (False = ilk kurulum, adresi gir)
    onay_zamani: float | None = None
    adres_degisti_zamani: float | None = None
    dogrulama: str | None = None         # None | dogrulaniyor | dogrulandi | dogrulanamiyor | mesaj_gelmedi
    dogrulama_mesaj: str = ""
    ilk_kurulum: bool = False            # hiç onay yok → bant "Webhook adresini Kick'e bir kez gir" desin ("değişti" değil)
    adres_dogrulama: str = "bekliyor"    # tasarım adı: bekliyor | dogrulaniyor | zaman_asimi | cozuldu
    ilk_mesaj_zamani_adres_sonrasi: float = 0.0   # onaydan sonra ilk mesaj (0 = henüz yok)


@dataclass
class SessizYayinci:
    yayinci: str
    dk: int                              # kaç dakikadır CANLI ama mesaj yok


@dataclass
class DinleyiciDurumu:
    calisiyor: bool                      # süreç var mı
    yanit_veriyor: bool                  # durum dosyası taze mi
    durum: str                           # kapali | aciliyor | calisiyor | hata | yanit_vermiyor
    mesaj: str                           # kullanıcıya gösterilecek tek cümle
    pid: int | None = None
    dosya_yasi_sn: float | None = None
    adim: str | None = None              # tunel | abonelik | dinleme
    baslangic_zamani: float | None = None
    hata_mesaji: str | None = None
    yeniden_deneme_sn: int | None = None
    webhook_url: str | None = None
    webhook_adresi_degisti: bool = False
    eski_adres: str | None = None
    tunel_durumu: str | None = None      # aciliyor | calisiyor | yeniden_aciliyor | hata | kapali
    tunel_acik: bool = False
    son_saglik: SaglikTesti | None = None
    kick_webhook_acik: bool = True
    ag_durumu: str | None = None         # dogrudan | proxy | yok
    proxy_adresi: str | None = None      # dinleyicinin o an kullandığı proxy ('http://host:port'); doğrudansa None
    ag_secili: str | None = None         # dogrudan | clash | telefon | eski_telefon | ek | proxy | yok (dinleyicinin seçtiği çıkış)
    ag_etiketi: str | None = None        # "Ağ: doğrudan" | "Ağ: Clash" | "Ağ: telefon" | "Ağ: proxy" | "Ağ: yok"
    sayac: Sayac = field(default_factory=Sayac)
    uyarilar: list = field(default_factory=list)       # list[Uyari]
    yayincilar: list = field(default_factory=list)     # list[YayinciDurumu]
    yeni_surum: bool = True              # False: eski dinle.py (durum dosyası yazmıyor)
    tunel: TunelDurumu | None = None     # tünel tutucunun durumu (dinleyici kapalıyken de dolu)
    adres: AdresDurumu | None = None     # adres onayı / uyarı bandı verisi
    sessizlik: list = field(default_factory=list)   # list[SessizYayinci]: canlı ama sessiz_bant_sn'dir mesaj yok
    uyku_engeli: dict | None = None      # {"mod": hep|canli|kapali, "aktif": bool, "yontem": ["kde","logind"]}; eski dinleyicide None


@dataclass
class DurdurSonucu:
    durdu: bool
    pid: int | None
    sure_sn: float
    mesaj: str


@dataclass
class EnCok:
    metin: str
    adet: int


@dataclass
class Olay:
    no: int
    tarih: str                   # YYYY-MM-DD (Kick/TR saati)
    yayinci: str
    saat: str                    # HH:MM:SS Kick saati
    puan: float                  # güç puanı (normalin kaç katı)
    vod_zamani: str | None       # "H:MM:SS" ya da None
    vod_sn: float | None
    en_cok_yazilanlar: list      # list[EnCok], en fazla 5
    klip_sayisi: int
    klip_linkleri: list
    klasor_yolu: str
    etiket: str | None           # None | "gercek" | "sahte"
    sebep: str
    tur: str                     # "hiz" | "klip"
    pencere_mesaj: int
    kesit_var: bool              # klasörde kesit.mp4 var mı
    an: float                    # olay anı (unix)
    olay_id: str
    kesit_durumu: dict = field(default_factory=dict)   # kısa: {durum, yuzde, sira, kalite, alt_kalite, hata_kisa, sonraki_deneme, engel_bitis}
    kapak_kucuk_yol: str = ""                          # kapak_kucuk.jpg (144x256) ya da ""


@dataclass
class TespitSonucu:
    bulunan: int
    yeni: int
    gunler: list


@dataclass
class AyarSonucu:
    kaydedildi: bool
    yeniden_baslatma_gerekli: bool
    mesaj: str
    degisenler: list = field(default_factory=list)


@dataclass
class Ayarlar:
    yayincilar: list
    proxy_kullan: bool
    proxy: str
    tespit: dict
    dinleyici: dict
    bildirim: dict = field(default_factory=dict)             # {ses, masaustu, klip_sor, sessizlik_uyar} (bool)
    indirme_klasorleri: list = field(default_factory=list)   # [] = otomatik (~/Downloads, ~/İndirilenler)
    baslangic: dict = field(default_factory=dict)            # {oturumda_baslat, dinlemeyi_baslat, arka_planda} (bool)
    gorsel_nick: str = "maskeli"                             # "maskeli" | "gercek" (yorum görsellerindeki nick)
    proxy_otomatik: bool = True                              # True: proxy = varsayılan ağ geçidi + proxy_port; `proxy` yedek
    proxy_port: int = 1080


@dataclass
class EsikBilgisi:
    anahtar: str
    ad: str
    aciklama: str
    tur: str                     # "int" | "float" | "bool"
    min: float | None
    max: float | None
    varsayilan: object
    birim: str
    sicak: bool                  # True: dinleyici yeniden başlatılmadan geçerli olur


@dataclass
class YayinciDogrulama:
    bulundu: bool
    ad: str
    kullanici_adi: str | None = None
    canli: bool = False
    broadcaster_user_id: int | None = None
    hata: str | None = None


@dataclass
class AgTesti:
    tamam: bool
    ms: int | None
    ag_durumu: str               # dogrudan | proxy
    hata: str | None = None


@dataclass
class AdresTesti:
    tamam: bool
    ms: int | None
    url: str | None
    hata: str | None = None
    son_mesaj_sn_once: float | None = None   # dinleyici en son ne zaman mesaj aldı (yayıncılar arası en yeni)


@dataclass
class Bildirim:
    zaman: float
    tur: str                     # olay | olay_guncelle | adres_degisti | webhook_kapali | baglanti | sessizlik | uyari
    metin: str
    olay_no: int | None = None
    ham: dict = field(default_factory=dict)  # olay türünde tarih/yayinci/saat/puan/vod_zamani/klasor_yolu burada


# ---------------------------------------------------------------- ağ yardımcıları
def _oturum():
    return _ag.oturum()


def _kick_api():
    """Test için değiştirilebilir (mock)."""
    try:
        return KickAPI()
    except SystemExit as e:
        raise ServisHatasi("Kick anahtarları (.env) eksik.", str(e))


def _ag_hatasi(e):
    if isinstance(e, requests.Timeout):
        return AgHatasi("Bağlantı zaman aşımına uğradı (proxy yavaş olabilir). Biraz sonra tekrar dene.", str(e))
    if isinstance(e, requests.ConnectionError):
        return AgHatasi("Kick'e ulaşılamadı. İnternet/proxy açık mı?", str(e))
    return AgHatasi(f"Kick isteği başarısız: {e}", str(e))


# ---------------------------------------------------------------- dinleyici süreci
def _proc_baslangic(pid):
    return sistem.surec_baslangic(pid)


def _komut(pid):
    return sistem.surec_komut(pid)


def _bizim_dinleyici_mi(pid):
    k = _komut(pid)
    if not k or not any(Path(a).name == "dinle.py" for a in k[1:3]) or "python" not in Path(k[0]).name:
        return False
    kok = sistem.surec_ortam(pid).get("OLAYANI_KOK")
    return Path(kok or KOD).resolve() == KOK


_dogrulanan = {}                  # pid -> süreç başlangıç zamanı (kimliği bir kez doğrulanmış dinleyici; pid yeniden kullanımı başlangıçla yakalanır)
_tarama = {"t": 0.0, "sonuc": None}
TARAMA_ARALIK_SN = 15.0


def surec_bul():
    """Çalışan dinleyiciyi bul. Hızlı yol: pid dosyası + (bir kez doğrulanmış pid için yalnız /proc/<pid>/stat başlangıç zamanı).
    pid dosyası yoksa/eskiyse /proc taraması en çok 15 sn'de bir yapılır (baslat() önbelleği sıfırlar). Yoksa None."""
    p = dr.json_oku(dr.PID_DOSYASI) or {}
    pid = p.get("pid")
    if pid and sistem.surec_canli_mi(pid):
        bas = _proc_baslangic(pid)
        if _dogrulanan.get(pid) is not None and bas is not None and _dogrulanan[pid] == bas:
            return DinleyiciSurec(pid, p.get("baslangic"), "pid_dosyasi", _komut(pid))
        if _bizim_dinleyici_mi(pid):
            _dogrulanan[pid] = bas
            return DinleyiciSurec(pid, p.get("baslangic"), "pid_dosyasi", _komut(pid))
    _dogrulanan.pop(pid, None)
    simdi = time.time()
    if simdi - _tarama["t"] < TARAMA_ARALIK_SN:
        s = _tarama["sonuc"]
        if s is None or (sistem.surec_canli_mi(s.pid) and _proc_baslangic(s.pid) == s.baslangic):
            return s
    sonuc = None
    for d in sistem.surec_pidleri():
        if d != os.getpid() and _bizim_dinleyici_mi(d):
            sonuc = DinleyiciSurec(d, _proc_baslangic(d), "tarama", _komut(d))
            break
    _tarama.update(t=simdi, sonuc=sonuc)
    return sonuc


def baslat(yayincilar=None, sure=0, abonelik_birak=False):
    """dinle.py'yi arka planda (kendi oturumunda) başlatır; arayüz kapansa da çalışır. Dönüş: pid. Hızlı (~3 sn).
    Başlatma kilitli (iki arayüz/komut aynı anda başlatamaz); dinle.py de kendi flock kilidini alır (tek dinleyici)."""
    (KOK / "logs").mkdir(exist_ok=True)
    dr.DURUM_KLASORU.mkdir(parents=True, exist_ok=True)
    with open(dr.DURUM_KLASORU / "dinleyici_baslat.kilit", "a+") as kf:
        if not sistem.dosya_kilitle(kf, bekle=False):
            raise DinleyiciHatasi("Dinleyici şu an başka bir yerden başlatılıyor, biraz bekle.")
        if not sure:
            bekci_mod.istek_yaz(True)
        _tarama['t'] = 0.0
        mevcut = surec_bul()
        if mevcut:
            raise DinleyiciHatasi(f"Dinleyici zaten çalışıyor (pid {mevcut.pid}).")
        komut = [sistem.python_yolu(KOD), str(KOD / "dinle.py"), *[y.lower() for y in (yayincilar or [])]]
        if sure:
            komut += ["--sure", str(int(sure))]
        if abonelik_birak:
            komut.append("--abonelik-birak")
        cikti = open(KOK / "logs" / "dinle_cikti.log", "ab")
        try:
            pr = subprocess.Popen(sistem.ayri_grup_oneki() + komut, cwd=KOD, stdout=cikti, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                  **sistem.yeni_oturum_ayari(), env={**os.environ, "OLAYANI_KOK": str(KOK)})
        except OSError as e:
            raise DinleyiciHatasi("Dinleyici başlatılamadı.", str(e))
        finally:
            cikti.close()
        for _ in range(6):
            time.sleep(0.5)
            if pr.poll() is not None:
                _tarama['t'] = 0.0
                diger = surec_bul()
                if diger:
                    raise DinleyiciHatasi(f"Dinleyici zaten çalışıyor (pid {diger.pid}).")
                try:
                    son = (KOK / "logs" / "dinle_cikti.log").read_text(errors="ignore").strip().splitlines()[-1]
                except (OSError, IndexError):
                    son = ""
                raise DinleyiciHatasi("Dinleyici açılır açılmaz kapandı (ayar/.env hatası olabilir).", son)
        return pr.pid


def durdur(zaman_asimi=60):
    """SIGTERM (temiz kapanış: abonelik silme + tünel kapatma). zaman_asimi dolarsa durdu=False döner, süreç ÖLDÜRÜLMEZ
    (devam etmek için zorla_durdur()). Bloklayıcı → thread'de çağır. Bekçi artık kendiliğinden açmaz."""
    bekci_mod.istek_yaz(False)
    s = surec_bul()
    if not s:
        return DurdurSonucu(True, None, 0.0, "Dinleyici zaten kapalı.")
    t0 = time.time()
    sonuc = sistem.surec_sonlandir_sonuc(s.pid)
    if sonuc == "yok":
        return DurdurSonucu(True, s.pid, 0.0, "Dinleyici zaten kapalı.")
    if sonuc != "tamam":
        raise DinleyiciHatasi("Dinleyiciye sinyal gönderilemedi (izin yok).", sonuc)
    while time.time() - t0 < zaman_asimi:
        if not sistem.surec_canli_mi(s.pid) or surec_bul() is None:
            return DurdurSonucu(True, s.pid, round(time.time() - t0, 1), "Dinleyici durduruldu.")
        time.sleep(0.5)
    return DurdurSonucu(False, s.pid, round(time.time() - t0, 1),
                        f"Dinleyici {zaman_asimi} sn içinde kapanmadı (abonelikler/tünel kapatılıyor olabilir). "
                        "Beklemeye devam edebilir ya da zorla durdurabilirsin.")


def _arka_is_pidleri():
    """Bizim sanal ortamın python'uyla çalışan arka plan işleri (değerlendirme, üretim, tarama): durum dosyasında görünmeyenler dahil."""
    py, bulunan = sistem.python_yolu(KOD), []
    for pid in sistem.surec_pidleri():
        k = _komut(pid) if pid != os.getpid() else ""
        k = k if isinstance(k, str) else " ".join(k or [])
        if str(py) in k and re.search(r"-m olayani\.(analiz|uretim_kancasi|uretim|medya|gecmis)\b", k) \
                and (sistem.surec_ortam(pid).get("OLAYANI_KOK") or str(KOD)) == str(KOK):      # yalnız bu kurulumun işleri
            bulunan.append(pid)
    return bulunan


def tumunu_kapat(ilerleme=None):
    """Tepsiden "Tamamen kapat": arka plandaki HER ŞEY durur (dinleyici → değerlendirme → kesit motoru → tünel). Kuyruk kalıcıdır,
    sonraki açılışta kaldığı yerden sürer. Kick abonelikleri silinmez. Bloklayıcı → thread'de çağır. Dönüş: {ad: bool durdu mu}."""
    from .kesit import api as kesit_api
    from . import tunel_servisi as tunel_mod
    bildir_ = ilerleme or (lambda m: None)

    def dene(fn):
        try:
            return bool(fn())
        except Exception as e:      # noqa
            log.warning("tümünü kapat: %s", e)
            return False

    def analiz():
        with _VD_KILIT:
            _VD_SIRA.clear()
        for pid in _arka_is_pidleri():
            for p in sistem.alt_surecler(pid) + [pid]:
                sistem.surec_sonlandir_sonuc(p)
        return True

    s = {}
    bildir_("Dinleyici kapatılıyor…")      # önce dinleyici: yoksa motoru ve tüneli yeniden başlatır
    s["dinleyici"] = dene(lambda: durdur(30).durdu) or dene(zorla_durdur)
    bildir_("Kesit motoru kapatılıyor…")
    s["analiz"] = dene(analiz)
    s["kesit"] = dene(lambda: kesit_api.motor_durdur() is not False)
    bildir_("Bağlantı kapatılıyor…")
    s["tunel"] = dene(tunel_mod.tutucu_durdur)

    def tailscale():
        from .tailscale import yonetici
        return yonetici.daemon_durdur()
    s["tailscale"] = dene(tailscale)
    return s


def zorla_durdur():
    """İkinci SIGTERM (dinle.py hemen çıkar, tüneli kapatır); 10 sn sonra hâlâ yaşıyorsa SIGKILL. Dönüş: bool durdu mu."""
    s = surec_bul()
    if not s:
        return True
    for zorla, bekle in ((False, 10), (True, 5)):
        if sistem.surec_sonlandir_sonuc(s.pid, zorla=zorla) == "yok":
            return True
        t0 = time.time()
        while time.time() - t0 < bekle:
            if not sistem.surec_canli_mi(s.pid):
                return True
            time.sleep(0.3)
    return not sistem.surec_canli_mi(s.pid)


def yeniden_dene(yayincilar=None):
    """Durdur + başlat (hata ekranındaki 'tekrar dene'). Dönüş: yeni pid. Bloklayıcı."""
    r = durdur()
    if not r.durdu:
        raise DinleyiciHatasi(r.mesaj)
    return baslat(yayincilar)


def yeniden_baslat(yayincilar=None):
    """Arayüzün 'yeniden başlat' düğmesi (= yeniden_dene). Bloklayıcı → thread."""
    return yeniden_dene(yayincilar)


def webhook_yeniden_ac():
    """Çalışan (yeni sürüm) dinleyiciye tüneli yeniden açtır (SIGUSR1). Hemen döner; sonucu durum_oku()'dan izle."""
    s = surec_bul()
    d = dr.json_oku(dr.DURUM_DOSYASI)
    if not s:
        raise DinleyiciHatasi("Dinleyici çalışmıyor.")
    if not isinstance(d, dict) or d.get("pid") != s.pid:
        raise DinleyiciHatasi("Çalışan dinleyici eski sürüm; bu özellik için dinleyiciyi yeniden başlatman gerekiyor.")
    if not sistem.surec_yenile_sinyali(s.pid):          # Windows: SIGUSR1 yok → bayrak dosyası (dinle.py okur)
        dr.atomik_yaz(dr.DURUM_KLASORU / "dinleyici_yenile.bayrak", {"zaman": time.time()})


# ---------------------------------------------------------------- canlı durum
def durum_oku(eski_sn=20):
    """Hızlı, ağ kullanmaz (2 sn'de bir çağrılabilir). Dinleyici kapalıyken de `tunel` ve `adres` alanları dolu gelir."""
    n = _durum_oku_temel(eski_sn)
    try:
        n.tunel = tunel_durum()
        n.adres = adres_durumu()
    except Exception:  # bu ek bilgiler asıl durumu bozmasın
        pass
    n.sessizlik = [SessizYayinci(y.ad, y.sessiz_dk) for y in n.yayincilar if y.sessiz_dk]
    return n


def _durum_oku_temel(eski_sn=20):
    s = surec_bul()
    d = dr.json_oku(dr.DURUM_DOSYASI)
    if not s:
        return DinleyiciDurumu(False, False, "kapali", "Dinleyici kapalı.")
    if not isinstance(d, dict) or d.get("pid") != s.pid:
        return DinleyiciDurumu(True, False, "yanit_vermiyor", "Dinleyici çalışıyor ama canlı durum bilgisi yok "
                               "(eski sürüm olabilir; yeniden başlatınca görünür).", pid=s.pid, yeni_surum=False,
                               baslangic_zamani=s.baslangic)
    yas = time.time() - d.get("yazildi", 0)
    tun = d.get("tunel") or {}
    sh = tun.get("son_saglik")
    nes = DinleyiciDurumu(
        calisiyor=True, yanit_veriyor=yas <= eski_sn, durum=d.get("durum", "aciliyor"), mesaj="", pid=s.pid,
        dosya_yasi_sn=round(yas, 1), adim=d.get("adim"), baslangic_zamani=d.get("baslangic_zamani"),
        hata_mesaji=d.get("hata_mesaji"), yeniden_deneme_sn=d.get("yeniden_deneme_sn"),
        webhook_url=d.get("webhook_url"), webhook_adresi_degisti=bool(d.get("webhook_adresi_degisti")),
        eski_adres=d.get("eski_adres"), tunel_durumu=tun.get("durum"), tunel_acik=bool(d.get("tunel_acik")),
        son_saglik=SaglikTesti(sh["zaman"], sh["basarili"]) if sh else None,
        kick_webhook_acik=bool(d.get("kick_webhook_acik", True)), ag_durumu=d.get("ag_durumu"),
        proxy_adresi=d.get("proxy_adresi"), ag_secili=d.get("ag_secili"), ag_etiketi=d.get("ag_etiketi"),
        sayac=Sayac(**{k: v for k, v in (d.get("sayac") or {}).items() if k in Sayac.__dataclass_fields__}),
        uyarilar=[Uyari(**u) for u in d.get("uyarilar", [])], uyku_engeli=d.get("uyku_engeli"))
    simdi = time.time()
    for y in d.get("yayincilar", []):
        y = {k: v for k, v in y.items() if k in YayinciDurumu.__dataclass_fields__}
        yd = YayinciDurumu(**y)
        yd.yayin_sn = int(simdi - yd.yayin_baslangic) if yd.canli and yd.yayin_baslangic else None
        nes.yayincilar.append(yd)
    if not nes.yanit_veriyor:
        nes.durum = "yanit_vermiyor"
        nes.mesaj = f"Dinleyici yanıt vermiyor ({int(yas)} sn'dir durum yazmıyor)."
    else:
        nes.mesaj = {"calisiyor": "Dinleyici çalışıyor.", "aciliyor": "Dinleyici açılıyor...",
                     "hata": f"Dinleyici hata verdi, yeniden deneniyor: {nes.hata_mesaji or ''}",
                     "kapali": "Dinleyici kapanıyor."}.get(nes.durum, nes.durum)
    return nes


def ag_testi():
    """Proxy (ya da doğrudan) internet testi: api.kick.com'a basit GET. Hata fırlatmaz. Ağ kullanır."""
    durum = "proxy" if _ag.proxy_adresi() else "dogrudan"
    t0 = time.time()
    try:
        _oturum().get("https://api.kick.com", timeout=15)
        return AgTesti(True, int((time.time() - t0) * 1000), durum)
    except requests.RequestException as e:
        return AgTesti(False, None, durum, str(_ag_hatasi(e)))


proxy_dene = ag_testi


@dataclass
class AgGecidi:
    gecit: str | None            # algılanan varsayılan ağ geçidi (yoksa None)
    proxy: str | None            # şu an kullanılacak proxy 'http://host:port' (proxy kapalıysa None)
    ulasilabilir: bool           # proxy portu 1,5 sn içinde TCP'ye yanıt verdi mi
    kaynak: str | None           # "otomatik" (geçitten) | "elle" (ag.proxy) | None (proxy kapalı/yok)


def ag_secimi():
    """Şu an seçili ağ çıkışı (olayani.ag): `{mod: otomatik|dogrudan|proxy, secili: dogrudan|clash|telefon|eski_telefon|ek|proxy|yok,
    adres: 'http://host:port'|None, etiket: 'Ağ: doğrudan'|'Ağ: Clash'|'Ağ: telefon'|'Ağ: proxy'|'Ağ: yok'}`. İlk çağrıda aday
    denemesi 0-16 sn sürebilir (sonra önbellekli); arayüz iş parçacığından çağır. Hata fırlatmaz."""
    try:
        return _ag.durum()
    except Exception:
        return {"mod": "otomatik", "secili": "yok", "adres": None, "etiket": "Ağ: yok"}


def ag_gecidi_algila():
    """Varsayılan ağ geçidini (sudo'suz; Linux rota tablosu, Windows `route print`) ve ondan türeyen proxy adresini bulur, portu yoklar.
    Ayar proxy_otomatik kapalıysa gecit yine okunur ama proxy elle girilen adrestir. Hata fırlatmaz; ≤1,5 sn."""
    _ag.tazele()
    p, kaynak, g = _ag.proxy_cozumle(taze=True)
    if g is None:
        g = _ag.gecit_oku()
    return AgGecidi(g, p, _ag.port_acik(p), kaynak)


def adres_kontrol():
    """Webhook adresine dışarıdan sağlık GET'i (Tunel.saglikli benzeri; tüneli açıp kapatmaz). Ağ kullanır."""
    d = dr.json_oku(dr.DURUM_DOSYASI) or {}
    url = d.get("webhook_url")
    if not url:
        try:
            url = (KOK / "logs" / "webhook_adresi.txt").read_text().strip() or None
        except OSError:
            url = None
    if not url:
        return AdresTesti(False, None, None, "Webhook adresi henüz yok (dinleyici hiç açılmadı).")
    son = [y["son_mesaj_zamani"] for y in d.get("yayincilar", []) if y.get("son_mesaj_zamani")]
    son_yas = round(time.time() - max(son), 1) if son else None
    t0 = time.time()
    try:
        r = _oturum().get(url, timeout=20)
        ok = r.status_code == 200 and r.text == "ok"
        return AdresTesti(ok, int((time.time() - t0) * 1000), url, None if ok else f"Beklenmeyen cevap (HTTP {r.status_code}).",
                          son_yas)
    except requests.RequestException as e:
        return AdresTesti(False, None, url, str(_ag_hatasi(e)), son_yas)


# ---------------------------------------------------------------- olaylar
_GUN = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def bugun():
    return datetime.now(tespit_mod.TR).strftime("%Y-%m-%d")


def gunleri_listele():
    """output/ altındaki sıçrama günleri, yeniden eskiye: ['2026-11-23', ...]"""
    if not CIKTI.exists():
        return []
    return sorted((p.name for p in CIKTI.iterdir() if p.is_dir() and _GUN.match(p.name) and (p / "sira.json").exists()),
                  reverse=True)


def _meta_olay(klasor, gun, sira_an, etiketler, tol):
    m = json.loads((klasor / "meta.json").read_text(encoding="utf-8"))
    no = m["sira_no"]
    an = sira_an.get(no) or datetime.fromisoformat(m["kick_saati"]).timestamp()
    et = olaylar.etiket_bul({"yayinci": m["yayinci"], "an": an}, tol, etiketler)
    if et and et["etiket"] not in ("gercek", "sahte"):
        et = None
    vod = m.get("vod_sn")
    try:
        _ko, _kk = kesit_mod.kesit_ozeti(klasor)
    except Exception:
        _ko, _kk = {}, ""
    return Olay(
        no=no, tarih=gun, yayinci=m["yayinci"], saat=m["kick_saati"][11:19], puan=m["guc_puani"],
        vod_zamani=tespit_mod.sure_yaz(vod) if vod is not None else None, vod_sn=vod,
        en_cok_yazilanlar=[EnCok(x["mesaj"], x["adet"]) for x in m.get("en_cok_yazilanlar", [])],
        klip_sayisi=m.get("klip_linki_sayisi", 0), klip_linkleri=m.get("klip_linkleri", []),
        klasor_yolu=str(klasor), etiket=et["etiket"] if et else None, sebep=et["sebep"] if et else "",
        tur=m.get("tur", "hiz"), pencere_mesaj=m.get("pencere_mesaj_sayisi", 0),
        kesit_var=(klasor / "kesit.mp4").exists(), an=an, olay_id=m.get("olay_id", ""),
        kesit_durumu=_ko, kapak_kucuk_yol=_kk)


def olaylari_getir(gun=None, yayinci=None):
    """Bir günün sıçramaları (varsayılan: bugün), sıra numarasına göre. Diskten meta.json okur; ağ yok, hızlı."""
    gun = gun or bugun()
    if not _GUN.match(gun):
        raise AyarHatasi("Tarih YYYY-AA-GG biçiminde olmalı.")
    kok = CIKTI / gun
    if not (kok / "sira.json").exists():
        return []
    sira_an = {o["no"]: o["an"] for o in json.loads((kok / "sira.json").read_text())["olaylar"]}
    etiketler = olaylar.etiketleri_oku()
    tol = tespit_mod.ayarlar()["sogume_sn"]
    sonuc = []
    for k in sorted(kok.iterdir()):
        if k.is_dir() and (k / "meta.json").exists():
            try:
                o = _meta_olay(k, gun, sira_an, etiketler, tol)
            except (ValueError, KeyError, OSError):
                continue
            if not yayinci or o.yayinci == yayinci.lower():
                sonuc.append(o)
    return sorted(sonuc, key=lambda o: o.no)


# ---------------------------------------------------------------- video değeri (olayani/analiz/birlesik.py)
def _neden_oku(klasor):
    try:
        return json.loads((Path(klasor) / "neden_olay.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def videoluk_esigi():
    """Son puanın "videoluk" sayıldığı eşik (config.yaml analiz.videoluk_esik, varsayılan 50)."""
    try:
        return float((ayar_oku().get("analiz") or {}).get("videoluk_esik", 50))
    except (TypeError, ValueError):
        return 50.0


def olay_nedeni(tarih, no):
    """"Neden olay?" kartı verisi: neden_olay.json içeriği ya da None (henüz değerlendirilmedi).
    {puan, sinyal_puani, llm_puani|None, videoluk, gerekce, sinyal_gerekcesi, saniye (kesit içi)|None, kanca, bilesen, kare_sayisi,
    konusma_var, llm_kullanildi, llm_hata, hesap_zamani, sure}"""
    _, klasor = _olay_bul(tarih, no)
    return _neden_oku(klasor)


def olaylari_puana_gore(gun=None, yayinci=None, sadece_videoluk=False, gunler=None):
    """gunler: None (varsayılan) -> tek gün `gun` (geriye uyumlu). Liste ['2026-11-30', ...] -> o günlerin hepsi tek sıralamada;
    'hepsi' -> bütün günler (gunleri_listele()); tamsayı N -> son N gün (olay olan günlerden en yeni N). Günü d['olay'].tarih verir.
    Bir günün (ya da günlerin) olayları VİDEO DEĞERİ puanına göre azalan sırada (Olaylar ekranı varsayılanı). Hiçbir olay elenmez;
    sadece_videoluk=True yalnız "Videoluk" sekmesi içindir (puan >= videoluk_esigi()). Değerlendirilmemiş olaylar sonda, güç puanına göre.
    -> [{'olay': Olay, 'video_puani': float|None, 'videoluk': bool, 'gerekce': str, 'saniye': float|None, 'kanca': str, 'degerlendirildi': bool}]"""
    esik = videoluk_esigi()
    liste = []
    if gunler is None:
        kaynak = olaylari_getir(gun, yayinci)
    else:
        if gunler == "hepsi":
            gunler = gunleri_listele()
        elif isinstance(gunler, int) and not isinstance(gunler, bool):
            gunler = gunleri_listele()[:max(0, gunler)]
        elif not isinstance(gunler, (list, tuple)):
            raise AyarHatasi("gunler liste, 'hepsi' ya da son N gün (sayı) olmalı.")
        kaynak = [o for g in dict.fromkeys(gunler) for o in olaylari_getir(g, yayinci)]
    for o in kaynak:
        n = _neden_oku(o.klasor_yolu)
        vp = n["puan"] if n else None
        liste.append({"olay": o, "video_puani": vp, "videoluk": bool(vp is not None and vp >= esik),
                      "gerekce": (n or {}).get("gerekce", ""), "saniye": (n or {}).get("saniye"), "kanca": (n or {}).get("kanca", ""),
                      "degerlendirildi": n is not None})
    liste.sort(key=lambda d: (d["video_puani"] is None, -(d["video_puani"] or 0), -d["olay"].puan))
    return [d for d in liste if d["videoluk"]] if sadece_videoluk else liste


def video_degeri_durumu():
    """Arka plan değerlendirmesinin durumu: {'durum': 'yok'|'calisiyor'|'bitti'|'hata', 'toplam', 'islenen', 'pid', 'guncelleme', 'hata'}."""
    try:
        d = json.loads((KOK / "data" / "analiz" / "durum.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"durum": "yok"}
    if d.get("durum") == "calisiyor":
        if not sistem.surec_canli_mi(d.get("pid") or 0):
            d["durum"] = "hata"
            d["hata"] = "süreç beklenmedik biçimde kapandı"
    return d


_VD_SIRA = []                       # bekleyen tek olay işleri: [(tarih, sira, klasor)]
_VD_KILIT = threading.Lock()
_VD_SON = [None]                    # son başlatılan Popen
_VD_IS_PARCACIGI = [None]


def _vd_mesgul():
    p = _VD_SON[0]
    if p is not None and p.poll() is None:
        return True
    return video_degeri_durumu().get("durum") == "calisiyor"


def _vd_baslat(arglar, yeniden):
    (KOK / "logs").mkdir(exist_ok=True)
    cikti = open(KOK / "logs" / "analiz.log", "ab")
    try:
        pr = subprocess.Popen(sistem.agir_is_oneki(19) + [sistem.python_yolu(KOD), "-m", "olayani.analiz.birlesik"] + arglar +
                              (["--yeniden"] if yeniden else []), cwd=KOD, stdout=cikti, stderr=subprocess.STDOUT,
                              stdin=subprocess.DEVNULL, **sistem.yeni_oturum_ayari(dusuk=True), env={**os.environ, "OLAYANI_KOK": str(KOK)})
    finally:
        cikti.close()
    _VD_SON[0] = pr
    return pr.pid


def _vd_sira_isle():
    """Bekleyen tek olay işlerini, çalışan değerlendirme bitince sırayla başlatır (en çok 1 süreç)."""
    while True:
        with _VD_KILIT:
            if not _VD_SIRA:
                _VD_IS_PARCACIGI[0] = None
                return
            mesgul = _vd_mesgul()
            if not mesgul:
                _t, _n, klasor, yeniden = _VD_SIRA.pop(0)
                try:
                    _vd_baslat(["klasor", str(klasor)], yeniden)
                except OSError:
                    pass
        time.sleep(2.0)


def video_degeri_hesapla(tarih=None, sira=None, yeniden=False):
    """Video değeri değerlendirmesini AYRI süreçte, düşük öncelikle (nice 19) başlatır (Whisper -> Gemma görsel; iş bitince süreç kapanır,
    modeller bellekten çıkar). AYNI ANDA TEK değerlendirme.
      sira=None : günün (varsayılan bugün) tüm olayları. Zaten çalışıyorsa yenisini başlatmaz. -> pid (int)
      sira=N    : yalnız tarih gününün N numaralı olayı. Değerlendirme meşgulse işi sıraya alır ve 'kuyrukta' (str) döner; sıra
                  boşalınca otomatik başlar. Başladıysa -> pid (int). Aynı olay zaten sıradaysa yine 'kuyrukta'.
    yeniden=True: neden_olay.json varsa da yeniden hesapla. (Geriye uyum: ikinci konumsal argüman bool ise yeniden sayılır.)
    Sonuç neden_olay.json/meta.json'a yazılır; ilerleme video_degeri_durumu()."""
    if isinstance(sira, bool):
        sira, yeniden = None, sira
    tarih = tarih or bugun()
    if not _GUN.match(tarih):
        raise AyarHatasi("Tarih YYYY-AA-GG biçiminde olmalı.")
    if sira is None:
        if video_degeri_durumu().get("durum") == "calisiyor":
            return video_degeri_durumu().get("pid")
        return _vd_baslat(["gun", tarih], yeniden)
    if isinstance(sira, bool) or not isinstance(sira, int):
        raise AyarHatasi("Olay sırası tam sayı olmalı.")
    _, klasor = _olay_bul(tarih, sira)
    with _VD_KILIT:
        if any(k == klasor for _t, _n, k, _y in _VD_SIRA):
            return "kuyrukta"
        if _VD_SIRA or _vd_mesgul():
            _VD_SIRA.append((tarih, sira, klasor, yeniden))
            if _VD_IS_PARCACIGI[0] is None:
                t = threading.Thread(target=_vd_sira_isle, name="vd-sira", daemon=True)
                _VD_IS_PARCACIGI[0] = t
                t.start()
            return "kuyrukta"
        return _vd_baslat(["klasor", str(klasor)], yeniden)


def etiket_agirlik_ozeti():
    """Etiketlerin ağırlıklara etkisi: {'n','n_gercek','n_sahte','guven','carpan': {sinyal: x}, 'ortalama', 'metin': str}."""
    from .analiz import etiket_agirlik
    h = etiket_agirlik.hesapla()
    return {**h, "metin": etiket_agirlik.ozet_metin()}


def tespiti_calistir(yayincilar=None, klasor_yaz=True, uretim=True):
    """Bütün kayıtlı chat üzerinde tespiti elle çalıştırır (tespit.py gibi). Bildirim göndermez. Ağ yok ama
    büyük veride birkaç sn sürebilir → thread. uretim=True: yeni/puanı değişen/üretimi eksik olaylar için
    olayani.uretim.olay_klasorunu_doldur arka planda çağrılır (modül yoksa atlanır)."""
    a = tespit_mod.ayarlar()
    sluglar = [s.lower() for s in yayincilar] if yayincilar else sorted(
        {*ayar_oku()["yayincilar"], *(p.name for p in (KOK / "data" / "chat_logs").glob("*") if p.is_dir())})
    etiketler = olaylar.etiketleri_oku()
    bulunan = yeni = 0
    gunler = set()
    for s in sluglar:
        for c in tespit_mod.tespit_et(s, a):
            bulunan += 1
            gunler.add(tespit_mod.kick_saati(c["an"]).strftime("%Y-%m-%d"))
            if klasor_yaz:
                yeni_mi = not olaylar.bilinen_mi(c, a["sogume_sn"])
                yeni += yeni_mi
                gun, no, k = olaylar.numara_ver(c, a["sogume_sn"])
                eski_puan = None
                try:
                    eski_puan = json.loads((k / "meta.json").read_text(encoding="utf-8")).get("guc_puani")
                except (OSError, ValueError):
                    pass
                olaylar.meta_yaz(k, gun, no, c, olaylar.etiket_bul(c, a["sogume_sn"], etiketler))
                if uretim and (yeni_mi or eski_puan != round(c["guc"], 2) or uretim_k.doldur_gerekli_mi(k)):
                    uretim_k.doldur_siraya_ekle(k)
    return TespitSonucu(bulunan, yeni, sorted(gunler, reverse=True))


def _olay_bul(gun, no):
    sira_p = CIKTI / gun / "sira.json"
    if not _GUN.match(gun or "") or not sira_p.exists():
        raise ServisHatasi(f"{gun} için sıçrama kaydı yok.")
    kayit = next((o for o in json.loads(sira_p.read_text())["olaylar"] if o["no"] == no), None)
    klasor = next((CIKTI / gun).glob(f"{no:03d}_*"), None)
    if not kayit or not klasor or not (klasor / "meta.json").exists():
        raise ServisHatasi(f"#{no:03d} numaralı olay bulunamadı.")
    return kayit, klasor


def etiketle(tarih, no, etiket, sebep=""):
    """etiket: "gercek" | "sahte" (sahte için sebep zorunlu). Aynı olaya yeniden etiket öncekini geçersiz kılar.
    Dönüş: güncel Olay. Diske yazar, ağ yok."""
    if etiket not in ("gercek", "sahte"):
        raise AyarHatasi("Etiket 'gercek' ya da 'sahte' olmalı.")
    sebep = (sebep or "").strip()
    if etiket == "sahte" and not sebep:
        raise AyarHatasi("Sahte olarak işaretlerken bir sebep yazmalısın.")
    return _etiket_yaz(tarih, no, etiket, sebep if etiket == "sahte" else "")


def etiketi_kaldir(tarih, no):
    return _etiket_yaz(tarih, no, "yok", "")


def _etiket_yaz(tarih, no, etiket, sebep):
    kayit, klasor = _olay_bul(tarih, no)
    m = json.loads((klasor / "meta.json").read_text(encoding="utf-8"))
    c = {"yayinci": kayit["yayinci"], "an": kayit["an"], "tur": m.get("tur"), "guc": m.get("guc_puani"),
         "z": m.get("z_puani"), "normal": m.get("normal_hiz_msj_sn"), "tepe_hiz": m.get("tepe_hiz_msj_sn"),
         "pencere_mesaj": m.get("pencere_mesaj_sayisi"), "klip_sayisi": m.get("klip_linki_sayisi"),
         "en_cok": [[x["mesaj"], x["adet"]] for x in m.get("en_cok_yazilanlar", [])], "vod_sn": m.get("vod_sn")}
    olaylar.etiket_yaz(c, etiket, sebep)
    m["etiket"] = {"etiket": etiket, "sebep": sebep} if etiket != "yok" else None
    (klasor / "meta.json").write_text(json.dumps(m, ensure_ascii=False, indent=1))
    return next(o for o in olaylari_getir(tarih) if o.no == no)


VARSAYILAN_SEBEPLER = ["yayına giriş/selamlaşma", "raid", "abonelik/hediye abone", "çekiliş/komut spam", "bot/spam"]


def onceki_sebepler():
    """Daha önce yazılmış sahte sebepleri (sık kullanılandan aza) + varsayılan öneriler. Önerilerde tekrar yok."""
    sayac = {}
    for e in olaylar.etiketleri_oku():
        if e.get("etiket") == "sahte" and e.get("sebep"):
            sayac[e["sebep"]] = sayac.get(e["sebep"], 0) + 1
    kullanilan = sorted(sayac, key=lambda k: -sayac[k])
    return kullanilan + [s for s in VARSAYILAN_SEBEPLER if s not in sayac]


def klasoru_ac(klasor_yolu):
    """Klasörü dosya yöneticisinde açar (sistem.klasoru_ac). Sadece output/ altındaki klasörler."""
    yol = Path(klasor_yolu).resolve()
    if CIKTI.resolve() not in yol.parents and yol != CIKTI.resolve():
        raise ServisHatasi("Sadece çıktı klasörleri açılabilir.")
    if not yol.is_dir():
        raise ServisHatasi("Klasör bulunamadı (silinmiş olabilir).")
    if not sistem.klasoru_ac(yol):
        raise ServisHatasi("Dosya yöneticisi açılamadı; klasörü elle aç: " + str(yol))


def olay_akisi_oku(konum=0):
    """Artımlı okuma: (kayıt_sözlükleri, yeni_konum). İlk çağrıda konum=0; sonraki çağrılara dönen konumu ver.
    Dosya yoksa ([], 0). Yarım satır atlanır."""
    try:
        with open(dr.OLAY_AKISI, "rb") as f:
            if konum > f.seek(0, 2):
                konum = 0
            f.seek(konum)
            veri = f.read()
    except OSError:
        return [], 0
    son = veri.rfind(b"\n") + 1
    kayitlar = []
    for satir in veri[:son].splitlines():
        try:
            kayitlar.append(json.loads(satir))
        except ValueError:
            pass
    return kayitlar, konum + son


def bildirim_akisi(son=50):
    """Son `son` bildirim, YENİDEN ESKİYE (olay, adres değişti, webhook kapalı, bağlantı, sessizlik)."""
    kayitlar, _ = olay_akisi_oku(0)
    cikti = []
    for k in kayitlar[-son:][::-1]:
        ham = {a: b for a, b in k.items() if a not in ("zaman", "tur", "metin", "olay_no")}
        cikti.append(Bildirim(k.get("zaman", 0), k.get("tur", "uyari"), k.get("metin", ""), k.get("olay_no"), ham))
    return cikti


# ---------------------------------------------------------------- ayarlar
ESIKLER = [
    # (anahtar, bölüm, ad, açıklama, tür, min, max, birim, sıcak)
    ("esik_kat", "tespit", "Sıçrama eşiği", "Chat hızı yayıncının normalinin kaç katına çıkarsa sıçrama sayılsın. "
     "Düşürürsen daha çok, yükseltirsen daha az olay bulunur.", "float", 1.5, 50, "kat", True),
    ("min_mesaj", "tespit", "En az mesaj", "Sıçrama anında ölçüm penceresinde en az bu kadar mesaj olmalı; "
     "sessiz chat'te birkaç mesaj olay sayılmasın.", "int", 3, 1000, "mesaj", True),
    ("pencere_sn", "tespit", "Ölçüm penceresi", "Chat hızı son kaç saniyeye bakılarak ölçülsün.", "int", 2, 120, "sn", True),
    ("sogume_sn", "tespit", "Soğuma süresi", "İki sıçrama arası bundan kısaysa aynı olay sayılır (tekrar aday çıkmasın).",
     "int", 10, 1800, "sn", True),
    ("taban_dk", "tespit", "Normal hız süresi", "'Normal' hız, yayıncının son kaç dakikalık chat ortalamasından hesaplansın.",
     "int", 1, 120, "dk", True),
    ("taban_min_dk", "tespit", "En az kayıt", "Normal hızı hesaplamak için en az kaç dakikalık kayıt gerekli.",
     "int", 1, 60, "dk", True),
    ("taban_max_geri_dk", "tespit", "En fazla geriye bakış", "Normal hız en fazla kaç dakika geriye bakarak hesaplansın.",
     "int", 5, 600, "dk", True),
    ("taban_alt_sinir", "tespit", "Normal hız alt sınırı", "Normal hız bundan düşükse bu kabul edilir; çok sessiz chat'te "
     "birkaç mesaj olay sayılmasın.", "float", 0.01, 20, "msj/sn", True),
    ("bosluk_sn", "tespit", "Kayıt boşluğu", "Bu kadar saniye hiç mesaj yoksa dinleyici kapalıydı sayılır "
     "(o aralık normal hıza katılmaz).", "int", 10, 3600, "sn", True),
    ("once_sn", "tespit", "Kesit öncesi", "Olay anından kaç saniye öncesi kesite/rapora alınsın (chat geç tepki verir).",
     "int", 0, 300, "sn", True),
    ("sonra_sn", "tespit", "Kesit sonrası", "Olay anından kaç saniye sonrası alınsın.", "int", 0, 300, "sn", True),
    ("klip_sonra_sn", "tespit", "Klip linki süresi", "Olaydan sonra bu süreye kadar paylaşılan Kick klip linkleri sayılır.",
     "int", 10, 1800, "sn", True),
    ("klip_pencere_sn", "tespit", "Klip sinyali süresi", "Sadece klip linkiyle aday için: bu süre içinde...",
     "int", 10, 1800, "sn", True),
    ("klip_esik", "tespit", "Klip sinyali eşiği", "...en az bu kadar klip linki paylaşılırsa (hız sıçramasa da) listelenir.",
     "int", 1, 100, "link", True),
    ("canli_tespit", "dinleyici", "Canlı tespit", "Dinleyici çalışırken sıçramaları canlı bul, klasör aç ve bildirim gönder.",
     "bool", None, None, "", False),
    ("tespit_sn", "dinleyici", "Canlı tespit aralığı", "Canlı tespit kaç saniyede bir çalışsın.", "int", 10, 600, "sn", False),
    ("tespit_veri_saat", "dinleyici", "Canlı tespit veri süresi", "Canlı tespit son kaç saatlik chat'e baksın (hız için).",
     "int", 1, 24, "saat", False),
    ("bildirim_max_yas_sn", "dinleyici", "Bildirim yaşı", "Bundan eski olaylar için masaüstü bildirimi gönderilmez.",
     "int", 30, 3600, "sn", False),
    ("sessizlik_uyari_dk", "dinleyici", "Sessizlik uyarısı", "Yayıncı canlı ama bu kadar dakikadır mesaj yoksa uyar.",
     "int", 1, 120, "dk", False),
    ("abonelik_kontrol_sn", "dinleyici", "Abonelik kontrolü", "Kick aboneliklerini kaç saniyede bir kontrol et.",
     "int", 60, 3600, "sn", False),
    ("saglik_kontrol_sn", "dinleyici", "Tünel sağlık testi", "Tünel dışarıdan kaç saniyede bir test edilsin.",
     "int", 15, 600, "sn", False),
    ("saglik_hata_esigi", "dinleyici", "Sağlık hata eşiği", "Üst üste kaç başarısız testte tünel yeniden açılsın.",
     "int", 1, 20, "test", False),
]
_ESIK = {(b, a): (a, b, ad, ac, t, mn, mx, br, s) for a, b, ad, ac, t, mn, mx, br, s in ESIKLER}
VARSAYILANLAR = {"tespit": tespit_mod.VARSAYILAN,
                 "dinleyici": {"abonelik_kontrol_sn": 300, "saglik_kontrol_sn": 60, "saglik_hata_esigi": 3,
                               "ozet_sn": 60, "sessizlik_uyari_dk": 5, "canli_tespit": True, "tespit_sn": 45,
                               "tespit_veri_saat": 3, "bildirim_max_yas_sn": 300, "durum_sn": 5}}


def esik_bilgileri(bolum=None):
    """Her ayarın Türkçe adı/açıklaması/aralığı (arayüz formu için)."""
    return [EsikBilgisi(a, ad, ac, t, mn, mx, VARSAYILANLAR[b].get(a), br, s)
            for (b, a), (_, _, ad, ac, t, mn, mx, br, s) in _ESIK.items() if bolum in (None, b)]


def _ruamel():
    try:
        from ruamel.yaml import YAML
    except ImportError:
        raise ServisHatasi("ruamel.yaml kurulu değil (pip install ruamel.yaml).")
    y = YAML(typ="rt")
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def _config_yukle():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return _ruamel().load(f)
    except OSError as e:
        raise ServisHatasi("config.yaml okunamadı.", str(e))


def _config_yaz(veri):
    gecici = saglam.gecici_ad(CONFIG)
    with open(gecici, "w", encoding="utf-8") as f:
        _ruamel().dump(veri, f)
    os.replace(gecici, CONFIG)


def config_ayar_yaz(bolum, **alan):
    """Genel config yazıcı: config.yaml'daki `bolum` ('gecmis', 'youtube', 'oto_edit', 'tunel' ya da noktalı 'oto_edit.zoom') bölümüne
    verilen alanları yazar. Yorumlar/sıra korunur, kilitli + atomik. Değer None -> anahtar silinir. Değerler str/sayı/bool/liste/sözlük olabilir
    (sözlük/liste bütün olarak değiştirilir). Gizli bilgi (token/anahtar) için KULLANMA (.env). Geçersiz bölüm/değer -> AyarHatasi.
    -> {'bolum': str, 'yazilan': [anahtar], 'silinen': [anahtar], 'atlanan': [anahtar]}"""
    try:
        yazilan, silinen, atlanan = config_yaz_mod.yaz(CONFIG, bolum, alan)
    except ValueError as e:
        raise AyarHatasi(str(e))
    except OSError as e:
        raise ServisHatasi("config.yaml yazılamadı.", str(e))
    return {"bolum": bolum, "yazilan": yazilan, "silinen": silinen, "atlanan": atlanan}


def _duz(x):
    if isinstance(x, dict):
        return {str(k): _duz(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_duz(v) for v in x]
    return x


def _liste_guncelle(c, yeni):
    """Listeyi yerinde değiştir (yorum/boş satırlar korunsun)."""
    seq = c["yayincilar"]
    for i in reversed(range(len(seq))):
        if seq[i] not in yeni:
            del seq[i]
    for y in yeni:
        if y not in seq:
            seq.append(y)


BILDIRIM_VARSAYILAN = {"ses": True, "masaustu": True, "klip_sor": True, "sessizlik_uyar": True, "kesit_hazir": True}
BASLANGIC_VARSAYILAN = {"oturumda_baslat": False, "dinlemeyi_baslat": True, "arka_planda": True}


def ayarlari_oku():
    c = _duz(_config_yukle())
    ag = c.get("ag") or {}
    return Ayarlar(list(c.get("yayincilar") or []), (bool(ag.get("proxy_kullan")) if "mod" not in ag else _ag.mod(c)[0] != "dogrudan"), ag.get("proxy", ""),
                   {**VARSAYILANLAR["tespit"], **(c.get("tespit") or {})},
                   {**VARSAYILANLAR["dinleyici"], **(c.get("dinleyici") or {})},
                   {**BILDIRIM_VARSAYILAN, **(c.get("bildirim") or {})},
                   list((c.get("indirme") or {}).get("klasorler") or []),
                   {**BASLANGIC_VARSAYILAN, **(c.get("baslangic") or {})},
                   "maskeli" if (c.get("gorsel") or {}).get("nick_maske", True) else "gercek",
                   bool(ag.get("proxy_otomatik", True)), int(ag.get("proxy_port") or 1080))


def tespit_onizleme(esikler, son_saat=None):
    """Eşikleri KAYDETMEDEN kayıtlı chat üzerinde dener: {'toplam': n, 'yayincilar': {ad: n}}. Ayarlar ekranında
    'bu eşikle X an bulunurdu' için. son_saat: sadece son N saatin verisi (hızlı); None = bütün kayıt (büyükte sn → thread)."""
    temiz, hatalar = esikleri_dogrula("tespit", esikler)
    if hatalar:
        raise AyarHatasi("; ".join(hatalar.values()), hatalar)
    a = {**tespit_mod.ayarlar(), **temiz}
    sayi = {}
    for slug in [y.lower() for y in ayar_oku()["yayincilar"]]:
        sayi[slug] = len(tespit_mod.tespit_et(slug, a, son_saat * 3600 if son_saat else None))
    return {"toplam": sum(sayi.values()), "yayincilar": sayi}


def esikleri_dogrula(bolum, degerler):
    """degerler: {anahtar: değer}. Dönüş: (temiz_değerler, hatalar{anahtar: Türkçe mesaj}). Hata fırlatmaz."""
    temiz, hatalar = {}, {}
    for a, v in degerler.items():
        bilgi = _ESIK.get((bolum, a))
        if not bilgi:
            hatalar[a] = "Bilinmeyen ayar."
            continue
        _, _, ad, _, tur, mn, mx, br, _ = bilgi
        try:
            if tur == "bool":
                if not isinstance(v, bool):
                    raise ValueError
                temiz[a] = v
                continue
            if isinstance(v, bool):
                raise ValueError
            x = int(v) if tur == "int" and float(v) == int(float(v)) else float(v)
            if tur == "int" and not isinstance(x, int):
                raise ValueError
        except (TypeError, ValueError):
            hatalar[a] = f"{ad}: {'tam sayı' if tur == 'int' else 'sayı'} olmalı."
            continue
        if x < mn or x > mx:
            hatalar[a] = f"{ad}: {mn:g} ile {mx:g} {br} arasında olmalı."
        else:
            temiz[a] = x
    return temiz, hatalar


def _capraz(t):
    h = {}
    if t.get("taban_min_dk", 0) > t.get("taban_dk", 10):
        h["taban_min_dk"] = "En az kayıt, normal hız süresinden büyük olamaz."
    if t.get("taban_max_geri_dk", 60) < t.get("taban_dk", 10):
        h["taban_max_geri_dk"] = "En fazla geriye bakış, normal hız süresinden küçük olamaz."
    return h


def tespit_ayarla(degerler):
    """Sadece verilen eşikleri değiştirir. Canlı tespit her turda config'i okuduğu için yeniden başlatma GEREKMEZ."""
    return ayarlari_kaydet(tespit=degerler)


def uyku_engeli_oku():
    """Ayardaki mod: 'hep' (varsayılan) | 'canli' | 'kapali'. Dinleyicinin o anki gerçek durumu: durum_oku().uyku_engeli."""
    from . import uyku_engeli as ue
    try:
        return ue.mod_temizle((ayar_oku().get("dinleyici") or {}).get("uyku_engeli"))
    except (OSError, ValueError, AttributeError):
        return ue.VARSAYILAN


def uyku_engeli_ayarla(mod):
    """config.yaml dinleyici.uyku_engeli yazar (geçersiz mod ServisHatasi). Dinleyici ~60 sn içinde uygular; yeniden başlatma GEREKMEZ."""
    from . import uyku_engeli as ue
    if mod not in ue.MODLAR:
        raise ServisHatasi("Uyku engeli: hep, canli ya da kapali olmalı.")
    c = _config_yukle()
    hedef = c.setdefault("dinleyici", {})
    if hedef.get("uyku_engeli") != mod:
        hedef["uyku_engeli"] = mod
        _config_yaz(c)
    return mod


def _proxy_dogrula(p):
    return bool(re.fullmatch(r"https?://[A-Za-z0-9._-]+:\d{1,5}", p or ""))


def ayarlari_kaydet(yayincilar=None, proxy_kullan=None, proxy=None, tespit=None, dinleyici=None, bildirim=None,
                    indirme_klasorleri=None, baslangic=None, gorsel_nick=None,
                    proxy_otomatik=None, proxy_port=None):
    """Verilen alanları config.yaml'a yazar (yorumlar korunur, atomik). Geçersizse AyarHatasi (hiçbir şey yazılmaz).
    yeniden_baslatma_gerekli: dinleyici çalışıyorsa ve yayıncı/proxy/dinleyici bölümü değiştiyse True."""
    hatalar = {}
    t_temiz = d_temiz = {}
    if tespit is not None:
        t_temiz, h = esikleri_dogrula("tespit", tespit)
        hatalar.update(h)
    if dinleyici is not None:
        d_temiz, h = esikleri_dogrula("dinleyici", dinleyici)
        hatalar.update(h)
    if yayincilar is not None:
        yayincilar = [_slug(y) for y in yayincilar]
        if not yayincilar:
            hatalar["yayincilar"] = "En az bir yayıncı olmalı."
        if not all(_izin.slug_gecerli(y) for y in yayincilar):
            hatalar["yayincilar"] = "Yayıncı adı yalnız küçük harf, rakam, _ ve - içerebilir."
        if len(set(yayincilar)) != len(yayincilar):
            hatalar["yayincilar"] = "Aynı yayıncı iki kez yazılmış."
    if proxy is not None and not _proxy_dogrula(proxy):
        hatalar["proxy"] = "Proxy adresi 'http://adres:port' biçiminde olmalı."
    if proxy_port is not None and not (isinstance(proxy_port, int) and not isinstance(proxy_port, bool)
                                       and 1 <= proxy_port <= 65535):
        hatalar["proxy_port"] = "Proxy portu 1-65535 arasında bir sayı olmalı."
    for ad, deger, izinli in (("bildirim", bildirim, BILDIRIM_VARSAYILAN), ("baslangic", baslangic, BASLANGIC_VARSAYILAN)):
        if deger is not None and (not isinstance(deger, dict) or any(k not in izinli or not isinstance(v, bool)
                                                                       for k, v in deger.items())):
            hatalar[ad] = f"{ad}: bilinen anahtarlar ve true/false değerleri olmalı ({', '.join(izinli)})."
    if gorsel_nick is not None and gorsel_nick not in ("maskeli", "gercek"):
        hatalar["gorsel_nick"] = "Nick gösterimi 'maskeli' ya da 'gercek' olmalı."
    if indirme_klasorleri is not None and not all(isinstance(x, str) and Path(x).expanduser().is_dir()
                                                   for x in indirme_klasorleri):
        hatalar["indirme_klasorleri"] = "Her indirme klasörü var olan bir klasör olmalı."
    if hatalar:
        raise AyarHatasi("; ".join(hatalar.values()), hatalar)
    c = _config_yukle()
    mevcut_t = {**VARSAYILANLAR["tespit"], **_duz(c.get("tespit") or {}), **t_temiz}
    h = _capraz(mevcut_t)
    if h and t_temiz:
        raise AyarHatasi("; ".join(h.values()), h)
    degisen, yeniden = [], False
    if yayincilar is not None and yayincilar != list(c.get("yayincilar") or []):
        _liste_guncelle(c, yayincilar)
        degisen.append("yayincilar")      # çalışan dinleyici config'i izler (dinle.yayincilari_yenile): yeniden başlatma gerekmez
    ag = c.setdefault("ag", {})
    if proxy_kullan is not None and bool(ag.get("proxy_kullan")) != bool(proxy_kullan):
        ag["proxy_kullan"] = bool(proxy_kullan)
        if "mod" in ag and not str(ag["mod"]).startswith("proxy:"):
            ag["mod"] = "otomatik" if proxy_kullan else "dogrudan"      # mod, eski anahtarın önüne geçtiği için eşitle
        degisen.append("proxy_kullan")
        yeniden = True
    if proxy_otomatik is not None and bool(ag.get("proxy_otomatik", True)) != bool(proxy_otomatik):
        ag["proxy_otomatik"] = bool(proxy_otomatik)
        degisen.append("proxy_otomatik")
    if proxy_port is not None and ag.get("proxy_port") != proxy_port:
        ag["proxy_port"] = proxy_port
        degisen.append("proxy_port")
    if proxy is not None and ag.get("proxy") != proxy:
        ag["proxy"] = proxy
        degisen.append("proxy")
        yeniden = True
    for bolum, temiz in (("tespit", t_temiz), ("dinleyici", d_temiz)):
        if temiz:
            hedef = c.setdefault(bolum, {})
            for a, v in temiz.items():
                if hedef.get(a) != v:
                    hedef[a] = v
                    degisen.append(f"{bolum}.{a}")
                    yeniden = yeniden or not _ESIK[(bolum, a)][8]
    for bolum, deger in (("bildirim", bildirim), ("baslangic", baslangic)):   # dinleyiciyi etkilemez (arayüz ayarı)
        if deger:
            hedef = c.setdefault(bolum, {})
            for a, v in deger.items():
                if hedef.get(a) != v:
                    hedef[a] = v
                    degisen.append(f"{bolum}.{a}")
    if indirme_klasorleri is not None and list((c.get("indirme") or {}).get("klasorler") or []) != indirme_klasorleri:
        c.setdefault("indirme", {})["klasorler"] = list(indirme_klasorleri)
        degisen.append("indirme.klasorler")
    if gorsel_nick is not None and bool((c.get("gorsel") or {}).get("nick_maske", True)) != (gorsel_nick == "maskeli"):
        c.setdefault("gorsel", {})["nick_maske"] = gorsel_nick == "maskeli"
        degisen.append("gorsel.nick_maske")
    if not degisen:
        return AyarSonucu(True, False, "Değişiklik yok.", [])
    _config_yaz(c)
    calisiyor = surec_bul() is not None
    gerek = yeniden and calisiyor
    return AyarSonucu(True, gerek, "Ayarlar kaydedildi." + (
        " Çalışan dinleyiciye uygulanması için yeniden başlatılmalı." if gerek else ""), degisen)


def _slug(ad):
    ad = (ad or "").strip().lower()
    m = re.match(r"^(?:https?://)?(?:www\.)?kick\.com/([^/?#\s]+)", ad)      # yalnız gerçek kick.com bağlantısından ayıkla;
    return m.group(1) if m else ad                                           # "a/b", "../x" gibi girdiler olduğu gibi kalır → doğrulamada reddedilir


def yayinci_dogrula(ad):
    """Kick'te kanal var mı? Sadece GET /channels (abonelik yok). Ağ kullanır → thread.
    Bulunamazsa bulundu=False (hata fırlatmaz); ağ/zaman aşımı → AgHatasi."""
    slug = _slug(ad)
    if not re.fullmatch(r"[a-z0-9_-]{2,40}", slug):
        return YayinciDogrulama(False, slug, hata="Kullanıcı adı yalnız harf, rakam, _ ve - içerebilir.")
    api = _kick_api()
    try:
        kanallar = api.kanallar([slug])
    except requests.RequestException as e:
        raise _ag_hatasi(e)
    except RuntimeError as e:
        raise AgHatasi("Kick'ten cevap alınamadı (token/izin sorunu olabilir).", str(e))
    k = next((k for k in kanallar if k.get("slug", "").lower() == slug), None)
    if not k:
        return YayinciDogrulama(False, slug, hata=f"Kick'te '{slug}' adlı kanal bulunamadı.")
    return YayinciDogrulama(True, slug, k.get("slug"), bool((k.get("stream") or {}).get("is_live")),
                            k.get("broadcaster_user_id"))


def yayinci_ekle(ad):
    """Doğrular (ağ) ve config.yaml'a ekler. Dönüş: (YayinciDogrulama, AyarSonucu). Bulunamazsa AyarHatasi."""
    d = yayinci_dogrula(ad)
    if not d.bulundu:
        raise AyarHatasi(d.hata or "Kanal bulunamadı.", {"yayincilar": d.hata})
    mevcut = ayarlari_oku().yayincilar
    if d.ad in mevcut:
        raise AyarHatasi(f"'{d.ad}' zaten listede.", {"yayincilar": "Zaten listede."})
    return d, ayarlari_kaydet(yayincilar=[*mevcut, d.ad])


def yayinci_cikar(ad):
    slug = _slug(ad)
    mevcut = ayarlari_oku().yayincilar
    if slug not in mevcut:
        raise AyarHatasi(f"'{slug}' listede yok.")
    return ayarlari_kaydet(yayincilar=[y for y in mevcut if y != slug])


def sinirlar_oku():
    """-> {'acik': bool}. Kapalıyken (varsayılan) saatlik/günlük indirme, tarama ve önizleme veri sınırları uygulanmaz."""
    from . import sinirlar
    return {"acik": sinirlar.acik()}


def sinirlar_ayarla(acik):
    """config.yaml `sinirlar.acik` yazar; çalışan süreçler yeniden başlamadan görür. -> {'acik': bool}"""
    from . import sinirlar
    try:
        return {"acik": sinirlar.ayarla(bool(acik))}
    except OSError as e:
        raise ServisHatasi("config.yaml yazılamadı.", str(e))


def dataclass_sozluk(x):
    """Dataclass (ya da liste) → JSON'a uygun sözlük."""
    return asdict(x) if hasattr(x, "__dataclass_fields__") else [dataclass_sozluk(i) for i in x]


# =============================================================== v2: tünel, adres, istatistik, chat, yayın, üretim
@dataclass
class SonAn:
    no: int
    tarih: str
    saat: str
    puan: float
    sn_once: float               # şimdi - olay anı
    zaman: float = 0.0           # olay anı (unix)


@dataclass
class YayinciOzet:
    """Ana ekran kartı + yayıncı detayı için her şey (diskten + son yayın bilgisi). tasarim.md §15 alan adları."""
    ad: str
    canli: bool
    baslik: str
    kategori: str
    izleyici: int
    izleyici_tepe: int                   # bu yayındaki en yüksek izleyici (dinleyici/yenileme gördüğü kadarıyla)
    kucuk_resim_url: str
    kucuk_resim: str | None              # yerel önbellek yolu (data/onbellek/thumb/<ad>.jpg; çevrimdışıyken son görülen)
    avatar_url: str
    yayin_baslangic: float | None
    yayin_sn: int
    son_yayin_bitis: float               # canlı değilse son chat mesajı zamanı (0 = bilinmiyor); API bitiş vermez
    son_yayin_sure_sn: int
    bugun_mesaj: int
    bugun_an_sayisi: int
    son_an: SonAn | None
    hiz_30dk: list                       # 60 sayı, 30 sn kova, eski→yeni
    hiz_2sa: list                        # 60 sayı, 2 dk kova
    hiz_bugun: list                      # 10 dk kova, TR gün başından şimdiye
    hiz_bugun_baslangic: float
    hiz_bugun_saatlik: list              # 24 sayı (TR günü saatleri; gelecek saatler 0)
    yayin_araliklari: list               # [[bas, bit], ...] chat etkinliği aralıkları (son 48 sa; grafikte "yayın yok" için)
    kick_dogrulandi: bool                # kanal Kick'te bulundu mu (yayın bilgisi bir kez alındıysa True)
    son_mesaj_zamani: float              # 0 = hiç mesaj yok
    son_mesaj_sn_once: float
    sessiz_sn: int                       # canlı + dinleyici çalışıyor + mesaj yok: kaç sn (yoksa 0)
    son_dk_mesaj: int = 0                # son 60 sn (diskten)
    dun_ayni_saate: int = 0              # dün 00:00'dan dünün bu saatine kadar toplam ("Dünden %8 fazla" kıyası)
    avatar_yol: str = ""                    # yerel profil fotoğrafı dosyası ('' = henüz inmedi); canlı değilken kartta bu gösterilir


@dataclass
class GenelIstatistik:
    mesaj_bugun_disk: int                # bugünkü JSONL'lerin toplamı (TR günü)
    mesaj_dun: int
    mesaj_dun_ayni_saate_kadar: int      # dün 00:00 → dünün şu anki saati
    bugun_an_sayisi: int
    kayip_bugun: int                     # olası kayıp webhook isteği
    kayip_orani: float                   # 0..1  = kayıp / (mesaj + kayıp)
    dakika_toplam_mesaj: int             # son 60 sn, bütün yayıncılar
    hesaplandi: float


@dataclass
class Istatistik:
    genel: GenelIstatistik
    yayincilar: list                     # list[YayinciOzet] (config sırasıyla)


@dataclass
class YayinBilgisi:
    ad: str
    canli: bool
    baslik: str
    kategori: str
    izleyici: int
    yayin_baslangic: float | None
    yayin_sn: int | None
    thumbnail_yol: str | None            # data/onbellek/thumb/<ad>.jpg (varsa; çevrimdışıyken son görülen)
    thumbnail_url: str
    dil: str = ""
    kick_dogrulandi: bool = True         # False: Kick bu kanalı döndürmedi → arayüz "KICK'TE DEĞİL" rozeti
    son_canli_zamani: float | None = None
    yas_sn: float | None = None          # bilginin yaşı


@dataclass
class KickBaglanti:
    url: str
    tur: str                             # "kanal" (canlı) | "videolar" (VOD sayfası)
    vod_sn: float | None = None
    vod_zamani: str | None = None        # "H:MM:SS" — kullanıcıya "VOD'da 8:34:31" göstermek için
    mesaj: str = ""


@dataclass
class KesitSonucu:
    klasor_yolu: str
    kesit_yolu: str
    tasindi: bool                        # True: taşındı (aynı dosya sistemi), False: kopyalandı
    pid: int | None                      # arka plan kesit_isle süreci
    yedek_yolu: str | None = None        # eski kesit.mp4 değiştirildiyse kesit_onceki.mp4 yolu


@dataclass
class DosyaKalemi:
    ad: str                              # chat_tam.pdf | en_cok_yazilanlar.pdf | yorumlar | meta.json | kesit_bekliyor.txt | kesit.mp4 | tepki.mp4 | ses_ham.m4a | ses_kurgu.wav | taslak.mp4
    durum: str                           # var | yok | uretiliyor | hata
    yol: str | None
    adet: int | None = None              # yorumlar için PNG sayısı
    boyut: int | None = None
    mesaj: str = ""


@dataclass
class DosyaDurumu:
    klasor_yolu: str
    kalemler: list                       # list[DosyaKalemi]
    uretiliyor: bool                     # herhangi bir kalem üretiliyor
    hata_var: bool
    kesit_var: bool
    uretim_durumu: dict = field(default_factory=dict)   # backend-2 dosyası (ham)
    uretim_medya: dict = field(default_factory=dict)    # medya dosyası (ham)
    kanca: dict = field(default_factory=dict)           # kanca kaydı (ham)


# ---------------------------------------------------------------- tünel tutucu
def tunel_baslat():
    """Tünel tutucuyu (dinleyiciden bağımsız, ayrı oturum) başlatır; zaten çalışıyorsa pid'ini döner. Hızlı (~1 sn);
    adresin hazır olması 10-60 sn sürebilir → tunel_durum()'dan izle. Ağ: tutucu proxy üzerinden tünel açar."""
    try:
        return tunel_mod.tutucu_baslat()
    except OSError as e:
        raise ServisHatasi("Tünel tutucu başlatılamadı.", str(e))


def tunel_durdur(zaman_asimi=30):
    """Tutucuyu durdurur (cloudflared kapanır). UYARI: uzun süre kapalı kalırsa Cloudflare geçici tüneli siler,
    sonraki açılışta ADRES DEĞİŞİR. Bloklayıcı (<=zaman_asimi sn) → thread. Dönüş: bool (durdu mu)."""
    return tunel_mod.tutucu_durdur(zaman_asimi)


def tunel_yeniden_ac():
    """Çalışan tutucuya 'sağlayıcıyı yeniden seç / tüneli yeniden aç' ister (SIGUSR1 ya da bayrak dosyası; süreçler arası).
    Dönüş: {"ok": True} | {"ok": False, "neden": "tutucu yok"}. (Adres değişebilir; tunel_durum()'dan izle.)"""
    if not tunel_mod.tutucu_yeniden_ac():
        return {"ok": False, "neden": "tutucu yok"}
    return {"ok": True, "neden": ""}


def kick_anahtar_dogrula(client_id, client_secret):
    """Kick uygulama anahtarını id.kick.com/oauth/token (client_credentials) ile dener; proxy ayarı ag.py'den, zaman aşımı 10 sn.
    Anahtarlar loglanmaz/yazılmaz. -> {"ok": bool, "neden": str}"""
    client_id, client_secret = (client_id or "").strip(), (client_secret or "").strip()
    if not client_id or not client_secret:
        return {"ok": False, "neden": "Client ID ve Client Secret boş olamaz."}
    try:
        r = _oturum().post("https://id.kick.com/oauth/token", data={
            "grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret}, timeout=10)
    except requests.Timeout:
        return {"ok": False, "neden": "Bağlantı zaman aşımına uğradı (10 sn)."}
    except requests.RequestException as e:
        return {"ok": False, "neden": f"Kick'e ulaşılamadı ({type(e).__name__})."}
    if r.status_code == 200:
        try:
            if r.json().get("access_token"):
                return {"ok": True, "neden": ""}
        except ValueError:
            pass
        return {"ok": False, "neden": "Kick beklenmeyen yanıt verdi."}
    if r.status_code in (400, 401, 403):
        return {"ok": False, "neden": "Anahtarlar Kick tarafından reddedildi (ID/Secret yanlış)."}
    return {"ok": False, "neden": f"Kick HTTP {r.status_code} döndü."}


def tunel_durum():
    """Hızlı, ağ yok. Dinleyici kapalıyken de tünelin durumunu verir."""
    pid = tunel_mod.tutucu_pid()
    d = tunel_mod.durum_oku() or {}
    yas = time.time() - d["yazildi"] if d.get("yazildi") else None
    sh = d.get("son_saglik") if isinstance(d.get("son_saglik"), dict) else None
    kayip_bugun = int((d.get("kayip_gunluk") or {}).get(bugun(), 0))
    tur = d.get("durum") or "kapali"
    if not pid:
        tur, mesaj = "kapali", "Tünel tutucu çalışmıyor."
    elif yas is not None and yas > 30:
        tur, mesaj = "yanit_vermiyor", f"Tünel tutucu yanıt vermiyor ({int(yas)} sn'dir durum yazmıyor)."
    else:
        mesaj = {"calisiyor": "Tünel açık.", "aciliyor": "Tünel açılıyor...", "yeniden_aciliyor": "Tünel yeniden açılıyor...",
                 "hata": f"Tünel hatası: {d.get('hata_mesaji') or ''}"}.get(tur, tur)
    return TunelDurumu(
        calisiyor=bool(pid), durum=tur, mesaj=mesaj, pid=pid, webhook_url=d.get("webhook_url"),
        acik=bool(pid and d.get("acik")), son_saglik=SaglikTesti(sh["zaman"], sh["basarili"]) if sh else None,
        alici_hazir=bool(pid and d.get("alici_hazir")), adres_degisti_zamani=d.get("adres_degisti_zamani"),
        eski_adres=d.get("eski_adres"), acilis_zamani=d.get("acilis_zamani"),
        yeniden_acma_sayisi=int(d.get("yeniden_acma_sayisi") or 0), kayip_bugun=kayip_bugun,
        kayip_toplam=int(d.get("kayip_toplam") or 0), hata_mesaji=d.get("hata_mesaji"), saglayici=d.get("saglayici"),
        dosya_yasi_sn=round(yas, 1) if yas is not None else None,
        son_mesaj_sn_once=round(time.time() - _son_chat_yazimi(), 1) if _son_chat_yazimi() else 0.0)


# ---------------------------------------------------------------- adres onayı
def _son_chat_yazimi():
    """Chat kayıt dosyalarından en yeni yazım zamanı (yerel saat; sadece stat)."""
    en = None
    if (KOK / "data" / "chat_logs").exists():
        for d in (KOK / "data" / "chat_logs").iterdir():
            for f in d.glob("*.jsonl") if d.is_dir() else []:
                try:
                    m = f.stat().st_mtime
                except OSError:
                    continue
                en = m if en is None or m > en else en
    return en


def _canli_var(dd):
    if isinstance(dd, dict) and dd.get("yayincilar") and dd.get("yazildi", 0) > time.time() - 120:
        return any(y.get("canli") for y in dd["yayincilar"])
    bilgi, yas = yb_mod.oku()
    return bool(yas is not None and yas < 600 and any(b.get("canli") for b in bilgi.values()))


def adres_durumu():
    """Uyarı bandı + doğrulama verisi (hızlı, ağ yok; doğrulama durumunu gerekirse diske yazar)."""
    s = surec_bul()
    dd = dr.json_oku(dr.DURUM_DOSYASI)
    dd = dd if isinstance(dd, dict) else None
    ozet = adres_mod.ozet(
        dinleyici_calisiyor=bool(s), canli_var=_canli_var(dd if s else None),
        son_mesaj_zamani=_son_chat_yazimi(), dinleyici_baslangic=(dd or {}).get("baslangic_zamani") if s else None)
    dg = ozet.get("dogrulama") or {}
    eslem = {"dogrulaniyor": "dogrulaniyor", "dogrulandi": "cozuldu", "mesaj_gelmedi": "zaman_asimi"}
    son = _son_chat_yazimi() or 0.0
    onay = ozet["onay_zamani"] or 0
    return AdresDurumu(ozet["mevcut"], ozet["onayli"], ozet["degisti"], ozet["onaylandi_mi"], ozet["onay_zamani"],
                       ozet["adres_degisti_zamani"], dg.get("durum"), dg.get("mesaj", ""),
                       not ozet["onaylandi_mi"], eslem.get(dg.get("durum"), "bekliyor"), son if onay and son > onay else 0.0)


def adres_onaylandi(adres=None):
    """Kullanıcı 'Güncelledim' dedi: şu anki (ya da verilen) adres 'onaylı' olarak kaydedilir ve doğrulama başlar:
    ilk geçerli webhook mesajı gelene kadar 'dogrulaniyor'. Dönüş: güncel AdresDurumu. Hızlı, ağ yok."""
    if not adres_mod.onayla(adres):
        raise ServisHatasi("Henüz bir webhook adresi yok. Önce tüneli başlat.")
    return adres_durumu()


# ---------------------------------------------------------------- yayın bilgisi
def _yayin_bilgi_nesnesi(ad, b, yas):
    bas = b.get("yayin_baslangic")
    return YayinBilgisi(ad, bool(b.get("canli")), b.get("baslik", ""), b.get("kategori", ""), int(b.get("izleyici") or 0),
                        bas, int(time.time() - bas) if bas and b.get("canli") else None, b.get("thumbnail_yol"),
                        b.get("thumbnail_url", ""), b.get("dil", ""), b.get("bulundu", True), b.get("son_canli_zamani"),
                        round(yas, 1) if yas is not None else None)


def yayin_bilgisi_oku():
    """Dosyadan (ağ yok, hızlı) {yayinci: YayinBilgisi}. Dinleyici çalışıyorsa 60 sn'de bir kendisi yeniler; kapalıysa
    yayin_bilgisi_yenile()'yi thread'de çağır."""
    bilgi, yas = yb_mod.oku()
    return {ad: _yayin_bilgi_nesnesi(ad, b, yas) for ad, b in bilgi.items()}


_son_deneme = {"t": 0.0}


def yayin_bilgisi_yenile(en_az_aralik_sn=50):
    """Kick /channels'tan yenile (AĞ → thread). Dosya `en_az_aralik_sn`'den tazeyse istek atmaz. Dönüş: yayin_bilgisi_oku()."""
    _, yas = yb_mod.oku()
    if (yas is not None and yas < en_az_aralik_sn) or time.time() - _son_deneme["t"] < en_az_aralik_sn:
        return yayin_bilgisi_oku()      # hız sınırı: başarılı ya da başarısız her deneme arası en az 50 sn
    _son_deneme["t"] = time.time()
    api = _kick_api()
    try:
        yb_mod.yenile(api, ayar_oku()["yayincilar"])
    except requests.RequestException as e:
        raise _ag_hatasi(e)
    except RuntimeError as e:
        raise AgHatasi("Kick'ten cevap alınamadı (token/izin sorunu olabilir).", str(e))
    return yayin_bilgisi_oku()


# ---------------------------------------------------------------- olay yardımcıları
def _olay_coz(olay):
    """Olay | (tarih, no) | {'tarih','no'} → Olay."""
    if isinstance(olay, Olay):
        return olay
    if isinstance(olay, dict):
        tarih, no = olay.get("tarih"), olay.get("no")
    else:
        tarih, no = olay
    o = next((x for x in olaylari_getir(tarih) if x.no == no), None)
    if not o:
        raise ServisHatasi(f"#{no} numaralı olay bulunamadı.")
    return o


def olay_klasoru(olay):
    return Path(_olay_coz(olay).klasor_yolu)


def kick_url(yayinci):
    """Yayıncının Kick sayfası: canlıysa kanal (kick.com/<ad>), değilse videolar sayfası. Ağ yok (yayın bilgisi dosyasından)."""
    slug = _slug(yayinci)
    if not _izin.slug_gecerli(slug):
        raise ServisHatasi("Geçersiz yayıncı adı.")
    b = yayin_bilgisi_oku().get(slug)
    canli = bool(b and b.canli and (b.yas_sn is None or b.yas_sn < 600))
    return f"https://kick.com/{slug}" if canli else f"https://kick.com/{slug}/videos"


def olay_kick_url(olay):
    """Olayın Kick bağlantısı + VOD zamanı. Yayın hâlâ sürüyorsa kanal sayfası, bittiyse videolar sayfası.
    TEK YER: VOD bağlantısı belgelenince sadece burası değişir. vod_zamani: 'VOD'da H:MM:SS'."""
    o = _olay_coz(olay)
    b = yayin_bilgisi_oku().get(o.yayinci)
    canli = bool(b and b.canli and (b.yas_sn is None or b.yas_sn < 600) and b.yayin_baslangic and o.an >= b.yayin_baslangic)
    if canli:
        return KickBaglanti(f"https://kick.com/{o.yayinci}", "kanal", o.vod_sn, o.vod_zamani,
                            "Yayın sürüyor: kanalda geri sar ya da klip al.")
    return KickBaglanti(f"https://kick.com/{o.yayinci}/videos", "videolar", o.vod_sn, o.vod_zamani,
                        "Yayın kaydını (VOD) aç ve gösterilen dakikaya git." if o.vod_zamani else "VOD zamanı bilinmiyor.")


# ---------------------------------------------------------------- chat
def chat_akisi(yayinci, son=300):
    """Son `son` mesaj (eskiden yeniye) → chat.ChatSayfa(mesajlar, imlec). Diskten, ağ yok."""
    return chat_mod.chat_akisi(_slug(yayinci), son)


def chat_yeni(yayinci, imlec, en_fazla=2000):
    """İmleçten sonraki yeni mesajlar → chat.ChatSayfa (yeni imleç dahil). Arayüz 1 sn'de bir çağırabilir."""
    return chat_mod.chat_yeni(_slug(yayinci), imlec, en_fazla)


def chat_son(yayinci, n=300):
    """tasarım adı: chat_akisi(yayinci, n) ile aynı."""
    return chat_akisi(yayinci, n)


def chat_akisi_oku(yayinci, konum):
    """tasarım adı: chat_yeni(yayinci, imlec) ile aynı (konum = imlec metni)."""
    return chat_yeni(yayinci, konum)


def olay_chat(olay, once=60, sonra=60, kova_sn=5, en_fazla=6000):
    """Olay çevresindeki chat: [olay anı - once, olay anı + sonra] → chat.OlayChat(mesajlar, hiz=HizSerisi, ...)."""
    o = _olay_coz(olay)
    bas, son = o.an - once, o.an + sonra
    mesajlar, kesildi = chat_mod.aralik_mesajlari(o.yayinci, bas, son, en_fazla)
    return chat_mod.OlayChat(mesajlar, chat_mod.hiz_serisi(mesajlar, bas, son, kova_sn, o.an), o.an, bas, son, kesildi)


# ---------------------------------------------------------------- istatistik (diskten)
_olay_onbellek = {"t": 0, "v": None}


def _olay_ozeti():
    """{yayinci: (bugun_an_sayisi, SonAn|None)} — 10 sn önbellekli. Son an: son 7 günün en yenisi."""
    if time.time() - _olay_onbellek["t"] < 10 and _olay_onbellek["v"] is not None:
        return _olay_onbellek["v"]
    sonuc, simdi = {}, time.time()
    for gun in gunleri_listele()[:7]:
        for o in olaylari_getir(gun):
            n, son = sonuc.get(o.yayinci, (0, None))
            n += gun == bugun()
            if son is None or o.an > son.zaman:
                son = SonAn(o.no, gun, o.saat, o.puan, simdi - o.an, o.an)
            sonuc[o.yayinci] = (n, son)
    _olay_onbellek.update(t=time.time(), v=sonuc)
    return sonuc


_avatar = {}


def _avatar_url(slug):
    """Profil resmi URL'si: önce avatar önbelleği (resmi /users), yoksa chat kaydındaki broadcaster.profile_picture (kuyruktan 1 mesaj; önbellekli). Yoksa ''."""
    a = avatar_mod.url(slug)
    if a:
        return a
    if slug not in _avatar:
        try:
            s = chat_mod.chat_akisi(slug, 1)
            bulundu = ""
            dosyalar = sorted((KOK / "data" / "chat_logs" / slug).glob("*.jsonl"))
            if s.mesajlar and dosyalar:
                with open(dosyalar[-1], "rb") as f:
                    f.seek(max(0, f.seek(0, 2) - 8192))
                    son = f.read().splitlines()[-1]
                bulundu = ((json.loads(son).get("veri") or {}).get("broadcaster") or {}).get("profile_picture") or ""
            _avatar[slug] = bulundu
        except (OSError, ValueError, IndexError):
            _avatar[slug] = ""
    return _avatar[slug]


def yayinci_avatar(ad):
    """Yayıncının yerel profil fotoğrafı dosya yolu; yoksa ''. Ağ yok."""
    return avatar_mod.yol(_slug(ad))


def yayinci_ozet(ad, _hazir=None):
    """Tek yayıncının özeti → YayinciOzet. Diskten (+ önbellekli yayın bilgisi); ağ yok."""
    slug = _slug(ad)
    if _hazir is None:
        ist_mod.guncelle()
    simdi = time.time()
    r = ist_mod.yayinci_istatistigi(slug, simdi)
    n_an, son_an = _olay_ozeti().get(slug, (0, None))
    ham, _ = yb_mod.oku()
    b = ham.get(slug) or {}
    canli = bool(b.get("canli"))
    bas = b.get("yayin_baslangic") if canli else None
    son = r["son_mesaj_zamani"] or 0
    baslangiclar = [datetime.fromisoformat(k["baslangic"].replace("Z", "+00:00")).timestamp()
                    for k in _yayin_mod._oku() if k.get("yayinci") == slug]
    bitis = 0 if canli else float(son)
    onceki = [t for t in baslangiclar if t <= bitis] if bitis else []
    dd = dr.json_oku(dr.DURUM_DOSYASI)
    sessiz = 0
    if isinstance(dd, dict) and surec_bul():
        y = next((y for y in dd.get("yayincilar", []) if y.get("ad") == slug), None)
        sessiz = int((y or {}).get("sessiz_dk") or 0) * 60
    return YayinciOzet(
        slug, canli, b.get("baslik", ""), b.get("kategori", ""), int(b.get("izleyici") or 0), int(b.get("izleyici_tepe") or 0),
        b.get("thumbnail_url", ""), b.get("thumbnail_yol"), _avatar_url(slug), bas,
        int(simdi - bas) if bas else 0, bitis, int(bitis - max(onceki)) if onceki else 0,
        r["bugun_mesaj"], n_an, son_an, r["hiz_30dk"], r["hiz_2sa"], r["hiz_bugun"], r["hiz_bugun_baslangic"],
        r["hiz_bugun_saatlik"], r["yayin_araliklari"], b.get("bulundu", True) if b else True, float(son), round(simdi - son, 1) if son else 0.0,
        sessiz, sum(r["hiz_30dk"][-2:]), r["dun_ayni_saate"], avatar_mod.yol(slug))


def hiz_serisi(ad, aralik="30dk"):
    """Mesaj hızı serisi (diskten). aralik: '30dk' (60x30 sn) | '2sa' (60x2 dk) | 'bugun' (10 dk kova) | 'saatlik' (24).
    Dönüş: {'baslangic': unix, 'kova_sn': int, 'sayilar': [...]}."""
    ist_mod.guncelle()
    o = yayinci_ozet(ad, _hazir=True)
    simdi = time.time()
    if aralik == "30dk":
        return {"baslangic": simdi // 30 * 30 - 59 * 30, "kova_sn": 30, "sayilar": o.hiz_30dk}
    if aralik == "2sa":
        return {"baslangic": simdi // 120 * 120 - 59 * 120, "kova_sn": 120, "sayilar": o.hiz_2sa}
    if aralik == "bugun":
        return {"baslangic": o.hiz_bugun_baslangic, "kova_sn": 600, "sayilar": o.hiz_bugun}
    if aralik == "saatlik":
        return {"baslangic": o.hiz_bugun_baslangic, "kova_sn": 3600, "sayilar": o.hiz_bugun_saatlik}
    raise AyarHatasi("aralik '30dk', '2sa', 'bugun' ya da 'saatlik' olmalı.")


def istatistik_oku():
    """Ana ekranın tek çağrılık verisi: Istatistik(genel, yayincilar=[YayinciOzet]). Diskten, artımlı önbellek
    (data/onbellek/istatistik.json). Dinleyici kapalıyken de dolu. İlk çağrı büyük kayıtta birkaç sn sürebilir → thread;
    sonrakiler ms. Ağ yok."""
    ist_mod.guncelle()
    simdi = time.time()
    sonuc = [yayinci_ozet(s, _hazir=True) for s in [y.lower() for y in ayar_oku()["yayincilar"]]]
    toplam = sum(o.bugun_mesaj for o in sonuc)
    ist_ham = [ist_mod.yayinci_istatistigi(o.ad, simdi) for o in sonuc]
    dun = sum(r["dun_mesaj"] for r in ist_ham)
    dun_ayni = sum(r["dun_ayni_saate"] for r in ist_ham)
    kayip = tunel_durum().kayip_bugun
    return Istatistik(GenelIstatistik(toplam, dun, dun_ayni, sum(o.bugun_an_sayisi for o in sonuc), kayip,
                                      round(kayip / (toplam + kayip), 4) if toplam + kayip else 0.0,
                                      sum(o.son_dk_mesaj for o in sonuc), simdi), sonuc)


# ---------------------------------------------------------------- üretim: kesit ekleme ve dosya durumu
def kesit_ekle(olay, dosya_yolu, degistir=False):
    """Kullanıcının indirdiği klibi olay klasörüne kesit.mp4 olarak TAŞIR (aynı dosya sisteminde; değilse KOPYALAR) ve
    arka planda (ayrı süreç) olayani.medya.kesit_isle(klasor)'u başlatır. İlerleme: olay_dosya_durumu(olay).
    kesit.mp4 zaten varsa `degistir=True` olmadan ServisHatasi. Hızlı olay; kopyalama büyük dosyada sn sürebilir → thread."""
    k = olay_klasoru(olay)
    ham = Path(dosya_yolu).expanduser()
    sembolik = ham.is_symlink()      # sembolik bağ: asla TAŞIMA (hedef dosya başka yerde kalmalı), KOPYALA
    kaynak = ham.resolve()
    if not kaynak.is_file():
        raise ServisHatasi("Klip dosyası bulunamadı.", str(kaynak))
    if kaynak.suffix.lower() != ".mp4":
        raise AyarHatasi("Kesit .mp4 dosyası olmalı.")
    hedef = k / "kesit.mp4"
    if hedef.exists() and not degistir:
        raise ServisHatasi("Bu olayın kesiti zaten var. Değiştirmek istiyorsan onay ver.")
    yedek = None
    if hedef.exists() and kaynak != hedef.resolve():
        yedek = k / "kesit_onceki.mp4"      # tek yedek; varsa üzerine yazılır
        os.replace(hedef, yedek)
    if hedef.exists() and kaynak == hedef.resolve():
        tasindi = False
    elif not sembolik and os.stat(kaynak).st_dev == os.stat(k).st_dev:
        os.replace(kaynak, hedef)
        tasindi = True
    else:
        gecici = k / "kesit.mp4.kopya"
        shutil.copy2(kaynak, gecici)
        os.replace(gecici, hedef)
        tasindi = False
    return KesitSonucu(str(k), str(hedef), tasindi, uretim_k.kesit_baslat(k), str(yedek) if yedek else None)


def kesit_isle_yeniden(olay):
    """Klasörde kesit.mp4 varken medya işini yeniden başlatır (hata sonrası 'tekrar dene'). Dönüş: pid."""
    k = olay_klasoru(olay)
    if not (k / "kesit.mp4").exists():
        raise ServisHatasi("Bu olayda kesit.mp4 yok.")
    return uretim_k.kesit_baslat(k)


def uretimi_yenile(olay):
    """PDF/yorum/kesit_bekliyor üretimini yeniden sıraya alır (idempotent). Hemen döner; False: zaten sırada."""
    return uretim_k.doldur_siraya_ekle(olay_klasoru(olay))


def olay_dosya_durumu(olay):
    """Olay klasörünün kontrol listesi (hızlı, diskten) → DosyaDurumu. Kalemler: chat_tam.pdf, en_cok_yazilanlar.pdf,
    yorumlar (adet), meta.json, kesit_bekliyor.txt, kesit.mp4, tepki.mp4, ses_ham.m4a, ses_kurgu.wav, taslak.mp4;
    her biri var/yok/uretiliyor/hata + yol."""
    k = olay_klasoru(olay)
    kalemler = [DosyaKalemi(**x) for x in uretim_k.dosya_durumu(k)]
    for ad in ("kesit_genis.mp4", "kapak.jpg"):
        p = k / ad
        kalemler.append(DosyaKalemi(ad, "var" if p.is_file() else "yok", str(p) if p.is_file() else None, None,
                                    p.stat().st_size if p.is_file() else None))
    kd = k / "klipler"
    kl = sorted(kd.glob("izleyici_*.mp4")) if kd.is_dir() else []
    kalemler.append(DosyaKalemi("klipler", "var" if kl else "yok", str(kd) if kl else None, len(kl), sum(x.stat().st_size for x in kl) or None))
    ham = lambda ad: (lambda d: d if isinstance(d, dict) else {})(dr.json_oku(k / ad))
    return DosyaDurumu(str(k), kalemler, any(x.durum == "uretiliyor" for x in kalemler),
                       any(x.durum == "hata" for x in kalemler), (k / "kesit.mp4").exists(),
                       ham("uretim_durumu.json"), ham("uretim_medya.json"), uretim_k.kanca_durumu(k))


# =============================================================== v2: olay ayrıntısı, arama, klip eşleştirme
@dataclass
class OlayAyrinti:
    olay: Olay
    dosyalar: dict                       # {ad: {durum: hazir|uretiliyor|bekleniyor|beklemede|hata|yok, boyut, yol, hata_mesaji, adet}}
    yorumlar: list                       # list[str] PNG yolları (01.png ...)
    yorum_kaynaklari: list               # uretim_durumu.json'daki yorum kayıtları (dosya, mesaj, nick, grup ...) [] olabilir
    en_cok_yazilanlar: list              # list[EnCokAyrinti] (en fazla 10)
    hiz_serisi_olay: list                # 121 sayı: olay anı -60..+60 sn, 1 sn kova
    pencere_baslangic: float
    pencere_bitis: float
    kick_url: str
    vod_etiket: str                      # "8:34:31" ya da ""
    klip_bekliyor: bool                  # kesit.mp4 henüz yok
    isaretli_mesaj_sayisi: int           # küfür/kişisel bilgi işaretli mesaj (pencerede)
    mesaj_sayisi: int


@dataclass
class EnCokAyrinti:
    metin: str
    adet: int
    farkli_kisi: int
    ornekler: list                       # orijinal yazımdan en çok 3 örnek


_DOSYA_ESLEM = {"var": "hazir", "yok": "bekleniyor", "uretiliyor": "uretiliyor", "hata": "hata"}


def _anahtar(icerik):
    try:
        from .uretim import grup
        return grup.anahtar(icerik)[0]
    except Exception:
        return (icerik or "").strip().lower()


def olay_ayrinti(olay, chat_dahil=True):
    """Olay detay ekranı için her şey (diskten; ±60 sn chat'i okur → ms-onlarca ms). Ağ yok."""
    o = _olay_coz(olay)
    d = olay_dosya_durumu(o)
    dosyalar = {}
    for x in d.kalemler:
        durum = _DOSYA_ESLEM.get(x.durum, x.durum)
        if x.durum == "yok" and x.ad in ("tepki.mp4", "ses_ham.m4a", "ses_kurgu.wav", "taslak.mp4", "kapak.jpg") and not d.kesit_var:
            durum = "beklemede"          # kesit gelmeden üretilemez
        dosyalar[x.ad] = {"durum": durum, "boyut": x.boyut or 0, "yol": x.yol or "", "hata_mesaji": x.mesaj, "adet": x.adet or 0}
    k = Path(o.klasor_yolu)
    yorumlar = sorted(str(p) for p in (k / "yorumlar").glob("*.png")) if (k / "yorumlar").is_dir() else []
    kaynaklar = (d.uretim_durumu or {}).get("yorumlar") or []
    pb, pbit = o.an - 25, o.an + 10
    try:
        from .uretim import veri
        meta = json.loads((k / "meta.json").read_text(encoding="utf-8"))
        pb, pbit = veri.pencere(meta)[:2]
    except Exception:
        pass
    ec, isaretli, n = [], 0, 0
    hiz = [0] * 121
    if chat_dahil:
        msj, _ = chat_mod.aralik_mesajlari(o.yayinci, pb, pbit, 20000)
        n = len(msj)
        gr = {}
        for m in msj:
            g = gr.setdefault(_anahtar(m.icerik), {"adet": 0, "kisi": set(), "orn": {}})
            g["adet"] += 1
            g["kisi"].add(m.nick)
            g["orn"][m.icerik.strip()] = g["orn"].get(m.icerik.strip(), 0) + 1
            isaretli += bool(m.isaret.get("kufur") or m.isaret.get("kisisel"))
        for a, g in sorted(gr.items(), key=lambda x: -x[1]["adet"])[:10]:
            ec.append(EnCokAyrinti(re.sub(r"\be:(\w+)", r":\1:", a), g["adet"], len(g["kisi"]), [t for t, _ in sorted(g["orn"].items(), key=lambda x: -x[1])[:3]]))
        for m in chat_mod.aralik_mesajlari(o.yayinci, o.an - 60, o.an + 60, 20000)[0]:
            i = int(m.zaman - (o.an - 60))
            if 0 <= i <= 120:
                hiz[i] += 1
    kb = olay_kick_url(o)
    return OlayAyrinti(o, dosyalar, yorumlar, kaynaklar, ec, hiz, pb, pbit, kb.url, o.vod_zamani or "",
                       not d.kesit_var, isaretli, n)


def olay_ilerleme(olay):
    """Üretim ilerlemesi (hızlı): {'uretiliyor': bool, 'asama': 'doldur'|'kesit'|'', 'hazir': n, 'toplam': n, 'hata': [ad,...],
    'medya': <uretim_medya.json ham>, 'uretim': <uretim_durumu.json ham>}."""
    d = olay_dosya_durumu(olay)
    kd = dr.json_oku(Path(d.klasor_yolu) / "kesit_durumu.json")
    otomatik = isinstance(kd, dict) and kd.get("durum") not in (None, "yok", "kapali") and kd.get("kaynak") != "elle"
    # klipler isteğe bağlı (toplama girmez, bilgi olarak kalemlerde); kesit_genis yalnız otomatik kesitte beklenir; kapak kesitle gelir
    sayilacak = [x for x in d.kalemler if x.ad != "klipler" and (x.ad != "kesit_genis.mp4" or otomatik)
                 and (d.kesit_var or x.ad not in ("tepki.mp4", "ses_ham.m4a", "ses_kurgu.wav", "taslak.mp4", "kapak.jpg"))]
    asama = "kesit" if uretim_k.calisiyor_mu(d.klasor_yolu, "kesit") else "doldur" if uretim_k.calisiyor_mu(d.klasor_yolu, "doldur") else ""
    return {"uretiliyor": d.uretiliyor, "asama": asama, "hazir": sum(x.durum == "var" for x in sayilacak),
            "toplam": len(sayilacak), "hata": [x.ad for x in d.kalemler if x.durum == "hata"],
            "medya": d.uretim_medya, "uretim": d.uretim_durumu}


def _durum_yorumlari(k):
    d = dr.json_oku(k / "uretim_durumu.json")
    return list(d.get("yorumlar") or []) if isinstance(d, dict) else []


def yorumlari_yenile(olay, sadece=None):
    """Yorum görsellerini yeniden (farklı) seçtirir; eskiler yorumlar_onceki/'ne yedeklenir (geri almak için).
    sadece=[1, 3]: yalnız bu görseller (01.png=1; 1'den başlar) yenilenir, diğerleri aynen kalır; yeni seçilen mesaj
    eskisiyle ya da kalan görsellerdeki mesajlarla aynı olmaz (en çok 5 deneme). Bloklayıcı (sn) → thread.
    Dönüş: güncel PNG yolları [str]."""
    k = olay_klasoru(olay)
    try:
        from . import uretim
        f = uretim.yorumlari_yeniden_sec
    except (ImportError, AttributeError):
        raise ServisHatasi("Yorum üretimi henüz hazır değil.")
    y = k / "yorumlar"
    yedek = k / "yorumlar_onceki"
    if y.is_dir() and any(y.glob("*.png")):
        shutil.rmtree(yedek, ignore_errors=True)
        shutil.copytree(y, yedek)
    if not sadece:
        return [str(p) for p in f(k)]
    degisecek = {int(i) for i in sadece}
    eski = _durum_yorumlari(k)
    eski_n = len(list(yedek.glob("*.png"))) if yedek.is_dir() else 0
    if not eski_n:
        return [str(p) for p in f(k)]
    if not degisecek <= set(range(1, eski_n + 1)):
        raise AyarHatasi(f"Görsel numarası 1 ile {eski_n} arasında olmalı.")
    kalan_mesaj = {r.get("mesaj") for n, r in enumerate(eski, 1) if n not in degisecek}
    eski_mesaj = {r.get("mesaj") for n, r in enumerate(eski, 1) if n in degisecek}
    yeni = []
    for _ in range(5):
        f(k)
        yeni = _durum_yorumlari(k)
        yeni_mesaj = {r.get("mesaj") for n, r in enumerate(yeni, 1) if n in degisecek}
        if not (yeni_mesaj & (kalan_mesaj | eski_mesaj)):
            break
    for n in range(1, max(eski_n, len(yeni)) + 1):          # yeni turdan değişmeyecekleri eskiyle değiştir, fazlalığı sil
        hedef = y / f"{n:02d}.png"
        if n > eski_n:
            hedef.unlink(missing_ok=True)
        elif n not in degisecek and (yedek / f"{n:02d}.png").exists():
            shutil.copy2(yedek / f"{n:02d}.png", hedef)
    birlesik = [(yeni[n - 1] if n in degisecek and n <= len(yeni) else (eski[n - 1] if n <= len(eski) else None))
                for n in range(1, eski_n + 1)]
    d = dr.json_oku(k / "uretim_durumu.json")
    if isinstance(d, dict):
        d["yorumlar"] = [r for r in birlesik if r]
        try:
            dr.atomik_yaz(k / "uretim_durumu.json", d)
        except OSError:
            pass
    return sorted(str(p) for p in y.glob("*.png"))


def yorumlari_geri_al(olay):
    """yorumlari_yenile'den önceki görselleri geri koyar. Dönüş: bool (yedek vardı)."""
    k = olay_klasoru(olay)
    yedek = k / "yorumlar_onceki"
    if not yedek.is_dir():
        return False
    shutil.rmtree(k / "yorumlar", ignore_errors=True)
    shutil.move(str(yedek), str(k / "yorumlar"))
    return True


def olayi_yeniden_uret(olay, dosya=None):
    """PDF/yorum/kesit_bekliyor üretimini yeniden başlatır (arka plan, hemen döner). Klasörde kesit.mp4 varsa ve
    dosya None ya da medya dosyasıysa medya işi de yeniden başlar. Dönüş: {'doldur': bool, 'kesit_pid': int|None}."""
    k = olay_klasoru(olay)
    medya = dosya in ("tepki.mp4", "ses_ham.m4a", "ses_kurgu.wav", "taslak.mp4")
    sonuc = {"doldur": False, "kesit_pid": None}
    if not medya:
        sonuc["doldur"] = uretim_k.doldur_siraya_ekle(k)
    if (medya or dosya is None) and (k / "kesit.mp4").exists():
        sonuc["kesit_pid"] = uretim_k.kesit_baslat(k)
    return sonuc


def olay_toplam_boyut():
    """output/ klasörünün toplam boyutu (bayt) — 'Disk kullanımı' göstergesi. Büyük çıktıda yüzlerce ms → thread."""
    t = 0
    for dp, _, fs in os.walk(CIKTI):
        for f in fs:
            try:
                t += os.stat(os.path.join(dp, f)).st_size
            except OSError:
                pass
    return t


def olay_filtre(tarih_aralik=None, yayincilar=None, etiket=None, puan_min=None, puan_max=None, siralama="no"):
    """Olay listesi filtresi (meta.json'dan). tarih_aralik=(bas,son) 'YYYY-MM-DD' (dahil) ya da None=bugün;
    etiket: 'gercek'|'sahte'|'yok'(etiketsiz)|None; siralama: 'no'|'puan'|'yeni'|'eski'. Dönüş: [Olay]."""
    gunler = gunleri_listele()
    if tarih_aralik:
        bas, son = tarih_aralik
        gunler = [g for g in gunler if bas <= g <= son]
    else:
        gunler = [bugun()]
    sec = {y.lower() for y in yayincilar} if yayincilar else None
    out = []
    for g in gunler:
        for o in olaylari_getir(g):
            if sec and o.yayinci not in sec:
                continue
            if etiket and (o.etiket or "yok") != etiket:
                continue
            if puan_min is not None and o.puan < puan_min or puan_max is not None and o.puan > puan_max:
                continue
            out.append(o)
    anahtar = {"puan": lambda o: -o.puan, "yeni": lambda o: -o.an, "eski": lambda o: o.an}.get(siralama, lambda o: (o.tarih, o.no))
    return sorted(out, key=anahtar)


def olay_ara(metin, filtreler=None):
    """Olaylarda metin arar: yayıncı adı, 'en çok yazılanlar' ve (kısa pencere) chat içeriği. filtreler: olay_filtre
    argümanları (dict). Dönüş: [{'olay': Olay, 'eslesen': [str, ...]}] (eşleşen metinler en çok 3). Chat taraması
    yüzlerce olayda yavaş olabilir → thread."""
    q = (metin or "").strip().lower()
    if not q:
        return []
    sonuc = []
    for o in olay_filtre(**(filtreler or {})):
        es = [e.metin for e in o.en_cok_yazilanlar if q in e.metin.lower()]
        if q in o.yayinci or str(o.no) == q.lstrip("#0") :
            es.append(o.yayinci)
        if not es:
            try:
                es = [m.icerik for m in chat_mod.aralik_mesajlari(o.yayinci, o.an - 25, o.an + 10, 5000)[0]
                      if q in m.icerik.lower()][:3]
            except OSError:
                es = []
        if es:
            sonuc.append({"olay": o, "eslesen": es[:3]})
    return sonuc


# ---------------------------------------------------------------- klip eşleştirme (indirme izleyici = olayani/indirme.py)
_izleyici = None


def _iz():
    global _izleyici
    from . import indirme
    if _izleyici is None:
        _izleyici = indirme.IndirmeIzleyici()
    return _izleyici


@dataclass
class KlipAday:
    olay_klasoru: str
    tarih: str
    no: int
    yayinci: str
    kick_saati: str
    fark_dk: float
    kesit_var: bool
    guc: float = 0.0                     # olayın güç puanı
    etiket: str | None = None            # None | "gercek" | "sahte"


@dataclass
class KlipBulgusu:
    dosya: str
    boyut: int
    zaman: str
    adaylar: list = field(default_factory=list)    # list[KlipAday], en olası önce


def klip_tara():
    """İndirme klasörlerinde yeni, tamamlanmış, olaya uyan ve sorulmamış videolar (hızlı; 5 sn'de bir çağır).
    Dönüş: [KlipBulgusu(dosya, boyut, zaman, adaylar=[KlipAday(olay_klasoru, tarih, no, yayinci, kick_saati, fark_dk,
    kesit_var, guc, etiket)])]. Dinleyici açıkken aynı bulgu olay akışına 'klip_bulundu' olarak da yazılır."""
    onbellek, sonuc = {}, []
    for b in _iz().tara():
        adaylar = []
        for a in b.adaylar:
            tarih = Path(a.olay_klasoru).parent.name
            if tarih not in onbellek:
                try:
                    onbellek[tarih] = {o.no: o for o in olaylari_getir(tarih)}
                except ServisHatasi:
                    onbellek[tarih] = {}
            o = onbellek[tarih].get(a.no)
            adaylar.append(KlipAday(a.olay_klasoru, tarih, a.no, a.yayinci, a.kick_saati, a.fark_dk, a.kesit_var,
                                    o.puan if o else 0.0, o.etiket if o else None))
        sonuc.append(KlipBulgusu(b.dosya, b.boyut, b.zaman, adaylar))
    return sonuc


def klip_bilgisi(dosya):
    """İndirilen klibin bilgisi (ağ yok; ffprobe/ffmpeg → thread): {sure_sn, genislik, yukseklik, fps, boyut,
    kucuk_resim_yolu (data/onbellek/klip_kucuk/<ad>.jpg, ortadan tek kare)}. Sembolik bağ/dosya olmayan → ServisHatasi."""
    from .medya import arac
    yol = Path(dosya)
    try:
        b = arac.kesit_bilgisi(yol)
    except (RuntimeError, OSError, KeyError, ValueError) as e:
        raise ServisHatasi("Klip dosyası okunamadı.", str(e))
    v = b.get("video") or {}
    klasor = KOK / "data" / "onbellek" / "klip_kucuk"
    klasor.mkdir(parents=True, exist_ok=True)
    import hashlib
    st = yol.stat()
    kucuk = klasor / (hashlib.sha1(f"{yol}{st.st_size}{int(st.st_mtime)}".encode()).hexdigest()[:16] + ".jpg")
    if not kucuk.exists():
        r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-protocol_whitelist", "file", "-ss", str(max(0.0, b["sure_sn"] / 2)),
                            "-i", str(yol), "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", str(kucuk)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
        if r.returncode != 0 or not kucuk.exists():
            kucuk = None
    return {"sure_sn": b["sure_sn"], "genislik": v.get("genislik", 0), "yukseklik": v.get("yukseklik", 0),
            "fps": v.get("fps", 0.0), "boyut": b["boyut_bayt"], "kucuk_resim_yolu": str(kucuk) if kucuk else None}


def klip_eslestir(dosya, tarih, no, degistir=False):
    """'Evet, #no'nun klibi': dosyayı kesit.mp4 yapar (kesit_ekle) ve izleyiciye 'kabul' yazar. Dönüş: KesitSonucu."""
    r = kesit_ekle((tarih, no), dosya, degistir)
    _iz().isaretle(dosya, "kabul")
    return r


def klip_yoksay(dosya):
    """'Bu klip değil': dosya bir daha sorulmaz."""
    _iz().isaretle(dosya, "red")


def klip_sonra(dosya):
    """'Sonra': hiçbir şey kaydetmez (dosya yeniden sorulabilir). Arayüz kendi oturumunda gizler."""
    return None


# ---------------------------------------------------------------- canlı önizleme (ayrıntı: docs/servis_api.md "Canlı önizleme")
from . import onizleme as _oz   # noqa: E402


def onizleme_baslat(sahte=None):
    """Önizleme iş parçacıklarını başlatır (arayüz açılışında bir kez). sahte=True: ağsız taklit mod."""
    _oz.baslat(sahte)
    return True


def onizleme_durdur():
    _oz.durdur()


def onizleme_ayar_oku():
    return _oz.ayar_oku()


def onizleme_ayar_dogrula(ayar):
    """-> (temiz_ayar, hatalar {alan: Türkçe metin})."""
    return _oz.ayar_dogrula(ayar)


def onizleme_ayar_kaydet(**alan):
    """kart_sikligi_sn, detay_video, kapali, gunluk_sinir_mb. Geçersizse AyarHatasi(.hatalar). Anında geçerli."""
    return _oz.ayar_kaydet(**alan)


def onizleme_kullanim():
    return _oz.kullanim()


def onizleme_tahmin(canli_sayisi, kart_sn=None):
    return _oz.tahmin(canli_sayisi, kart_sn)


def kart_kare(kanal):
    return _oz.kart_kare(kanal)


def onizleme_gorunur(acik):
    _oz.gorunur(acik)


def onizleme_detay_acik(kanal):
    return _oz.detay_acik(kanal)


def onizleme_adresi(kanal, zorla=False):
    """zorla=True: detay_video=False iken de adres verir (tek seferlik [Videoyu aç]); kapali=True ya da günlük sınır doluysa yine vermez."""
    return _oz.adresi(kanal, zorla)


def onizleme_mpv_secenekleri():
    return _oz.mpv_secenekleri()


def onizleme_konum(kanal, time_pos, chat_zamani=None):
    """chat_zamani (isteğe bağlı): ekranda gösterilen en yeni chat satırının created_at'i -> sonuca gosterilen_kayma_sn eklenir."""
    return _oz.konum(kanal, time_pos, chat_zamani)


def canli_geride_sn(kanal):
    return _oz.canli_geride_sn(kanal)


def chat_kaymasi_sn(kanal):
    return _oz.chat_kaymasi_sn(kanal)


def onizleme_canliya_atlandi(kanal):
    _oz.canliya_atlandi(kanal)


def onizleme_chat_al(kanal, en_fazla=500):
    return _oz.chat_al(kanal, en_fazla)


def onizleme_durumu(kanal):
    return _oz.durumu(kanal)


def onizleme_bekci_durumu():
    """-> {durdu: bool, rss_mb, esik_mb, zaman}; uygulama RSS'i eşiği (onizleme.bekci_mb) aşınca durdu=True (önizleme durur)."""
    return _oz.bekci_durumu()


def onizleme_bekci_yeniden_ac():
    """Kullanıcı "Önizlemeyi aç" dedi: bekçi bayrağını kaldırır (ayar dosyası değişmez). -> onizleme_bekci_durumu() sözlüğü."""
    return _oz.bekci_yeniden_ac()


def onizleme_hwdec_bildir(hwdec_current, codec=""):
    """Arayüz: mpv oynamaya başlayınca m.hwdec_current'i bir kez bildirir (log). -> "donanim" | "yazilim"."""
    return _oz.hwdec_bildir(hwdec_current, codec)


def onizleme_olaylari(imlec=0):
    return _oz.olaylari_al(imlec)


def onizleme_dinle(fonksiyon):
    return _oz.dinle(fonksiyon)


def onizleme_bayt_bildir(kanal, bayt):
    """Gerek yok: bütün bayt yerel vekilde sayılır (çift saymamak için işlem yapmaz)."""
    return False


def onizleme_sahte_canli(sluglar):
    """Yalnız sahte modda: hangi kanallar canlı sayılsın (None = hepsi)."""
    _oz.sahte_canli_ayarla(sluglar)


# ---------------------------------------------------------------- bağlantı (HEDEF E) + geçmiş yayınlar (HEDEF B) — servis_ek.py
from .servis_ek import (baglanti_durumu, sabit_adres_kur, sabit_adrese_gec, sabit_adres_durumu, chat_bosluklari, ngrok_anahtari_kaydet, ngrok_anahtari_var_mi,  # noqa: E402,F401
                        gecmis_servislerini_baslat)


def __getattr__(ad):
    """gecmis_api tembel yüklenir: numpy/PIL/analiz zinciri açılışta belleğe girmesin (arayüz belleği)."""
    if ad == "gecmis_api":
        from .gecmis import api as _m
        globals()["gecmis_api"] = _m
        return _m
    raise AttributeError(f"module {__name__!r} has no attribute {ad!r}")


# ---------------------------------------------------------------- Kick hesabı / kurulum sihirbazı / Tailscale / sınırlar — servis_kurulum.py
from .servis_kurulum import (kick_hesap_durumu, kick_bagla_baslat, kick_bagla_iptal, kick_baglanti_kes, kick_anahtar_kaydet, kick_kurulum_denetle,  # noqa: E402,F401
                             tailscale_durumu, tailscale_kur, tailscale_giris_baslat, tailscale_funnel_ac, tailscale_sec)
