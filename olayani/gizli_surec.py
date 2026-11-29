"""Windows'ta arka plan alt süreçlerinin konsol penceresi açmasını engeller.

Neden: Uygulama `pythonw.exe` (konsolsuz) ile açılır. Böyle bir süreçten `cloudflared.exe`, `ffmpeg.exe`,
`yt-dlp.exe` gibi KONSOL uygulamaları başlatılınca Windows çocuk süreç için yeni bir siyah konsol penceresi açar.
Tünel her yeniden açıldığında bu pencere kapanıp yeniden açılır; kullanıcı bunu "uygulama açılıp kapanıyor"
diye görür. `subprocess.Popen`'a CREATE_NO_WINDOW ekleyerek pencere hiç oluşturulmaz.

Kural: Açıkça yeni konsol isteyen (CREATE_NEW_CONSOLE) ya da ayrık (DETACHED_PROCESS) başlatılan çağrılar
etkilenmez; yalnızca varsayılan başlatmalara bayrak eklenir.
"""
from __future__ import annotations

import os
import subprocess

_KURULU = False


def kur():
    """subprocess.Popen'ı (idempotent) konsol penceresi açmayacak şekilde sarar. Windows dışında hiçbir şey yapmaz."""
    global _KURULU
    if _KURULU or os.name != "nt":
        return
    _KURULU = True
    asil = subprocess.Popen.__init__
    gizle = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    yeni_konsol = getattr(subprocess, "CREATE_NEW_CONSOLE", 0x00000010)
    ayrik = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
    korunan = yeni_konsol | ayrik

    def __init__(self, *args, **kwargs):
        bayrak = kwargs.get("creationflags") or 0
        if not bayrak & korunan:
            kwargs["creationflags"] = bayrak | gizle
        asil(self, *args, **kwargs)

    subprocess.Popen.__init__ = __init__
