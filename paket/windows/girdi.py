"""Windows (PyInstaller) giriş noktası. Normalde arayüzü açar; ayrıca kod tabanının `python -m modul` / `python betik.py` ile
başlattığı arka plan süreçlerini (dinleyici, tünel, kesit, analiz) AYNI exe ile çalıştırır:
  OlayAni.exe -m olayani.kesit_servisi ...   |   OlayAni.exe dinle.py ...   |   OlayAni.exe --surum | --duman | --kapat
(Kod tabanı alt süreçleri [sys.executable, "-m", ...] ile açıyor; donmuş exe'de sys.executable bu exe'dir.)"""
import os
import runpy
import sys


def _hazirla():
    from olayani import sistem as P
    os.environ.setdefault("OLAYANI_KURULU", "1")
    veri = P.veri_klasoru()
    P.klasor_hazirla(veri)
    _config_tohumla(P, veri)
    _gtk_yolu(P)
    P.yolu_hazirla()
    return P


def _config_tohumla(P, veri):
    """İlk açılışta kişisel olmayan varsayılan config.yaml'ı veri klasörüne koyar (varsa ASLA ezmez)."""
    hedef = veri / "config.yaml"
    if hedef.exists():
        return
    for kaynak in (P.KOD / "paket" / "config.varsayilan.yaml", P.KOD / "config.varsayilan.yaml"):
        if kaynak.is_file():
            import shutil
            shutil.copyfile(kaynak, hedef)
            return


_dll = []


def _gtk_yolu(P):
    """WeasyPrint (PDF) Windows'ta Pango/GTK DLL'lerini arar: paketle gelen araclar\\gtk klasörünü göster."""
    for k in P.arac_klasorleri():
        if (k / "gtk").is_dir():
            gtk = str((k / "gtk").resolve())
            os.environ.setdefault("WEASYPRINT_DLL_DIRECTORIES", gtk)
            os.environ["PATH"] = gtk + os.pathsep + os.environ.get("PATH", "")      # cffi adla arar; WeasyPrint donmuş exe'de klasörü kendisi eklemez
            if hasattr(os, "add_dll_directory"):
                _dll.append(os.add_dll_directory(gtk))                               # tutamaç yaşadıkça geçerli
            return


def main():
    import multiprocessing
    multiprocessing.freeze_support()
    P = _hazirla()
    a = sys.argv[1:]
    if a[:1] == ["--surum"]:
        print(P.surum()); return 0
    if a[:1] == ["--duman"]:
        return P.main(["--duman"])
    if a[:1] == ["--kapat"]:                                # kurulum/yükseltme/kaldırma: arka plandaki her şeyi durdur
        try:
            from olayani import servis
            servis.tumunu_kapat()
        except Exception as e:                              # noqa
            print("kapat:", e)
        return 0
    if len(a) >= 2 and a[0] == "-m":                       # alt süreç: modül
        sys.argv = [a[1]] + a[2:]
        runpy.run_module(a[1], run_name="__main__", alter_sys=True)
        return 0
    if len(a) >= 2 and a[0] == "-c":                       # alt süreç: kısa kod (tepsideki "Tamamen kapat" vb.)
        sys.argv = ["-c"] + a[2:]
        exec(compile(a[1], "<olayani>", "exec"), {"__name__": "__main__"})
        return 0
    if a and os.path.basename(a[0]) == "uygulama.py":       # "pythonw uygulama.py ..." karşılığı: arayüzün kendisi
        a = a[1:]
        sys.argv = [sys.argv[0]] + a
    if a and a[0].endswith(".py") and not a[0].startswith("-"):   # alt süreç: kök betik (dinle.py vb.)
        yol = os.path.join(str(P.KOD), os.path.basename(a[0]))
        sys.argv = [yol] + a[1:]
        runpy.run_path(yol, run_name="__main__")
        return 0
    os.environ["OLAYANI_GERCEK_ACILIS"] = "1"
    from arayuz.giris import main as arayuz_main
    return arayuz_main()


def _hata_yaz():
    """Donmuş exe'de yakalanmamış hata pencere açıp süreci bekletmesin: dosyaya yazılır."""
    import time
    import traceback
    try:
        hedef = os.environ.get("OLAYANI_HATA_DOSYASI")
        if not hedef:
            from olayani import sistem as P
            hedef = P.klasor_hazirla(P.log_klasoru()) / "baslatma_hatasi.log"
        with open(hedef, "a", encoding="utf-8") as f:
            f.write(f"===== {time.strftime('%F %T')} {sys.argv[:3]}\n{traceback.format_exc()}\n")
    except Exception:                                       # noqa
        pass


if __name__ == "__main__":
    try:
        kod = main()
    except SystemExit:
        raise
    except BaseException:                                   # noqa
        _hata_yaz()
        kod = 1
    sys.exit(kod)
