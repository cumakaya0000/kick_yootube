"""fcntl.flock uyumluluğu: Windows'ta msvcrt ile dosya aralığı kilidi."""
import os

LOCK_SH = 1
LOCK_EX = 2
LOCK_NB = 4
LOCK_UN = 8


def flock(dosya, kip):
    if os.name != "nt":
        import fcntl
        return fcntl.flock(dosya, kip)

    import errno
    import msvcrt

    dosya.seek(0)
    if kip & LOCK_UN:
        try:
            msvcrt.locking(dosya.fileno(), msvcrt.LK_UNLCK, 1)
        except OSError as e:
            if e.errno not in (errno.EACCES, errno.EDEADLK, errno.EINVAL):
                raise
        return

    komut = msvcrt.LK_NBLCK if kip & LOCK_NB else msvcrt.LK_LOCK
    try:
        msvcrt.locking(dosya.fileno(), komut, 1)
    except OSError as e:
        raise BlockingIOError(errno.EWOULDBLOCK, "Dosya başka bir süreç tarafından kilitli") from e
