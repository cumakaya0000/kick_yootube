"""Gerçek output/ boşken (ya da hiç yokken) arayüz testleri için sahte olay klasörleri üretir.
Kaynak: data/chat_logs/rraenee/2026-11-23.jsonl'daki en yoğun 5 pencerenin zamanı; dosyalar küçük sahte (video kopyalanmaz)."""
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

TR = timezone(timedelta(hours=3))
GUN = "2026-11-23"
_PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082")


def sahte_cikti_uret(kok: Path, yayinci="rraenee", adet=5):
    log = kok / "data/chat_logs" / yayinci / f"{GUN}.jsonl"
    kovalar, mesajlar, metinler = Counter(), {}, {}
    for s in log.read_text(encoding="utf-8").splitlines():
        try:
            k = json.loads(s)
            t = datetime.fromisoformat(k["kick_zaman"].replace("Z", "+00:00")).timestamp()
        except (ValueError, KeyError):
            continue
        b = int(t // 30) * 30; kovalar[b] += 1
        m = (k.get("veri") or {}).get("content") or ""
        metinler.setdefault(b, []).append(f"{((k.get('veri') or {}).get('sender') or {}).get('username', '')} {m}".lower())
        if m:
            mesajlar.setdefault(b, Counter())[m] += 1
    secilen = []
    etiketli = [1795384104]   # gerçek etiket zamanlarından uzak dur (yoksa fazladan 'sahte/gerçek' eşleşir)
    et = kok / "data/etiketler.jsonl"
    if et.exists():
        etiketli = [json.loads(x).get("an", 0) for x in et.read_text(encoding="utf-8").splitlines() if x.strip()]
    for b, _ in kovalar.most_common():
        yakin = " ".join(t for x in (b - 60, b - 30, b, b + 30, b + 60) for t in metinler.get(x, []))
        if "hg" not in yakin and all(abs(b - x) > 300 for x in secilen) and all(abs(b - t) > 300 for t in etiketli):
            secilen.append(b)
        if len(secilen) == adet - 1:
            break
    secilen.sort()
    secilen.append(1795384104 - 15)   # #005 (son): gerçek etiketli olay (00:48:24, 'sahte')
    gun = kok / "output" / GUN; gun.mkdir(parents=True, exist_ok=True)
    kayit = []
    for no, b in enumerate(secilen, 1):
        an = float(b + 15); dt = datetime.fromtimestamp(an, TR)
        puan = round(50.7 if no == 5 else (2.5, 4.0, 5.5, 7.0)[no - 1], 1)   # yalnız #5 >=10, yalnız #1 <=3.3
        k = gun / f"{no:03d}_{yayinci}_{dt:%H-%M-%S}_puan{int(puan)}"; k.mkdir(exist_ok=True)
        (k / "yorumlar").mkdir(exist_ok=True)
        enc = [{"mesaj": m, "adet": n} for m, n in mesajlar.get(b, Counter()).most_common(8)]
        if no == 2:   # test_ui_olaylar arama testi: #002'nin en çok yazılanı "hg" (×17)
            enc.insert(0, {"mesaj": "hg", "adet": 17})
        meta = {"sira_no": no, "yayinci": yayinci, "kick_saati": dt.isoformat(), "guc_puani": puan, "vod_sn": 2892 + no * 60,
                "en_cok_yazilanlar": enc, "klip_linki_sayisi": 0, "klip_linkleri": [], "tur": "hiz",
                "pencere_mesaj_sayisi": sum(kovalar[x] for x in (b - 30, b, b + 30)), "olay_id": f"sahte{no}"}
        (k / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        (k / "kesit_bekliyor.txt").write_text("sahte", encoding="utf-8")
        for ad in ("chat_tam.pdf", "en_cok_yazilanlar.pdf"):
            (k / ad).write_bytes(b"%PDF-1.4 sahte\n")
        for i in range(1, 9):   # 1x1 geçerli PNG
            (k / "yorumlar" / f"{i:02d}.png").write_bytes(_PNG)
        kayit.append({"no": no, "an": an, "yayinci": yayinci})
    (gun / "sira.json").write_text(json.dumps({"son_no": len(kayit), "olaylar": kayit}, ensure_ascii=False), encoding="utf-8")
    return gun
