"""Arka plan işleri: ağ/ağır çağrılar arayüzü dondurmasın.
arka_plan(fn, *args, ok=cb, hata=cb): sonuç ana thread'de geri çağrılır. hata_metni(e) -> kullanıcıya gösterilecek Türkçe metin."""
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot

class _Dagitici(QObject):
    sonuc = Signal(object, object)
    @Slot(object, object)
    def _al(self, cb, deger):
        if cb is None: return
        try: cb(deger)
        except RuntimeError: pass     # pencere kapanmış olabilir

_dag = None
def _dagitici():
    global _dag
    if _dag is None:
        _dag = _Dagitici(); _dag.sonuc.connect(_dag._al)
    return _dag

class _Is(QRunnable):
    def __init__(self, fn, args, ok, hata):
        super().__init__(); self.fn, self.args, self.ok, self.hata = fn, args, ok, hata
    def run(self):
        d = _dagitici()
        try: r = self.fn(*self.args)
        except BaseException as e:    # noqa
            d.sonuc.emit(self.hata, e)
        else: d.sonuc.emit(self.ok, r)

def arka_plan(fn, *args, ok=None, hata=None):
    _dagitici(); QThreadPool.globalInstance().start(_Is(fn, args, ok, hata))

def hata_metni(e):
    m = getattr(e, "mesaj", None)
    return m or f"Beklenmeyen bir sorun oluştu ({type(e).__name__}). Tekrar dene; sürerse log dosyasına bak."
