"""Geçmiş yayınlar + sihirbaz için servis çağrıları (frontend-1). Hepsi BLOKLAYICIDIR: arayüz `arka_plan(...)` ile iş parçacığında çağırır.
hizmet(depo) -> Gercek (olayani.gecmis.api) | Taklit (bellekte sahte veri; diske/ağa dokunmaz; depo.taklit ise).
Eksik backend işi: kayıt kalitesi yazma için genel bir fonksiyon yok (kayit_kalite_yaz içeride ortak.ayar_kaydet'e düşer)."""
import hashlib
import os
import time
from pathlib import Path


# ------------------------------------------------------------------ yardımcılar
def kucuk_resim_yolu(url):
    """VOD küçük resmini önbelleğe indirir (<=300 KB, proxy ayarına uyar). Hata -> None. Bloklar: iş parçacığında çağır."""
    if not url or not str(url).startswith("https://"): return None
    try:
        from olayani import sistem
        kok = Path(sistem.onbellek_klasoru()) / "gecmis_kucuk"; kok.mkdir(parents=True, exist_ok=True)
        yol = kok / (hashlib.md5(url.encode()).hexdigest() + ".img")
        if yol.exists() and yol.stat().st_size > 0: return str(yol)
        import requests
        px = None
        try:
            from olayani import ag
            a = ag.proxy_adresi()
            px = {"http": a, "https": a} if a else None
        except Exception: pass
        r = requests.get(url, timeout=12, proxies=px, headers={"User-Agent": "Mozilla/5.0"}, stream=True)
        r.raise_for_status(); veri = r.raw.read(300_000 + 1, decode_content=True)
        if not veri or len(veri) > 300_000: return None
        yol.write_bytes(veri); return str(yol)
    except Exception:
        return None


def vod_suresi(sn):
    sn = int(sn or 0); s, d = sn // 3600, (sn % 3600) // 60
    return f"{s} sa {d:02d} dk" if s else f"{d} dk"


_AYLAR = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
def vod_tarihi(ts):
    t = time.localtime(ts or 0); return f"{t.tm_mday} {_AYLAR[t.tm_mon - 1]} {t.tm_year}"


def tahmini_bayt(sure_sn, kalite="en_yuksek"):
    """Kabaca: 1080p60 ≈ 6 Mbit/sn. Yalnız uyarı için tahmin."""
    mbit = {"en_yuksek": 6.0, "1080": 6.0, "720": 3.0, "480": 1.5, "360": 0.8}.get(kalite, 6.0)
    return int(sure_sn * mbit * 1e6 / 8)


def boyut_metni(b):
    b = float(b or 0)
    if b >= 1e9: return f"{b / 1e9:.1f} GB".replace(".", ",")
    return f"{max(1, int(round(b / 1e6)))} MB"


# ------------------------------------------------------------------ gerçek
class Gercek:
    taklit = False

    def _api(self):
        from olayani.gecmis import api
        return api

    def liste(self, yayinci, taze=False): return self._api().liste_getir(yayinci, taze)
    def indir_ekle(self, yayinci, uuid, bas=None, bit=None): return self._api().indir_ekle(yayinci, uuid, bas, bit)
    def indir_iptal(self, is_id): return self._api().indir_iptal(is_id)
    def indir_liste(self): return self._api().indir_liste()
    def indir_surdur(self): return self._api().indir_sirayi_surdur()
    def tarama_durum(self):
        """Durum + dosyadaki (süreçler arası) elle durdurma isteği: elle durdurulduysa ve boşta tarama açıksa 'duraklatildi' gösterilir."""
        d = dict(self._api().tarama_durum() or {})
        try:
            if self._api().bosta_ayar().get("elle_duraklat") and d.get("durum") not in ("kapali", None, ""): d["durum"] = "duraklatildi"
        except Exception: pass
        return d
    def taranan(self):
        try:
            from olayani.gecmis import tarama
            return tarama.taranan()
        except Exception: return {}
    def bosta_ayar(self, **alan): return self._api().bosta_ayar(**alan)
    def bosta_ac(self, acik):
        a = self._api(); a.bosta_ayar(bosta_acik=bool(acik))
        if acik: a.bosta_baslat()
        else: a.bosta_durdur()
        return a.bosta_ayar()
    def tarama_simdi(self): return self._api().tarama_simdi()
    def kayit_ayar(self, yayinci, acik): return self._api().kayit_ayar(yayinci, acik)
    def kayit_durum(self): return self._api().kayit_durum()
    def kayit_ayarlari(self):
        try:
            from olayani.kayit import motor
            return motor.ayar()
        except Exception: return {"yayincilar": {}, "kalite": "en_yuksek", "min_bos_gb": 5}
    def kayit_kalite_yaz(self, kalite):
        r = self._api().kayit_kalite(str(kalite))
        if not r.get("ok"): raise ValueError(r.get("neden") or "Kalite kaydedilemedi.")
        return True
    def kurtar(self): return self._api().kurtar()
    def disk_bos_gb(self):
        import shutil
        try:
            from olayani.kick_api import KOK
            return shutil.disk_usage(KOK).free / 1e9
        except Exception: return None


# ------------------------------------------------------------------ taklit (bellekte)
class Taklit:
    """Ağsız, diske yazmayan örnek veri. Arayüz denemeleri/ekran görüntüleri için."""
    taklit = True

    def __init__(self):
        self._t0 = time.time(); self._isler = []; self._n = 0; self._bosta = False; self._elle = False
        self._ayar = {"bosta_acik": False, "gunluk_mb": 3000, "tarama_gun": 3, "en_iyi_an": 5, "aday_sayisi": 8, "saatlik_indirme": 20, "elle_duraklat": False}
        self._kayit = {"burakoyunda": True}; self._kalite = "en_yuksek"

    def liste(self, yayinci, taze=False):
        gun = 86400; simdi = time.time()
        k = [{"uuid": f"{yayinci[:4]}-vod-{i}", "yayinci": yayinci, "baslik": b, "baslangic": simdi - d * gun, "baslangic_iso": "", "sure": s, "kucuk_resim": "",
              "izlenme": iz, "canli": c and yayinci in ("rraenee", "burakoyunda"), "url": "", "master_url": "", "kaynak": "taklit"}
             for i, (b, d, s, iz, c) in enumerate([("GECE YAYINI | Korku oyunu maratonu #3", 0.2, 3600 * 3 + 720, 1840, True),
                                                   ("Yeni haritada ilk gün, bakalım ne olacak?! Sohbet ve eğlence", 1.1, 3600 * 3 + 720, 5200, False),
                                                   ("Abonelere özel soru cevap + oyun", 2.3, 3600 + 300, 3100, False),
                                                   ("Resident Evil 4 final bölümü, sonunda bitirdik", 3.6, 3600 * 5 + 40, 9800, False),
                                                   ("Just Chatting: bu hafta ne oldu?", 5.2, 3600 * 2 + 1500, 2300, False)])]
        return {"yayinci": yayinci, "kayitlar": k, "zaman": simdi, "onbellekten": False, "hata": None}

    def indir_ekle(self, yayinci, uuid, bas=None, bit=None):
        self._n += 1; j = {"id": f"t{self._n}", "yayinci": yayinci, "uuid": uuid, "baslik": "Yayın kaydı", "bas_sn": bas, "bit_sn": bit, "durum": "kuyrukta", "neden": "",
                           "yuzde": 0, "bayt": 0, "hiz_bps": 0, "kalite": "1080p60", "hata": "", "deneme": 0, "hedef": "", "_t": time.time()}
        self._isler.append(j); return dict(j)

    def indir_iptal(self, is_id):
        for j in self._isler:
            if j["id"] == is_id: j["durum"] = "iptal"; return True
        return False

    def indir_liste(self):
        simdi = time.time(); cikti = []
        for j in self._isler:
            if j["durum"] in ("kuyrukta", "iniyor"):
                gecen = simdi - j["_t"]
                if gecen > 1:
                    j["yuzde"] = min(100, int(gecen * 6)); j["durum"] = "hazir" if j["yuzde"] >= 100 else "iniyor"; j["hiz_bps"] = 1_100_000; j["bayt"] = int(j["yuzde"] * 4e6)
            cikti.append({k: v for k, v in j.items() if not k.startswith("_")})
        if not self._isler:                              # ilk görünüm için örnek kuyruk
            return [{"id": "t0", "yayinci": "burakoyunda", "uuid": "01a1f05a-6778-7797", "baslik": "Burak Oyunda · 2:49:15–2:49:23", "bas_sn": 10155, "bit_sn": 10163, "durum": "iniyor",
                     "neden": "", "yuzde": 42, "bayt": 6_000_000, "hiz_bps": 1_050_000, "kalite": "1080p60", "hata": "", "deneme": 0, "hedef": ""},
                    {"id": "t00", "yayinci": "elraenn", "uuid": "x1", "baslik": "Yayın kaydı", "bas_sn": None, "bit_sn": None, "durum": "kuyrukta", "neden": "kesit_oncelik",
                     "yuzde": 0, "bayt": 0, "hiz_bps": 0, "kalite": "", "hata": "", "deneme": 0, "hedef": ""}]
        return cikti

    def indir_surdur(self): return True

    def tarama_durum(self):
        gecen = int(time.time() - self._t0)
        durum = "kapali" if not self._ayar["bosta_acik"] else ("duraklatildi" if self._elle else "taraniyor")
        d = {"durum": durum, "neden": "", "mesaj": "", "yayinci": "burakoyunda", "vod": "bura-vod-3", "baslik": "Resident Evil 4 final bölümü", "parca": 3 + gecen % 9, "toplam_parca": 12,
             "asama": "ses", "veri": {"gun": time.strftime("%Y-%m-%d"), "tarama_mb": 120, "indirme_mb": 80, "kayit_mb": 0, "sinir_mb": self._ayar["gunluk_mb"]}, "taranan_vod": 2,
             "kibar": {"ardisik_engel": 0, "engel_bitis": 0, "duraklatildi": False, "saatlik_kullanim": 3, "saatlik_sinir": 20}, "calisiyor": self._ayar["bosta_acik"], "son_ozet": []}
        return d

    def taranan(self): return {"bura-vod-2": {"yayinci": "burakoyunda", "zaman": time.time(), "baslik": "Yeni haritada", "olay_sayisi": 3}}
    def bosta_ayar(self, **alan):
        if "elle_duraklat" in alan: self._elle = bool(alan["elle_duraklat"])
        self._ayar.update({k: v for k, v in alan.items() if k in self._ayar}); return dict(self._ayar)
    def bosta_ac(self, acik): self._ayar["bosta_acik"] = bool(acik); return dict(self._ayar)
    def tarama_simdi(self): return True
    def kayit_ayar(self, yayinci, acik): self._kayit[yayinci] = bool(acik); return {"ok": True, "yayincilar": dict(self._kayit)}
    def kayit_durum(self):
        return {"burakoyunda": {"durum": "kaydediyor", "klasor": "", "calisiyor": True, "parcalar": [], "toplam_bayt": 2_300_000_000, "toplam_sure": 3840, "denemeler": [], "hata": ""}}
    def kayit_ayarlari(self): return {"yayincilar": dict(self._kayit), "kalite": self._kalite, "min_bos_gb": 5}
    def kayit_kalite_yaz(self, kalite): self._kalite = kalite; return True
    def kurtar(self): return []
    def disk_bos_gb(self): return 182.0


_ornek = {}
def hizmet(depo=None):
    """depo.taklit ise Taklit (bellekte, süreç boyunca tek örnek), değilse Gercek."""
    if depo is not None and getattr(depo, "taklit", False):
        if "t" not in _ornek: _ornek["t"] = Taklit()
        return _ornek["t"]
    if "g" not in _ornek: _ornek["g"] = Gercek()
    return _ornek["g"]


# ------------------------------------------------------------------ sihirbaz çağrıları (hepsi bloklar)
def anahtar_var_mi():
    """Kick anahtarları (ortam / anahtar deposu / .env) var mı? Değerler asla loga/ekrana yazılmaz."""
    try:
        from olayani import sistem
        a, b = sistem.kick_kimligi(); return bool(a and b)
    except Exception: return False


def kick_anahtari_kaydet(client_id, client_secret):
    from olayani import sistem
    sistem.gizli_yaz("KICK_CLIENT_ID", client_id.strip()); sistem.gizli_yaz("KICK_CLIENT_SECRET", client_secret.strip())
    return sistem.anahtar_deposu_adi()


def kick_anahtari_dogrula(client_id=None, client_secret=None):
    """Servisin kick_anahtar_dogrula'sını çağırır (ağ). -> (ok, mesaj)."""
    try:
        from olayani import servis, sistem
        if not (client_id and client_secret): client_id, client_secret = sistem.kick_kimligi()
        if not (client_id and client_secret): return False, "Anahtar bulunamadı."
        r = servis.kick_anahtar_dogrula(client_id, client_secret)
        if r.get("ok"): return True, "Anahtarlar çalışıyor"
        return False, r.get("neden") or "Kick bu anahtarı kabul etmedi."
    except Exception:
        return False, "Anahtar doğrulanamadı. İnternetini kontrol edip tekrar dene."


def env_bul():
    """Proje/veri klasöründeki .env yolu ve içindeki Kick anahtar sayısı -> (yol|None, sayi)."""
    try:
        from olayani import sistem
        yol = Path(sistem.ayar_klasoru()) / ".env"
        if not yol.exists(): return None, 0
        env = sistem._env_oku(yol)
        return str(yol), sum(1 for a in sistem.KICK_ANAHTARLARI if env.get(a))
    except Exception: return None, 0


def env_al():
    from olayani import sistem
    return sistem.env_den_keyringe_tasi()


def ngrok_kaydet(anahtar):
    from olayani import servis
    return servis.ngrok_anahtari_kaydet(anahtar.strip())


def sabit_adres_kur(anahtar):
    from olayani import servis
    return servis.sabit_adres_kur(anahtar.strip())


def baglanti_durumu():
    from olayani import servis
    return servis.baglanti_durumu()


def tunel_yeniden_ac():
    from olayani import servis
    return servis.tunel_yeniden_ac()


def youtube_durum():
    from olayani.youtube import kimlik
    return kimlik.durum()


def youtube_gizli_kaydet(yol):
    from olayani.youtube import kimlik
    return kimlik.istemci_gizli_kaydet(yol)


def youtube_baglan_baslat():
    from olayani.youtube import kimlik
    return kimlik.baglan_arka_planda()


def youtube_baglan_isi():
    from olayani.youtube import kimlik
    return kimlik.baglan_isi()


def modeller_durum():
    """-> {'whisper': (bool, bayt), 'gemma': ..., 'gemma_gorsel': ..., 'dizin': str}; boyutlar KAYNAKLAR'dan okunur."""
    from olayani.analiz import modeller as M
    d = M.durum()
    def boyut(ad): return sum((b or 0) for _u, _h, b, _s in M.KAYNAKLAR.get(ad, []))
    return {a: (bool(d.get(a)), boyut(a)) for a in ("whisper", "gemma", "gemma_gorsel")} | {"dizin": d.get("dizin", "")}


def modelleri_indir(log=lambda m: None):
    from olayani.analiz import modeller as M
    return M.hepsini_kur(log=log)


def sihirbaz_veri_klasoru():
    from olayani import sistem
    v = Path(sistem.veri_klasoru())
    if not (v / "data").is_dir():
        return v                                  # kurulu sürüm: veri klasörünün kendisi
    yeni = v / "data" / "arayuz"                  # geliştirici modu: proje köküne değil data/arayuz/ altına
    try:
        yeni.mkdir(parents=True, exist_ok=True)
        for ad in ("sihirbaz_tamam", "sihirbaz_adim"):        # eski konumdaki bayrak varsa taşı (sihirbaz yeniden açılmasın)
            eski = v / ad
            if eski.is_file():
                if not (yeni / ad).exists(): eski.replace(yeni / ad)
                else: eski.unlink(missing_ok=True)
    except OSError:
        return v
    return yeni
