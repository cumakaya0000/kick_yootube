"""Boşta mod (B7): HİÇBİR yayıncı canlı değilken taranmamış geçmiş yayınları otomatik tarar; biri canlı başlayınca (ya da kesit motoru /
kullanıcı indirmesi çalışınca) HEMEN durur ve canlı bitince/iş bitince kaldığı yerden sürer. Günlük veri sınırı dolunca ertesi güne bırakır.
Süreç olarak: python -m olayani.gecmis.bosta   (ya da api.bosta_baslat() ile iş parçacığı)."""
import logging
import threading
import time

from . import indir, ortak, tarama

log = logging.getLogger("olayani.gecmis.bosta")


class Bosta:
    def __init__(self, canli_fn=None):
        self.dur = threading.Event()
        self.t = None
        self._elle = False
        self._elle_z = 0.0
        self.canli_fn = canli_fn or self._canli_gercek
        self._onbellek = (0.0, False)

    @property
    def elle_duraklat(self):
        """Kalıcı istek dosyasından (1 sn önbellek): arayüz süreci yazar, bu süreç okur."""
        if time.time() - self._elle_z > 1:
            self._elle = ortak.bosta_istek_oku()["elle_duraklat"]
            self._elle_z = time.time()
        return self._elle

    @elle_duraklat.setter
    def elle_duraklat(self, v):
        ortak.bosta_istek_yaz(v)
        self._elle, self._elle_z = bool(v), time.time()

    @staticmethod
    def _canli_gercek():
        from ..kesit import ortak as ko
        return [s for s in ortak.ayar()["yayincilar"] if ko.yayin_canli(s)]

    def canli_yayincilar(self):
        return list(self.canli_fn())

    def iptal_mi(self):
        """Segment döngüsünde sık çağrılır: sonuç 3 sn önbelleklenir."""
        if self.dur.is_set() or self.elle_duraklat:
            return True
        z, v = self._onbellek
        if time.time() - z > 3:
            v = bool(self.canli_yayincilar()) or indir.bekleyen_var() or ortak.kesit_motoru_indiriyor()
            self._onbellek = (time.time(), v)
        return v

    def neden_bekliyor(self):
        if self.elle_duraklat:
            return "elle"
        if self.canli_yayincilar():
            return "canli"
        if indir.bekleyen_var():
            return "indirme"
        if ortak.kesit_motoru_indiriyor():
            return "kesit_oncelik"
        if ortak.tarama_limit_doldu():
            return "limit"
        k = ortak.Kibar()
        if k.duraklatildi or time.time() < k.bitis:
            return "engel"
        return ""

    def baslat(self):
        if self.t and self.t.is_alive():
            return
        self.dur.clear()
        self.t = threading.Thread(target=self.dongu, daemon=True, name="gecmis-bosta")
        self.t.start()

    def durdur(self, bekle=10):
        self.dur.set()
        if self.t:
            self.t.join(bekle)

    def dongu(self):
        bos_bekle = 0.0
        while not self.dur.is_set():
            a = ortak.ayar()
            if not a["bosta_acik"]:
                tarama.durum_yaz(durum="kapali", mesaj="Boşta tarama kapalı.")
                self.dur.wait(30)
                continue
            neden = self.neden_bekliyor()
            if neden:
                tarama.durum_yaz(durum={"canli": "duraklatildi_canli", "limit": "limit", "engel": "bekliyor_engel"}.get(neden, "duraklatildi"),
                                 neden=neden, mesaj={"canli": "Bir yayıncı canlı; tarama durdu.", "limit": "Günlük tarama sınırı doldu; yarın sürer.",
                                                     "elle": "Tarama elle duraklatıldı.", "indirme": "İndirme önce.",
                                                     "kesit_oncelik": "Kesit indirme önce.", "engel": "Kick engel verdi; bekleniyor."}[neden])
                self.dur.wait(a["canli_kontrol_sn"] if neden != "limit" else 600)
                continue
            if time.time() < bos_bekle:
                self.dur.wait(20)
                continue
            try:
                sonuc = tarama.tara(self.iptal_mi)
            except Exception:
                log.exception("tarama döngüsü hatası")
                sonuc = []
            if not any(s.get("vod") for s in sonuc) and not self.iptal_mi():
                bos_bekle = time.time() + 900       # taranacak bir şey yok: 15 dk sonra yeniden bak
                tarama.durum_yaz(durum="bosta", mesaj="Taranacak yeni geçmiş yayın yok.")


def main():
    import signal
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    b = Bosta()
    signal.signal(signal.SIGTERM, lambda *_: b.dur.set())
    signal.signal(signal.SIGINT, lambda *_: b.dur.set())
    b.baslat()
    b.dur.wait()
    b.durdur(30)


if __name__ == "__main__":
    main()
