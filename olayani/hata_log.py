"""Uygulama hata günlüğü: yakalanmayan Python/Qt/arka plan hatalarını döndürmeli dosyaya yazar."""
from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import faulthandler

_DOSYA = Path(os.environ.get("OLAYANI_KOK") or Path(__file__).resolve().parents[1]) / "logs" / "olay_ani_hatalar.log"
_NATIVE = None
_KURULU = False


def kur():
    global _KURULU
    if _KURULU:
        return _DOSYA
    _DOSYA.parent.mkdir(parents=True, exist_ok=True)
    kok = logging.getLogger()
    kok.setLevel(min(kok.level, logging.WARNING) if kok.level else logging.WARNING)
    if not any(getattr(h, "baseFilename", "") == str(_DOSYA.resolve()) for h in kok.handlers):
        h = RotatingFileHandler(_DOSYA, maxBytes=4_000_000, backupCount=5, encoding="utf-8")
        h.setLevel(logging.WARNING)
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        kok.addHandler(h)

    onceki_hook = sys.excepthook

    def python_hata(tur, deger, iz):
        if issubclass(tur, KeyboardInterrupt):
            onceki_hook(tur, deger, iz)
            return
        logging.getLogger("olayani.unhandled").critical("Yakalanmamış Python hatası", exc_info=(tur, deger, iz))

    sys.excepthook = python_hata

    try:
        from PySide6.QtCore import QtMsgType, qInstallMessageHandler

        def qt_hata(tur, baglam, mesaj):
            seviye = {QtMsgType.QtWarningMsg: logging.WARNING, QtMsgType.QtCriticalMsg: logging.ERROR,
                      QtMsgType.QtFatalMsg: logging.CRITICAL}.get(tur)
            if seviye is None:
                return
            kategori = getattr(baglam, "category", "") or "Qt"
            logging.getLogger("olayani.qt").log(seviye, "%s: %s", kategori, mesaj)

        qInstallMessageHandler(qt_hata)
    except Exception:
        logging.getLogger("olayani.hata_log").exception("Qt hata yakalayıcısı kurulamadı")
    logging.captureWarnings(True)
    # Yerel (C++) çökmede Python traceback'i yazılamaz; faulthandler en azından hangi thread/çağrıda
    # olduğunu logs/olay_ani_native_crash.log'a yazar (shiboken6/Qt erişim ihlallerini teşhis için).
    global _NATIVE
    try:
        if _NATIVE is None:
            _NATIVE = open(_DOSYA.with_name("olay_ani_native_crash.log"), "a", encoding="utf-8")
            faulthandler.enable(_NATIVE, all_threads=True)
    except Exception:
        logging.getLogger("olayani.hata_log").exception("faulthandler kurulamadı")
    _KURULU = True
    return _DOSYA


def dosya_yolu():
    return _DOSYA


def tumunu_oku():
    """Döndürme dosyalarıyla birlikte günlüğün tamamını kronolojik okuyup verir."""
    dosyalar = [Path(str(_DOSYA) + f".{i}") for i in range(5, 0, -1)] + [_DOSYA]
    bolumler = []
    for yol in dosyalar:
        try:
            metin = yol.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if metin:
            bolumler.append(metin)
    return "\n".join(bolumler)
