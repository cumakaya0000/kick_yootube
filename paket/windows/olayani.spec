# -*- mode: python ; coding: utf-8 -*-
# PyInstaller >= 6.15, onedir. Derleme (repo kökünden):  pyinstaller --noconfirm --clean paket/windows/olayani.spec
# Çıktı: dist/OlayAni/OlayAni.exe (+ _internal/). Harici araçlar (ffmpeg, yt-dlp, libmpv) araclari_indir.ps1 ile dist/OlayAni/araclar'a konur.
import os
from PyInstaller.utils.hooks import collect_all, collect_submodules

KOK = os.path.abspath(os.path.join(SPECPATH, "..", ".."))

datas, binaries, hiddenimports = [], [], []
for paket in ("yt_dlp", "curl_cffi", "streamlink", "faster_whisper", "ctranslate2", "weasyprint", "pyqtgraph", "mpv"):
    try:
        d, b, h = collect_all(paket)
        datas += d; binaries += b; hiddenimports += h
    except Exception as e:                                  # paket kurulu değilse (ör. mpv yalnız modül) atla
        print("collect_all atlandı:", paket, e)
hiddenimports += collect_submodules("olayani") + collect_submodules("arayuz") + ["keyring.backends.Windows", "win32ctypes.pywin32"]

# kod tabanındaki .py dışı kaynaklar (simgeler, qml) + paket meta + kök betikler (alt süreç olarak çalışırlar)
for kok_klasor in ("arayuz", "olayani"):
    for yol, _, dosyalar in os.walk(os.path.join(KOK, kok_klasor)):
        if "__pycache__" in yol:
            continue
        for f in dosyalar:
            if not f.endswith((".py", ".pyc", ".md")):
                datas.append((os.path.join(yol, f), os.path.relpath(yol, KOK)))
datas += [(os.path.join(KOK, "paket", "simge"), "paket/simge"),
          (os.path.join(KOK, "paket", "config.varsayilan.yaml"), "paket"),
          (os.path.join(KOK, "paket", "SURUM"), "."),
          (os.path.join(KOK, "paket", "SURUM"), "paket")]
for betik in ("dinle.py", "uret.py", "tespit.py", "etiketle.py", "dogrula.py", "modelleri_kur.py", "kacirma_kontrol.py"):
    if os.path.exists(os.path.join(KOK, betik)):
        datas.append((os.path.join(KOK, betik), "."))

dislanan = ["tkinter", "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.Qt3DCore",
            "PySide6.QtQuick3D", "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtPdf", "PySide6.QtPdfWidgets", "pytest"]

a = Analysis([os.path.join(SPECPATH, "girdi.py")], pathex=[KOK], binaries=binaries, datas=datas, hiddenimports=hiddenimports,
             excludes=dislanan, noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [("X utf8_mode=1", None, "OPTION")], exclude_binaries=True, name="OlayAni", console=False,
          icon=os.path.join(SPECPATH, "olay-ani.ico"), version=None, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="OlayAni")
