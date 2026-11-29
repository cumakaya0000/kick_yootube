#!/usr/bin/env python3
"""kur.py'nin kurduğu her şeyi geri alır (sudo YOK). Çalıştır: .venv/bin/python kaldir.py
Proje dosyalarına, data/, output/, config.yaml'a dokunmaz."""
import sys

import kur


def main():
    silinen = 0
    for p in kur.hedefler():
        if p.exists() or p.is_symlink():
            p.unlink(); silinen += 1; print("Silindi:", p)
    if not silinen:
        print("Silinecek bir şey yok (zaten kaldırılmış).")
    kur.onbellek_yenile()
    print("Kaldırma bitti.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
