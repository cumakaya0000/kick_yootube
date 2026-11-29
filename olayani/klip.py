"""Chat'te paylaşılan Kick klip linklerini bulur ve ayrıca kaydeder.

Tanınan biçimler:  kick.com/<kanal>/clips/<klip_id>   ve   kick.com/<kanal>?clip=<klip_id>
Kayıt: data/klip_linkleri/<yayinci>/<YYYY-MM-DD>.jsonl  (ileride sıçrama tespitinde 2. sinyal)
"""
import json
import re
import threading
from datetime import datetime
from pathlib import Path

from .kick_api import KOK

KLIP_RE = re.compile(
    r"(?<![\w.-])(?:https?://)?(?:www\.)?kick\.com/([A-Za-z0-9_-]+)(?:/clips/|/?\?(?:[^\s#]*&)?clip=)([A-Za-z0-9_-]+)",
    re.IGNORECASE)


def klipleri_bul(metin):
    """[(klip_kanali, klip_id, tam_link), ...]"""
    return [(m.group(1).lower(), m.group(2), m.group(0)) for m in KLIP_RE.finditer(metin or "")]


class KlipKaydedici:
    def __init__(self, kok=KOK / "data" / "klip_linkleri"):
        self.kok = Path(kok)
        self.kilit = threading.Lock()
        self.paylasim = {}   # yayıncı → toplam paylaşım
        self.tekil = {}      # yayıncı → {klip_id}

    def isle(self, slug, veri):
        bulunan = klipleri_bul(veri.get("content"))
        if not bulunan:
            return 0
        sender = veri.get("sender") or {}
        tarih = datetime.now().strftime("%Y-%m-%d")
        with self.kilit:
            klasor = self.kok / slug
            klasor.mkdir(parents=True, exist_ok=True)
            with open(klasor / f"{tarih}.jsonl", "a", encoding="utf-8") as f:
                for kanal, kid, link in bulunan:
                    f.write(json.dumps({
                        "zaman": veri.get("created_at"),
                        "yayinci": slug,
                        "nick": sender.get("username"),
                        "klip_kanal": kanal,
                        "klip_id": kid,
                        "link": link,
                        "mesaj": veri.get("content"),
                        "mesaj_id": veri.get("message_id"),
                    }, ensure_ascii=False) + "\n")
                    self.paylasim[slug] = self.paylasim.get(slug, 0) + 1
                    self.tekil.setdefault(slug, set()).add(kid)
        return len(bulunan)

    def ozet(self):
        with self.kilit:
            return {s: f"{n} paylaşım/{len(self.tekil.get(s, ()))} farklı" for s, n in self.paylasim.items()}
