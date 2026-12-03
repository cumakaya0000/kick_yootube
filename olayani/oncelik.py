"""Arka plan işleri için düşük öncelik yardımcıları (Linux nice + disk idle, Windows BELOW_NORMAL; ayrıntı sistem.py).
Chat dinleyici / webhook süreçlerinde ÇAĞRILMAZ."""
from . import sistem


def surec_dusur(nice=10):
    """Bu SÜREÇ (ve bundan sonra doğan alt süreçler) düşük öncelik + disk 'idle'. -> uygulanan nice."""
    return sistem.surec_dusur(nice)


def is_parcacigi_dusur(nice=10):
    """Yalnız ÇAĞIRAN iş parçacığı (Linux'ta öncelik iş parçacığı başınadır; sonradan doğan çocuklar miras alır)."""
    return sistem.is_parcacigi_dusur(nice)


def threading_native_id():
    import threading
    return threading.get_native_id()


def onek():
    """Alt süreç komutunun başına: düşük öncelik öneki (medya.arac ile aynı)."""
    from .medya.arac import oncelik_oneki
    return oncelik_oneki()
