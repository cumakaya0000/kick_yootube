"""Otomatik kesit servisi (ayrı süreç): python -m olayani.kesit_servisi
Tek kopya (flock), pid dosyası, logs/kesit.log (dönüşümlü). SIGTERM = temiz kapanış (kuyruk diskte kalır).
Chat dinleyiciden/tünelden bağımsızdır; data/durum/'a YAZMAZ (olay_akisi.jsonl'i yalnız okur)."""
import logging
import os
import signal
import sys
import time
from logging.handlers import RotatingFileHandler


def main():
    os.umask(0o077)
    from . import bellek
    bellek.arena_sinirla(2)
    from .oncelik import surec_dusur
    surec_dusur(10)               # arka plan işi: yt-dlp/ffmpeg çocukları da miras alır; chat dinleyiciyi etkilemez
    for k in [k for k in os.environ if k.lower() in ("http_proxy", "https_proxy", "all_proxy", "no_proxy")]:
        os.environ.pop(k)          # proxy yalnız config'ten (ag.proxy_adresi) gelir
    from .kick_api import KOK
    (KOK / "logs").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s",
                        handlers=[RotatingFileHandler(KOK / "logs" / "kesit.log", maxBytes=3_000_000, backupCount=3, encoding="utf-8")])
    from .kesit import ortak as o
    from .kesit.motor import Motor
    from .kilit import Kilit
    o.KLASOR.mkdir(parents=True, exist_ok=True, mode=0o700)
    kilit = Kilit(o.KILIT)
    if not kilit.al():
        print("Kesit motoru zaten çalışıyor.", file=sys.stderr)
        raise SystemExit(0)
    o.yaz(o.PID, {"pid": os.getpid(), "baslangic": time.time()})
    m = Motor()
    try:                          # HEDEF B: indirme işçisi, boşta tarama, canlı kayıt izleyici (+ yarım kayıt kurtarma); hata motoru etkilemez
        from .servis_ek import gecmis_servislerini_baslat
        gecmis_servislerini_baslat()
    except Exception:
        logging.getLogger("kesit").exception("geçmiş yayın servisleri başlatılamadı")
    signal.signal(signal.SIGTERM, lambda *a: setattr(m, "iptal", True))
    signal.signal(signal.SIGINT, lambda *a: setattr(m, "iptal", True))
    try:
        while not m.iptal:
            try:
                m.dongu()
            except Exception:
                logging.getLogger("kesit").exception("motor çöktü, 10 sn sonra yeniden")
                time.sleep(10)
    finally:
        try:
            o.PID.unlink()
        except OSError:
            pass
        kilit.birak()


if __name__ == "__main__":
    main()
