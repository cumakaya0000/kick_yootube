"""Arka plan işleri: ağ/ağır çağrılar arayüzü dondurmasın.
arka_plan(fn, *args, ok=cb, hata=cb): sonuç ana thread'de geri çağrılır. hata_metni(e) -> kullanıcıya gösterilecek Türkçe metin."""
import logging

from PySide6.QtCore import QCoreApplication, QObject, QRunnable, QThreadPool, Signal, Slot
import shiboken6

_log = logging.getLogger("olayani.arayuz.isler")

class _Dagitici(QObject):
    sonuc = Signal(object, object)
    @Slot(object, object)
    def _al(self, cb, deger):
        if cb is None: return
        try: cb(deger)
        except RuntimeError: pass     # pencere kapanmış olabilir
        except BaseException: _log.exception("Arka plan sonucunu arayüze aktaran callback hata verdi")

_dag = _Dagitici()
_dag.sonuc.connect(_dag._al)


def _dagitici():
    """Ana thread'de yaşayan dağıtıcı. Modül ilk içe aktarıldığında (ana thread) oluşturulur.

    Daha önce tembel oluşturuluyordu; ilk çağrı bir işçi thread'den gelirse QObject o thread'e bağlanıyor,
    sinyal de aynı thread'de doğrudan çalışıyor ve arayüz geri çağrıları yanlış thread'de Qt/shiboken
    erişim ihlaline (shiboken6.abi3.dll, c0000005) yol açabiliyordu."""
    return _dag

class _Is(QRunnable):
    def __init__(self, fn, args, ok, hata):
        super().__init__(); self.fn, self.args, self.ok, self.hata = fn, args, ok, hata
    def run(self):
        d = _dagitici()
        try: r = self.fn(*self.args)
        except BaseException as e:    # noqa
            _log.exception("Arka plan işi hata verdi: %s", getattr(self.fn, "__qualname__", repr(self.fn)))
            self._gonder(d, self.hata, e)
        else: self._gonder(d, self.ok, r)

    @staticmethod
    def _gonder(d, callback, deger):
        if callback is None:
            return
        app = QCoreApplication.instance()
        if app is None or QCoreApplication.closingDown() or not shiboken6.isValid(d):
            return
        try:
            d.sonuc.emit(callback, deger)
        except RuntimeError:
            _log.debug("Arka plan sonucu gönderilmedi; arayüz kapanmış.")

def arka_plan(fn, *args, ok=None, hata=None):
    _dagitici(); QThreadPool.globalInstance().start(_Is(fn, args, ok, hata))

def hata_metni(e):
    m = getattr(e, "mesaj", None)
    return m or f"Beklenmeyen bir sorun oluştu ({type(e).__name__}). Tekrar dene; sürerse log dosyasına bak."
