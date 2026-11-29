"""Arka plan işleri için düşük öncelik yardımcıları (Linux; başka sistemde sessizce hiçbir şey yapmaz).
Chat dinleyici / webhook süreçlerinde ÇAĞRILMAZ."""
import ctypes
import os

_IOPRIO_WHO_PROCESS, _IOPRIO_CLASS_IDLE = 1, 3
_MAKINE = os.uname().machine if hasattr(os, "uname") else "windows"
_SYS_IOPRIO_SET = {"x86_64": 251, "aarch64": 30, "i686": 289}.get(_MAKINE, 251)


def _ionice_idle(tid=0):
    if os.name == "nt":
        return False
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.syscall(_SYS_IOPRIO_SET, _IOPRIO_WHO_PROCESS, tid, _IOPRIO_CLASS_IDLE << 13) == 0
    except Exception:
        return False


def surec_dusur(nice=10):
    """Bu SÜREÇ (ve bundan sonra doğan alt süreçler) nice + disk 'idle'. -> uygulanan nice."""
    if not hasattr(os, "nice"):
        return 0
    try:
        os.nice(max(0, nice - os.nice(0)))
    except (OSError, AttributeError):
        pass
    _ionice_idle(0)
    return os.nice(0) if hasattr(os, "nice") else 0


def is_parcacigi_dusur(nice=10):
    """Yalnız ÇAĞIRAN iş parçacığı (Linux'ta öncelik iş parçacığı başınadır; sonradan doğan çocuklar miras alır)."""
    try:
        tid = threading_native_id()
        os.setpriority(os.PRIO_PROCESS, tid, nice)
        _ionice_idle(tid)
        return True
    except (OSError, AttributeError):
        return False


def threading_native_id():
    import threading
    return threading.get_native_id()


def onek():
    """Alt süreç komutunun başına: nice 15 + ionice idle (medya.arac ile aynı)."""
    from .medya.arac import oncelik_oneki
    return oncelik_oneki()
