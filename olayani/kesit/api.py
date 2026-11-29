"""Servis API'si (arayüz için, hızlı/diskten). docs/servis_api.md §13. servis.py bunları yeniden dışa aktarır."""
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from ..kick_api import KOD, KOK
from ..kilit import tutan_pid, tutuluyor
from . import ayar as ayarlar
from . import ortak as o


# ---------------------------------------------------------------- veri sınıfları
@dataclass
class MotorDurumu:
    durum: str = "kapali"        # calisiyor|iniyor|bekliyor_engel|duraklatildi|kapali|hata
    neden: str = ""              # engel3|kullanici|disk|ayar|arac_yok|ag|""
    neden_metni: str = ""
    engel_bitis: float = 0.0
    ardisik_engel: int = 0
    bekleyen_sayi: int = 0
    bos_alan_bayt: int = 0
    internet_var: bool = True
    mesaj: str = ""
    pid: int = 0
    sonraki_deneme: float = 0.0
    aktif_is: dict = field(default_factory=dict)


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
    toplam_boyut_bayt: int = 0
    saatlik_kalan: int = 20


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
class KesitDurumu:
    olay: dict = field(default_factory=dict)
    durum: str = "yok"
    yuzde: int = 0
    hiz_bps: int = 0
    kalan_sn: int = 0
    sira: int = 0
    asama: str = ""
    kaynak: str = ""
    kalite: str = ""
    alt_kalite: bool = False
    kismi: bool = False
    boyut_bayt: int = 0
    sure_sn: float = 0.0
    deneme: int = 0
    hata_kodu: str = ""
    hata_kisa: str = ""
    hata: str = ""
    sonraki_deneme: float = 0.0
    engel_bitis: float = 0.0
    pencere: dict = field(default_factory=dict)
    pencere_sonuc: dict = field(default_factory=dict)   # kesit_baslangic_sn/_epoch, kesit_bitis_sn/_epoch, bitis_nedeni, chat_normal_an_*, tepki_an_*, notlar
    gercek_baslangic_ofseti: float = 0.0
    isaretler: dict = field(default_factory=dict)
    kapak_yol: str = ""
    kapak_kucuk_yol: str = ""
    klip_sayisi: int = 0
    klipler: list = field(default_factory=list)
    dosyalar: dict = field(default_factory=dict)
    guncelleme: float = 0.0


@dataclass
class KesitSonucu2:
    girdi: bool
    reddedildi_nedeni: str          # ""|engel|duraklatildi|saatlik_sinir|zaten_var
    durum: KesitDurumu


# ---------------------------------------------------------------- motor süreci
def motor_pid():
    return tutan_pid(o.KILIT) if tutuluyor(o.KILIT) else None


def motor_baslat():
    """Motoru ayrı oturumda başlatır (çalışıyorsa pid'ini döner). ~1 sn."""
    pid = motor_pid()
    if pid:
        return pid
    py = (KOD / ".venv" / "Scripts" / "python.exe" if os.name == "nt"
          else KOD / ".venv" / "bin" / "python")
    (KOK / "logs").mkdir(exist_ok=True)
    o.KLASOR.mkdir(parents=True, exist_ok=True, mode=0o700)
    cikti = open(KOK / "logs" / "kesit_cikti.log", "ab")
    try:
        pr = subprocess.Popen([str(py if py.exists() else sys.executable), "-m", "olayani.kesit_servisi"], cwd=KOD,
                              stdout=cikti, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True,
                              env={**os.environ, "OLAYANI_KOK": str(KOK)})
    finally:
        cikti.close()
    time.sleep(1.0)
    return motor_pid() or pr.pid


def motor_durdur(zaman_asimi=20):
    pid = motor_pid()
    if not pid:
        return True
    try:
        if os.name == "nt":
            _komut(komut="durdur")
        else:
            import signal
            os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    bitis = time.time() + zaman_asimi
    while time.time() < bitis:
        if not motor_pid():
            return True
        time.sleep(0.3)
    return False


def _komut(**c):
    o.KOMUTLAR.mkdir(parents=True, exist_ok=True, mode=0o700)
    gecici = o.KOMUTLAR / f".{uuid.uuid4().hex}.tmp"
    fd = os.open(gecici, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(c, ensure_ascii=False))
    os.replace(gecici, o.KOMUTLAR / f"{time.time():.3f}_{uuid.uuid4().hex[:6]}.json")


def motor_devam():
    _komut(komut="devam")
    return True


def motor_duraklat():
    _komut(komut="duraklat")
    return True


def _motor_ham():
    d = o.json_oku(o.MOTOR_DURUM, {}) or {}
    return d if isinstance(d, dict) else {}


def motor_durumu():
    d = _motor_ham()
    pid = motor_pid()
    taze = d.get("yazildi") and time.time() - d["yazildi"] <= 30
    if not pid or not taze:
        return MotorDurumu(durum="kapali", mesaj="Otomatik kesit motoru çalışmıyor.", neden_metni="Otomatik kesit motoru çalışmıyor.",
                           pid=pid or 0, bekleyen_sayi=len((o.json_oku(o.KUYRUK, {}) or {}).get("isler", [])))
    return MotorDurumu(durum=d.get("durum", "calisiyor"), neden=d.get("neden", ""), neden_metni=d.get("neden_metni", ""),
                       engel_bitis=d.get("engel_bitis", 0.0), ardisik_engel=d.get("ardisik_engel", 0),
                       bekleyen_sayi=d.get("bekleyen_sayi", 0), bos_alan_bayt=d.get("bos_alan_bayt", 0),
                       internet_var=d.get("internet_var", True), mesaj=d.get("mesaj", ""), pid=pid,
                       sonraki_deneme=d.get("sonraki_deneme", 0.0), aktif_is=d.get("aktif_is") or {})


def kuyruk_ozeti():
    d = _motor_ham()
    ay = ayarlar.oku()
    a = d.get("aktif_is") or {}
    aktif = ({k: a.get(k, 0) for k in ("tarih", "no", "yayinci", "puan", "durum", "yuzde", "hiz_bps", "kalan_sn", "asama")}
             if a.get("tur") == "kesit" else {})
    sira = [x for x in d.get("kuyruk", []) if x.get("tur") == "kesit"]
    kul = int(d.get("saat_kullanim", 0))
    sinir = int(d.get("saat_sinir", ay["saatlik_sinir"]))
    return KuyrukOzeti(aktif=aktif, siradakiler=[{k: x[k] for k in ("tarih", "no", "yayinci", "puan", "sira")} for x in sira[:3]],
                       bekleyen_sayi=int(d.get("bekleyen_sayi", 0)), bugun_inen=int(d.get("bugun_inen", 0)),
                       bugun_basarisiz=int(d.get("bugun_basarisiz", 0)), bugun_boyut_bayt=int(d.get("bugun_boyut_bayt", 0)),
                       saat_kullanim=kul, saat_sinir=sinir, toplam_boyut_bayt=_toplam_boyut(), saatlik_kalan=max(0, sinir - kul))


_boyut_onb = [0.0, 0]


def _toplam_boyut():
    """output/ içindeki kesit dosyalarının toplamı; 60 sn önbellekli (yalnız kesit*.mp4 + klipler)."""
    if time.time() - _boyut_onb[0] < 60:
        return _boyut_onb[1]
    t = 0
    try:
        for g in o.CIKTI.iterdir():
            for k in g.iterdir() if g.is_dir() else []:
                for ad in ("kesit.mp4", "kesit_genis.mp4"):
                    try:
                        t += (k / ad).stat().st_size
                    except OSError:
                        pass
    except OSError:
        pass
    _boyut_onb[:] = [time.time(), t]
    return t


# ---------------------------------------------------------------- olay başına
def _klasor(tarih, no=None):
    k = o.olay_klasoru(tarih, no)
    if not k:
        from ..servis import ServisHatasi
        raise ServisHatasi("Olay klasörü bulunamadı.")
    return k


def klipleri_oku(kl):
    ks = o.json_oku(Path(kl) / "klipler" / "klipler.json", []) or []
    out = []
    for k in ks:
        if isinstance(k, dict):
            out.append(KlipKaydi(**{a: k.get(a, v) for a, v in KlipKaydi().__dict__.items()}))
    return out


def _isaretler(kl, d):
    mj = o.json_oku(kl / "uretim_medya.json", {}) or {}
    pen = d.get("pencere") or {}
    an_kesit = (pen.get("kesit") or {}).get("once_sn", 0)
    an_genis = (pen.get("genis") or {}).get("once_sn", 0)
    ofs = d.get("gercek_baslangic_ofseti") or 0
    t = mj.get("tepki") if isinstance(mj.get("tepki"), dict) else {}
    tepki = float(t.get("baslangic_sn") or 0)
    olay_k = max(0.0, an_kesit - ofs)
    fark = an_genis - an_kesit
    bolumler = []
    ta = mj.get("taslak") if isinstance(mj.get("taslak"), dict) else {}
    for b in (ta.get("bolumler") or []):
        if isinstance(b, dict) and {"ad", "baslangic_sn", "bitis_sn"} <= set(b):
            bolumler.append({"ad": b["ad"], "baslangic_sn": b["baslangic_sn"], "bitis_sn": b["bitis_sn"]})
    return {"kesit": {"olay_sn": round(olay_k, 2), "tepki_sn": round(tepki, 2)},
            "genis": {"olay_sn": round(olay_k + fark, 2), "tepki_sn": round(tepki + fark, 2)},
            "taslak": {"olay_sn": float(ta.get("olay_sn") or 0), "tepki_sn": float(ta.get("tepki_sn") or 0), "bolumler": bolumler}}


def _durum_nesnesi(kl, bilgi, motor=None, tam=True):
    d = o.json_oku(kl / "kesit_durumu.json", {}) or {}
    ay = ayarlar.oku()
    kesit_var = (kl / "kesit.mp4").is_file()
    durum = d.get("durum")
    if not durum:
        durum = "hazir" if kesit_var else ("kapali" if not (ay["acik"] and ay["yayincilar"].get(bilgi["yayinci"], True)) else "yok")
        d.setdefault("kaynak", "elle" if kesit_var else "")
    motor = motor if motor is not None else _motor_ham()
    sira = 0
    if durum == "kuyrukta":
        if motor.get("durum") == "duraklatildi":
            durum = "duraklatildi"
        for x in motor.get("kuyruk", []):
            if x.get("tarih") == bilgi["tarih"] and x.get("no") == bilgi["no"] and x.get("tur") == "kesit":
                sira = x["sira"]
    boyut = 0
    try:
        boyut = (kl / "kesit.mp4").stat().st_size
    except OSError:
        pass
    ks = KesitDurumu(olay={"tarih": bilgi["tarih"], "no": bilgi["no"], "yayinci": bilgi["yayinci"]}, durum=durum, sira=sira, boyut_bayt=boyut)
    for a in ("yuzde", "hiz_bps", "kalan_sn", "asama", "kaynak", "kalite", "alt_kalite", "kismi", "deneme", "hata_kodu", "hata_kisa",
              "hata", "sonraki_deneme", "engel_bitis", "pencere", "pencere_sonuc", "gercek_baslangic_ofseti", "dosyalar", "guncelleme"):
        if a in d and d[a] is not None:
            setattr(ks, a, d[a])
    ks.sure_sn = float(((d.get("dosyalar") or {}).get("kesit.mp4") or {}).get("sure") or 0)
    if (kl / "kapak.jpg").is_file():
        ks.kapak_yol = str(kl / "kapak.jpg")
    if (kl / "kapak_kucuk.jpg").is_file():
        ks.kapak_kucuk_yol = str(kl / "kapak_kucuk.jpg")
    if tam:
        ks.klipler = klipleri_oku(kl)
        ks.klip_sayisi = sum(1 for k in ks.klipler if k.durum == "hazir")
        if ks.pencere:
            ks.isaretler = _isaretler(kl, d)
    return ks


def kesit_durumu(tarih, no=None):
    kl = _klasor(tarih, no)
    return _durum_nesnesi(kl, o.klasor_bilgisi(kl))


def kesit_ozeti(klasor, motor=None):
    """Liste satırı için kısa sözlük + kapak_kucuk_yol (hızlı). Servis Olay nesnesine bunu koyar."""
    kl = Path(klasor)
    b = o.klasor_bilgisi(kl)
    if not b:
        return {"durum": "yok", "yuzde": 0, "sira": 0, "kalite": "", "alt_kalite": False, "hata_kisa": "",
                "sonraki_deneme": 0, "engel_bitis": 0}, ""
    s = _durum_nesnesi(kl, b, motor, tam=False)
    return ({"durum": s.durum, "yuzde": s.yuzde, "sira": s.sira, "kalite": s.kalite, "alt_kalite": s.alt_kalite,
             "hata_kisa": s.hata_kisa, "sonraki_deneme": s.sonraki_deneme, "engel_bitis": s.engel_bitis}, s.kapak_kucuk_yol)


def kesit_ilerleme(tarih, no=None):
    s = kesit_durumu(tarih, no)
    return {"durum": s.durum, "yuzde": s.yuzde, "hiz_bps": s.hiz_bps, "kalan_sn": s.kalan_sn, "asama": s.asama, "sira": s.sira}


def kesit_al(tarih, no=None, yeniden=False, on_pay_sn=None, son_pay_sn=None, min_sure_sn=None, max_sure_sn=None,
             genis_on_sn=None, genis_son_sn=None, genis=True, kesit=True, kesit_once_sn=None, kesit_sonra_sn=None,
             genis_once_sn=None, genis_sonra_sn=None):
    """Yeni ad: on_pay_sn/son_pay_sn/min_sure_sn/max_sure_sn/genis_on_sn/genis_son_sn. Eski adlar (kesit_once_sn=on_pay_sn,
    genis_once_sn=genis_on_sn, genis_sonra_sn=genis_son_sn) kabul edilir; kesit_sonra_sn artık yok sayılır."""
    kl = _klasor(tarih, no)
    b = o.klasor_bilgisi(kl)
    pencere = {a: v for a, v in (("on_pay_sn", on_pay_sn), ("son_pay_sn", son_pay_sn), ("min_sure_sn", min_sure_sn),
                                 ("max_sure_sn", max_sure_sn), ("genis_on_sn", genis_on_sn), ("genis_son_sn", genis_son_sn),
                                 ("kesit_once_sn", kesit_once_sn), ("kesit_sonra_sn", kesit_sonra_sn),
                                 ("genis_once_sn", genis_once_sn), ("genis_sonra_sn", genis_sonra_sn)) if v is not None}
    pencere = ayarlar.eski_adlari_cevir(pencere)
    h = ayarlar.dogrula(pencere)
    if h:
        from ..servis import AyarHatasi
        raise AyarHatasi("Pencere süresi geçersiz: " + "; ".join(h.values()), h)
    if (kl / "kesit.mp4").is_file() and not yeniden and kesit:
        return KesitSonucu2(False, "zaten_var", _durum_nesnesi(kl, b))
    _komut(komut="al", tarih=b["tarih"], no=b["no"], yeniden=bool(yeniden), pencere=pencere, genis=bool(genis), kesit=bool(kesit))
    m = _motor_ham()
    neden = ""
    if m.get("durum") == "duraklatildi":
        neden = "duraklatildi"
    elif m.get("durum") == "bekliyor_engel":
        neden = "engel"
    elif m.get("saat_kullanim", 0) >= m.get("saat_sinir", 1 << 30):
        neden = "saatlik_sinir"
    return KesitSonucu2(not neden, neden, _durum_nesnesi(kl, b))


def kesit_toplu_al(liste, yeniden=False):
    e = a = 0
    for t, n in liste:
        try:
            r = kesit_al(t, n, yeniden=yeniden)
        except Exception:
            a += 1
            continue
        if r.reddedildi_nedeni == "zaten_var":
            a += 1
        else:
            e += 1
    return {"eklenen": e, "atlanan": a}


def kesit_tekrar_dene(tarih, no=None):
    kl = _klasor(tarih, no)
    b = o.klasor_bilgisi(kl)
    _komut(komut="tekrar", tarih=b["tarih"], no=b["no"])
    return True


def izleyici_klipleri(tarih, no=None):
    return klipleri_oku(_klasor(tarih, no))


def izleyici_klibi_tekrar(tarih, no, dosya):
    import re
    if not re.match(r"^izleyici_\d\d\.mp4$", str(dosya)):
        return False
    b = o.klasor_bilgisi(_klasor(tarih, no))
    _komut(komut="klip_tekrar", tarih=b["tarih"], no=b["no"], dosya=str(dosya))
    return True


# ---------------------------------------------------------------- disk
def _olay_klasorleri():
    try:
        for g in sorted(o.CIKTI.iterdir()):
            if g.is_dir() and o.TARIH_RE.match(g.name):
                for k in sorted(g.iterdir()):
                    if k.is_dir() and o.KLASOR_RE.match(k.name):
                        yield g.name, k
    except OSError:
        return


def disk_kullanimi(gun=30):
    from datetime import date
    sinir = date.fromordinal(date.today().toordinal() - gun).isoformat()
    kesit = genis = klip = diger = es = eb = 0
    for tarih, k in _olay_klasorleri():
        for p in k.rglob("*"):
            try:
                if p.is_symlink() or not p.is_file():
                    continue
                n = p.stat().st_size
            except OSError:
                continue
            if p.name == "kesit.mp4":
                kesit += n
            elif p.name == "kesit_genis.mp4":
                genis += n
                if tarih < sinir:
                    es += 1
                    eb += n
            elif "klipler" in p.parts:
                klip += n
            else:
                diger += n
    try:
        bos = shutil.disk_usage(o.CIKTI if o.CIKTI.exists() else KOK).free
    except OSError:
        bos = 0
    return {"kesit_bayt": kesit, "genis_bayt": genis, "klip_bayt": klip, "diger_bayt": diger, "bos_bayt": bos,
            "eski_genis_sayisi": es, "eski_genis_bayt": eb}


def eski_genis_sil(gun=30, onay=True):
    """Yalnız kesit_genis.mp4 dosyalarını siler (gun günden eski olay klasörlerinde). onay=False: silmeden sayar."""
    from datetime import date
    sinir = date.fromordinal(date.today().toordinal() - int(gun)).isoformat()
    s = b = 0
    for tarih, k in _olay_klasorleri():
        p = k / "kesit_genis.mp4"
        if tarih < sinir and p.is_file() and not p.is_symlink() and o.yol_icinde(p, o.CIKTI):
            try:
                n = p.stat().st_size
                if onay:
                    p.unlink()
                s += 1
                b += n
            except OSError:
                pass
    _boyut_onb[0] = 0
    return {"silinen": s, "bayt": b}


# ---------------------------------------------------------------- ayar / bildirim
def kesit_ayarlari_oku():
    return ayarlar.oku()


def kesit_ayarlari_kaydet(**alan):
    return ayarlar.kaydet(**alan)


def kesit_ayar_dogrula(ayarlari):
    return ayarlar.dogrula(ayarlari)


def kesit_bildirimleri(konum=0):
    """Artımlı okuma: (kayıtlar, yeni_konum)."""
    try:
        with open(o.BILDIRIMLER, "rb") as f:
            if konum > f.seek(0, 2):
                konum = 0
            f.seek(konum)
            veri = f.read()
    except OSError:
        return [], 0
    son = veri.rfind(b"\n") + 1
    out = []
    for s in veri[:son].splitlines():
        try:
            out.append(json.loads(s))
        except ValueError:
            pass
    return out, konum + son


# takma adlar (eski adlar)
kesit_motoru_baslat = motor_baslat
kesit_motoru_durdur = motor_durdur
kesit_motoru_durum = motor_durumu
kesit_motoru_devam = motor_devam
kesit_kuyrugu = kuyruk_ozeti
kesit_disk_kullanimi = disk_kullanimi
eski_genisleri_sil = eski_genis_sil
