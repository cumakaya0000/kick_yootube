"""Kick abonelik bekçisi (HEDEF E-c). Resmi API: GET/POST/DELETE /public/v1/events/subscriptions.

Kick, bir olayı 1 günden uzun işleyemezse uygulamayı aboneliklerden çıkarır → açılışta ve düzenli aralıkla (varsayılan 10 dk)
GET ile bakılır; eksik yayıncı/olay varsa POST ile yeniden eklenir, aynı yayıncıya çift abonelik varsa fazlası silinir.
Hız sınırı: yalnız GET (+ gerekirse POST); hata/429'da üstel bekleme (30 sn → en çok aralık kadar).
Durum dosyası (gizli bilgi yok): data/durum/abonelik.json  {zaman, ok, eksik[], eklenen[], silinen, hata, art_arda_hata}
"""
import logging
import time

from . import durum as dr

log = logging.getLogger("abonelik")
OLAY = "chat.message.sent"
DOSYA = dr.DURUM_KLASORU / "abonelik.json"
VARSAYILAN_ARALIK_SN = 600


class WebhookKapali(RuntimeError):
    """Kick'te geliştirici panelinde webhook kapalı (kullanıcı açmalı)."""


class Bekci:
    def __init__(self, api, olay=OLAY, aralik_sn=VARSAYILAN_ARALIK_SN, dosya=None, saat=time.time):
        self.api = api
        self.olay = olay
        self.aralik = int(aralik_sn)
        self.dosya = dosya or DOSYA
        self.saat = saat
        self.art_arda_hata = 0
        self.son = {}

    def bekleme_sn(self):
        """Bir sonraki kontrole kadar süre: sağlıklıyken aralık, hata sonrası üstel (30·2^n, en çok aralık)."""
        if not self.art_arda_hata:
            return self.aralik
        return min(self.aralik, 30 * 2 ** (self.art_arda_hata - 1))

    def _yaz(self, **alan):
        self.son = {"zaman": self.saat(), "olay": self.olay, "aralik_sn": self.aralik, **alan}
        try:
            dr.atomik_yaz(self.dosya, self.son)
        except OSError as e:
            log.warning("abonelik durumu yazılamadı: %s", e)

    def kontrol(self, id_slug):
        """id_slug: {broadcaster_user_id(str): slug} — izlenmesi gereken yayıncılar. Dönüş: sonuç sözlüğü (ok, eksik, eklenen, silinen).
        Ağ hatasında istisna FIRLATMAZ (art_arda_hata artar, ok=False). WebhookKapali fırlatır (kullanıcıya özel mesaj için)."""
        eksik, eklenen, silinen = [], [], 0
        try:
            mevcut = {}
            for a in self.api.abonelikler():
                bid = str(a.get("broadcaster_user_id"))
                if a.get("event") == self.olay and bid in id_slug:
                    mevcut.setdefault(bid, []).append(a["id"])
            fazla = [i for idler in mevcut.values() for i in idler[1:]]
            if fazla:
                self.api.abonelik_sil(fazla)
                silinen = len(fazla)
                log.info("çift abonelik silindi: %d", silinen)
            eksik = [slug for bid, slug in id_slug.items() if bid not in mevcut]
            for bid, slug in id_slug.items():
                if bid in mevcut:
                    continue
                try:
                    self.api.abone_ol(int(bid), (self.olay,))
                except RuntimeError as e:
                    if "webhook not enabled" in str(e).lower():
                        self._yaz(ok=False, eksik=eksik, eklenen=eklenen, silinen=silinen, hata="webhook_kapali",
                                  art_arda_hata=self.art_arda_hata)
                        raise WebhookKapali(str(e)) from e
                    raise
                eklenen.append(slug)
                log.info("abonelik eklendi (eksikti): %s", slug)
        except WebhookKapali:
            raise
        except Exception as e:      # noqa  (ağ, 429, 5xx)
            self.art_arda_hata += 1
            self._yaz(ok=False, eksik=eksik, eklenen=eklenen, silinen=silinen, hata=str(e)[:200],
                      art_arda_hata=self.art_arda_hata)
            log.warning("abonelik kontrolü yapılamadı (%d. kez, %d sn sonra tekrar): %s", self.art_arda_hata,
                        self.bekleme_sn(), e)
            return dict(self.son)
        self.art_arda_hata = 0
        self._yaz(ok=True, eksik=[s for s in eksik if s not in eklenen], eklenen=eklenen, silinen=silinen, hata=None,
                  art_arda_hata=0)
        return dict(self.son)


def durum_oku():
    """data/durum/abonelik.json ya da None."""
    d = dr.json_oku(DOSYA)
    return d if isinstance(d, dict) else None
