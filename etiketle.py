"""Sıçramaya etiket ver: gerçek / sahte + sebep. data/etiketler.jsonl'e eklenir, meta.json güncellenir.

Kullanım:
  .venv/bin/python etiketle.py 001 gercek
  .venv/bin/python etiketle.py 002 sahte "yayına giriş/selamlaşma"
  .venv/bin/python etiketle.py 003 sahte "raid" --tarih 2026-11-23     (tarih boşsa bugün, Kick saatine göre)
"""
import argparse
import json
import sys
from datetime import datetime

from olayani.olaylar import CIKTI, etiket_yaz, meta_yaz
from olayani.tespit import TR, ayarlar, kick_saati, tespit_et


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("no", type=int)
    ap.add_argument("etiket", choices=["gercek", "sahte"])
    ap.add_argument("sebep", nargs="?", default="")
    ap.add_argument("--tarih", default=datetime.now(TR).strftime("%Y-%m-%d"))
    a = ap.parse_args()
    if a.etiket == "sahte" and not a.sebep:
        sys.exit('Sahte için sebep yaz: etiketle.py 002 sahte "sebep"')
    sira_p = CIKTI / a.tarih / "sira.json"
    if not sira_p.exists():
        sys.exit(f"{a.tarih} için sıçrama yok (önce tespit.py çalıştır).")
    kayit = next((o for o in json.loads(sira_p.read_text())["olaylar"] if o["no"] == a.no), None)
    if not kayit:
        sys.exit(f"#{a.no:03d} bulunamadı.")
    ayar = ayarlar()
    c = min(tespit_et(kayit["yayinci"], ayar), key=lambda c: abs(c["an"] - kayit["an"]), default=None)
    if not c or abs(c["an"] - kayit["an"]) > ayar["sogume_sn"]:
        sys.exit("Bu sıçrama şimdiki eşiklerle artık bulunmuyor.")
    et = etiket_yaz(c, a.etiket, a.sebep)
    klasor = next((CIKTI / a.tarih).glob(f"{a.no:03d}_*"), None)
    if klasor:
        meta_yaz(klasor, a.tarih, a.no, c, et)
    print(f"#{a.no:03d} {c['yayinci']} {kick_saati(c['an']):%H:%M:%S} → {a.etiket.upper()}"
          f"{' — ' + a.sebep if a.sebep else ''}  (data/etiketler.jsonl)")


if __name__ == "__main__":
    main()
