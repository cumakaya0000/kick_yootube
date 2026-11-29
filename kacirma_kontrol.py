"""Mesaj kaçırma kontrolü: Kick sayfasındaki chat'ten (ekran görüntüsünden okunan) mesajları kayıtla karşılaştırır.

Girdi dosyası (her satır):  SS:DD  nick: mesaj      (saat isteğe bağlı)
Kullanım:
  .venv/bin/python kacirma_kontrol.py rraenee data/kontrol/ornek.txt [--tarih 2026-11-23]
"""
import argparse
import json
import re
import unicodedata
from datetime import datetime, timedelta

from olayani.kick_api import KOK

SATIR = re.compile(r"^\s*(?:(\d{1,2}):(\d{2})(?::\d{2})?\s+)?([^:\s]+)\s*:\s*(.*)$")


def sade(metin):
    metin = unicodedata.normalize("NFKC", metin or "").casefold()
    return re.sub(r"[^\w]", "", metin)  # emoji/emote/boşluk farklarını yok say


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("yayinci")
    ap.add_argument("dosya")
    ap.add_argument("--tarih", default=datetime.now().strftime("%Y-%m-%d"))
    a = ap.parse_args()

    kayit = []
    for satir in open(KOK / "data" / "chat_logs" / a.yayinci.lower() / f"{a.tarih}.jsonl", encoding="utf-8"):
        v = json.loads(satir)["veri"]
        t = datetime.fromisoformat(v["created_at"][:19] + "+00:00").astimezone()
        kayit.append((t, (v.get("sender") or {}).get("username", "").casefold(), sade(v.get("content"))))

    bulunan, eksik = 0, []
    satirlar = [s for s in open(a.dosya, encoding="utf-8") if SATIR.match(s)]
    for s in satirlar:
        m = SATIR.match(s)
        nick, msj = m.group(3).casefold(), sade(m.group(4))
        aday = kayit
        if m.group(1):  # saat varsa ±2 dk içinde ara
            hedef = kayit[0][0].replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0) if kayit else None
            aday = [k for k in kayit if hedef and abs(k[0] - hedef) <= timedelta(minutes=2)]
        if any(k[1] == nick and (not msj or msj in k[2] or k[2] in msj) and k[2] for k in aday) \
                or any(k[1] == nick and not msj for k in aday):
            bulunan += 1
        else:
            eksik.append(s.strip())
    n = len(satirlar)
    print(f"Ekrandaki mesaj: {n} | kayıtta bulunan: {bulunan} | oran: %{100 * bulunan / max(n, 1):.1f}")
    for e in eksik:
        print("  BULUNAMADI:", e)


if __name__ == "__main__":
    main()
