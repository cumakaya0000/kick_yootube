"""Faz 1: Kick chat dinleyici (resmi API + webhook). Tünel ayrı "tünel tutucu" süreçte (olayani/tunel_servisi.py).

Kullanım:
  .venv/bin/python dinle.py                         # config.yaml'daki herkes, Ctrl+C'ye kadar
  .venv/bin/python dinle.py rraenee --sure 180      # tek yayıncı, 180 sn sonra kapat (test)

Kendini toparlama:
  - Tüneli dinleyici AÇMAZ: tünel tutucu çalışmıyorsa başlatır, adresini kullanır; kapanırken tutucuyu KAPATMAZ
    (--tunel-kapat verilirse kapatır). Tutucu tüneli sürekli açık tutar, bozulursa kendi yeniden açar.
  - Abonelikler düzenli kontrol edilir; eksik olan eklenir, çift olan silinir.
  - Beklenmeyen bir hatada her şey kapatılıp bekleyerek (10 sn → en fazla 5 dk) baştan başlanır.
  - Webhook adresi değişirse / Kick'te webhook kapalıysa masaüstü bildirimi gelir.
"""
import argparse
import logging
import os
import signal
import threading
import time
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler

from olayani import durum as dr
from olayani import olaylar
from olayani import tespit as tespit_mod
from olayani.bildirim import bildir
from olayani.kick_api import KOK, KickAPI, ayar_oku
from olayani import adres as adres_mod
from olayani import ag as ag_mod
from olayani import izin
from olayani import istatistik as ist_mod
from olayani import tunel_servisi as tunel_mod
from olayani import uretim_kancasi as uretim_k
from olayani import yayin_bilgisi as yb_mod
from olayani import avatar as avatar_mod
from olayani.kilit import Kilit
from olayani.webhook import YOL, Alici, JSONLYazici

PORT = 8787
OLAY = "chat.message.sent"

(KOK / "logs").mkdir(exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s",
                    handlers=[RotatingFileHandler(KOK / "logs" / "dinle.log", maxBytes=5_000_000,
                                                  backupCount=5, encoding="utf-8"),
                              logging.StreamHandler()])
log = logging.getLogger("dinle")


class Durdur(Exception):
    pass


class Dinleyici:
    def __init__(self, sluglar, sure):
        self.sluglar = sluglar
        self.sure = sure
        self.ayar = {"abonelik_kontrol_sn": 300, "saglik_kontrol_sn": 60, "saglik_hata_esigi": 3,
                     "ozet_sn": 60, "sessizlik_uyari_dk": 5, "durum_sn": 5, "tespit_sn": 45,
                     "tespit_veri_saat": 3, "bildirim_max_yas_sn": 300, "canli_tespit": True,
                     "sessiz_bant_sn": 120, "yayin_bilgisi_sn": 60, "klip_izle": True,
                     **(ayar_oku().get("dinleyici") or {})}
        ag = ayar_oku().get("ag") or {}
        self.proxy_acik = ag_mod.mod()[0] != "dogrudan"
        self.durdur = False
        self.api = KickAPI()
        self.kanallar = {}
        self.canli = {}
        self.yazici = JSONLYazici()
        self.alici = None
        self.tunel_kapat = False
        self.klip_iz = self.klip_dur = None
        self.tunel_d = {}                # tünel tutucunun son durumu (data/durum/tunel_durum.json)
        self.kanal_kilit = threading.Lock()
        self._abonelik_kilit = threading.Lock()
        self._ayar_yenile_kilit = threading.Lock()
        self._ayar_yenile_sonraki = 0.0
        self._config_yazim = self._config_mtime()
        self.uyarilan = set()
        self.baslangic = time.time()
        # --- arayüz için durum bilgisi ---
        self.durum = "aciliyor"          # kapali | aciliyor | calisiyor | hata
        self.adim = "tunel"              # tunel | abonelik | dinleme
        self.hata_mesaji = None
        self.yeniden_deneme_sn = None
        self.webhook_url = None
        self.eski_adres = None
        self.adres_degisti = False
        self.kick_webhook_acik = True
        self.ag = "proxy" if self.proxy_acik else "dogrudan"   # dogrudan | proxy | yok
        self.son_saglik = None
        self.tunel_ilk_acildi = False
        self.uyarilar = dr.UyariListesi()
        self.adres_yenile = False
        self.bildirilen = {}             # (gün, no) -> son bildirilen puan
        self.tespit_kilit = threading.Lock()
        self.durum_thread = None
        self.durum_detay_thread = None
        self.durum_tunel = "aciliyor"   # aciliyor | calisiyor | yeniden_aciliyor | hata | kapali
        self.durum_dur = threading.Event()

    # --- yardımcılar ---
    def uyku(self, sn):
        bitis = time.time() + sn
        while time.time() < bitis:
            if os.name == "nt":
                komut = dr.komut_al()
                if komut == "durdur":
                    self.durdur = True
                elif komut == "adres_yenile":
                    self.adres_yenile = True
            if self.durdur:
                raise Durdur()
            time.sleep(min(1, bitis - time.time()))

    def uyar_bir_kez(self, anahtar, baslik, metin):
        log.warning("%s: %s", baslik, metin)
        tur = ("adres_degisti" if anahtar.startswith("adres") else "webhook_kapali"
               if anahtar.startswith("webhook") else "sessizlik" if anahtar.startswith("sessiz") else "uyari")
        self.uyari_ekle(tur, baslik, metin)
        if anahtar not in self.uyarilan:
            self.uyarilan.add(anahtar)
            bildir(baslik, metin, acil=True)

    def uyari_ekle(self, tur, baslik, metin="", olay_no=None):
        """Durum dosyasındaki uyarı listesine + arayüzün bildirim akışına (olay_akisi.jsonl) ekler."""
        if self.uyarilar.ekle(tur, baslik, metin):
            try:
                dr.olay_akisina_ekle({"zaman": time.time(), "tur": tur, "metin": f"{baslik}. {metin}".strip(),
                                      "olay_no": olay_no})
            except OSError as e:
                log.warning("bildirim akışına yazılamadı: %s", e)

    def kanallari_yukle(self):
        bulunan = {k["slug"].lower(): k for k in self.api.kanallar(self.sluglar)}
        eksik = set(self.sluglar) - set(bulunan)
        if eksik:
            if not self.kanallar:  # ilk açılışta: kanal adı yanlış → kullanıcı düzeltmeli
                raise SystemExit(f"Bulunamayan kanal: {', '.join(eksik)}")
            log.warning("Kick şu kanalları döndürmedi (eski bilgi kullanılıyor): %s", ", ".join(eksik))
            bulunan = {**{s: self.kanallar[s] for s in eksik if s in self.kanallar}, **bulunan}
        self.kanallar = bulunan
        try:   # yayın bilgisi dosyası + thumbnail + yayinlar.jsonl
            yb_mod.isle(list(bulunan.values()), self.api.s, self.sluglar)
        except Exception as e:
            log.warning("yayın bilgisi işlenemedi: %s", e)
        try:   # profil fotoğrafı (günde ≤1; vadesi gelmediyse ağ isteği yok)
            avatar_mod.yenile(self.api, list(bulunan.values()))
        except Exception as e:
            log.warning("avatar yenilenemedi: %s", e)
        self.canli = {s: bool((k.get("stream") or {}).get("is_live")) for s, k in bulunan.items()}

    def _config_mtime(self):
        try: return (KOK / "config.yaml").stat().st_mtime_ns
        except OSError: return None

    def _ayar_degisti_mi(self):
        """Ayarlar ekranından eklenen/çıkarılan yayıncıları dinleyici açıkken devreye al."""
        mtime = self._config_mtime()
        if mtime is None or mtime == self._config_yazim or time.time() < self._ayar_yenile_sonraki: return
        self._config_yazim = mtime
        yeni = [str(s).lower() for s in (ayar_oku().get("yayincilar") or [])]
        if yeni == self.sluglar: return
        log.info("yayıncı listesi değişti; yeni kanallar yükleniyor: %s", ", ".join(yeni))
        self.sluglar = yeni
        if self._ayar_yenile_kilit.acquire(blocking=False):
            threading.Thread(target=self._ayar_yenile_thread, daemon=True, name="yayinci-yenile").start()

    def _ayar_yenile_thread(self):
        try:
            # Ayar dosyası işlem sürerken bir kez daha değişmiş olabilir; son listeyi de uygula.
            while True:
                onceki_mtime = self._config_mtime()
                self.sluglar = [str(s).lower() for s in (ayar_oku().get("yayincilar") or [])]
                if not self._abonelik_kilit.acquire(blocking=False):
                    time.sleep(0.5)
                    continue
                try:
                    with self.kanal_kilit:
                        self.kanallari_yukle()
                    tamam = self.abonelik_kontrol(kanallar_hazir=True, _kilit_alindi=True)
                finally:
                    self._abonelik_kilit.release()
                if not tamam:
                    raise RuntimeError("Kick chat aboneliği açılamadı; webhook ayarını kontrol et.")
                guncel_mtime = self._config_mtime()
                if guncel_mtime == onceki_mtime:
                    self._config_yazim = guncel_mtime
                    self._ayar_yenile_sonraki = 0.0
                    break
        except Exception:
            self._config_yazim = None
            self._ayar_yenile_sonraki = time.time() + 30
            log.exception("yeni yayıncılar dinleyiciye eklenemedi; sonraki ayar değişikliğinde tekrar denenecek")
        finally:
            self._ayar_yenile_kilit.release()

    def tunel_ac(self):
        """Tünel tutucunun açık adresini alır (tutucu yoksa başlatır). Tüneli kendisi AÇMAZ."""
        self.durum_tunel = "yeniden_aciliyor" if self.tunel_ilk_acildi else "aciliyor"
        tunel_mod.tutucu_baslat()
        try:    # otomatik kesit motoru: ayrı süreç, zaten çalışıyorsa dokunmaz; dinlemeyi etkilemez
            from olayani.kesit import api as kesit_api
            kesit_api.motor_baslat()
        except Exception as e:
            log.warning("kesit motoru başlatılamadı: %s", e)
        d = tunel_mod.hazir_bekle(240, dur=lambda: self.durdur)
        if self.durdur:
            raise Durdur()
        if not d:
            self.durum_tunel = "hata"
            self.hata_mesaji = "Tünel hazır olmadı (logs/tunel_servisi.log)"
            raise RuntimeError(self.hata_mesaji)
        self.tunel_ilk_acildi = True
        self.tunel_d = d
        self.durum_tunel = "calisiyor"
        self.adres_guncelle(d["webhook_url"])

    def klip_bulundu(self, k):
        """İndirme izleyicisi yeni bir klip buldu → bildirim akışına 'klip_bulundu' (arayüz kullanıcıya sorar)."""
        ad = os.path.basename(k.dosya)
        en = k.adaylar[0] if k.adaylar else None
        dr.olay_akisina_ekle({"zaman": time.time(), "tur": "klip_bulundu",
                              "metin": f"Yeni klip: {ad}" + (f" — #{en.no:03d} {en.yayinci} olabilir" if en else ""),
                              "olay_no": en.no if en else None, **k.sozluk()})
        log.info("klip bulundu: %s (%d aday)", ad, len(k.adaylar))

    def adres_guncelle(self, url):
        if url == self.webhook_url:
            return
        if self.webhook_url:
            self.eski_adres = self.webhook_url
        self.webhook_url = url
        log.info("WEBHOOK ADRESİ: %s", url)
        if not self.adres_onayli(url):
            self.uyarilan.discard("webhook_kapali")
            ilk = not dr.json_oku(adres_mod.DOSYA)
            self.uyar_bir_kez(f"adres:{url}", "Webhook adresini Kick'e bir kez gir" if ilk else "Webhook adresi değişti",
                              f"Kick → kick.com/settings/developer → uygulama → Webhook URL:\n{url}")

    def adres_onayli(self, url=None):
        o = dr.json_oku(adres_mod.DOSYA)
        return isinstance(o, dict) and o.get("adres") == (url or self.webhook_url)

    def tunel_izle(self):
        """Tutucu hâlâ yaşıyor mu, adres değişti mi? Bozuksa tutucuyu (yeniden) başlatır; tüneli kendisi onarmaz."""
        if tunel_mod.tutucu_pid() is None:
            log.warning("tünel tutucu çalışmıyor, başlatılıyor")
            self.durum_tunel = "yeniden_aciliyor"
            tunel_mod.tutucu_baslat()
            return
        d = tunel_mod.durum_oku() or {}
        self.tunel_d = d
        self.durum_tunel = d.get("durum") or self.durum_tunel
        if isinstance(d.get("son_saglik"), dict):
            self.son_saglik = d["son_saglik"]
        self.ag = ("yok" if "nternet" in (d.get("hata_mesaji") or "") else
                   "proxy" if self.proxy_acik else "dogrudan")
        if d.get("acik") and d.get("webhook_url"):
            self.adres_guncelle(d["webhook_url"])

    def kayip_bugun(self):
        return int(((self.tunel_d or {}).get("kayip_gunluk") or {}).get(
            datetime.now(tespit_mod.TR).strftime("%Y-%m-%d"), 0))

    def kanal_thread(self):
        try:
            self.kanallari_yukle()
        except (Exception, SystemExit) as e:
            log.warning("yayın bilgisi yenilenemedi: %s", e)
        finally:
            self.kanal_kilit.release()

    # --- düzenli kontroller ---
    def abonelik_kontrol(self, kanallar_hazir=False, _kilit_alindi=False):
        """Her yayıncı için tam 1 chat aboneliği olsun. Canlı durumunu ve sessizliği de kontrol et."""
        if not _kilit_alindi and not self._abonelik_kilit.acquire(blocking=False): return False
        try:
            if not kanallar_hazir:
                with self.kanal_kilit: self.kanallari_yukle()
            id_slug = {str(k["broadcaster_user_id"]): s for s, k in self.kanallar.items()}
            mevcut = {}
            for a in self.api.abonelikler():
                ev = a.get("event") or a.get("events")
                ev_eslesir = (ev == OLAY) if isinstance(ev, str) else (OLAY in ev if isinstance(ev, list) else False)
                if ev_eslesir and str(a.get("broadcaster_user_id")) in id_slug:
                    mevcut.setdefault(id_slug[str(a["broadcaster_user_id"])], []).append(a["id"])
            fazla = [i for idler in mevcut.values() for i in idler[1:]]
            if fazla:
                self.api.abonelik_sil(fazla)
                log.info("çift abonelik silindi: %d", len(fazla))
            for slug in self.sluglar:
                if slug in mevcut: continue
                try:
                    self.api.abone_ol(self.kanallar[slug]["broadcaster_user_id"])
                    log.info("abonelik eklendi: %s", slug)
                except RuntimeError as e:
                    if "webhook not enabled" in str(e).lower():
                        adres = (KOK / "logs" / "webhook_adresi.txt").read_text().strip()
                        self.kick_webhook_acik = False
                        self.uyar_bir_kez("webhook_kapali", "Kick'te webhook kapalı",
                                          f"kick.com/settings/developer → Webhooks'u aç, adres:\n{adres}")
                        return False
                    log.error("abonelik eklenemedi (%s): %s", slug, e)
            self.uyarilan.discard("webhook_kapali")
            self.kick_webhook_acik = True
            return True
        finally:
            if not _kilit_alindi: self._abonelik_kilit.release()
        # Yayıncı canlı ama uzun süredir mesaj yok → adres yanlış / teslimat sorunu olabilir
        simdi = time.time()
        esik = self.ayar["sessizlik_uyari_dk"] * 60
        for slug, canli in self.canli.items():
            son = self.alici.son_mesaj.get(slug, self.baslangic)
            if canli and simdi - son > esik and simdi - self.baslangic > esik:
                self.uyar_bir_kez(f"sessiz:{slug}:{int(son)}", f"{slug} canlı ama mesaj gelmiyor",
                                  f"{int((simdi - son) / 60)} dk'dır mesaj yok. Kick'teki webhook adresini kontrol et.")

    def ozet(self):
        g = self.alici.gecikme_ozeti()
        satirlar = []
        for slug in self.sluglar:
            n, med, mx = g.get(slug, (0, "-", "-"))
            satirlar.append(f"{slug}{'🔴' if self.canli.get(slug) else ''}: {n} msj (gecikme med {med}s / max {mx}s)")
        log.info("ÖZET %s | toplam %s | tekrar %s | imza hatası %s | olası kayıp %s | klip %s",
                 " · ".join(satirlar), self.alici.istatistik["gecerli"], self.alici.istatistik["tekrar"],
                 self.alici.istatistik["imza_hatali"], self.kayip_bugun(), self.alici.klip.ozet() or "0")

    # --- ana akış ---
    def tek_calisma(self):
        self.kanallari_yukle()
        log.info("yayıncılar: %s", ", ".join(f"{s}{' (CANLI)' if c else ''}" for s, c in self.canli.items()))
        if self.alici is None:
            self.alici = Alici(self.api.public_key(), self.yazici, PORT)
            self.alici.baslat()
        if self.ayar["klip_izle"] and self.klip_iz is None:
            try:
                from olayani.indirme import izleyici_baslat
                self.klip_iz, self.klip_dur = izleyici_baslat(self.klip_bulundu)
            except Exception as e:
                log.warning("indirme izleyicisi başlatılamadı: %s", e)
        self.durum, self.adim, self.hata_mesaji, self.yeniden_deneme_sn = "aciliyor", "tunel", None, None
        self.tunel_ac()
        self.adim = "abonelik"
        self.abonelik_kontrol(kanallar_hazir=True)
        self.durum, self.adim = "calisiyor", "dinleme"
        log.info("dinleme başladı")
        son = {"abonelik": time.time(), "saglik": time.time(), "ozet": time.time(), "tespit": 0, "kanal": time.time()}
        while True:
            self.uyku(1)
            simdi = time.time()
            self._ayar_degisti_mi()
            if self.sure and simdi - self.baslangic >= self.sure:
                raise Durdur()
            if self.adres_yenile:  # arayüz "webhook'u yeniden aç" dedi (SIGUSR1) → tutucuya ilet
                self.adres_yenile = False
                log.info("tünel istek üzerine yeniden açtırılıyor")
                tunel_mod.tutucu_yeniden_ac()
                self.uyku(4)
                self.tunel_ac()
            if self.ayar["canli_tespit"] and simdi - son["tespit"] >= self.ayar["tespit_sn"]:
                son["tespit"] = simdi
                if self.tespit_kilit.acquire(blocking=False):
                    threading.Thread(target=self._tespit_thread, daemon=True, name="tespit").start()
            if simdi - son["kanal"] >= self.ayar["yayin_bilgisi_sn"]:
                son["kanal"] = simdi
                if self.kanal_kilit.acquire(blocking=False):
                    threading.Thread(target=self.kanal_thread, daemon=True, name="kanal").start()
            if simdi - son["saglik"] >= min(self.ayar["saglik_kontrol_sn"], 30):
                son["saglik"] = simdi
                self.tunel_izle()
            if simdi - son["abonelik"] >= self.ayar["abonelik_kontrol_sn"]:
                son["abonelik"] = simdi
                try:
                    self.abonelik_kontrol()
                except Exception as e:  # geçici ağ hatası: bir sonraki turda tekrar denenir
                    log.warning("abonelik kontrolü yapılamadı: %s", e)
            if simdi - son["ozet"] >= self.ayar["ozet_sn"]:
                son["ozet"] = simdi
                self.ozet()

    def calis(self):
        bekleme = 10
        while True:
            bas = time.time()
            try:
                self.tek_calisma()
            except Durdur:
                raise
            except SystemExit:
                if not self.kanallar:  # ilk açılış ayar hatası (.env / kanal adı) → kapan
                    raise
                log.exception("HATA (SystemExit) — %d sn sonra yeniden başlanacak", bekleme)
                self.hata_goster("Ayar/anahtar hatası", bekleme)
                self.uyku(bekleme)
                bekleme = min(bekleme * 2, 300)
            except Exception:
                log.exception("HATA — %d sn sonra yeniden başlanacak", bekleme)
                self.hata_goster("Beklenmeyen hata (ayrıntı logs/dinle.log)", bekleme)
                if time.time() - bas > 600:
                    bekleme = 10
                self.uyku(bekleme)
                bekleme = min(bekleme * 2, 300)

    def hata_goster(self, mesaj, bekleme):
        self.durum, self.hata_mesaji, self.yeniden_deneme_sn = "hata", mesaj, bekleme
        self.uyari_ekle("baglanti", "Dinleyici hata verdi", f"{mesaj}; {bekleme} sn sonra yeniden denenecek.")

    # --- arayüz için durum dosyası ---
    def durum_sozlugu(self):
        simdi = time.time()
        hiz = self.alici.hiz if self.alici else dr.HizSayac()
        try:
            bugun = olaylar._sira_oku(datetime.now(tespit_mod.TR).strftime("%Y-%m-%d"))["olaylar"]
        except Exception:
            bugun = []
        try:  # sayaçlar diskten: dinleyici yeniden başlasa da "bugün" sıfırlanmaz
            ist_mod.guncelle()
        except Exception as e:
            log.warning("istatistik güncellenemedi: %s", e)
        esik = self.ayar["sessizlik_uyari_dk"] * 60
        bant = self.ayar["sessiz_bant_sn"]
        td = tunel_mod.durum_oku() or {}
        if td:
            self.tunel_d = td
        yayincilar, mesaj_bugun = [], 0
        for slug in self.sluglar:
            st = (self.kanallar.get(slug) or {}).get("stream") or {}
            bas = None
            if self.canli.get(slug) and st.get("start_time") and not st["start_time"].startswith("0001"):
                try:
                    bas = datetime.fromisoformat(st["start_time"].replace("Z", "+00:00")).timestamp()
                except ValueError:
                    pass
            ds = ist_mod.yayinci_istatistigi(slug, simdi)
            mesaj_bugun += ds["bugun_mesaj"]
            son = (self.alici.son_mesaj.get(slug) if self.alici else None) or ds["son_mesaj_zamani"]
            son_bellek = (self.alici.son_mesaj.get(slug) if self.alici else None) or self.baslangic
            seri10 = hiz.seri(slug)
            sessiz_sn = simdi - max(son_bellek, self.baslangic)
            yayincilar.append({
                "ad": slug, "canli": bool(self.canli.get(slug)), "yayin_baslangic": bas,
                "dinleme_baslangic": self.baslangic, "dinlenen_sn": int(simdi - self.baslangic),
                "mesaj_dk_son60": hiz.dakika_seri(slug), "mesaj_10sn_son10dk": seri10,
                "son_dk_mesaj": hiz.son_dakika(slug), "normal_hiz": round(sum(seri10) / 600, 3),
                "son_mesaj_zamani": son, "bugun_mesaj": ds["bugun_mesaj"],
                "bugun_an_sayisi": sum(1 for o in bugun if o["yayinci"] == slug),
                "sessiz": bool(self.canli.get(slug) and sessiz_sn > esik and simdi - self.baslangic > esik),
                "sessiz_dk": int(sessiz_sn // 60) if self.canli.get(slug) and sessiz_sn > bant else None,
            })
        ist = dict(self.alici.istatistik) if self.alici else {"gecerli": 0, "tekrar": 0, "imza_hatali": 0, "klip": 0}
        son_msj = max([self.alici.son_mesaj.get(s, 0) for s in self.sluglar], default=0) if self.alici else 0
        try:
            ad = adres_mod.ozet(True, any(self.canli.values()), son_msj or None, self.baslangic)
        except Exception as e:
            log.warning("adres özeti hesaplanamadı: %s", e)
            ad = {}
        self.adres_degisti = bool(ad.get("degisti"))
        td_pid = tunel_mod.tutucu_pid()
        acik = bool(td_pid and td.get("acik"))
        return {
            "sema": dr.SEMA_SURUMU, "yazildi": simdi, "pid": os.getpid(), "baslangic_zamani": self.baslangic,
            "durum": self.durum, "adim": self.adim, "hata_mesaji": self.hata_mesaji,
            "yeniden_deneme_sn": self.yeniden_deneme_sn,
            "webhook_url": self.webhook_url, "webhook_adresi_degisti": self.adres_degisti, "eski_adres": self.eski_adres,
            "tunel": {"durum": self.durum_tunel, "acik": acik, "son_saglik": self.son_saglik},
            "tunel_acik": acik, "kick_webhook_acik": self.kick_webhook_acik, "ag_durumu": self.ag,
            "proxy_adresi": ag_mod.proxy_adresi(), "ag_secili": ag_mod.durum()["secili"], "ag_etiketi": ag_mod.durum()["etiket"],
            "sayac": {"gecerli": ist["gecerli"], "tekrar": ist["tekrar"], "imza_hatasi": ist["imza_hatali"],
                      "kayip": self.kayip_bugun(), "klip": ist["klip"], "mesaj_bugun": mesaj_bugun,
                      "olay": len(self.bildirilen)},
            "adres": ad,
            "uyarilar": self.uyarilar.hepsi(),
            "yayincilar": yayincilar,
        }

    def durum_dongusu(self):
        """Hafif kalp atışı: pahalı istatistik/ağ okumaları ana durumun bayat görünmesine yol açmasın."""
        while not self.durum_dur.is_set():
            try:
                eski = dr.json_oku(dr.DURUM_DOSYASI) or {}
                ayni_surec = eski.get("pid") == os.getpid()
                td = self.tunel_d or {}
                acik = bool(td.get("acik") and self.durum_tunel == "calisiyor")
                if ayni_surec and isinstance(eski.get("yayincilar"), list):
                    for y in eski["yayincilar"]:
                        if y.get("ad") in self.canli:
                            y["canli"] = bool(self.canli[y["ad"]])
                else:
                    eski["yayincilar"] = [{"ad": s, "canli": bool(self.canli.get(s))} for s in self.sluglar]
                eski.update({
                    "sema": dr.SEMA_SURUMU, "yazildi": time.time(), "pid": os.getpid(),
                    "baslangic_zamani": self.baslangic, "durum": self.durum, "adim": self.adim,
                    "hata_mesaji": self.hata_mesaji, "yeniden_deneme_sn": self.yeniden_deneme_sn,
                    "webhook_url": self.webhook_url, "webhook_adresi_degisti": self.adres_degisti,
                    "eski_adres": self.eski_adres, "tunel_acik": acik,
                    "tunel": {"durum": self.durum_tunel, "acik": acik, "son_saglik": self.son_saglik},
                })
                dr.atomik_yaz(dr.DURUM_DOSYASI, eski)
            except Exception as e:
                log.warning("durum dosyası yazılamadı: %s", e)
            self.durum_dur.wait(self.ayar["durum_sn"])

    def durum_detay_dongusu(self):
        """İstatistikleri ayrıca güncelle; bu iş yavaşlasa da canlılık kalp atışı sürer."""
        while not self.durum_dur.is_set():
            try:
                d = self.durum_sozlugu()
                d.update(yazildi=time.time(), pid=os.getpid(), durum=self.durum, adim=self.adim,
                         hata_mesaji=self.hata_mesaji, yeniden_deneme_sn=self.yeniden_deneme_sn)
                dr.atomik_yaz(dr.DURUM_DOSYASI, d)
            except Exception as e:
                log.warning("ayrıntılı durum yazılamadı: %s", e)
            self.durum_dur.wait(15)

    # --- canlı olay tespiti ---
    def _tespit_thread(self):
        try:
            self.canli_tespit()
        except Exception:
            log.exception("canlı tespit hatası")
        finally:
            self.tespit_kilit.release()

    def canli_tespit(self):
        ayar = tespit_mod.ayarlar()  # her turda config'ten: eşik değişikliği anında geçerli
        tol = ayar["sogume_sn"]
        simdi = time.time()
        etiketler = olaylar.etiketleri_oku()
        for slug in self.sluglar:
            for c in tespit_mod.tespit_et(slug, ayar, self.ayar["tespit_veri_saat"] * 3600):
                if olaylar.silindi_mi(c, tol):
                    continue
                bilinen = olaylar.bilinen_mi(c, tol)
                if bilinen and simdi - c["bitis"] > 900:
                    continue  # bitmiş eski olay, dokunma
                gun, no, klasor = olaylar.numara_ver(c, tol)
                olaylar.meta_yaz(klasor, gun, no, c, olaylar.etiket_bul(c, tol, etiketler))
                anahtar = (gun, no)
                yeni = not bilinen
                if not yeni and anahtar in self.bildirilen and c["guc"] >= self.bildirilen[anahtar] * 1.2:
                    tur = "olay_guncelle"
                elif yeni:
                    tur = "olay"
                else:
                    continue
                bildirildi = simdi - c["an"] <= self.ayar["bildirim_max_yas_sn"]
                if tur == "olay" and not bildirildi:
                    log.info("eski olay kaydedildi (bildirim yok): #%03d %s", no, slug)
                    uretim_k.doldur_siraya_ekle(klasor)
                    continue
                self.bildirilen[anahtar] = c["guc"]
                saat = tespit_mod.kick_saati(c["an"]).strftime("%H:%M:%S")
                vod = tespit_mod.sure_yaz(c["vod_sn"]) if c["vod_sn"] is not None else None
                log.info("OLAY #%03d %s %s güç %.1fx%s", no, slug, saat, c["guc"], " (güncelleme)" if tur != "olay" else "")
                dr.olay_akisina_ekle({
                    "zaman": simdi, "tur": tur, "olay_no": no, "tarih": gun, "yayinci": slug,
                    "saat": saat, "puan": round(c["guc"], 2), "vod_zamani": vod,
                    "klasor_yolu": str(klasor),
                    "metin": f"{slug} {saat} — güç {c['guc']:.1f}x" + (f" — VOD {vod}" if vod else "")})
                uretim_k.doldur_siraya_ekle(klasor)   # PDF/yorum/kesit_bekliyor (modül yoksa atlanır)
                if tur == "olay":
                    bildir(f"OLAY: {slug} — güç {c['guc']:.1f}x", f"Kick saati {saat}. Kick'te hemen klip al.", acil=True)

    def kapat(self):
        self.durum = "kapali"
        if self.klip_dur:
            self.klip_dur.set()
        try:
            self._abonelikleri_sil()
        except BaseException as e:
            log.warning("abonelik silinemedi: %s", e)
        finally:
            if self.tunel_kapat:   # varsayılan: tünel tutucu AÇIK kalır (adres kaybolmasın)
                tunel_mod.tutucu_durdur()
            if self.alici:
                try:
                    self.ozet()
                finally:
                    self.alici.durdur()
            log.info("BİTTİ: %s | yayıncı başına mesaj: %s",
                     self.alici and self.alici.istatistik, self.yazici.sayac)

    def _abonelikleri_sil(self):
        if self.kanallar:
            ids = [a["id"] for a in self.api.abonelikler() if a.get("event") == OLAY and
                   str(a.get("broadcaster_user_id")) in {str(k["broadcaster_user_id"]) for k in self.kanallar.values()}]
            self.api.abonelik_sil(ids)
            log.info("abonelikler silindi (%d)", len(ids))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("yayincilar", nargs="*", help="boşsa config.yaml'daki liste")
    ap.add_argument("--sure", type=int, default=0, help="kaç sn dinlensin (0=sınırsız)")
    ap.add_argument("--tunel-kapat", action="store_true", help="kapanırken tünel tutucuyu da kapat (varsayılan: açık kalır)")
    ap.add_argument("--abonelik-birak", action="store_true",
                    help="kapanırken abonelikleri silme (hızlı yeniden başlatma için)")
    a = ap.parse_args()
    os.umask(0o077)
    izin.duzelt(olustur=True)
    sluglar = [s.lower() for s in (a.yayincilar or ayar_oku()["yayincilar"])]
    kotu = [s for s in sluglar if not izin.slug_gecerli(s)]
    if kotu:
        raise SystemExit(f"Geçersiz yayıncı adı (yalnız a-z, 0-9, _, -): {', '.join(kotu)}")
    d = Dinleyici(sluglar, a.sure)

    def sinyal(*_):
        if d.durdur:  # ikinci Ctrl+C: beklemeden çık (tünel tutucu açık kalır)
            log.warning("zorla kapatılıyor")
            os._exit(1)
        d.durdur = True
        log.info("kapanıyor... (hemen çıkmak için tekrar Ctrl+C)")
    if hasattr(signal, "SIGUSR1"):
        signal.signal(signal.SIGUSR1, lambda *_: setattr(d, "adres_yenile", True))
    signal.signal(signal.SIGTERM, sinyal)
    signal.signal(signal.SIGINT, sinyal)
    d.tunel_kapat = a.tunel_kapat
    # tek dinleyici: flock kilidi (süreç ölünce otomatik düşer; yarış yok) + pid dosyası bilgi içindir
    kilit = Kilit(dr.DURUM_KLASORU / "dinleyici.kilit")
    if not kilit.al():
        from olayani.kilit import tutan_pid
        raise SystemExit(f"Dinleyici zaten çalışıyor (pid {tutan_pid(dr.DURUM_KLASORU / 'dinleyici.kilit')}).")
    dr.komut_al()  # Eski süreçten kalmış bir Windows komutunu yeni oturuma taşımayız.
    dr.atomik_yaz(dr.PID_DOSYASI, {"pid": os.getpid(), "baslangic": d.baslangic})
    d.durum_dur = threading.Event()
    d.durum_thread = threading.Thread(target=d.durum_dongusu, daemon=True, name="durum")
    d.durum_thread.start()
    d.durum_detay_thread = threading.Thread(target=d.durum_detay_dongusu, daemon=True, name="durum-ayrinti")
    d.durum_detay_thread.start()
    try:
        d.calis()
    except Durdur:
        pass
    finally:
        if a.abonelik_birak:
            d.kanallar = {}
        try:
            d.kapat()
        finally:
            d.durum_dur.set()
            d.durum_thread.join(3)
            d.durum_detay_thread.join(3)
            try:
                dr.atomik_yaz(dr.DURUM_DOSYASI, d.durum_sozlugu())  # son durum: kapali
            except Exception:
                pass
            dr.PID_DOSYASI.unlink(missing_ok=True)
            kilit.birak()


if __name__ == "__main__":
    main()
