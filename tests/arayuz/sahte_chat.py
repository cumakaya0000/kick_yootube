"""Temiz depoda (gerçek kayıt yokken, ör. CI) arayüz testleri için tekrarlanabilir sahte chat kaydı + etiket üretir. Kişisel veri yok."""
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

GUN = "2026-11-23"
AN5 = 1795384104        # #005'in (son sahte olay) anı: 00:48:24 TR
_METIN = ["oha", "ohaaaa", "sjsjsj", "ahahah", "KEKW", "gg", "nasıl ya", "bu ne abi", "efsane", "devam", "helal", "yok artık", "selam", "😂😂", "[emote:37226:KEKW]"]
_RENK = ["#B9D6F6", "#FF9D00", "#75FD46", "#E9113C", "#93EBE0", "#BC66FF"]


def _satir(rnd, slug, t, n):
    z = datetime.fromtimestamp(t, timezone.utc)
    u = rnd.randrange(400)
    return {"alindi": (z + timedelta(seconds=2)).isoformat(timespec="milliseconds"), "olay": "chat.message.sent", "mesaj_id": f"SAHTE{slug}{n}",
            "kick_zaman": z.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "veri": {"message_id": f"sahte-{slug}-{n}", "replies_to": None,
                     "broadcaster": {"is_anonymous": False, "user_id": 1, "username": slug, "is_verified": True, "profile_picture": "", "channel_slug": slug, "identity": None},
                     "sender": {"is_anonymous": False, "user_id": 1000 + u, "username": f"izleyici{u}", "is_verified": False, "profile_picture": "", "channel_slug": f"izleyici{u}",
                                "identity": {"username_color": _RENK[u % 6], "badges": [{"text": "Subscriber", "type": "subscriber", "count": 1}] if u % 3 == 0 else []}},
                     "content": "[emote:37226:KEKW]" if slug == "rraenee" and abs(t - AN5) < 14 and n % 2 else rnd.choice(_METIN), "emotes": [], "created_at": z.strftime("%Y-%m-%dT%H:%M:%S.000000Z")}}


def sahte_chat_uret(kok: Path):
    rnd = random.Random(23)
    bas = AN5 - 2300
    tepe = [bas + x for x in (900, 3200, 4700, 6200, 7700)] + [AN5]
    for slug, adet in (("rraenee", 9000), ("burakoyunda", 2500), ("elraenn", 10)):
        ts = [bas + rnd.random() * 8400 for _ in range(adet)]
        if slug == "rraenee":
            ts += [t - 12 + rnd.random() * 24 for t in tepe for _ in range(70)]
        d = kok / "data" / "chat_logs" / slug
        d.mkdir(parents=True, exist_ok=True)
        with open(d / f"{GUN}.jsonl", "w", encoding="utf-8") as f:
            for n, t in enumerate(sorted(ts)):
                f.write(json.dumps(_satir(rnd, slug, t, n), ensure_ascii=False) + "\n")


def sahte_etiket_ve_yayin(kok: Path):
    (kok / "data").mkdir(parents=True, exist_ok=True)
    (kok / "data" / "etiketler.jsonl").write_text(json.dumps({
        "etiket_zamani": "2026-11-23T01:03:05+03:00", "olay_id": "rraenee_2026-11-23_00-48-24", "yayinci": "rraenee",
        "kick_saati": "2026-11-23T00:48:24+03:00", "an": AN5, "etiket": "sahte", "sebep": "yayına giriş/selamlaşma", "ozellikler": {}}, ensure_ascii=False) + "\n", encoding="utf-8")
    y = {a: {"canli": False, "baslik": "", "kategori": "", "izleyici": 0, "dil": "", "yayin_baslangic": None, "thumbnail_url": "", "thumbnail_yol": None,
             "bulundu": True, "son_canli_zamani": AN5} for a in ("rraenee", "burakoyunda", "elraenn", "eray", "ebonivon", "pintipanda")}
    (kok / "data" / "durum").mkdir(parents=True, exist_ok=True)
    (kok / "data" / "durum" / "yayin_bilgisi.json").write_text(json.dumps({"sema": 1, "yazildi": AN5, "yayincilar": y}), encoding="utf-8")
