"""YouTube video ölçümlerini olay özellikleriyle CSV'de eşleştirir.

Ortalama izlenme süresi/yüzdesi için YouTube Analytics API gerekir. Mevcut OAuth
KAPSAM'ında youtube-analytics.readonly yoksa kapsamı kendiliğinden istemez.
"""
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from olayani import youtube

ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"
FIELDS = ("chat_tepki", "katilimci", "ortak_tepki", "ses_tepki", "kanca", "butunluk", "konusma",
          "hareket", "rutin_cezasi", "spam_cezasi", "sessizlik_cezasi", "muzik_cezasi")


def videos():
    for p in (ROOT / "output").glob("????-??-??/*/youtube.json"):
        meta = youtube._json_oku(p, {})
        if meta.get("status") == "yuklendi" and meta.get("video_id"):
            kd = youtube._json_oku(p.parent / "kesit_durumu.json", {})
            d = ((kd.get("pencere_sonuc") or {}).get("degerlendirme") or {})
            yield p.parent, meta, d


def corr(xs, ys):
    if len(xs) < 3:
        return 0.0
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    vx = sum((x - mx) ** 2 for x in xs); vy = sum((y - my) ** 2 for y in ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (vx * vy) ** .5 if vx and vy else 0.0


def main():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cikti", type=Path, default=ROOT / "review" / "youtube_analitik.csv")
    a = ap.parse_args()
    items = list(videos())
    if not items:
        print("Yüklenmiş ve video_id kayıtlı video bulunamadı.")
        return
    token = youtube._json_oku(youtube.TOKEN, {})
    scopes = str(token.get("scope", "")).split()
    analytics_ok = any(ANALYTICS_SCOPE in s or "yt-analytics.readonly" in s for s in scopes)
    if not analytics_ok:
        print("Eksik izin: yt-analytics.readonly. Otomatik OAuth kapsamı eklenmedi; süre/yüzde alanları boş kalacak.")
    ids = [m["video_id"] for _, m, _ in items]
    stats = {}
    for start in range(0, len(ids), 50):
        try:
            r = youtube._api(youtube.API + "/videos", params={"part": "statistics", "id": ",".join(ids[start:start + 50])})
            stats.update({x["id"]: x.get("statistics", {}) for x in r.json().get("items", [])})
        except Exception as e:
            print(f"YouTube görüntülenme istatistiği alınamadı: {e}")
            break
    analytics = {}
    if analytics_ok:
        try:
            for vid in ids:
                r = youtube._api("https://youtubeanalytics.googleapis.com/v2/reports", params={
                    "ids": "channel==MINE", "startDate": "2000-01-01", "endDate": datetime.now(timezone.utc).date().isoformat(),
                    "metrics": "views,averageViewDuration,averageViewPercentage", "dimensions": "video", "filters": f"video=={vid}"})
                rows = r.json().get("rows", [])
                if rows:
                    analytics[vid] = {"views_analytics": rows[0][1], "ortalama_izlenme_sn": rows[0][2], "ortalama_izlenme_yuzde": rows[0][3]}
        except Exception as e:
            print(f"YouTube Analytics isteği başarısız: {e}")
    a.cikti.parent.mkdir(parents=True, exist_ok=True)
    satirlar = []
    for klasor, meta, deger in items:
        vid = meta["video_id"]
        satir = {"video_id": vid, "olay": str(klasor.relative_to(ROOT)), "baslik": meta.get("title", ""),
                 "goruntulenme": stats.get(vid, {}).get("viewCount", ""), **analytics.get(vid, {})}
        satir.update((deger.get("ozellik") or {}))
        satirlar.append(satir)
    cols = list(dict.fromkeys(k for row in satirlar for k in row))
    with a.cikti.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(satirlar)
    print(f"CSV yazıldı: {a.cikti} ({len(satirlar)} video)")
    target = [float(x["ortalama_izlenme_yuzde"]) for x in satirlar if x.get("ortalama_izlenme_yuzde") not in (None, "")]
    if target:
        correlations = []
        valid = [x for x in satirlar if x.get("ortalama_izlenme_yuzde") not in (None, "")]
        for field in FIELDS:
            pairs = [(float((x.get(field) or 0)), float(x["ortalama_izlenme_yuzde"])) for x in valid]
            correlations.append((corr([p[0] for p in pairs], [p[1] for p in pairs]), field))
        print("analiz.agirlik için gözlemsel yön önerisi (otomatik uygulanmadı):")
        for value, field in sorted(correlations, reverse=True)[:5]:
            print(f"  {field}: ilişki {value:+.2f} → ağırlığı artırmayı değerlendir")
        for value, field in sorted(correlations)[:3]:
            print(f"  {field}: ilişki {value:+.2f} → ağırlığı azaltmayı değerlendir")
    else:
        print("İzlenme yüzdesi yok; ağırlık önerisi için Analytics kapsamı ve ölçüm verisi gerekir.")


if __name__ == "__main__":
    main()
