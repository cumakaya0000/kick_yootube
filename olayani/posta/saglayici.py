"""Tünel sağlayıcısı olarak posta kutusu (tunel_servisi.Tutucu kullanır). Adres sabittir; ağ/proxy değişince yalnız bağlantı yenilenir."""
import time

import requests

from .. import sistem
from ..tunel_saglayici import YOL, PORT, Saglayici
from . import istemci, kur


class PostaKutusu(Saglayici):
    ad = "posta"
    sabit = True

    def __init__(self, port=PORT):
        self.port = port
        self.ist = None
        self.adres = None
        self.proxy_url = None
        self._kopuk_bas = None

    def ac(self):
        a, gizli = kur.ayar(), sistem.gizli_oku(kur.GIZLI_ADI)
        if not a or not gizli:
            raise RuntimeError("Sabit adres kurulu değil.")
        self.kapat()
        self.adres = a["adres"]
        self.ist = istemci.Istemci(self.adres, gizli, f"http://127.0.0.1:{self.port}", proxy_fn=self._proxy)
        self.ist.baslat()
        son = time.time() + 30
        while time.time() < son and not self.ist.bagli:
            time.sleep(0.2)
        # bağlanamasa da adres geçerlidir: kutu mesajları bekletir, istemci arkada denemeyi sürdürür
        return self.adres, False

    def _proxy(self):
        from .. import ag
        self.proxy_url = ag.proxy_adresi()
        return self.proxy_url

    def kapat(self):
        if self.ist:
            self.ist.kapat()
            self.ist = None

    def calisiyor_mu(self):
        return bool(self.ist and self.ist.calisiyor_mu())

    def saglik(self):
        if not (self.ist and self.ist.bagli):
            self._kopuk_bas = self._kopuk_bas or time.time()
            if self.ist and self.ist.kota and self.ist.calisiyor_mu():
                return "kota"          # yeniden açmak işe yaramaz; hak yenilenince istemci kendisi bağlanır
            return "bozuk" if time.time() - self._kopuk_bas > 180 else "tunel_var"
        self._kopuk_bas = None
        try:
            s = requests.Session()
            s.trust_env = False
            r = s.get(f"http://127.0.0.1:{self.port}{YOL}", timeout=5)
            return "alici_var" if r.status_code == 200 and r.text == "ok" else "tunel_var"
        except requests.RequestException:
            return "tunel_var"

    def proxy_calisiyor_mu(self):
        return True

    def proxy_ile_yeniden_ac(self, yeni_proxy):
        if self.ist:
            self.ist.yeniden_baglan()      # istemci yeni proxy'yi kendisi seçer; arada gelenler kutuda bekler
        return self.adres, False, True
