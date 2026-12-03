"""İndirme ve veri sınırlarının arayüzdeki ortak durumu (3 Aralık kararı: varsayılan KAPALI = sınırsız).
Servis `sinirlar_oku/sinirlar_ayarla` gerçek kaynaktır; burada yalnız son bilinen değer ve değişim sinyali tutulur,
böylece çipler, kartlar ve Ayarlar alanları tutarlı yazılır. Qt'ye en fazla sinyal için bağlıdır."""
from PySide6.QtCore import QObject, Signal


class _Durum(QObject):
    degisti = Signal(bool)

    def __init__(self):
        super().__init__()
        self._acik = False
        self.surum = 0              # her yazmada artar: yazmadan ÖNCE başlamış okumanın eski sonucu anahtarı geri çevirmesin

    def acik(self):
        return self._acik

    def ata(self, acik):
        acik = bool(acik)
        if acik != self._acik:
            self._acik = acik
            self.degisti.emit(acik)


durum = _Durum()


def acik():
    return durum.acik()


def ata(a):
    durum.ata(a)


def surum():
    return durum.surum


def yazildi():
    durum.surum += 1


def okundu(a, okuma_surumu):
    """Arka planda okunan değer; okuma başladıktan sonra kullanıcı değiştirdiyse yok sayılır."""
    if okuma_surumu == durum.surum:
        durum.ata(a)


def yukle(sv, arka, ok=None):
    """Servisten (arka planda) okur, durumu günceller."""
    s = surum()

    def bitti(r):
        okundu((r or {}).get("acik", False), s)
        if ok:
            ok(acik())
    arka(lambda: sv.sinirlar_oku(), ok=bitti, hata=lambda e: None)


def saat_metni(kullanim, sinir, kisa=lambda x: str(x)):
    """'Bu saat 10 indirme' (sınırsız) ya da 'Bu saat 10/20 indirme' (sınır açık)."""
    return f"Bu saat {kisa(kullanim)}/{kisa(sinir)} indirme" if acik() and sinir else f"Bu saat {kisa(kullanim)} indirme"
