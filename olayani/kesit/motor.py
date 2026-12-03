"""Otomatik kesit motoru (ayrı süreçte çalışır: python -m olayani.kesit_servisi).
Kuyruk kalıcıdır (data/kesit/kuyruk.json); tek indirme; medya zinciri ayrı iş parçacığında."""
import json
import math
import os
import re
import queue
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from pathlib import Path

from .. import durum as dr
from .. import olaylar
from .. import oncelik
from .. import sistem
from ..kick_api import KOD, KOK
from . import ayar as ayarlar
from . import kaynak as kn
from . import ortak as o
from .. import sinirlar
from .. import bellek

log = o.log
SIRA = ["vod", "vod", "ytdlp", "canli", "ytdlp"]     # deneme sırasına göre kaynak (canlı yalnız yayın sürüyorsa)
MAX_DENEME = 5
ENGEL_BEKLEME_SN = 1800
VOD_BEKLE_SN = 600
VOD_BEKLE_MAX_SN = 86400
KLIP_ARALIK_SN = 300
MEDYA_MIN_BOS_MB = 2500         # medya işi (en çok ~1,5 GB) ancak bu kadar boş bellek varken başlar
MEDYA_BEKLE_SN = 2 * 3600
DENEME_CARPANI = 3            # saatlik toplam deneme tavanı = saatlik_sinir x 3 (0 baytlık denemeler için)
VOD_CANLI_BEKLE_SN = 240      # yayın sürerken VOD henüz yoksa: 4 dk'da bir
VOD_CANLI_MAX_SN = 3600       # ...en çok 1 saat
GEC_BASLAMA_SN = 20           # VOD ilk segmenti olaydan en çok bu kadar sonra başlıyorsa eldekiyle kes
KLIP_PENCERE_SN = 900
MIN_BOS_BAYT = 2 * 1024 ** 3
PENCERE_ANAHTAR = ("on_pay_sn", "son_pay_sn", "min_sure_sn", "max_sure_sn", "genis_on_sn", "genis_son_sn")
TEPKI_MIN_ARTIS_DB = 3.0      # tepki penceresi çevresine göre en az bu kadar yüksek değilse "tepki yok" sayılır
YEDEK_SONRA_SN = 10           # chat de tepki de bulunamazsa bitiş = sıçrama + bu kadar sn
TEPKI_ARAMA_SONRA_SN = 20     # tepki, sıçramadan en çok bu kadar sn sonrasına kadar aranır
KLIP_DOSYA_RE = re.compile(r"^izleyici_\d\d\.mp4$")


def _sayi_ok(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and 0 <= v <= 600


def _simdi():
    return time.time()


class Motor:
    def __init__(self):
        self.k = threading.RLock()
        self.isler = []
        self.durumlar = {}           # klasor -> kesit_durumu sözlüğü (bellek önbelleği)
        self.aktif = {}
        self.iptal = False
        self.ardisik_engel = 0
        self.engel_bitis = 0.0
        self.duraklatildi = ""       # "" | engel3 | kullanici | disk
        self.hata = ("", "")
        self.gecmis = []             # {zaman, olay, tur, ok, bayt}
        self.medya_k = queue.Queue()
        self.hiz = kn.Hiz()
        self.kota_atla = ""
        self.ag_ok = _simdi()
        self.ag_hata = 0.0
        self.akis_konum = None
        self.son_tarama = 0.0
        self.son_yazilan = {}
        self._yukle()

    # ------------------------------------------------------------------ kalıcılık
    def _yukle(self):
        d = o.json_oku(o.KUYRUK, {}) or {}
        self.isler = [j for j in d.get("isler", []) if isinstance(j, dict) and o.yol_icinde(j.get("klasor", ""), o.CIKTI)]
        m = d.get("motor") or {}
        self.ardisik_engel = int(m.get("ardisik_engel") or 0)
        self.engel_bitis = float(m.get("engel_bitis") or 0)
        self.duraklatildi = m.get("duraklatildi") or ""
        try:
            for s in o.GECMIS.read_text(encoding="utf-8").splitlines()[-2000:]:
                try:
                    self.gecmis.append(json.loads(s))
                except ValueError:
                    pass
        except OSError:
            pass
        for j in self.isler:      # yarım kalan iş yeniden kuyruğa
            j["aktif"] = False

    def kaydet(self):
        with self.k:
            o.yaz(o.KUYRUK, {"isler": self.isler, "motor": {
                "ardisik_engel": self.ardisik_engel, "engel_bitis": self.engel_bitis, "duraklatildi": self.duraklatildi}})

    # ------------------------------------------------------------------ kesit_durumu.json
    def yer_guncelle(self, j):
        """Olay klasörü (puanı yükselip) yeniden adlandırıldıysa işi yeni adına taşır. -> Path"""
        yeni = str(olaylar.guncel_klasor(j["klasor"]))
        if yeni != j["klasor"]:
            with self.k:
                eski = j["klasor"]
                log.info("%s: klasör yeniden adlandırılmış, %s", j["id"], Path(yeni).name)
                if eski in self.durumlar:
                    self.durumlar[yeni] = self.durumlar.pop(eski)
                if self.aktif.get("klasor") == eski:
                    self.aktif["klasor"] = yeni
                j["klasor"] = yeni
        return Path(yeni)

    def durum_yaz(self, j, zorla=True, **alan):
        if j["tur"] != "kesit":
            return
        kl = self.yer_guncelle(j)
        if not kl.is_dir():         # silinmiş klasörü boş olarak yeniden oluşturma
            return
        with self.k:
            d = self.durumlar.get(j["klasor"])
            if d is None:
                d = o.json_oku(kl / "kesit_durumu.json", {}) or {}
                self.durumlar[j["klasor"]] = d
            eski = d.get("durum")
            d.update(alan)
            d["guncelleme"] = _simdi()
            d.setdefault("olay", {"tarih": j["tarih"], "no": j["no"], "yayinci": j["yayinci"]})
            t = _simdi()
            if not zorla and t - self.son_yazilan.get(j["klasor"], 0) < 1.0:
                return
            self.son_yazilan[j["klasor"]] = t
            try:
                o.yaz(kl / "kesit_durumu.json", d)
            except OSError as e:
                log.warning("kesit_durumu yazılamadı: %s", e)
            if alan.get("durum") and alan["durum"] != eski:
                o.bildirim_yaz("kesit_degisti", tarih=j["tarih"], no=j["no"], yayinci=j["yayinci"], durum=d["durum"], yuzde=d.get("yuzde", 0))
            if self.aktif.get("klasor") == j["klasor"]:
                for a in ("durum", "yuzde", "hiz_bps", "kalan_sn", "asama", "kaynak", "kalite"):
                    if a in alan:
                        self.aktif[a] = alan[a]

    def meta_ozet(self, j, d):
        try:
            yol = self.yer_guncelle(j) / "meta.json"
            m = o.json_oku(yol, {}) or {}
            m["kesit"] = {k: d.get(k) for k in ("durum", "kaynak", "kalite", "alt_kalite", "kismi", "deneme", "hata",
                                                 "pencere", "pencere_sonuc", "gercek_baslangic_ofseti", "dosyalar", "guncelleme")}
            o.yaz(yol, m)
        except OSError:
            pass

    # ------------------------------------------------------------------ kuyruk
    def is_bul(self, klasor, tur="kesit"):
        return next((j for j in self.isler if j["klasor"] == str(klasor) and j["tur"] == tur), None)

    def ekle(self, bilgi, elle=False, yeniden=False, pencere=None, genis=True, kesit=True, tur="kesit"):
        ay = ayarlar.oku()
        with self.k:
            j = self.is_bul(bilgi["klasor"], tur)
            if j and j.get("aktif"):
                return j
            if j:
                self.isler.remove(j)
            # indirme, geniş pencerenin +genis_son_sn kısmını kapsayan VOD segmentleri (~9 sn geride) hazır olunca başlar
            gecikme = max(ay["baslama_gecikmesi_sn"], ay["genis_son_sn"] + 9)
            sonraki = 0 if elle else bilgi["an"] + gecikme
            j = {"id": f"{bilgi['tarih']}/{bilgi['no']}/{tur}", "tur": tur, **{k: bilgi[k] for k in ("klasor", "tarih", "no", "yayinci", "an", "puan")},
                 "elle": bool(elle), "yeniden": bool(yeniden), "pencere": pencere or {}, "genis": bool(genis), "kesit": bool(kesit),
                 "eklendi": _simdi(), "deneme": 0, "sonraki": max(sonraki, 0), "aktif": False, "vod_bekle_basi": 0}
            self.isler.append(j)
            self.kaydet()
        if tur == "kesit":
            self.durum_yaz(j, durum="kuyrukta", yuzde=0, hiz_bps=0, hata="", hata_kodu="", hata_kisa="", deneme=0,
                           sonraki_deneme=j["sonraki"] if j["sonraki"] > _simdi() else 0)
        return j

    def bugun_bayt(self):
        gun = time.strftime("%Y-%m-%d")
        return sum(int(g.get("bayt") or 0) for g in self.gecmis if time.strftime("%Y-%m-%d", time.localtime(g.get("zaman", 0))) == gun)

    def _saat_kayitlari(self):
        e = _simdi() - 3600
        return [g for g in self.gecmis if g.get("zaman", 0) >= e]

    @staticmethod
    def _klip_ek(g):
        return g.get("tur") == "klip" and "/izleyici_" in str(g.get("olay"))

    def saat_kullanim(self):
        """Son 1 saatte veri inen (bayt>0) ya da şu an aktif TÜM indirmeler (kesit + izleyici klibi); toplam <= saatlik_sinir.
        Klip iş kaydı sayılmaz (klipler tek tek 'ek' kayıtlarla sayılır; çift sayım olmasın). 0 baytlık denemeler sayılmaz."""
        n = 0
        for g in self._saat_kayitlari():
            if g.get("tur") == "klip" and not self._klip_ek(g):
                n += 1 if g.get("ok") is None else 0
            elif g.get("ok") is None or g.get("bayt") is None or int(g.get("bayt") or 0) > 0:
                n += 1
        return n

    def saat_klip_kullanim(self):
        return sum(1 for g in self._saat_kayitlari() if self._klip_ek(g) and int(g.get("bayt") or 0) > 0)

    def saat_deneme(self):
        """Son 1 saatteki TÜM denemeler (kesit + klip, 0 baytlıklar dahil) — sonsuz istek döngüsüne karşı geniş tavan."""
        return len(self._saat_kayitlari())

    def kesit_dolu(self, ay):
        if not sinirlar.acik():
            return False
        return self.saat_kullanim() >= ay["saatlik_sinir"] or self.saat_deneme() >= DENEME_CARPANI * ay["saatlik_sinir"]

    def gunluk_dolu(self, ay):
        return sinirlar.acik() and self.bugun_bayt() >= ay["gunluk_sinir_mb"] * 1024 ** 2

    def klip_dolu(self, ay):
        return sinirlar.acik() and (self.kesit_dolu(ay) or self.saat_klip_kullanim() >= max(1, ay["saatlik_sinir"] // 2))

    def sec(self):
        t = _simdi()
        if self.duraklatildi == "kota" and not sinirlar.acik():      # sınır kapatıldı: kendiliğinden devam
            self.duraklatildi = ""
            self.kaydet()
            o.bildirim_yaz("motor_degisti", durum="calisiyor", neden="")
        if self.duraklatildi or t < self.engel_bitis:
            return None
        ay = ayarlar.oku()
        if shutil.disk_usage(o.CIKTI if o.CIKTI.exists() else KOK).free < MIN_BOS_BAYT:
            self.duraklatildi = "disk"
            self.kaydet()
            o.bildirim_yaz("motor_degisti", durum="duraklatildi", neden="disk")
            return None
        if self.gunluk_dolu(ay) and self.kota_atla != time.strftime("%Y-%m-%d"):
            self.duraklatildi = "kota"
            self.kaydet()
            o.bildirim_yaz("motor_degisti", durum="duraklatildi", neden="kota")
            self.masaustu("Otomatik kesit durdu", "Günlük indirme sınırına ulaşıldı. Devam etmek için arayüzden \"Devam et\" de.")
            return None
        kesit_dolu, klip_dolu = self.kesit_dolu(ay), self.klip_dolu(ay)
        hazir = [j for j in self.isler if not j.get("aktif") and j["sonraki"] <= t
                 and not (kesit_dolu if j["tur"] != "klip" else klip_dolu)]
        if not hazir:
            return None
        return min(hazir, key=lambda j: (j["tur"] == "klip", not j["elle"], -j["puan"], j["an"]))

    # ------------------------------------------------------------------ keşif
    def aday_mi(self, bilgi, ay):
        k = Path(bilgi["klasor"])
        return (ay["acik"] and ay["yayincilar"].get(bilgi["yayinci"], True) and not (k / "kesit.mp4").exists()
                and not (k / "kesit_durumu.json").exists() and not self.is_bul(k))

    def tara(self):
        ay = ayarlar.oku()
        t = _simdi()
        # olay akışı (yalnız okunur)
        try:
            with open(dr.OLAY_AKISI, "rb") as f:
                boy = f.seek(0, 2)
                if self.akis_konum is None or self.akis_konum > boy:
                    self.akis_konum = boy
                f.seek(self.akis_konum)
                veri = f.read()
            son = veri.rfind(b"\n") + 1
            self.akis_konum += son
            for s in veri[:son].splitlines():
                try:
                    r = json.loads(s)
                except ValueError:
                    continue
                if r.get("tur") == "olay" and r.get("klasor_yolu"):
                    b = o.klasor_bilgisi(r["klasor_yolu"])
                    if b and t - b["an"] <= 1800 and self.aday_mi(b, ay):
                        self.ekle(b)
        except OSError:
            pass
        if t - self.son_tarama < 60:
            return
        self.son_tarama = t
        for g in o.son_gunler(2):
            d = o.CIKTI / g
            for k in sorted(d.iterdir()) if d.is_dir() else []:
                b = o.klasor_bilgisi(k) if k.is_dir() else None
                if b and t - b["an"] <= 1800 and self.aday_mi(b, ay):
                    self.ekle(b)
        # elle eklenmiş kesit: kuyruktaki işin kesit.mp4'ü kullanıcı koymuş
        for j in list(self.isler):
            if j["tur"] == "kesit" and not j.get("aktif") and not j["yeniden"] and j["kesit"] and (Path(j["klasor"]) / "kesit.mp4").exists():
                with self.k:
                    self.isler.remove(j)
                    self.kaydet()
                self.durum_yaz(j, durum="hazir", yuzde=100, kaynak="elle", hata="", hata_kodu="", hata_kisa="", sira=0, sonraki_deneme=0)

    def komutlari_isle(self):
        if not o.KOMUTLAR.is_dir():
            return
        for p in sorted(o.KOMUTLAR.glob("*.json")):
            c = o.json_oku(p, None) if (p.is_file() and not p.is_symlink() and p.stat().st_size < 4096) else None
            try:
                p.unlink()
            except OSError:
                pass
            if not isinstance(c, dict):
                continue
            k = c.get("komut")
            if k == "devam":
                if self.duraklatildi == "kota":
                    self.kota_atla = time.strftime("%Y-%m-%d")
                self.duraklatildi, self.ardisik_engel, self.engel_bitis = "", 0, 0.0
                self.kaydet()
                o.bildirim_yaz("motor_degisti", durum="calisiyor", neden="")
            elif k == "duraklat":
                self.duraklatildi = "kullanici"
                self.kaydet()
                o.bildirim_yaz("motor_degisti", durum="duraklatildi", neden="kullanici")
            elif k in ("al", "tekrar"):
                kl = o.olay_klasoru(c.get("tarih"), c.get("no"))
                b = o.klasor_bilgisi(kl) if kl else None
                if b:
                    if k == "tekrar":
                        c["yeniden"] = False
                    pen = c.get("pencere") if isinstance(c.get("pencere"), dict) else {}
                    pen = {a: v for a, v in pen.items() if a in PENCERE_ANAHTAR and _sayi_ok(v)}
                    self.ekle(b, elle=True, yeniden=bool(c.get("yeniden")), pencere=pen,
                              genis=bool(c.get("genis", True)), kesit=bool(c.get("kesit", True)))
            elif k == "klip_tekrar":
                kl = o.olay_klasoru(c.get("tarih"), c.get("no"))
                b = o.klasor_bilgisi(kl) if kl else None
                if b and KLIP_DOSYA_RE.match(str(c.get("dosya") or "")):
                    kj = self.ekle(b, elle=True, tur="klip")
                    kj["tekrar"] = str(c["dosya"])
                    self.kaydet()

    # ------------------------------------------------------------------ ana döngü
    def dongu(self):
        threading.Thread(target=self._durum_yazici, daemon=True).start()
        threading.Thread(target=self._medya_isci, daemon=True).start()
        log.info("kesit motoru başladı (pid %s)", os.getpid())
        try:
            self.yetim_isleri_topla()
        except Exception:
            log.exception("yetim işler taranamadı")
        try:
            import importlib.util
            if importlib.util.find_spec("yt_dlp") is None:      # yalnız var mı bak: 18 MB'lık modülü boşuna yükleme
                raise ImportError("yt_dlp yok")
            if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
                raise ImportError("ffmpeg yok")
        except ImportError as e:
            self.hata = ("arac_yok", f"Gerekli araç eksik: {e}")
        while not self.iptal:
            try:
                self.komutlari_isle()
                self.tara()
                j = self.sec()
                if j:
                    self.calistir(j)
                    self._is_bitti = True
                else:
                    if getattr(self, "_is_bitti", False):      # iş bitti, kuyruk boş: ağır modülleri bellekten at, boşta küçük kal
                        self._is_bitti = False
                        bellek.modulleri_birak(("yt_dlp", "mutagen", "websockets"))   # yalnız saf Python (C eklentileri yeniden yüklenmez)
                    time.sleep(2)
            except Exception:
                log.exception("döngü hatası")
                time.sleep(5)
        self.kaydet()
        log.info("kesit motoru durdu")

    def yetim_isleri_topla(self):
        """Motor medya zincirinin ortasında kapandıysa (durum 'isleniyor', kesit.mp4 var) zinciri yeniden başlat."""
        for g in o.son_gunler(3):
            d = o.CIKTI / g
            for k in sorted(d.iterdir()) if d.is_dir() else []:
                b = o.klasor_bilgisi(k) if k.is_dir() else None
                kd = (o.json_oku(k / "kesit_durumu.json", {}) or {}) if b else {}
                if b and kd.get("durum") == "isleniyor" and (k / "kesit.mp4").is_file():
                    j = {"tur": "kesit", **{a: b[a] for a in ("klasor", "tarih", "no", "yayinci", "an", "puan")}}
                    log.info("yarım kalan medya zinciri sürdürülüyor: %s/%s", b["tarih"], b["no"])
                    self.medya_k.put(j)

    def _durum_yazici(self):
        while not self.iptal:
            try:
                self.motor_durum_yaz()
            except Exception:
                log.exception("motor_durum yazılamadı")
            time.sleep(3)

    def motor_durum_yaz(self):
        t = _simdi()
        ay = ayarlar.oku()
        with self.k:
            bekle = [j for j in self.isler if not j.get("aktif")]
            sirali = sorted(bekle, key=lambda j: (j["tur"] == "klip", not j["elle"], -j["puan"], j["an"]))
            gun = o.son_gunler(1)[0]
            bugun = [g for g in self.gecmis if time.strftime("%Y-%m-%d", time.localtime(g.get("zaman", 0))) == time.strftime("%Y-%m-%d")]
            durum, neden, metin = "calisiyor", "", ""
            if self.duraklatildi:
                durum, neden = "duraklatildi", self.duraklatildi
                metin = {"engel3": "Kick 3 kez üst üste engelledi; otomatik kesit durduruldu.",
                         "kullanici": "Otomatik kesit elle duraklatıldı.",
                         "disk": "Diskte yeterli boş yer yok (2 GB'ın altında).",
                         "kota": "Günlük indirme sınırına ulaşıldı (Ayarlar → Sınırlar'dan kapatılabilir)."}.get(neden, "")
            elif t < self.engel_bitis:
                durum, neden, metin = "bekliyor_engel", "", "Kick engel verdi; kısa süre beklenecek."
            elif self.hata[0]:
                durum, neden, metin = "hata", self.hata[0], self.hata[1]
            elif self.aktif and self.aktif.get("tur") == "kesit":
                durum = "iniyor"
            elif not ay["acik"]:
                metin = "Otomatik kesit kapalı (Ayarlar)."
            elif self.kesit_dolu(ay):
                metin = "Saatlik indirme sınırına ulaşıldı; kısa süre beklenecek (Ayarlar → Sınırlar'dan kapatılabilir)."
            ileri = [j["sonraki"] for j in bekle if j["sonraki"] > t]
            try:
                bos = shutil.disk_usage(o.CIKTI if o.CIKTI.exists() else KOK).free
            except OSError:
                bos = 0
            sira = []
            for n, j in enumerate(sirali[:20], 1):
                sira.append({"tarih": j["tarih"], "no": j["no"], "yayinci": j["yayinci"], "puan": j["puan"], "sira": n, "tur": j["tur"]})
            d = {"yazildi": t, "pid": os.getpid(), "durum": durum, "neden": neden, "neden_metni": metin, "mesaj": metin,
                 "engel_bitis": self.engel_bitis if t < self.engel_bitis else 0, "ardisik_engel": self.ardisik_engel,
                 "bekleyen_sayi": len(bekle), "bos_alan_bayt": bos, "internet_var": not (self.ag_hata > self.ag_ok and t - self.ag_hata < 300),
                 "sonraki_deneme": min(ileri) if ileri else 0, "aktif_is": dict(self.aktif), "kuyruk": sira,
                 "saat_kullanim": self.saat_kullanim(), "saat_sinir": ay["saatlik_sinir"], "saat_deneme": self.saat_deneme(), "saat_dolu": self.kesit_dolu(ay), "sinirlar_acik": sinirlar.acik(),
                 "bugun_inen": sum(1 for g in bugun if g.get("ok") and g.get("tur") == "kesit"),
                 "bugun_basarisiz": sum(1 for g in bugun if not g.get("ok") and g.get("tur") == "kesit"),
                 "bugun_boyut_bayt": sum(int(g.get("bayt") or 0) for g in bugun)}
        o.yaz(o.MOTOR_DURUM, d)

    # ------------------------------------------------------------------ iş çalıştırma
    def calistir(self, j):
        self.yer_guncelle(j)
        j["aktif"] = True
        j["deneme_baslangic"] = _simdi()
        self.aktif = {"klasor": j["klasor"], "tarih": j["tarih"], "no": j["no"], "yayinci": j["yayinci"], "puan": j["puan"],
                      "tur": j["tur"], "durum": "iniyor", "yuzde": 0, "hiz_bps": 0, "kalan_sn": 0, "asama": "", "kaynak": "", "kalite": ""}
        self.kaydet()
        self.gecmis.append({"zaman": _simdi(), "olay": j["id"], "tur": j["tur"], "ok": None, "bayt": 0})
        sonuc = {"bayt": 0}
        try:
            if j["tur"] == "klip":
                self.klip_isi(j, sonuc)
            else:
                self.kesit_isi(j, sonuc)
            self.ardisik_engel = 0
            self.ag_ok = _simdi()
        except kn.Iptal:
            self.yeni_temizle(Path(j["klasor"]))
            j["aktif"] = False
            self.durum_yaz(j, durum="kuyrukta")
        except kn.Engel as e:
            self.yeni_temizle(Path(j["klasor"]))
            self.engel(j, str(e))
        except kn.OlayOncesi as e:
            self.basarisiz(j, str(e), "video_yok", kesin=True)
        except kn.VodYok as e:
            self.vod_yok(j, str(e))
        except kn.Gecici as e:
            self.ag_hata = _simdi()
            self.basarisiz(j, str(e), getattr(e, "kod", "ag"))
        except Exception as e:
            log.exception("iş hatası %s", j["id"])
            self.basarisiz(j, f"Beklenmeyen hata: {str(e)[:150]}", "bilinmiyor")
        finally:
            j["aktif"] = False
            g = self.gecmis[-1]
            if g.get("ok") is None:
                g["ok"] = bool(sonuc.get("ok"))
            g["bayt"] = sonuc.get("bayt", 0)
            try:
                o.jsonl_ekle(o.GECMIS, g)
            except OSError:
                pass
            self.aktif = {}
            self.hiz = kn.Hiz()
            self.kaydet()

    @staticmethod
    def yeni_temizle(kl):
        """Yarım kalmış kesit.yeni.mp4 / kesit_genis.yeni.mp4 (+ .gecici.mp4) artıklarını sil."""
        for ad in ("kesit.yeni.mp4", "kesit_genis.yeni.mp4", "kesit.yeni.gecici.mp4", "kesit_genis.yeni.gecici.mp4"):
            try:
                (Path(kl) / ad).unlink(missing_ok=True)
            except OSError:
                pass

    def engel(self, j, mesaj):
        self.ardisik_engel += 1
        self.engel_bitis = _simdi() + ENGEL_BEKLEME_SN
        j["sonraki"] = self.engel_bitis
        self.durum_yaz(j, durum="engel", hata_kodu="engel", hata_kisa="Kick engelledi", engel_bitis=self.engel_bitis,
                       sonraki_deneme=self.engel_bitis, hata="Kick isteği engelledi; 30 dakika beklenecek. " + mesaj[:100], yuzde=0)
        log.warning("ENGEL (%d): %s", self.ardisik_engel, mesaj)
        if self.ardisik_engel >= 3:
            self.duraklatildi = "engel3"
            o.bildirim_yaz("motor_degisti", durum="duraklatildi", neden="engel3")
            self.masaustu("Otomatik kesit durdu", "Kick 3 kez üst üste engelledi. Arayüzden \"Devam et\" ile açabilirsin.", acil=True)
        else:
            o.bildirim_yaz("motor_degisti", durum="bekliyor_engel", neden="")

    def vod_yok(self, j, mesaj):
        t = _simdi()
        canli = o.yayin_canli(j["yayinci"]) and j["tur"] == "kesit"
        if not j["vod_bekle_basi"]:
            j["vod_bekle_basi"] = t
        # yayın sürerken VOD geç görünür: deneme hakkı yakılmaz, 4 dk'da bir en çok 1 saat; yayın bitmişse 10 dk'da bir 24 saat
        gecen = t - j["vod_bekle_basi"]
        aralik = VOD_CANLI_BEKLE_SN if canli and gecen <= VOD_CANLI_MAX_SN else VOD_BEKLE_SN     # canlıda ilk saat 4 dk, sonra 10 dk
        if gecen > VOD_BEKLE_MAX_SN:
            return self.basarisiz(j, "Yayının kaydı (VOD) 24 saat içinde görünmedi.", "vod_yok", kesin=True)
        j["sonraki"] = t + aralik
        self.durum_yaz(j, durum="vod_bekleniyor", hata="Yayın kaydı (VOD) henüz görünmüyor; %d dakikada bir denenecek." % (aralik // 60),
                       hata_kodu="vod_yok", hata_kisa="VOD bekleniyor", sonraki_deneme=j["sonraki"], yuzde=0)

    def basarisiz(self, j, mesaj, kod, kesin=False):
        j["deneme"] += 1
        if kod == "dosya_bozuk":
            j["bozuk"] = int(j.get("bozuk") or 0) + 1
        if j["tur"] == "klip":
            j["sonraki"] = _simdi() + KLIP_ARALIK_SN
            if j["deneme"] >= 3:
                self.isler.remove(j) if j in self.isler else None
            return
        son = kesin or j["deneme"] >= MAX_DENEME
        kisa = {"engel": "Kick engelledi", "vod_yok": "VOD bulunamadı", "ag": "Ağ sorunu", "dosya_bozuk": "Dosya bozuk",
                "disk_dolu": "Disk dolu", "video_yok": "Video yok", "klasor_yok": "Klasör yok"}.get(kod, "Hata")
        j["sonraki"] = _simdi() + 60 * j["deneme"]
        alan = dict(durum="basarisiz" if son else "kuyrukta", hata=mesaj, hata_kodu=kod, hata_kisa=kisa, deneme=j["deneme"],
                    yuzde=0, hiz_bps=0, sonraki_deneme=0 if son else j["sonraki"])
        self.durum_yaz(j, **alan)
        log.warning("%s başarısız (%d/%d): %s", j["id"], j["deneme"], MAX_DENEME, mesaj)
        if son:
            with self.k:
                if j in self.isler:
                    self.isler.remove(j)
            shutil.rmtree(Path(j["klasor"]) / ".kesit_gecici", ignore_errors=True)
            self.yeni_temizle(Path(j["klasor"]))
            o.bildirim_yaz("kesit_basarisiz", tarih=j["tarih"], no=j["no"], yayinci=j["yayinci"], hata_kodu=kod, hata_kisa=kisa,
                           baslik=f"#{j['no']:03d} kesit alınamadı", metin=mesaj)
            self.meta_ozet(j, self.durumlar.get(j["klasor"], {}))
            self.klip_ekle(j)

    # ------------------------------------------------------------------ kesit işi
    def pencere(self, j, ay):
        p = {a: ay[a] for a in PENCERE_ANAHTAR}
        p.update({a: v for a, v in (j.get("pencere") or {}).items() if a in p and _sayi_ok(v)})
        p["min_sure_sn"] = min(p["min_sure_sn"], p["max_sure_sn"])
        p["max_sure_sn"] = max(p["max_sure_sn"], p["on_pay_sn"] + p["son_pay_sn"])
        p["genis_on_sn"] = max(p["genis_on_sn"], p["on_pay_sn"])                       # geniş asla kesitten kısa olmaz
        p["genis_son_sn"] = max(p["genis_son_sn"], p["max_sure_sn"] - p["on_pay_sn"])
        return p

    def kaynak_sec(self, j):
        n = j["deneme"]
        k = SIRA[min(n, len(SIRA) - 1)]
        if k == "canli" and not (o.yayin_canli(j["yayinci"]) and _simdi() - (j["an"] - self.pencere(j, ayarlar.oku())["genis_on_sn"]) < 28):
            k = "ytdlp"
        return k

    def kesit_isi(self, j, sonuc):
        ay = ayarlar.oku()
        kl = Path(j["klasor"])
        if not o.yol_icinde(kl, o.CIKTI) or not kl.is_dir():
            raise kn.Gecici("Olay klasörü bulunamadı.", "klasor_yok")
        p = self.pencere(j, ay)
        kademe = int(j.get("bozuk") or 0) // 2      # yalnız dosya_bozuk başarısızlıkları kaliteyi düşürür
        kay = self.kaynak_sec(j)
        try:
            gecici = o.guvenli_alt(kl, ".kesit_gecici")
        except ValueError as e:
            raise kn.Gecici(str(e), "dosya_bozuk")
        gecici.mkdir(exist_ok=True)
        self.durum_yaz(j, durum="iniyor", yuzde=0, hiz_bps=0, kaynak="dvr" if kay == "canli" else "vod", deneme=j["deneme"],
                       pencere={"kesit": {"once_sn": p["on_pay_sn"], "sonra_sn": p["max_sure_sn"] - p["on_pay_sn"], "min_sure_sn": p["min_sure_sn"],
                                  "max_sure_sn": p["max_sure_sn"], "son_pay_sn": p["son_pay_sn"]},
                                "genis": {"once_sn": p["genis_on_sn"], "sonra_sn": p["genis_son_sn"]}},
                       hata="", hata_kodu="", hata_kisa="", sonraki_deneme=0, sira=0, kismi=False, alt_kalite=kademe > 0)
        if not j["genis"]:      # geniş istenmediyse de tepki/chat çözümlemesi için kesit penceresinin en geniş hali indirilir
            p = {**p, "genis_on_sn": p["on_pay_sn"], "genis_son_sn": p["max_sure_sn"] - p["on_pay_sn"]}
        t_bas, t_bit = j["an"] - p["genis_on_sn"], j["an"] + p["genis_son_sn"]
        for tekrar in range(2):          # bozuk çıktı → bir kez yeniden indir
            ts, ilk_pdt, kalite, kismi = self.kaynaktan_al(j, kay, ay, kademe, t_bas, t_bit, p, gecici, sonuc)
            self.durum_yaz(j, kalite=kalite, kismi=kismi, asama="dogrulaniyor", yuzde=99)
            r = self.kes(j, kl, ts, ilk_pdt, p, kismi)
            if r:
                break
            self.yeni_temizle(kl)
            shutil.rmtree(gecici, ignore_errors=True)
            gecici.mkdir(exist_ok=True)
        else:
            self.yeni_temizle(kl)
            raise kn.Gecici("İndirilen kesit bozuk çıktı.", "dosya_bozuk")
        shutil.rmtree(gecici, ignore_errors=True)
        sonuc["ok"] = True
        d = self.durumlar.get(j["klasor"], {})
        mesaj = ""
        if kademe > 0:
            mesaj = "2 başarısızlıktan sonra bir alt kalite denendi."
        self.durum_yaz(j, durum="isleniyor", yuzde=100, hiz_bps=0, asama="taslak", hata=mesaj, hata_kodu="", sira=0,
                       dosyalar=r["dosyalar"], gercek_baslangic_ofseti=r["ofset"], gercek_bas_kesit=r["gercek_kesit"],
                       gercek_bas_genis=r["gercek_genis"], deneme=j["deneme"], pencere_sonuc=r.get("pencere_sonuc") or {})
        with self.k:
            if j in self.isler:
                self.isler.remove(j)
            self.kaydet()
        self.medya_k.put(dict(j))
        self.klip_ekle(j)

    def kaynaktan_al(self, j, kay, ay, kademe, t_bas, t_bit, p, gecici, sonuc):
        """→ (ts_listesi, ilk_pdt, kalite_etiketi, kismi)."""
        sess = kn.oturum()
        iptal = lambda: self.iptal
        if kay == "canli":
            fl = kn.formatlar(f"https://kick.com/{j['yayinci']}", ay["kalite"])
            f = fl[min(kademe, len(fl) - 1)]
            segs, _ = kn.playlist_oku(sess, f[3], vod=False)
            sec = kn.secim(segs, t_bas, t_bit)
            if not sec:
                raise kn.Gecici("Canlı yayın penceresi olaydan çok eski; kesit alınamadı.", "vod_yok")
            ts = self.indir(j, sess, sec, gecici / "canli", ay, sonuc)
            kismi = sec[0].bas > j["an"] - p["on_pay_sn"] + 2 or sec[-1].bit < j["an"] + p["min_sure_sn"] - p["on_pay_sn"] - 2
            return ts, sec[0].bas, f"{f[0]}p{int(f[1])}", kismi
        # VOD (kendi indirici) ya da yt-dlp bölümü: ikisi de aynı VOD'u kullanır
        girdi = kn.vod_bul(j["yayinci"], j["an"])
        vod_url = girdi["url"]
        fl = kn.formatlar(vod_url, ay["kalite"])
        f = fl[min(kademe, len(fl) - 1)]
        etiket = f"{f[0]}p{int(f[1])}"
        son_zaman = _simdi() + 180
        yerel = gecici / f"vod_{f[2]}"
        yerel.mkdir(exist_ok=True)
        indirilen = {}
        while True:
            segs, bitti = kn.playlist_oku(sess, f[3])
            if segs and segs[0].bas > j["an"] + GEC_BASLAMA_SN:
                if float(girdi.get("timestamp") or 0) > j["an"]:      # yayının kendisi de olaydan sonra başlamış: kesin
                    raise kn.OlayOncesi("Olay yayın başlamadan önce olmuş; video yok.")
                raise kn.VodYok("VOD listesi olayın zamanını henüz kapsamıyor.")      # pencereli/DVR liste olabilir: bekle
            if not segs or segs[-1].bit < j["an"] - 30:     # yayının ilk saniyelerindeki olayda önceki pay eksik olabilir
                raise kn.VodYok("Bu VOD olayın zamanını kapsamıyor.")
            sec = kn.secim(segs, t_bas, t_bit)
            kapsam = segs[-1].bit >= t_bit or (bitti and not girdi.get("is_live"))   # canlı VOD playlist'inde de ENDLIST görülüyor
            if kay == "vod":
                self.indir_kismen(j, sess, sec, yerel, ay, sonuc, indirilen)
            if kapsam:
                break
            if _simdi() > son_zaman:
                if segs[-1].bit >= j["an"] + p["min_sure_sn"] - p["on_pay_sn"]:
                    break
                raise kn.Gecici("VOD henüz yetişmedi; biraz sonra tekrar denenecek.", "ag")
            for _ in range(10):
                if self.iptal:
                    raise kn.Iptal()
                time.sleep(1)
        if kay == "vod":
            ts = [indirilen[s.idx] for s in sec if s.idx in indirilen]
            if len(ts) != len(sec):
                raise kn.Gecici("Segmentler eksik indi.", "ag")
            return ts, sec[0].bas, etiket, sec[0].bas > j["an"] - p["on_pay_sn"] + 2
        # yt-dlp bölümü
        bas_ofs = int(max(0.0, t_bas - segs[0].bas))      # yt-dlp'ye giden tam sayı başlangıç (yuvarlama burada belli olsun)
        bit_ofs = t_bit - segs[0].bas
        self.durum_yaz(j, asama="ytdlp", yuzde=10)
        dosya = kn.ytdlp_bolum(vod_url, f[2], bas_ofs, min(bit_ofs, segs[-1].bit - segs[0].bas), gecici / "ytdlp")
        sonuc["bayt"] += dosya.stat().st_size
        ts, onrulo = kn.ytdlp_ts(dosya, gecici / "ytdlp" / "bolum.ts")      # mp4/mkv → MPEG-TS (medya.kesim yalnız TS kabul eder)
        ilk_pdt = segs[0].bas + bas_ofs - onrulo      # asıl ilk paket: istenen başlangıçtan önceki anahtar kare payı kadar önce
        return [ts], ilk_pdt, etiket, ilk_pdt > j["an"] - p["on_pay_sn"] + 2

    def indir_kismen(self, j, sess, sec, yerel, ay, sonuc, indirilen):
        yeni = [s for s in sec if s.idx not in indirilen]
        tamam0 = len(indirilen)
        toplam_say = len(sec)
        bayt_ort = 0
        for i, s in enumerate(yeni):
            if self.iptal:
                raise kn.Iptal()
            hedef = yerel / f"{s.idx:06d}.ts"
            b = kn.segment_indir(sess, s, hedef, ay["hiz_siniri_kbps"], self.hiz, lambda: self.iptal)
            indirilen[s.idx] = hedef
            sonuc["bayt"] += b
            if sonuc["bayt"] > max(1, toplam_say) * kn.SEG_MAX_BAYT:
                raise kn.Gecici("İş beklenenden çok veri indirdi; durduruldu.", "dosya_bozuk")
            bayt_ort = sonuc["bayt"] / max(1, len(indirilen))
            kalan = (toplam_say - len(indirilen)) * bayt_ort
            bps = self.hiz.bps()
            self.durum_yaz(j, zorla=False, yuzde=int(min(98, 100 * len(indirilen) / max(1, toplam_say))), hiz_bps=bps,
                           kalan_sn=int(kalan / bps) if bps else 0, asama="")

    def indir(self, j, sess, sec, yerel, ay, sonuc):
        yerel.mkdir(parents=True, exist_ok=True)
        ind = {}
        self.indir_kismen(j, sess, sec, yerel, ay, sonuc, ind)
        return [ind[s.idx] for s in sec]

    @staticmethod
    def bitis_karari(p, chat_normal_sn, tepki_sn, chat_durum=""):
        """Saf karar: kesit bitişi (olaya göre sn) ve nedeni. chat_normal_sn / tepki_sn = olaya göre sn ya da None.
        bitiş = max(chat_normal, tepki, 0) + son_pay (sıçramadan önceki bir tepki kesiti sıçramadan önce BİTİRMEZ);
        chat normale dönüşü bulunamadıysa yerine sıçrama + YEDEK_SONRA_SN konur; süre [min, max]'a kırpılır."""
        on = p["on_pay_sn"]
        if chat_normal_sn is not None:
            adaylar = [(chat_normal_sn, "chat_normal")]
        elif chat_durum == "donmedi":      # chat pencere sonuna kadar yoğun kaldı → en uzun kesit (yedek DEĞİL)
            adaylar = [(p["max_sure_sn"] - on + p["son_pay_sn"], "chat_donmedi")]
        else:                              # veri_yok / bilinmiyor → yedek
            adaylar = [(YEDEK_SONRA_SN, "yedek")]
        if tepki_sn is not None:
            adaylar.append((tepki_sn, "tepki"))
        v, neden = max(adaylar, key=lambda x: x[0])
        if v < 0:
            v = 0
        bitis = v + p["son_pay_sn"]
        if bitis + on < p["min_sure_sn"]:
            bitis, neden = p["min_sure_sn"] - on, "min_sure"
        elif bitis + on > p["max_sure_sn"]:
            bitis, neden = p["max_sure_sn"] - on, ("chat_donmedi" if neden == "chat_donmedi" else "max_sure")
        return round(bitis, 2), neden

    def tepki_bul(self, yol, baslangic_epoch, an, p):
        """Geniş dosyanın sesinden tepki anı (epoch) ya da (None, neden). medya.tepki'nin enerji/tepe mantığı, arama
        penceresi [an - on_pay, an + TEPKI_ARAMA_SONRA_SN]."""
        from ..medya import tepki as tp
        try:
            db = tp.enerji_serisi(yol, 0.1)
        except Exception as e:
            return None, f"ses_yok: {str(e)[:60]}"
        lo = max(0.0, an - p["on_pay_sn"] - baslangic_epoch)
        hi = max(lo, an + TEPKI_ARAMA_SONRA_SN - baslangic_epoch)
        dilim = db[int(lo / 0.1):int(hi / 0.1)]
        if len(dilim) < 20:
            return None, "ses_kisa"
        r = tp.tepki_bul(dilim, 0.1)
        if r.get("artis_db") is None or r["artis_db"] < TEPKI_MIN_ARTIS_DB:
            return None, "tepki_belirgin_degil"
        return baslangic_epoch + int(lo / 0.1) * 0.1 + r["tepe_sn"], ""

    def kes(self, j, kl, ts, ilk_pdt, p, kismi):
        """Önce geniş pencere (tek indirme), tepki + chat çözümlemesi bu yerel dosyadan, sonra kesit.mp4 aynı segmentlerden."""
        from ..medya import kesim
        from .. import tespit
        an = j["an"]
        on_var = max(0.0, an - ilk_pdt)      # kaynakta olaydan önce kaç sn var (yayının ilk dakikasında paydan kısa olabilir)
        gecici = kl / ".kesit_gecici"
        gen_yol = (kl / "kesit_genis.yeni.mp4") if j["genis"] else (gecici / "analiz.mp4")
        gen_yol.parent.mkdir(exist_ok=True)
        rg = kesim.segmentlerden_kes(ts, ilk_pdt, [(gen_yol, an - p["genis_on_sn"], an + p["genis_son_sn"])], hassas=False)[0]
        if rg.get("hata") or not Path(gen_yol).is_file():
            log.warning("geniş kesim hatası: %s", rg.get("hata"))
            return None
        vg = kesim.dogrula(gen_yol, rg.get("sure") or (p["genis_on_sn"] + p["genis_son_sn"]), tolerans_sn=1e6)
        if not vg.get("ok") or (not kismi and (vg.get("sure") or 0) < 0.7 * (p["genis_son_sn"] + min(p["genis_on_sn"], on_var))):
            log.warning("doğrulama hatası kesit_genis.mp4: %s", vg.get("hata") or vg.get("sure"))
            return None
        gbas = rg.get("gercek_bas") or (an - p["genis_on_sn"])
        # --- bitişi belirle
        notlar = []
        try:
            tep, neden = self.tepki_bul(gen_yol, gbas, an, p)
        except Exception as e:
            tep, neden = None, f"tepki_hata: {str(e)[:60]}"
        if tep is None:
            notlar.append("tepki:" + neden)
        try:
            cn = tespit.normale_donus(j["yayinci"], an)
        except Exception as e:
            cn = {"an": None, "neden": f"hata: {str(e)[:60]}"}
        cn_an = cn.get("an")
        chat_durum = "donmedi" if cn.get("neden") == "donmedi" else ""
        if cn_an is None:
            notlar.append("chat:" + (cn.get("neden") or "bulunamadi"))
        elif cn_an > an + p["genis_son_sn"]:
            cn_an = None
            chat_durum = "donmedi"
            notlar.append("chat:pencere_disi")
        bitis, bitis_nedeni = self.bitis_karari(p, None if cn_an is None else cn_an - an, None if tep is None else tep - an, chat_durum)
        if ilk_pdt > an:      # kaynak olaydan sonra başlıyor: kesit boş kalmasın (en az ~10 sn içerik), geniş pencereyi aşmasın
            bitis = round(min(max(bitis, ilk_pdt - an + 10), p["genis_son_sn"]), 2)
            notlar.append("kaynak_gec_basladi")
        ps = {"kesit_baslangic_sn": -p["on_pay_sn"], "kesit_bitis_sn": bitis, "kesit_baslangic_epoch": an - p["on_pay_sn"],
              "kesit_bitis_epoch": an + bitis, "bitis_nedeni": bitis_nedeni}
        if cn_an is not None:
            ps.update(chat_normal_an_sn=round(cn_an - an, 2), chat_normal_an_epoch=cn_an)
        if tep is not None:
            ps.update(tepki_an_sn=round(tep - an, 2), tepki_an_epoch=round(tep, 2))
        if notlar:
            ps["notlar"] = notlar
        hedef = [(gen_yol, an - p["genis_on_sn"], an + p["genis_son_sn"])]
        dosyalar = {"kesit_genis.mp4": {k: vg.get(k) for k in ("sure", "genislik", "yukseklik", "fps", "video", "ses", "boyut")}} if j["genis"] else {}
        gercek = {"kesit_genis.mp4": gbas}
        if j["kesit"]:
            ky = kl / "kesit.yeni.mp4"
            rk = kesim.segmentlerden_kes(ts, ilk_pdt, [(ky, an - p["on_pay_sn"], an + bitis)], hassas=False)[0]
            if rk.get("hata") or not ky.is_file():
                log.warning("kesim hatası kesit.mp4: %s", rk.get("hata"))
                return None
            v = kesim.dogrula(ky, rk.get("sure") or (p["on_pay_sn"] + bitis), tolerans_sn=1e6)
            if not v.get("ok") or (not kismi and (v.get("sure") or 0) < 0.7 * (bitis + min(p["on_pay_sn"], on_var))):
                log.warning("doğrulama hatası kesit.mp4: %s", v.get("hata") or v.get("sure"))
                return None
            dosyalar["kesit.mp4"] = {k: v.get(k) for k in ("sure", "genislik", "yukseklik", "fps", "video", "ses", "boyut")}
            gercek["kesit.mp4"] = rk.get("gercek_bas") or (an - p["on_pay_sn"])
            hedef.append((ky, 0, 0))
        for yol, _, _ in hedef:
            ad = "kesit.mp4" if Path(yol).name.startswith("kesit.") else "kesit_genis.mp4"
            if ad == "kesit_genis.mp4" and not j["genis"]:
                continue
            son = kl / ad
            if son.exists() and j["yeniden"]:
                (kl / "onceki").mkdir(exist_ok=True)
                os.replace(son, kl / "onceki" / ad)
            if son.exists() and not j["yeniden"] and ad == "kesit.mp4":
                Path(yol).unlink(missing_ok=True)        # kullanıcı bu arada kendi kesitini koymuş: dokunma
                continue
            os.replace(yol, son)
        gk = gercek.get("kesit.mp4")
        ofset = round((gk - (an - p["on_pay_sn"])), 2) if gk else 0.0
        return {"dosyalar": dosyalar, "ofset": ofset, "gercek_kesit": gk or 0, "gercek_genis": gercek.get("kesit_genis.mp4", 0),
                "pencere_sonuc": ps}

    # ------------------------------------------------------------------ medya zinciri (ayrı iş parçacığı)
    def _medya_isci(self):
        while not self.iptal:
            try:
                j = self.medya_k.get(timeout=2)
            except queue.Empty:
                continue
            try:
                sistem.bellek_bekle(MEDYA_MIN_BOS_MB, MEDYA_BEKLE_SN, lambda: self.iptal)
                if self.iptal:          # kapanıyor: yarım kalan zincir açılışta sürer
                    return
                with bellek.agir_is("medya"):
                    self.medya_isle(j)
                bellek.buda()
            except Exception:
                log.exception("medya zinciri hatası")

    def medya_isle(self, j):
        kl = Path(j["klasor"])
        hatalar = []
        self.durum_yaz(j, asama="taslak")
        for deneme in range(2):       # ffmpeg -9 (bellek yetersiz, SIGKILL) gibi geçici ölümlere karşı bir kez daha dene
            hatalar = []
            try:
                from ..medya import kesit_isle
                r = kesit_isle(kl)     # tepki/ses/taslak + (tepki bulunduktan sonra) kapak; var olan güncel çıktıları atlar
                if r and r.get("hatalar"):
                    hatalar += [str(x)[:100] for x in r["hatalar"]][:3]
            except Exception as e:
                hatalar.append(f"medya: {str(e)[:100]}")
            if not hatalar or deneme == 1 or self.iptal:
                break
            log.warning("medya zinciri hata verdi, 30 sn sonra yeniden denenecek: %s", hatalar)
            time.sleep(30)
            if any("bellek" in h for h in hatalar):
                sistem.bellek_bekle(MEDYA_MIN_BOS_MB, MEDYA_BEKLE_SN, lambda: self.iptal)
        try:       # kapak yoksa ya da yeni kesitten eskiyse (kesit_isle üretememişse) bir kez daha dene
            kp, ks = kl / "kapak.jpg", kl / "kesit.mp4"
            if ks.is_file() and (not kp.is_file() or kp.stat().st_mtime < ks.stat().st_mtime):
                from ..medya.kapak import kapak_uret
                r = kapak_uret(kl)
                if r.get("hata"):
                    hatalar.append(r["hata"])
        except Exception as e:
            hatalar.append(f"kapak: {str(e)[:100]}")
        mesaj = self.durumlar.get(j["klasor"], {}).get("hata") or ""
        if hatalar:
            mesaj = (mesaj + " Üretim uyarısı: " + "; ".join(hatalar)).strip()
        self.durum_yaz(j, durum="hazir", yuzde=100, asama="", hata=mesaj, sira=0)
        self.meta_ozet(j, self.durumlar.get(j["klasor"], {}))
        try:       # video değeri (ayrı süreç) + isteğe bağlı oto edit; hata motoru etkilemez
            from .. import uretim_kancasi
            uretim_kancasi.kesit_hazir(kl)
        except Exception as e:
            log.warning("kesit_hazir kancası: %s", e)
        d = self.durumlar.get(j["klasor"], {})
        # kesit.mp4 asıl çıktı; taslak/tepki/ses üretilemediyse bildirim bunu açıkça söyler
        # dosya yoksa YA DA bu adım hata verdiyse (eski/yarım dosya kalmış olabilir) "üretilemedi" denir
        eksik = [ad for ad, dsy in (("taslak", "taslak.mp4"), ("tepki", "tepki.mp4"), ("ses", "ses_kurgu.wav"))
                 if not (kl / dsy).is_file() or any(h.lower().startswith((ad, "ses_kurgu" if ad == "ses" else ad)) for h in hatalar)]
        baslik = f"#{j['no']:03d} kesit hazır" + (" — taslak hazır" if not eksik else f" — {', '.join(eksik)} üretilemedi")
        metin = f"{j['yayinci']} · güç {j['puan']:.1f}"
        o.bildirim_yaz("kesit_hazir", tarih=j["tarih"], no=j["no"], yayinci=j["yayinci"], baslik=baslik, metin=metin)
        if ayarlar.bildirim_acik():
            self.masaustu(baslik, metin, olay=f"{j['tarih']}/{j['no']}")

    # ------------------------------------------------------------------ izleyici klipleri
    def klip_ekle(self, j):
        ay = ayarlar.oku()
        if j["tur"] != "kesit" or not ay["izleyici_klipleri"]:
            return
        b = {k: j[k] for k in ("klasor", "tarih", "no", "yayinci", "an", "puan")}
        with self.k:
            if self.is_bul(j["klasor"], "klip"):
                return
            kj = {"id": f"{j['tarih']}/{j['no']}/klip", "tur": "klip", **b, "elle": False, "yeniden": False, "pencere": {},
                  "genis": False, "kesit": False, "eklendi": _simdi(), "deneme": 0, "sonraki": max(_simdi(), j["an"] + 30),
                  "aktif": False, "vod_bekle_basi": 0}
            self.isler.append(kj)
            self.kaydet()

    def klip_adaylari(self, j):
        out, gorulen = [], set()
        for g in {time.strftime("%Y-%m-%d", time.gmtime(j["an"] - 60)), time.strftime("%Y-%m-%d", time.gmtime(j["an"] + 600)), j["tarih"]}:
            if not o.TARIH_RE.match(g):
                continue
            yol = KOK / "data" / "klip_linkleri" / j["yayinci"] / f"{g}.jsonl"
            try:
                satirlar = yol.read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            for s in satirlar:
                try:
                    r = json.loads(s)
                except ValueError:
                    continue
                z = o.iso_unix(r.get("zaman"))
                if (r.get("klip_kanal") == j["yayinci"] and j["an"] - 60 <= z <= j["an"] + 600
                        and o.KLIP_RE.match(str(r.get("klip_id"))) and r["klip_id"] not in gorulen):
                    gorulen.add(r["klip_id"])
                    out.append({"klip_id": r["klip_id"], "nick": str(r.get("nick") or ""), "zaman": z})
        return sorted(out, key=lambda x: x["zaman"])

    def klip_isi(self, j, sonuc):
        ay = ayarlar.oku()
        kl = Path(j["klasor"])
        try:
            kd = o.guvenli_alt(kl, "klipler")
        except ValueError as e:
            raise kn.Gecici(str(e), "dosya_bozuk")
        yol = kd / "klipler.json"
        kayitlar = o.json_oku(yol, []) or []
        if j.get("tekrar"):
            kayitlar = [k for k in kayitlar if not (k.get("dosya") == j["tekrar"] and k.get("durum") == "basarisiz")]
            j["tekrar"] = ""
        mevcut = {k.get("klip_id") for k in kayitlar if k.get("durum") != "basarisiz"}
        adaylar = [a for a in self.klip_adaylari(j) if a["klip_id"] not in mevcut]
        hazir = sum(1 for k in kayitlar if k.get("durum") == "hazir")
        if ay["izleyici_klipleri"]:
            for a in adaylar:
                if hazir >= 3:
                    break
                kd.mkdir(exist_ok=True)
                n = len(kayitlar) + 1
                ad = f"izleyici_{n:02d}.mp4"
                kayit = {"dosya": ad, "klip_id": a["klip_id"], "yol": str(kd / ad), "paylasan": a["nick"], "paylasan_renk": "",
                         "paylasim_zamani": a["zaman"], "kick_url": f"https://kick.com/{j['yayinci']}/clips/{a['klip_id']}",
                         "durum": "iniyor", "yuzde": 0, "hata_kisa": "", "kucuk_resim_yol": "", "sure_sn": 0, "cozunurluk": "", "boyut_bayt": 0}
                kayitlar.append(kayit)
                o.yaz(yol, kayitlar)
                try:
                    if self.klip_dolu(ay) or self.gunluk_dolu(ay):
                        kayit["durum"], kayit["hata_kisa"] = "kuyrukta", "Saatlik sınır"
                        break
                    f = kn.klip_indir(j["yayinci"], a["klip_id"], kd / f"izleyici_{n:02d}")
                    kayit.update(self.klip_bilgi(f, kd, n))
                    kayit["durum"] = "hazir"
                    hazir += 1
                    ek = {"zaman": _simdi(), "olay": f"{j['id']}/{ad}", "tur": "klip", "ok": True, "bayt": kayit["boyut_bayt"]}
                    self.gecmis.append(ek)      # her klip indirmesi saatlik sayaca ayrı sayılır (iş kaydı 1 kez, klipler ek)
                    try:
                        o.jsonl_ekle(o.GECMIS, ek)
                    except OSError:
                        pass
                    sonuc["bayt"] += kayit["boyut_bayt"]
                    sonuc["ok"] = True
                except kn.Engel:
                    kayitlar.remove(kayit)
                    o.yaz(yol, kayitlar)
                    raise
                except Exception as e:
                    kayit["durum"], kayit["hata_kisa"] = "basarisiz", "İndirilemedi"
                    log.warning("klip indirilemedi %s: %s", a["klip_id"], e)
                o.yaz(yol, kayitlar)
        bitti = hazir >= 3 or _simdi() > j["an"] + KLIP_PENCERE_SN + 600 or not ay["izleyici_klipleri"]
        with self.k:
            if bitti:
                if j in self.isler:
                    self.isler.remove(j)
            else:
                j["sonraki"] = _simdi() + KLIP_ARALIK_SN
        sonuc.setdefault("ok", True)

    def klip_bilgi(self, f, kd, n):
        from ..medya import kesim
        v = kesim.dogrula(f, 1.0, tolerans_sn=1e9)
        kucuk = kd / f"izleyici_{n:02d}.jpg"
        try:
            subprocess.run(oncelik.onek() + ["ffmpeg", "-threads", "1", "-v", "error", "-y", "-ss", "1", "-i", str(f), "-frames:v", "1", "-vf", "scale=160:90",
                            str(kucuk)], timeout=60, check=False)
        except (OSError, subprocess.TimeoutExpired):
            pass
        return {"sure_sn": v.get("sure") or 0, "cozunurluk": f"{v.get('genislik') or 0}x{v.get('yukseklik') or 0}",
                "boyut_bayt": v.get("boyut") or 0, "kucuk_resim_yol": str(kucuk) if kucuk.exists() else ""}

    # ------------------------------------------------------------------ masaüstü bildirimi
    def masaustu(self, baslik, metin, acil=False, olay=None):
        def is_():
            try:
                from .. import sistem
                if not olay:
                    sistem.bildir(baslik, metin, acil)
                elif sistem.bildir_eylemli(baslik, metin, acil, "Olayı aç"):
                    subprocess.Popen([sistem.python_yolu(KOD), str(KOD / "uygulama.py"), "--olay", olay],
                                     cwd=KOD, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, **sistem.yeni_oturum_ayari(),
                                     stderr=subprocess.DEVNULL, env={**os.environ, "OLAYANI_KOK": str(KOK)})
            except Exception:
                pass
        threading.Thread(target=is_, daemon=True).start()
