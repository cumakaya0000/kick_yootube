"""Yayın başlangıç saatlerinin kaydı (VOD'daki dakika/saniye için).

Kick API başlangıç saatini sadece yayın SÜRERKEN veriyor; bu yüzden dinleyici her kanal
kontrolünde canlı yayınların start_time'ını data/durum/yayinlar.jsonl'e yazar (tekrarsız).
"""
import json
from datetime import datetime

from . import saglam
from .kick_api import KOK

DOSYA = KOK / "data" / "durum" / "yayinlar.jsonl"


def _oku():
    if not DOSYA.exists():
        return []
    return saglam.jsonl_oku(DOSYA)


def kaydet(kanallar):
    """kanallar: Kick /channels cevabındaki kanal sözlükleri."""
    bilinen = {(k["yayinci"], k["baslangic"]) for k in _oku()}
    yeni = []
    for k in kanallar:
        st = k.get("stream") or {}
        if st.get("is_live") and st.get("start_time") and not st["start_time"].startswith("0001"):
            anahtar = (k["slug"].lower(), st["start_time"])
            if anahtar not in bilinen:
                yeni.append({"yayinci": anahtar[0], "baslangic": anahtar[1],
                             "baslik": k.get("stream_title", "")})
    if yeni:
        DOSYA.parent.mkdir(parents=True, exist_ok=True)
        with open(DOSYA, "a", encoding="utf-8") as f:
            for y in yeni:
                f.write(json.dumps(y, ensure_ascii=False) + "\n")


def baslangic_bul(yayinci, an):
    """'an' (aware datetime) anında süren yayının başlangıcı; bilinmiyorsa None."""
    adaylar = [datetime.fromisoformat(k["baslangic"].replace("Z", "+00:00"))
               for k in _oku() if k["yayinci"] == yayinci]
    adaylar = [b for b in adaylar if b <= an and (an - b).total_seconds() < 48 * 3600]   # daha eskisi başka yayındır (yayın açılmadan önceki chat)
    return max(adaylar) if adaylar else None
