"""Tünel tutucu: dinleyiciden BAĞIMSIZ, uzun yaşayan süreç. Tüneli (cloudflared + aktarıcı) sürekli açık tutar.

Neden: trycloudflare geçici tüneli, bağlayıcı bağlı değilken Cloudflare tarafından silinir (45 dk boşta → "Tunnel not found"
→ yeni adres). Tutucu dinleyici kapalıyken de bağlı kalır; 8787'de alıcı yoksa Kick 502 alır, tünel silinmez.

Başlatma:  python -m olayani.tunel_servisi        (servis.tunel_baslat() bunu setsid ile açar)
Durum:     data/durum/tunel_durum.json (atomik; şema docs/servis_api.md → TunelDurumu)
Kilit:     data/durum/tunel_tutucu.kilit (flock) + tunel_tutucu_pid.json
Sinyal:    SIGTERM = temiz kapan (tüneli kapatır), SIGUSR1 = tüneli şimdi yeniden aç.

Sağlayıcı soyutlaması (olayani/tunel_saglayici.py): `Saglayici` arayüzü; config.yaml → tunel.saglayici:
  otomatik (varsayılan) = ngrok anahtarı varsa ngrok (SABİT adres), yoksa cloudflared (adres değişebilir) + "ngrok anahtarı gir" durumu
  ngrok | cloudflared;  SAGLAYICILAR sözlüğündeki ad (testler/yeni sağlayıcı) bunların önüne geçer.
Bağlantı güvenceleri: proxy/ağ değişimi izlenir (ag_sn), YENİ tünel sağlıklı olmadan ESKİ kapatılmaz; kopma aralıkları durum
dosyasında ("kopmalar") + webhook alıcısı kaçan aralıkları data/chat_bosluklari.jsonl'e yazar.
"""
import logging
import os
import signal
import sys
import subprocess
import time
from datetime import datetime

from . import ag as _ag
from . import bildirim
from . import durum as dr
from . import sistem
from . import tunel_saglayici as tsg
from .kick_api import KOD, KOK, ayar_oku
from .kilit import Kilit, tutan_pid, tutuluyor
from .tunel_saglayici import Saglayici, Ngrok, AnahtarYok  # noqa: F401  (dışarıya açık)

log = logging.getLogger("tunel_servisi")
DURUM_DOSYASI = dr.DURUM_KLASORU / "tunel_durum.json"
KILIT_DOSYASI = dr.DURUM_KLASORU / "tunel_tutucu.kilit"
PID_DOSYASI = dr.DURUM_KLASORU / "tunel_tutucu_pid.json"
YENILE_BAYRAGI = dr.DURUM_KLASORU / "tunel_yenile.bayrak"     # SIGUSR1 olmayan sistemde (Windows) 'şimdi yeniden aç' isteği
DURDUR_BAYRAGI = dr.DURUM_KLASORU / "tunel_durdur.bayrak"     # Windows'ta nazik kapatma isteği (SIGTERM yok)
YOL = tsg.YOL
PORT = tsg.PORT
SEMA = 1


# ------------------------------------------------------------------ sağlayıcılar
class CloudflareGecici(Saglayici):
    """trycloudflare.com geçici tüneli (olayani/tunel.py Tunel sınıfı). YEDEK sağlayıcı: adres yeniden açılışta değişebilir."""
    ad = "cloudflared"
    sabit = False

    def __init__(self, port=PORT):
        from .tunel import Tunel
        self.t = Tunel(port)
        self.t.alici_gerekli = False

    def ac(self):
        return self.t.ac()

    def kapat(self):
        self.t.kapat()

    def calisiyor_mu(self):
        return self.t.calisiyor_mu()

    def saglik(self):
        import requests
        try:
            r = self.t._oturum().get(self.t.adres + YOL, timeout=20)
        except requests.RequestException:
            return "bozuk"
        if r.status_code == 200 and r.text == "ok":
            return "alici_var"
        return "tunel_var" if r.status_code in (502, 503, 504) else "bozuk"

    def kesilen_istekler(self):
        return self.t.kesilen_istekler()

    def proxy_calisiyor_mu(self):
        return self.t.proxy_calisiyor_mu()

    @property
    def proxy_url(self):
        return self.t.baslangic_proxy

    def proxy_yeniden_gerekli(self, yeni_proxy):
        return self.t.proxy_degisimi_gerekli(yeni_proxy)

    def proxy_ile_yeniden_ac(self, yeni_proxy):
        if self.t.yeniden_proxy():                         # kesintisiz: yeni cloudflared hazır olunca eski kapanır
            return self.t.adres, False, True
        self.t.kapat()
        adres, degisti = self.t.ac()
        return adres, degisti, False


SAGLAYICILAR = {"trycloudflare": CloudflareGecici, "cloudflared": CloudflareGecici}


# ------------------------------------------------------------------ durum
def _bugun():
    from .tespit import TR
    return datetime.now(TR).strftime("%Y-%m-%d")


class Tutucu:
    KOPMA_SINIRI = 20

    def __init__(self):
        ayar = (ayar_oku().get("tunel") or {})
        self.ayar = {"saglayici": "otomatik", "saglik_sn": 60, "hata_esigi": 2, "durum_sn": 5,
                     "ag_sn": 60, "ngrok_tekrar_sn": 600, **ayar}
        ad = str(self.ayar["saglayici"]).lower()
        if ad in SAGLAYICILAR:                       # adı bilinen (test/yeni) sağlayıcı
            self.saglayici, self.bilgi = SAGLAYICILAR[ad](PORT), {"ngrok_anahtar_gerekli": False, "yedek_neden": None}
        else:                                        # otomatik | ngrok | bilinmeyen
            self.saglayici, self.bilgi = tsg.sec(self.ayar, CloudflareGecici, PORT)
        self.yedek = None                             # tailscale ana yolken sessizce açık kalan Cloudflare posta kutusu
        self.proxy_fn = self._proxy_sec               # testler/taklit değiştirebilir: () -> (ad, url|None)
        self.bildir_fn = bildirim.bildir
        self.dur = False
        self.yenile = False
        onceki = dr.json_oku(DURUM_DOSYASI)
        onceki = onceki if isinstance(onceki, dict) else {}
        self.d = {
            "sema": SEMA, "saglayici": self.saglayici.ad, "durum": "aciliyor", "adres": None, "webhook_url": None,
            "acik": False, "son_saglik": None, "alici_hazir": False,
            "adres_degisti_zamani": onceki.get("adres_degisti_zamani"), "eski_adres": onceki.get("eski_adres"),
            "son_adres": onceki.get("adres") or onceki.get("son_adres"),
            "acilis_zamani": None, "yeniden_acma_sayisi": 0, "kayip_toplam": int(onceki.get("kayip_toplam") or 0),
            "kayip_gunluk": onceki.get("kayip_gunluk") or {}, "hata_mesaji": None,
            "baslangic_zamani": time.time(), "pid": os.getpid(),
            "sabit_mi": bool(getattr(self.saglayici, "sabit", False)), "taklit": bool(getattr(self.saglayici, "taklit", False)),
            "ngrok_anahtar_gerekli": bool(self.bilgi.get("ngrok_anahtar_gerekli")), "yedek_neden": self.bilgi.get("yedek_neden"),
            "proxy": None, "gecis_sayisi": int(onceki.get("gecis_sayisi") or 0), "son_gecis_zamani": onceki.get("son_gecis_zamani"),
            "kopmalar": [k for k in (onceki.get("kopmalar") or []) if k.get("bit")][-self.KOPMA_SINIRI:],
        }
        self.sonraki_yaz = 0
        self.son_iyi = time.time()           # son sağlıklı an (kopma başlangıcı için)
        self.kota_dolu = False               # posta: Cloudflare günlük ücretsiz hakkı doldu
        self.acik_kopma = None               # sürmekte olan kopma kaydı (d["kopmalar"] içindeki sözlük)
        self.son_ngrok_deneme = time.time()
        self.eski_tunel = None               # (eski sağlayıcı, kapanış zamanı): sabit adrese geçişte

    # ---- durum
    def yaz(self):
        self.d["yazildi"] = time.time()
        self.d["acik"] = bool(self.d["adres"] and self.saglayici.calisiyor_mu() and self.d["durum"] == "calisiyor")
        self.d["saglayici"] = self.saglayici.ad
        self.d["sabit_mi"] = bool(getattr(self.saglayici, "sabit", False))
        try:
            dr.atomik_yaz(DURUM_DOSYASI, self.d)
        except OSError as e:
            log.warning("tünel durumu yazılamadı: %s", e)

    def _bayrak_var(self):
        try:
            if YENILE_BAYRAGI.exists():
                YENILE_BAYRAGI.unlink()
                return True
        except OSError:
            pass
        return False

    def uyku(self, sn):
        bitis = time.time() + sn
        while time.time() < bitis and not self.dur and not self.yenile:
            if time.time() >= self.sonraki_yaz:
                self.yaz()
                self.sonraki_yaz = time.time() + self.ayar["durum_sn"]
            if self._bayrak_var():
                self.yenile = True
            if DURDUR_BAYRAGI.exists():
                DURDUR_BAYRAGI.unlink(missing_ok=True)
                self.dur = True
            time.sleep(1.0)

    # ---- kopma kayıtları (chat boşluğu için)
    def kopma_baslat(self, neden, bas=None):
        if self.acik_kopma is not None or (self.saglayici.ad == "posta" and neden != "gunluk_sinir"):
            # posta kutusunda mesaj bekler: chat boşluğu oluşmaz (günlük sınır dolunca ise Kick'e 429 döner, mesaj KAYBOLUR)
            return
        k = {"bas": bas if bas is not None else time.time(), "bit": None, "neden": neden}
        self.d["kopmalar"].append(k)
        self.d["kopmalar"] = self.d["kopmalar"][-self.KOPMA_SINIRI:]
        self.acik_kopma = k
        self.yaz()

    def kopma_bitir(self):
        if self.acik_kopma is not None:
            self.acik_kopma["bit"] = time.time()
            log.info("tünel kopması bitti: %s (%.0f sn)", self.acik_kopma["neden"], self.acik_kopma["bit"] - self.acik_kopma["bas"])
            self.acik_kopma = None

    # ---- ağ / sağlayıcı seçimi
    @staticmethod
    def _proxy_sec(taze=False):
        """ag.py'nin güncel çıkış seçimi (doğrudan → Clash → ağ geçidi:1080 → eski telefon → yok). taze=True: yeniden yoklatır.
        Taklitte kontrol dosyasından okunur."""
        if tsg.taklit_modu():
            from .tunel_taklit import taklit_proxy
            return taklit_proxy()
        if taze:
            _ag.tazele()
        return _ag.secili()

    def _bildir(self, baslik, metin, acil=True):
        if os.environ.get("OLAYANI_BILDIRIM_YOK"):
            return
        try:
            self.bildir_fn(baslik, metin, acil)
        except Exception:      # noqa
            pass

    def _adres_isle(self, adres, degisti):
        """Yeni açılan/geçilen adresi duruma işler; değiştiyse (sabit olmayan sağlayıcıda) kullanıcıyı uyarır."""
        onceki = self.d.get("son_adres")
        if degisti or (onceki and onceki != adres):
            self.d["eski_adres"] = (onceki + YOL) if onceki else self.d.get("eski_adres")
            self.d["adres_degisti_zamani"] = time.time()
            log.warning("TÜNEL ADRESİ DEĞİŞTİ: %s → %s", onceki, adres)
            if onceki:
                self._bildir("Webhook adresi değişti — Kick panelinde güncelle",
                             f"kick.com/settings/developer → Webhook URL:\n{adres + YOL}")
        self.d.update(adres=adres, son_adres=adres, webhook_url=adres + YOL, durum="calisiyor",
                      acilis_zamani=time.time(), hata_mesaji=None)
        (KOK / "logs").mkdir(exist_ok=True)
        (KOK / "logs" / "webhook_adresi.txt").write_text(adres + YOL + "\n")

    def yedek_ac(self):
        """Ana yol tailscale iken Cloudflare posta kutusu da açık kalır (Kick paneli geçişi sürerken ve sonra yedek; istek gelmedikçe kota tüketmez)."""
        if self.saglayici.ad != "tailscale" or self.yedek is not None or tsg.taklit_modu() or not tsg.posta_kurulu():
            return
        try:
            from .posta.saglayici import PostaKutusu
            y = PostaKutusu(PORT)
            y.ac()
            self.yedek = y
        except Exception as e:      # noqa
            log.warning("posta yedeği açılamadı: %s", e)

    def tailscale_gecisi(self):
        """config tunel.saglayici=tailscale ama şu an başka sağlayıcıdayız: funnel hazırsa ona geçer; eski yol YEDEK olarak açık kalır."""
        if self.saglayici.ad == "tailscale" or tsg.taklit_modu():
            return False
        if str((ayar_oku().get("tunel") or {}).get("saglayici") or "").lower() != "tailscale":
            return False
        try:
            from .tailscale import kur as _tk
            from .tailscale.yonetici import TailscaleFunnel
            if not _tk.kurulu_mu():
                return False
            yeni = TailscaleFunnel(PORT)
            adres, _ = yeni.ac()
        except Exception as e:      # noqa
            log.warning("tailscale'e geçilemedi: %s", e)
            return False
        eski, self.saglayici = self.saglayici, yeni
        if eski.ad == "posta" and self.yedek is None:
            self.yedek = eski
        else:
            self.eski_tunel = (eski, time.time() + 1800)
        self._adres_isle(adres, True)
        self.d["gecis_sayisi"] += 1
        self.d["son_gecis_zamani"] = time.time()
        self._proxy_kaydet()
        self.yaz()
        log.info("tailscale funnel'a geçildi: %s", adres)
        return True

    def _yedege_dus(self, hata):
        """ngrok açılamadı → cloudflared (adres değişebilir; arayüz kırmızı bant gösterir). Dönüş: yeni sağlayıcı ya da None."""
        if self.saglayici.ad == "tailscale":        # funnel açılamadı: posta kutusu / geçici tünel
            from .posta.saglayici import PostaKutusu
            self.saglayici = PostaKutusu(PORT) if tsg.posta_kurulu() else CloudflareGecici(PORT)
            self.d["yedek_neden"] = f"tailscale açılamadı: {hata}"
            return self.saglayici
        if not isinstance(self.saglayici, Ngrok) or str(self.ayar["saglayici"]).lower() == "ngrok":
            return None
        self.d["ngrok_anahtar_gerekli"] = isinstance(hata, AnahtarYok)
        self.d["yedek_neden"] = "ngrok anahtarı yok" if isinstance(hata, AnahtarYok) else f"ngrok açılamadı: {hata}"
        log.warning("ngrok kullanılamıyor (%s) → cloudflared yedeği", hata)
        self.saglayici = CloudflareGecici(PORT)
        self.son_ngrok_deneme = time.time()
        return self.saglayici

    def ac(self, yeniden=False):
        self.d["durum"] = "yeniden_aciliyor" if yeniden else "aciliyor"
        self.d["hata_mesaji"] = None
        self.yaz()
        try:
            try:
                adres, degisti = self.saglayici.ac()
            except Exception as e:
                if self._yedege_dus(e) is None:
                    raise
                adres, degisti = self.saglayici.ac()
        except Exception as e:
            self.d["durum"], self.d["hata_mesaji"] = "hata", f"Tünel açılamadı: {e}"
            self.d["acik"] = False
            log.exception("tünel açılamadı: %s", e)
            self.yaz()
            return False
        self._adres_isle(adres, degisti)
        if yeniden:
            self.d["yeniden_acma_sayisi"] += 1
        self.son_iyi = time.time()
        self.kopma_bitir()
        self._proxy_kaydet()
        self.yedek_ac()
        self.yaz()
        return True

    def _proxy_kaydet(self):
        p = getattr(self.saglayici, "proxy_url", None)
        self.d["proxy"] = {"var": bool(p), "adres": p}

    def kayip_say(self):
        n = self.saglayici.kesilen_istekler()
        if n:
            g = _bugun()
            self.d["kayip_toplam"] += n
            self.d["kayip_gunluk"][g] = self.d["kayip_gunluk"].get(g, 0) + n
            for k in sorted(self.d["kayip_gunluk"])[:-3]:
                del self.d["kayip_gunluk"][k]
            log.warning("yarıda kesilen webhook isteği: %d (olası kayıp mesaj)", n)

    def calis(self):
        bekleme = 10
        while not self.dur:
            if self.ac():
                bekleme = 10
                self.dongu()
                if self.dur:
                    break
            else:
                self.kopma_baslat("tunel_kopma")
                self.uyku(bekleme)
                bekleme = min(bekleme * 2, 300)

    # ---- geçişler
    def gecis(self, yeni_proxy, neden="proxy_degisti"):
        """Proxy değişti: sağlayıcı kesintisiz geçişi dener (YENİ sağlıklı olmadan ESKİ kapanmaz). Kesintiliyse chat boşluğu kaydı."""
        bas = time.time()
        self.d["gecis"] = {"neden": neden, "baslangic": bas}
        self.yaz()
        try:
            adres, degisti, kesintisiz = self.saglayici.proxy_ile_yeniden_ac(yeni_proxy)
        except Exception as e:
            log.exception("proxy geçişinde tünel açılamadı: %s", e)
            self.d["durum"], self.d["hata_mesaji"] = "hata", f"Tünel proxy geçişinde açılamadı: {e}"
            self.d.pop("gecis", None)
            self.kopma_baslat("tunel_gecis", bas)
            self.yaz()
            return False
        self.d.pop("gecis", None)
        if not kesintisiz:
            self.d["kopmalar"].append({"bas": bas, "bit": time.time(), "neden": "tunel_gecis"})
            self.d["kopmalar"] = self.d["kopmalar"][-self.KOPMA_SINIRI:]
        self._adres_isle(adres, degisti)
        self.d["gecis_sayisi"] += 1
        self.d["son_gecis_zamani"] = time.time()
        self.son_iyi = time.time()
        self._proxy_kaydet()
        log.info("tünel proxy geçişi tamam (%s, %s)", "kesintisiz" if kesintisiz else "kesintili", self.d["webhook_url"])
        self.yaz()
        return True

    def _proxy_oku(self, taze):
        try:
            return self.proxy_fn(taze)
        except TypeError:           # () imzalı sahte işlev
            return self.proxy_fn()

    def ag_izle(self):
        """Periyodik: ağ/proxy seçimi değişti mi? Sağlayıcı gerekli görürse kontrollü yeniden başlatma."""
        try:
            ad, url = self._proxy_oku(False)
        except Exception as e:      # noqa
            log.debug("proxy seçimi yapılamadı: %s", e)
            return
        if ad == "yok":             # internet yok: yeniden başlatmak işe yaramaz, bağlantı gelince bakılır
            return
        if self.saglayici.proxy_yeniden_gerekli(url):
            log.warning("ağ çıkışı değişti (%s) → tünel kontrollü yeniden başlatılıyor", ad)
            self.gecis(url)

    def ngrok_gecisi_gerekli(self):
        if isinstance(self.saglayici, Ngrok) or tsg.taklit_modu():
            return False
        if str(self.ayar["saglayici"]).lower() != "ngrok" or self.saglayici.ad == "posta":
            return False
        return bool(tsg.ngrok_anahtari())

    def ngrok_gecisi(self):
        """Cloudflared yedeğindeyken ngrok anahtarı geldi/ngrok düzeldi: ngrok açılır, SAĞLIKLI olunca cloudflared kapanır.
        Adres değişir (sabit adrese geçiş) → kullanıcı panelde bir kez günceller."""
        self.son_ngrok_deneme = time.time()
        yeni = Ngrok(PORT)
        try:
            adres, degisti = yeni.ac()
        except Exception as e:
            self.d["ngrok_anahtar_gerekli"] = isinstance(e, AnahtarYok)
            self.d["yedek_neden"] = "ngrok anahtarı yok" if isinstance(e, AnahtarYok) else f"ngrok açılamadı: {e}"
            log.warning("ngrok'a geçiş başarısız (%s); cloudflared sürüyor", e)
            self.yaz()
            return False
        eski, self.saglayici = self.saglayici, yeni
        try:
            eski.kapat()
        except Exception:      # noqa
            pass
        self.d["ngrok_anahtar_gerekli"], self.d["yedek_neden"] = False, None
        self._adres_isle(adres, True)
        self.d["gecis_sayisi"] += 1
        self.d["son_gecis_zamani"] = time.time()
        self.son_iyi = time.time()
        self._proxy_kaydet()
        self.yaz()
        log.info("ngrok'a geçildi (sabit adres): %s", adres)
        return True

    def posta_gecisi(self):
        """Sabit adres yeni kurulduysa ona geçer (yeni hazır olmadan eski kapanmaz). True = geçildi."""
        if self.saglayici.ad == "posta" or tsg.taklit_modu() or str(self.ayar["saglayici"]).lower() != "otomatik" or not tsg.posta_kurulu():
            return False
        from .posta.saglayici import PostaKutusu
        yeni = PostaKutusu(PORT)
        try:
            adres, _ = yeni.ac()
        except Exception as e:      # noqa
            log.warning("sabit adrese geçilemedi: %s", e)
            return False
        eski, self.saglayici = self.saglayici, yeni
        self.eski_tunel = (eski, time.time() + 1800)      # Kick paneli güncellenene kadar eski adres 30 dk daha açık kalır
        self.d["ngrok_anahtar_gerekli"], self.d["yedek_neden"] = False, None
        self._adres_isle(adres, True)
        self.d["gecis_sayisi"] += 1
        self.d["son_gecis_zamani"] = time.time()
        self._proxy_kaydet()
        self.yaz()
        log.info("sabit adrese geçildi: %s", adres)
        return True

    def eski_tunel_kapat(self, zorla=False):
        if self.eski_tunel and (zorla or time.time() >= self.eski_tunel[1]):
            try:
                self.eski_tunel[0].kapat()
            except Exception:      # noqa
                pass
            self.eski_tunel = None

    def dongu(self):
        """Sağlıklı kaldığı sürece döner; yeniden açma gerekince çıkar (calis() yeniden açar)."""
        hata = 0
        son = time.time()
        son_ag = time.time()
        while not self.dur:
            self.uyku(1)
            if self.yenile:
                self.yenile = False
                if self.posta_gecisi() or self.tailscale_gecisi():
                    hata = 0
                    continue
                log.info("tünel istek üzerine yeniden açılıyor")
                if self.ngrok_gecisi_gerekli() and self.ngrok_gecisi():
                    hata = 0
                    continue
                self.kopma_baslat("tunel_gecis")
                self.ac_yeniden()
                hata = 0
                continue
            if time.time() - son_ag >= self.ayar["ag_sn"]:
                son_ag = time.time()
                self.ag_izle()
                self.eski_tunel_kapat()
                self.posta_gecisi()
                self.tailscale_gecisi()
                if self.ngrok_gecisi_gerekli() and time.time() - self.son_ngrok_deneme >= self.ayar["ngrok_tekrar_sn"]:
                    self.ngrok_gecisi()
            if time.time() - son < self.ayar["saglik_sn"]:
                continue
            son = time.time()
            from . import bellek
            bellek.buda()          # sağlık turu başına bir kez: serbest sayfaları geri ver
            self.kayip_say()
            if not self.saglayici.calisiyor_mu():
                log.warning("tünel süreci durmuş, yeniden açılıyor")
                self.kopma_baslat("tunel_kopma", self.son_iyi)
                self.ac_yeniden()
                hata = 0
                continue
            s = self.saglayici.saglik()
            self.d["son_saglik"] = {"zaman": time.time(), "basarili": s != "bozuk"}
            self.d["alici_hazir"] = s == "alici_var"
            if s == "kota":
                hata = 0
                self.d["son_saglik"]["basarili"] = False
                self.kota_doldu()
                continue
            if s != "bozuk":
                hata = 0
                self.kota_bitti()
                self.son_iyi = time.time()
                self.kopma_bitir()
                continue
            hata += 1
            log.warning("tünel sağlık testi başarısız (%d/%d)", hata, self.ayar["hata_esigi"])
            self.kopma_baslat("tunel_kopma", self.son_iyi)
            if hata >= self.ayar["hata_esigi"]:
                if self.saglayici.proxy_calisiyor_mu():
                    self.ac_yeniden()
                else:  # internet/proxy yok: yeniden açmak işe yaramaz, bekle
                    self.d["hata_mesaji"] = "İnternet/proxy erişilemiyor; bağlantı gelince devam edilecek."
                    log.warning("internet/proxy erişilemiyor; tünel yeniden açılmadı")
                    try:        # ağ değişmiş olabilir: seçimi tazele, değiştiyse yeni proxy ile aç
                        ad, url = self._proxy_oku(True)
                        if ad != "yok" and self.saglayici.proxy_yeniden_gerekli(url):
                            self.gecis(url, "ag_degisti")
                    except Exception:      # noqa
                        pass
                hata = 0

    def kota_doldu(self):
        """Cloudflare ücretsiz günlük hakkı doldu: chat gelmiyor. Durum 'hata' + bir kez masaüstü bildirimi."""
        from .posta import istemci
        saat = time.strftime("%H:%M", time.localtime(istemci.kota_sifirlanma()))
        self.kopma_baslat("gunluk_sinir", self.son_iyi)
        self.d["durum"] = "hata"
        self.d["hata_mesaji"] = f"Cloudflare'in günlük ücretsiz sınırı doldu, chat gelmiyor. {saat}'de kendiliğinden devam eder."
        if not self.kota_dolu:
            self.kota_dolu = True
            log.warning("günlük istek sınırı doldu (HTTP 429); %s'de yenilenir", saat)
            self._bildir("Chat durdu: günlük sınır doldu", self.d["hata_mesaji"])
            self.yaz()

    def kota_bitti(self):
        if not self.kota_dolu:
            return
        self.kota_dolu = False
        self.d["durum"], self.d["hata_mesaji"] = "calisiyor", None
        log.info("günlük istek sınırı yenilendi, chat yeniden geliyor")

    def ac_yeniden(self):
        if not self.ac(yeniden=True):
            self.uyku(15)
            # açılamadıysa bir sonraki sağlık turunda yeniden denenir (süreç çalışmıyor sayılır)

    def kapat(self):
        self.eski_tunel_kapat(True)
        if self.yedek:
            try:
                self.yedek.kapat()
            except Exception:      # noqa
                pass
        self.kopma_bitir()
        self.d["durum"], self.d["acik"] = "kapali", False
        try:
            self.saglayici.kapat()
        finally:
            self.yaz()


def main():
    os.umask(0o077)
    from . import bellek
    bellek.arena_sinirla(2)
    from .izin import duzelt
    duzelt(olustur=True)
    from logging.handlers import RotatingFileHandler
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s",
                        handlers=[RotatingFileHandler(KOK / "logs" / "tunel_servisi.log", maxBytes=3_000_000,
                                                      backupCount=3, encoding="utf-8")])
    kilit = Kilit(KILIT_DOSYASI)
    if not kilit.al():
        print("Tünel tutucu zaten çalışıyor.", file=sys.stderr)
        raise SystemExit(0)
    t = Tutucu()
    dr.atomik_yaz(PID_DOSYASI, {"pid": os.getpid(), "baslangic": t.d["baslangic_zamani"]})
    signal.signal(signal.SIGTERM, lambda *_: setattr(t, "dur", True))
    signal.signal(signal.SIGINT, lambda *_: setattr(t, "dur", True))
    if sistem.sinyal_yenile_var_mi():                      # Windows'ta SIGUSR1 yok → tunel_yenile.bayrak dosyası
        signal.signal(signal.SIGUSR1, lambda *_: setattr(t, "yenile", True))
    log.info("tünel tutucu başladı (pid %d, sağlayıcı %s)", os.getpid(), t.saglayici.ad)
    try:
        t.calis()
    except Exception:
        log.exception("tünel tutucu çöktü")
        t.d["durum"], t.d["hata_mesaji"] = "hata", "Tünel tutucu beklenmeyen hatayla durdu (logs/tunel_servisi.log)."
    finally:
        t.kapat()
        PID_DOSYASI.unlink(missing_ok=True)
        kilit.birak()
        log.info("tünel tutucu kapandı")


# ------------------------------------------------------------------ dışarıdan yönetim (servis.py ve dinle.py kullanır)
def tutucu_pid():
    """Çalışan tutucunun pid'i (kilit tutuluyor + /proc doğrulaması) ya da None."""
    if not tutuluyor(KILIT_DOSYASI):
        return None
    pid = tutan_pid(KILIT_DOSYASI) or (dr.json_oku(PID_DOSYASI) or {}).get("pid")
    if not pid or not sistem.surec_canli_mi(pid):
        return None
    args = sistem.surec_komut(pid)
    if not args:                       # komut satırı okunamadı (Windows'ta psutil yok): kilit tutuluyor + süreç canlı → bizimki
        return pid if not sistem.LINUX else None
    return pid if any(a == "-m" and b == "olayani.tunel_servisi" for a, b in zip(args, args[1:])) else None


def tutucu_baslat():
    """Tutucu çalışmıyorsa ayrı oturumda (setsid) başlatır. Dönüş: pid. Hızlı; adresin hazır olmasını BEKLEMEZ."""
    pid = tutucu_pid()
    if pid:
        return pid
    (KOK / "logs").mkdir(exist_ok=True)
    cikti = open(KOK / "logs" / "tunel_servisi_cikti.log", "ab")
    try:
        pr = subprocess.Popen(sistem.ayri_grup_oneki() + [sistem.python_yolu(KOD), "-m", "olayani.tunel_servisi"], cwd=KOD,
                              stdout=cikti, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                              **sistem.yeni_oturum_ayari(), env={**os.environ, "OLAYANI_KOK": str(KOK)})
    finally:
        cikti.close()
    time.sleep(1.0)
    return tutucu_pid() or pr.pid


def tutucu_durdur(zaman_asimi=30):
    """SIGTERM → tutucu tüneli kapatır. Dönüş: bool (durdu mu)."""
    pid = tutucu_pid()
    if not pid:
        return True
    if sistem.WINDOWS:                  # nazik kapanış bayrakla; sonra gerekirse zorla
        dr.atomik_yaz(DURDUR_BAYRAGI, {"zaman": time.time()})
    elif sistem.surec_sonlandir_sonuc(pid) == "yok":
        return True
    bitis = time.time() + zaman_asimi
    while time.time() < bitis:
        if tutucu_pid() is None:
            return True
        time.sleep(0.4)
    if sistem.WINDOWS:
        sistem.surec_sonlandir(pid, zorla=True)
    return False


def tutucu_yeniden_ac():
    pid = tutucu_pid()
    if not pid:
        return False
    if not sistem.surec_yenile_sinyali(pid):          # Windows: bayrak dosyası (tutucu her saniye bakar)
        dr.atomik_yaz(YENILE_BAYRAGI, {"zaman": time.time()})
    return True


def durum_oku():
    """tunel_durum.json (sözlük) ya da None. Dosya taze değilse tutucu ölmüş olabilir → çağıran tutucu_pid() ile bakar."""
    d = dr.json_oku(DURUM_DOSYASI)
    return d if isinstance(d, dict) else None


def hazir_bekle(sn=120, dur=lambda: False):
    """Tutucunun durum dosyasında açık adres görünene kadar bekler. Dönüş: durum sözlüğü ya da None."""
    bitis = time.time() + sn
    while time.time() < bitis and not dur():
        d = durum_oku()
        if d and d.get("acik") and d.get("webhook_url") and d.get("pid") == tutucu_pid():
            return d
        time.sleep(1)
    return None


if __name__ == "__main__":
    main()
