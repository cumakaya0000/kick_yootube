"""Dinleyici açıkken bilgisayarın BOŞTA olduğu için uykuya dalmasını engeller (1 Aralık'ta yayınlar bu yüzden kaçtı).

- Yalnız boşta uyku (idle) engellenir: kullanıcı kendisi uyutursa / kapağı kapatırsa / güç düğmesine basarsa ENGELLENMEZ.
- KDE'nin otomatik uyutmasını logind kilidi değil KDE'nin kendi PolicyAgent'ı (kde-inhibit --power) durdurur (doğrulandı:
  HasInhibition(InterruptSession)=true); genel Linux için `systemd-inhibit --what=idle --mode=block` da eklenir.
- Her yardımcı süreç `tail --pid=<dinleyici pid> -f /dev/null` çalıştırır: dinleyici nasıl ölürse ölsün (SIGKILL dahil)
  en geç ~1 sn içinde kilit kendiliğinden bırakılır. sudo gerekmez; araç yoksa sessizce geçilir.
Ayar: config.yaml dinleyici.uyku_engeli = hep (varsayılan) | canli (yalnız takip edilen biri canlıyken) | kapali.
"""
import logging
import os
import shutil
import subprocess
import sys
import time

log = logging.getLogger("dinle")
MODLAR = ("hep", "canli", "kapali")
VARSAYILAN = "hep"


def mod_temizle(m):
    m = str(m or VARSAYILAN).strip().lower()
    return m if m in MODLAR else VARSAYILAN


def komutlar(pid=None, ortam=None):
    """Kurulabilecek yardımcı komutlar: [(ad, argv)]. Linux dışında ya da `tail` yoksa boş."""
    if not sys.platform.startswith("linux") or not shutil.which("tail"):
        return []
    bekle = ["tail", f"--pid={pid or os.getpid()}", "-f", "/dev/null"]
    out = []
    masaustu = (ortam if ortam is not None else os.environ).get("XDG_CURRENT_DESKTOP", "").upper()
    if "KDE" in masaustu and shutil.which("kde-inhibit"):
        out.append(("kde", ["kde-inhibit", "--power"] + bekle))
    if shutil.which("systemd-inhibit"):
        out.append(("logind", ["systemd-inhibit", "--what=idle", "--mode=block", "--who=Olay Ani Otomasyonu",
                               "--why=Chat dinleniyor; bilgisayar boşta uykuya dalarsa yayınlar kaçar"] + bekle))
    return out


class UykuEngeli:
    def __init__(self):
        self.surecler = {}          # ad -> Popen
        self.mod = VARSAYILAN
        self._son_deneme = 0.0

    def aktif(self):
        return [a for a, p in self.surecler.items() if p.poll() is None]

    def durum(self):
        return {"mod": self.mod, "aktif": bool(self.aktif()), "yontem": self.aktif()}

    def guncelle(self, mod, canli_var):
        """Her turda çağrılır (ucuz). Gerekirse kilidi alır/bırakır."""
        self.mod = mod = mod_temizle(mod)
        istenen = mod == "hep" or (mod == "canli" and canli_var)
        if not istenen:
            self.birak()
            return
        if len(self.aktif()) == len(self.surecler) and self.surecler:
            return
        if time.time() - self._son_deneme < 60:      # ölen yardımcıyı dakikada en çok bir kez yeniden başlat
            return
        self._son_deneme = time.time()
        self.birak()
        for ad, argv in komutlar():
            try:
                self.surecler[ad] = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                     stderr=subprocess.DEVNULL, start_new_session=True)
                log.info("uyku engeli açıldı (%s)", ad)
            except OSError as e:
                log.warning("uyku engeli (%s) açılamadı: %s", ad, e)

    def birak(self):
        for ad, p in list(self.surecler.items()):
            if p.poll() is None:
                try:
                    p.terminate()
                    p.wait(timeout=3)
                except (OSError, subprocess.TimeoutExpired):
                    try:
                        p.kill()
                    except OSError:
                        pass
                log.info("uyku engeli bırakıldı (%s)", ad)
        self.surecler.clear()
