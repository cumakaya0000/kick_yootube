"""Yerel analiz modellerini kurar (tek komut, tekrar çalıştırılabilir, kaldığı yerden devam eder).
Kullanım:  ionice -c3 nice -n19 .venv/bin/python modelleri_kur.py [--pip-yok]"""
import sys

from olayani.analiz import modeller


def main():
    log = lambda m: print(m, flush=True)
    s = modeller.hepsini_kur(log=log, pip="--pip-yok" not in sys.argv)
    print({k: (v if isinstance(v, str) else {a.rsplit('/', 1)[-1]: b for a, b in v.items()}) for k, v in s.items()})
    print(modeller.durum())


if __name__ == "__main__":
    main()
