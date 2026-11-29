"""Testler için ortak yardımcılar (sentetik chat üretimi, aday sözlüğü)."""
import json
from datetime import datetime, timezone

# 2026-01-10 12:00:00 UTC = Kick/TR saati 15:00:00
T0 = 1768046400.0
YAYINCI = "tstyay"   # gerçek yayıncı adlarıyla karışmasın; koruma testi bu öneki arar


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"


def akis(t0, sn, hiz):
    """t0'dan başlayarak sn saniye boyunca saniyede `hiz` mesaj: [(t, nick, içerik)]."""
    out = []
    for s in range(int(sn)):
        for k in range(int(hiz)):
            out.append((t0 + s + k / hiz, f"u{(s * hiz + k) % 50}", f"msj{k}"))
    return out


def chat_yaz(kok, yayinci, mesajlar, ad="2026-01-10.jsonl"):
    d = kok / "data" / "chat_logs" / yayinci
    d.mkdir(parents=True, exist_ok=True)
    with open(d / ad, "a", encoding="utf-8") as f:
        for t, nick, icerik in sorted(mesajlar):
            f.write(json.dumps({"olay": "chat.message.sent", "veri": {
                "created_at": iso(t), "sender": {"username": nick}, "content": icerik,
                "broadcaster": {"channel_slug": yayinci}}}) + "\n")
    return d / ad


def klip_yaz(kok, yayinci, zamanlar, ad="2026-01-10.jsonl"):
    d = kok / "data" / "klip_linkleri" / yayinci
    d.mkdir(parents=True, exist_ok=True)
    with open(d / ad, "a", encoding="utf-8") as f:
        for i, t in enumerate(zamanlar):
            f.write(json.dumps({"zaman": iso(t), "link": f"kick.com/{yayinci}/clips/clip_{i}"}) + "\n")


def yayin_yaz(kok, yayinci, baslangic_t):
    d = kok / "data" / "durum"
    d.mkdir(parents=True, exist_ok=True)
    with open(d / "yayinlar.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"yayinci": yayinci, "baslangic": iso(baslangic_t)[:19] + "Z", "baslik": "t"}) + "\n")


def sicrama(t0=T0, taban_sn=600, sicrama_sn=10, hiz=10, sonra_sn=100):
    """Normal 1 msj/sn + ani sıçrama + tekrar normal."""
    return (akis(t0, taban_sn, 1) + akis(t0 + taban_sn, sicrama_sn, hiz)
            + akis(t0 + taban_sn + sicrama_sn, sonra_sn, 1))


def aday(yayinci=YAYINCI, an=T0 + 600, guc=8.0, **kw):
    c = {"tur": "hiz", "yayinci": yayinci, "an": an, "bitis": an + 12, "tepe_an": an + 8, "normal": 1.0,
         "sapma": 0.0, "tepe_hiz": guc, "guc": guc, "z": None, "pencere_mesaj": 120,
         "en_cok": [("oha", 40), ("ahaha", 20)], "klip_sayisi": 0, "klip_linkleri": [],
         "yayin_baslangic": None, "vod_sn": None}
    c.update(kw)
    return c
