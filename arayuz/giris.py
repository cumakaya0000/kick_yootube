"""Uygulama girişi: tek örnek (QLocalServer), tema, pencere, --tepside, --taklit."""
import hashlib
import os
import re
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

# Proje içindeki libmpv ve varsa eşlik eden DLL'leri, python-mpv içe aktarılmadan önce yükleyiciye tanıt.
_MPV_DLL_DIR = None
if os.name == "nt":
    _mpv_dll = Path(__file__).resolve().parents[1] / "paket" / "mpv-dev"
    if (_mpv_dll / "libmpv-2.dll").is_file():
        os.environ["PATH"] = str(_mpv_dll) + os.pathsep + os.environ.get("PATH", "")
        _MPV_DLL_DIR = os.add_dll_directory(str(_mpv_dll))


def _soket_adi():
    kok = os.environ.get("OLAYANI_KOK") or str(Path(__file__).resolve().parent.parent)
    return "olay-ani-" + hashlib.md5(kok.encode()).hexdigest()[:10]


def _yerel_ve_yama():
    """QApplication'dan HEMEN sonra: LC_NUMERIC=C (libmpv Türkçe locale'de 'Non-C locale detected' ile çöker; sayı gösterimini
    ortak/bicim.py kendi biçimler, etkilenmez) + aynı QSS metnini tekrar atamayı atla (her atama yeniden cilalama = pahalı)."""
    import locale
    try: locale.setlocale(locale.LC_NUMERIC, "C")
    except Exception: pass
    from PySide6.QtWidgets import QWidget
    if getattr(QWidget, "_olayani_qss_yamali", False): return
    asil = QWidget.setStyleSheet

    def setStyleSheet(self, s):
        try:
            if self.styleSheet() == s: return
        except Exception: pass
        asil(self, s)
    QWidget.setStyleSheet = setStyleSheet; QWidget._olayani_qss_yamali = True


def main(argv=None, test=False):
    argv = list(argv if argv is not None else sys.argv)
    tepside = "--tepside" in argv; taklit = True if "--taklit" in argv else None
    argv = [a for a in argv if a not in ("--tepside", "--taklit")]
    olay_arg = ""                                    # --olay <tarih>/<no>: yalnız katı biçim kabul edilir, yoksa yok sayılır
    temiz = []
    atla = False
    for i, a in enumerate(argv):
        if atla:
            atla = False
            continue
        if a == "--olay":
            atla = True
            deger = argv[i + 1] if i + 1 < len(argv) else ""
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}/\d{1,3}", deger):
                olay_arg = deger
            continue
        if a.startswith("--olay="):
            deger = a[7:]
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}/\d{1,3}", deger):
                olay_arg = deger
            continue
        temiz.append(a)
    argv = temiz
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    QApplication.setAttribute(Qt.AA_DontCreateNativeWidgetSiblings, True)     # hiçbir widget kendiliğinden yerel pencere olmasın (Wayland alt yüzey tuzağı)
    app = QApplication(argv)
    from olayani.hata_log import kur as hata_log_kur
    hata_log_kur()
    _yerel_ve_yama()
    app.setApplicationName("olay-ani"); app.setApplicationDisplayName("Olay Anı"); app.setDesktopFileName("olay-ani")
    app.setQuitOnLastWindowClosed(False)
    ad = _soket_adi(); s = QLocalSocket(); s.connectToServer(ad)
    if s.waitForConnected(300):                      # bir örnek var gibi: gerçekten yanıt veriyor mu?
        belirtec = os.environ.get("XDG_ACTIVATION_TOKEN", "")
        s.write(("ac|" + belirtec + "|" + olay_arg).encode()); s.flush(); s.waitForBytesWritten(300)
        if s.waitForReadyRead(1500) and bytes(s.readAll()).startswith(b"tamam"):
            print("Olay Anı zaten açık; mevcut pencere öne getirildi."); return 0
        print("Eski/yanıtsız örnek soketi temizleniyor.")   # bayat soket: devam et
    s.abort()
    QLocalServer.removeServer(ad); sunucu = QLocalServer(); sunucu.listen(ad)
    app.setStyle("Fusion")
    from .ortak import tema
    tema.font_kur(app); app.setStyleSheet(tema.qss())
    from PySide6.QtGui import QPalette, QColor
    pal = app.palette()
    for rol, renk in ((QPalette.Window, tema.ZEMIN), (QPalette.Base, tema.KART), (QPalette.Text, tema.YAZI), (QPalette.WindowText, tema.YAZI),
                      (QPalette.Button, tema.KART), (QPalette.ButtonText, tema.YAZI), (QPalette.Highlight, tema.MARKA_DUGME), (QPalette.HighlightedText, "#FFFFFF"),
                      (QPalette.ToolTipBase, tema.YUKSELTILMIS), (QPalette.ToolTipText, tema.YAZI)):
        pal.setColor(rol, QColor(renk))
    app.setPalette(pal)
    try: import mpv      # noqa — libmpv'nin libav'ı Qt Multimedia'dan ÖNCE yüklensin (bkz. ortak/canli_video.py)
    except Exception: pass
    from .depo import Depo
    from .pencere import AnaPencere, uygulama_simgesi
    app.setWindowIcon(uygulama_simgesi())
    depo = Depo(taklit=taklit)
    from . import kesit_depo
    kesit_depo.taklit_ata(depo.taklit)
    from .depo_f2 import arka as _arka
    _arka(kesit_depo.kesit_motoru_baslat)            # motoru (yoksa) başlat; thread'de, hata sessiz
    pencere = AnaPencere(depo, tepside=tepside)
    if not test and not depo.taklit and os.environ.get("OLAYANI_ONIZLEME", "1") != "0":   # canlı önizleme (§17); testlerde/taklitte açılmaz
        from .ortak.onizleme_kopru import kopru as _oz
        _k = _oz(depo); _k.pencere_izle(pencere); _k.baslat()

    def baglandi():
        c = sunucu.nextPendingConnection()
        if c.waitForReadyRead(200):
            veri = bytes(c.readAll()).decode(errors="ignore"); c.write(b"tamam"); c.flush(); c.waitForBytesWritten(200); _p = veri.split("|"); pencere.one_getir(_p[1] if len(_p) > 1 else ""); _o = _p[2] if len(_p) > 2 else ""
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}/\d{1,3}", _o): pencere.olay_ac_arg(_o)
        else: pencere.one_getir()
    sunucu.newConnection.connect(baglandi)
    if tepside and pencere.tepsi: pass
    else: pencere.show()
    app.pencere = pencere; app.sunucu = sunucu; app.depo = depo
    if olay_arg: pencere.olay_ac_arg(olay_arg)
    if test: return app
    return app.exec()
