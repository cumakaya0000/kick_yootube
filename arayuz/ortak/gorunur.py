"""Görünmeyen şey çizilmez/hesaplanmaz: ekran/kart/grafik pencere küçültülmüşken ya da başka sayfadayken güncelleme isteklerini
ERTELER (kirli işaretler), tekrar göründüğünde BİR kez yeniler. Kullanım: sınıf `Ertele`'den (ilk taban olarak) türer,
güncelleme yöntemi `if self._ertele(): return` ile başlar, `yenile_ekran()` ertelenen işi yapar.
İlk gösterimden ÖNCE ertelenmez (sayfa kurulurken / testlerde doğrudan çağrı her zaman çalışır)."""
import weakref

_KAYIT = weakref.WeakSet()


class Ertele:
    _goruldu = False
    _kirli = False

    def cizilebilir(self):
        try:
            return bool(self.isVisible() and not self.window().isMinimized())
        except RuntimeError:
            return False

    def _ertele(self):
        if self._goruldu and not self.cizilebilir():
            self._kirli = True; _KAYIT.add(self); return True
        return False

    def kirli_bosalt(self):
        if self._kirli and self.cizilebilir():
            self._kirli = False
            try: self.yenile_ekran()
            except Exception: pass

    def yenile_ekran(self): pass

    def showEvent(self, e):
        super().showEvent(e); self._goruldu = True; self.kirli_bosalt()


def hepsini_bosalt():
    """Pencere küçültülmüşten geri gelince: ertelenen her şey bir kez yenilenir."""
    for w in list(_KAYIT):
        try: w.kirli_bosalt()
        except Exception: pass
