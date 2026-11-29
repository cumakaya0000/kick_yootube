#!/usr/bin/env python3
"""Olay klasörlerini doldurur: chat_tam.pdf, en_cok_yazilanlar.pdf, yorumlar/*.png, kesit_bekliyor.txt.

  uret.py <olay klasörü> [--yorumlari-yeniden-sec]
  uret.py --hepsi        output/ altındaki bütün olay klasörleri (eksik dosyası olanlar)
  uret.py --hepsi --zorla  hepsini yeniden üret
"""
import argparse
import sys
from pathlib import Path

from olayani.kick_api import KOK
from olayani.uretim import olay_klasorunu_doldur, yorumlari_yeniden_sec

GEREKEN = ["chat_tam.pdf", "en_cok_yazilanlar.pdf", "kesit_bekliyor.txt", "uretim_durumu.json"]


def _eksik(k):
    return any(not (k / g).exists() for g in GEREKEN) or not list((k / "yorumlar").glob("*.png"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("klasor", nargs="?")
    ap.add_argument("--hepsi", action="store_true")
    ap.add_argument("--zorla", action="store_true", help="--hepsi ile: eksik olmayanları da yeniden üret")
    ap.add_argument("--yorumlari-yeniden-sec", action="store_true")
    a = ap.parse_args()
    if a.hepsi:
        klasorler = sorted(p for p in (KOK / "output").glob("*/*") if (p / "meta.json").exists())
        if not a.zorla:
            klasorler = [k for k in klasorler if _eksik(k)]
    elif a.klasor:
        klasorler = [Path(a.klasor)]
    else:
        ap.error("olay klasörü ya da --hepsi ver")
    kotu = 0
    for k in klasorler:
        if a.yorumlari_yeniden_sec:
            print(f"{k.name}: {len(yorumlari_yeniden_sec(k))} yorum görseli")
            continue
        r = olay_klasorunu_doldur(k)
        d = ", ".join(f"{ad}={c['durum']}" for ad, c in r["ciktilar"].items()) or f"HATA {r['hata']}"
        print(f"{k.name} ({r['sure_sn']} sn): {d}")
        kotu += bool(r["hata"]) or any(c["durum"] == "hata" for c in r["ciktilar"].values())
    print(f"{len(klasorler)} klasör işlendi" + (f", {kotu} hatalı" if kotu else ""))
    return 1 if kotu else 0


if __name__ == "__main__":
    sys.exit(main())
