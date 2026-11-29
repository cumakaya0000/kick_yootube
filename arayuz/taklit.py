"""SADECE GELİŞTİRME İÇİN: servis API'sine (olayani/servis.py) uygun taklit veri sağlayıcısı.
Gerçek servis dataclass'larını döner, böylece arayüz farkı görmez. Etkinleştirme: OLAYANI_TAKLIT=1 ya da `uygulama.py --taklit`.
Hiçbir şeye (dosya, ağ, süreç, tünel) dokunmaz."""
import random
import time
from olayani import servis as S
from olayani import chat as C

_T0 = time.time()
ADLAR = ["elraenn", "rraenee", "pintipanda", "burakoyunda"]
_NICK = ["kerem_34", "ayse.k", "xX_gamer_Xx", "mehmet61", "zeynep_tr", "oha_adam", "KralBurak", "sjsjsj", "deniz90", "tuna_k", "bi_izleyici", "ahmet.s"]
_RENK = ["#FF6B6B", "#4DA3FF", "#53FC18", "#FFD166", "#C77DFF", "#FF9F43", "#2EC4B6", "#E8264F", None]
_MSJ = ["oha", "ohaaaa", "sjsjsjsj", "KEKW", "yok artık", "hahahaha", "Pog", "dur dur ne oldu", "abi inanamıyorum", "😂😂😂", "gg", "LUL", "ne yaptın sen", "BAYILDIM", "asdasdasd", "efsane", "geri sar geri sar", "hocam selam", "@rraenee bak buraya"]
_BASLIK = {"elraenn": ("Çevrimdışı", "Just Chatting"), "rraenee": ("Yeni haritada ilk gün, bakalım ne olacak?! Sohbet ve eğlence", "Valorant"),
           "pintipanda": ("", ""), "burakoyunda": ("GECE YAYINI | Korku oyunu maratonu #3", "Resident Evil 4")}

def _kume(ad, n, ort):
    r = random.Random(hash(ad) & 0xffff)
    return [max(0, int(ort * (0.6 + 0.8 * r.random()) + (ort * 2.5 if i in (n - 7, n - 8) and ort > 50 else 0))) for i in range(n)]

class TaklitServis:
    ServisHatasi = S.ServisHatasi
    AgHatasi = S.AgHatasi
    AyarHatasi = S.AyarHatasi
    DinleyiciHatasi = S.DinleyiciHatasi
    taklit = True

    def __init__(self):
        self._calisiyor = True; self._pid = 4242; self._bas = time.time() - 3 * 3600 - 700
        self._chat_n = 0

    # ---- kimlik
    def bugun(self): return time.strftime("%Y-%m-%d")
    def gunleri_listele(self): return [self.bugun(), time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))]
    def ayarlari_oku(self): return S.Ayarlar(yayincilar=list(ADLAR), proxy_kullan=True, proxy="http://proxy.example:1080", tespit={}, dinleyici={})

    # ---- durum
    def _yd(self, ad):
        canli = ad in ("rraenee", "burakoyunda")
        ort = {"rraenee": 142, "burakoyunda": 12}.get(ad, 0)
        d = S.YayinciDurumu(ad=ad, canli=canli)
        if canli:
            d.yayin_baslangic = time.time() - 3900; d.yayin_sn = 3900; d.dinleme_baslangic = self._bas; d.dinlenen_sn = int(time.time() - self._bas)
            d.mesaj_dk_son60 = _kume(ad, 60, ort); d.mesaj_10sn_son10dk = _kume(ad, 60, ort / 6)
            d.son_dk_mesaj = d.mesaj_dk_son60[-1]; d.normal_hiz = ort / 60 * 0.8; d.son_mesaj_zamani = time.time() - 2
            d.bugun_an_sayisi = 3 if ad == "rraenee" else 0
        return d

    def durum_oku(self, eski_sn=20):
        yds = [self._yd(a) for a in ADLAR]
        sayac = S.Sayac(gecerli=12480, tekrar=3, imza_hatasi=0, kayip=12, klip=2, mesaj_bugun=12480, olay=9)
        tun = S.TunelDurumu(calisiyor=True, durum="calisiyor", mesaj="Tünel açık.", pid=4300, webhook_url="https://abc-def-ghi.trycloudflare.com/kick/webhook",
                            acik=True, son_saglik=S.SaglikTesti(time.time() - 120, True), alici_hazir=True, kayip_bugun=12)
        ad = S.AdresDurumu(mevcut=tun.webhook_url, onayli=tun.webhook_url, degisti=False, onaylandi_mi=True)
        return S.DinleyiciDurumu(calisiyor=self._calisiyor, yanit_veriyor=True, durum="calisiyor" if self._calisiyor else "kapali",
                                 mesaj="Dinleyici çalışıyor." if self._calisiyor else "Dinleyici kapalı.", pid=self._pid if self._calisiyor else None,
                                 adim="dinleme", baslangic_zamani=self._bas, webhook_url=tun.webhook_url, tunel_durumu="calisiyor", tunel_acik=True,
                                 son_saglik=tun.son_saglik, ag_durumu="proxy", sayac=sayac, yayincilar=yds if self._calisiyor else [], tunel=tun, adres=ad)

    def istatistik_oku(self):
        now = time.time(); gb = time.mktime(time.strptime(self.bugun(), "%Y-%m-%d")); yl = []
        for a in ADLAR:
            canli = a in ("rraenee", "burakoyunda")
            ort = {"rraenee": 142, "burakoyunda": 12, "elraenn": 20}.get(a, 0)
            n10 = max(1, int((now - gb) // 600)); bugun = _kume(a, n10, ort * 10) if ort else [0] * n10
            h_ = time.localtime().tm_hour; sa = [int(ort * 600 * (0.4 + 0.6 * ((h * 7) % 5) / 5)) if (ort and h <= h_) else 0 for h in range(24)]
            if ort and a == "elraenn": bugun = [max(v, 100) for v in bugun]
            son = (S.SonAn(6, self.bugun(), "12:41:07", 4.2, 720, now - 720) if a == "rraenee" else (S.SonAn(2, self.bugun(), "09:10:44", 3.5, 3 * 3600, now - 3 * 3600) if a == "elraenn" else None))
            b, k = _BASLIK[a]
            yl.append(S.YayinciOzet(ad=a, canli=canli, baslik=b, kategori=k, izleyici=12400 if a == "rraenee" else (870 if canli else 0), izleyici_tepe=13000,
                kucuk_resim_url="", kucuk_resim=None, avatar_url="", yayin_baslangic=now - 3900 if canli else None, yayin_sn=3900 if canli else 0,
                son_yayin_bitis=0 if canli else (now - 3 * 3600 if ort else 0), son_yayin_sure_sn=0 if canli else (7800 if ort else 0),
                bugun_mesaj=sum(sa) if not canli else sum(bugun), bugun_an_sayisi=5 if a == "elraenn" else (3 if a == "rraenee" else 0), son_an=son,
                hiz_30dk=_kume(a, 60, ort / 2) if canli else [0] * 60, hiz_2sa=_kume(a, 60, ort * 2) if canli else [0] * 60, hiz_bugun=bugun,
                hiz_bugun_baslangic=gb, hiz_bugun_saatlik=sa, yayin_araliklari=[[now - 7200, now]] if canli else [], kick_dogrulandi=a != "pintipanda",
                son_mesaj_zamani=(now - 2 if canli else (now - 3 * 3600 if ort else 0)), son_mesaj_sn_once=2.0 if canli else 3 * 3600.0, sessiz_sn=0,
                son_dk_mesaj=ort))
        g = S.GenelIstatistik(mesaj_bugun_disk=sum(y.bugun_mesaj for y in yl), mesaj_dun=9800, mesaj_dun_ayni_saate_kadar=9000, bugun_an_sayisi=8, kayip_bugun=12, kayip_orani=0.0008,
                              dakika_toplam_mesaj=sum(y.son_dk_mesaj for y in yl), hesaplandi=now)
        return S.Istatistik(genel=g, yayincilar=yl)

    def yayin_bilgisi_oku(self):
        o = {}
        for a in ADLAR:
            b, k = _BASLIK[a]; canli = a in ("rraenee", "burakoyunda")
            o[a] = S.YayinBilgisi(ad=a, canli=canli, baslik=b, kategori=k, izleyici=12400 if a == "rraenee" else (870 if canli else 0),
                                  yayin_baslangic=time.time() - 3900 if canli else None, yayin_sn=3900 if canli else None, thumbnail_yol=None, thumbnail_url="")
        return o
    def yayin_bilgisi_yenile(self, en_az_aralik_sn=20): return self.yayin_bilgisi_oku()

    def _olay(self, no, yay, saat, puan, ago, etiket=None):
        return S.Olay(no=no, tarih=self.bugun(), yayinci=yay, saat=saat, puan=puan, vod_zamani="1:12:05", vod_sn=4325,
                      en_cok_yazilanlar=[S.EnCok("oha", 142), S.EnCok("sjsjsj", 61)], klip_sayisi=0, klip_linkleri=[], klasor_yolu="/tmp/yok",
                      etiket=etiket, sebep="", tur="hiz", pencere_mesaj=900, kesit_var=False, an=time.time() - ago, olay_id=f"{self.bugun()}-{no}")
    def olaylari_getir(self, gun=None, yayinci=None):
        l = [self._olay(6, "rraenee", "12:41:07", 4.2, 720), self._olay(5, "elraenn", "11:02:10", 3.1, 3600, "gercek"),
             self._olay(4, "rraenee", "10:20:00", 5.5, 7000), self._olay(3, "burakoyunda", "09:40:00", 3.3, 9000, "sahte"),
             self._olay(2, "elraenn", "09:10:44", 3.5, 3 * 3600), self._olay(1, "rraenee", "08:30:00", 12.0, 11000, "gercek")]
        return [o for o in l if not yayinci or o.yayinci == yayinci]
    def bildirim_akisi(self, son=50): return []
    def olay_akisi_oku(self, konum=0): return [], konum

    # ---- chat
    def _mesaj(self, ad, t):
        self._chat_n += 1; m = random.choice(_MSJ)
        parcalar = []
        for w in m.split(" "):
            if w in ("KEKW", "Pog", "LUL"): parcalar.append(C.Parca(tur="emote", metin=w, emote_id="1", ad=w))
            else: parcalar.append(C.Parca(tur="metin", metin=w + " "))
        roz = random.choice([[], [], [C.Rozet("subscriber", "Abone")], [C.Rozet("moderator", "Moderatör")], [C.Rozet("vip", "VIP"), C.Rozet("subscriber", "Abone")], [C.Rozet("broadcaster", "Yayıncı")]])
        return C.ChatMesaj(zaman=t, saat=time.strftime("%H:%M:%S", time.localtime(t)), mesaj_id=f"{ad}{self._chat_n}", nick=random.choice(_NICK),
                           renk=random.choice(_RENK), rozetler=roz, icerik=m, parcalar=parcalar)
    def chat_akisi(self, yayinci, son=300):
        t = time.time() - son * 1.5
        return C.ChatSayfa(mesajlar=[self._mesaj(yayinci, t + i * 1.5) for i in range(son)] if yayinci != "pintipanda" else [], imlec=str(time.time()))
    def chat_yeni(self, yayinci, imlec, en_fazla=2000):
        if yayinci not in ("rraenee", "burakoyunda"): return C.ChatSayfa(mesajlar=[], imlec=imlec)
        n = random.randint(1, 6) if yayinci == "rraenee" else random.randint(0, 1)
        return C.ChatSayfa(mesajlar=[self._mesaj(yayinci, time.time()) for _ in range(n)], imlec=str(time.time()))

    # ---- eylemler (sadece durumu çevirir)
    def baslat(self, *a, **k): time.sleep(.2); self._calisiyor = True; self._bas = time.time(); return self._pid
    def durdur(self, zaman_asimi=60): time.sleep(.2); self._calisiyor = False; return S.DurdurSonucu(True, self._pid, 1.0, "Dinleyici durdu.")
    def zorla_durdur(self): self._calisiyor = False; return True
    def yeniden_dene(self, *a, **k): self._calisiyor = True; return self._pid
    def tunel_durum(self): return self.durum_oku().tunel
    def tunel_yeniden_ac(self): return None
    def adres_durumu(self): return self.durum_oku().adres
    def adres_onaylandi(self, adres=None): return self.durum_oku().adres
    def adres_kontrol(self): return S.AdresTesti(True, 180, "https://abc-def-ghi.trycloudflare.com/kick/webhook", None, 2)
    def ag_testi(self): return S.AgTesti(True, 175, "proxy")
    def kick_url(self, y): return f"https://kick.com/{y}"
    def klasoru_ac(self, y): return None
