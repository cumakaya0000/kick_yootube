#!/usr/bin/env python3
"""Olay Anı masaüstü arayüzü. Çalıştır: .venv/bin/python uygulama.py  [--tepside] [--taklit]"""
import os
import sys

from arayuz.giris import main

if __name__ == "__main__":
    os.environ["OLAYANI_GERCEK_ACILIS"] = "1"       # gerçek açılış: kesit motoru ve önizleme köprüsü yalnız bununla başlar
    sys.exit(main())
