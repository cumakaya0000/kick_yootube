"""Kesit adaylarını inceler, etiketler ve altın set için basit kalite özeti üretir.

Örnekler:
  python tools/kesit_degerlendir.py --son 50
  python tools/kesit_degerlendir.py --etiket 'cumakaya_2026-12-03_14-20-00=gercek' --sebep 'komik'
  python tools/kesit_degerlendir.py --rapor
Etiketler: gercek (iyi), sahte (zayıf), incelenmedi.
"""
import argparse
from datetime import datetime
from html import escape
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from olayani import olaylar


def oku_olaylar():
    out = []
    for p in sorted((ROOT / "output").glob("????-??-??/*/meta.json")):
        try:
            meta = json.loads(p.read_text(encoding="utf-8"))
            durum = json.loads((p.parent / "kesit_durumu.json").read_text(encoding="utf-8"))
            ps = durum.get("pencere_sonuc") or {}
            deger = ps.get("degerlendirme") or {}
            kick = datetime.fromisoformat(meta["kick_saati"])
            out.append({"path": p.parent, "meta": meta, "durum": durum, "ps": ps, "deger": deger,
                        "an": kick.timestamp(), "olay_id": meta.get("olay_id", "")})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(out, key=lambda x: (float(x["deger"].get("yayin_puani", -1)), x["an"]), reverse=True)


def kareler(olay, out):
    video = olay["path"] / "kesit.mp4"
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not video.is_file():
        return []
    sure = float((olay["ps"].get("gercek_sure_sn") or 0) or 1)
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, oran in enumerate((.1, .5, .9)):
        target = out / f"{olay['path'].parent.name}_{olay['path'].name}_{i}.jpg"
        r = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-y", "-ss", str(sure * oran), "-i", str(video),
                            "-frames:v", "1", "-vf", "scale=240:426:force_original_aspect_ratio=decrease,pad=240:426:(ow-iw)/2:(oh-ih)/2", str(target)],
                           capture_output=True, timeout=20)
        if r.returncode == 0 and target.is_file():
            paths.append(target.relative_to(out.parent).as_posix())
    return paths


def indeks_yaz(olaylar_, target):
    target.mkdir(parents=True, exist_ok=True)
    thumb = target / "kareler"; rows = []
    for o in olaylar_:
        ims = kareler(o, thumb)
        m, p, d = o["meta"], o["ps"], o["deger"]
        msgs = " · ".join(str(x.get("mesaj", "")) for x in m.get("en_cok_yazilanlar", [])[:3])
        photos = "".join(f'<img src="{escape(src)}" alt="kare">' for src in ims) or "<p>Kare alınamadı (ffmpeg veya kesit yok).</p>"
        rows.append(f"<article><h2>{escape(m.get('yayinci','?'))} · {escape(o['olay_id'])}</h2>"
                    f"<b>{d.get('yayin_puani','—')}/100 · {escape(str(d.get('yayin_sinif','?')))}</b> — {escape(d.get('gerekce',''))}"
                    f"<p>Süre {p.get('gercek_sure_sn','?')} sn · başlangıç {escape(p.get('baslangic_nedeni','?'))} · bitiş {escape(p.get('bitis_nedeni','?'))}</p>"
                    f'<p>{escape(msgs)}</p><div class="frames">{photos}</div>'
                    f"<p>Etiket: <code>python tools/kesit_degerlendir.py --etiket '{escape(o['olay_id'])}=gercek'</code> veya <code>=sahte</code></p></article>")
    html = "<!doctype html><meta charset='utf-8'><title>Kesit inceleme</title><style>body{font:16px sans-serif;max-width:1000px;margin:2em auto;background:#111;color:#eee}article{padding:1em;margin:1em 0;background:#222;border-radius:12px}.frames{display:flex;gap:8px}.frames img{width:160px;height:auto;object-fit:contain}</style>" + "\n".join(rows)
    (target / "index.html").write_text(html, encoding="utf-8")


def etiketle(anahtar, etiket, sebep=""):
    bulunan = next((x for x in oku_olaylar() if x["olay_id"] == anahtar), None)
    if not bulunan:
        raise SystemExit(f"Olay bulunamadı: {anahtar}")
    m = bulunan["meta"]
    c = {"yayinci": m["yayinci"], "an": bulunan["an"], "tur": m.get("tur", "hiz"),
         "guc": m.get("guc_puani", 0), "z": m.get("z_puani"), "normal": m.get("normal_hiz_msj_sn"),
         "tepe_hiz": m.get("tepe_hiz_msj_sn", 0), "tepki_merkez": bulunan["ps"].get("tepki_an_epoch", bulunan["an"]),
         "pencere_mesaj": m.get("pencere_mesaj_sayisi", 0), "etkilesim_puani": m.get("etkilesim_puani", 0),
         "katilimci_sayisi": m.get("katilimci_sayisi", 0), "tepki_orani": m.get("tepki_orani", 0),
         "klip_sayisi": m.get("klip_linki_sayisi", 0), "en_cok": [[x.get("mesaj", ""), x.get("adet", 0)] for x in m.get("en_cok_yazilanlar", [])],
         "vod_sn": m.get("vod_sn"), "yayin_puani": bulunan["deger"].get("yayin_puani"),
         "yayin_sinif": bulunan["deger"].get("yayin_sinif"), "yayin_ozellikleri": bulunan["deger"].get("ozellik"),
         "kesit_suresi": bulunan["ps"].get("gercek_sure_sn"), "baslangic_nedeni": bulunan["ps"].get("baslangic_nedeni"),
         "bitis_nedeni": bulunan["ps"].get("bitis_nedeni")}
    olaylar.etiket_yaz(c, etiket, sebep)
    print(f"Etiket kaydedildi: {anahtar} = {etiket}")


def kenar_sessizligi(olay):
    try:
        import numpy as np
        from olayani.medya.tepki import enerji_serisi
        db = np.asarray(enerji_serisi(olay["path"] / "kesit.mp4", .1), dtype=float)
        db = db[np.isfinite(db)]
        if len(db) < 10:
            return None, None
        q, hi = np.percentile(db, [8, 75]); esik = q + min(16, max(6, (hi - q) * .32))
        quiet = db <= esik
        lead = 0
        for x in quiet:
            if not x: break
            lead += 1
        tail = 0
        for x in quiet[::-1]:
            if not x: break
            tail += 1
        return lead * .1, tail * .1
    except Exception:
        return None, None


def altin_raporu(items):
    labels = {}
    for e in olaylar.etiketleri_oku():
        labels[e.get("olay_id")] = e.get("etiket")
    reviewed = [x for x in items if x["olay_id"] in labels and labels[x["olay_id"]] in ("gercek", "sahte")]
    top = reviewed[:5]
    precision = sum(labels[x["olay_id"]] == "gercek" for x in top) / 5
    baslar = [x["ps"].get("baslangic_nedeni") for x in reviewed]
    bitler = [x["ps"].get("bitis_nedeni") for x in reviewed]
    dogal_bas = sum(x != "yedek" for x in baslar) / max(1, len(baslar))
    dogal_bit = sum(x not in ("yedek", "max_sure") for x in bitler) / max(1, len(bitler))
    kenarlar = [kenar_sessizligi(x) for x in reviewed]
    baslar_sessiz = [x[0] for x in kenarlar if x[0] is not None]
    bitler_sessiz = [x[1] for x in kenarlar if x[1] is not None]
    print(f"Etiketli olay: {len(reviewed)} | precision@5: {precision:.3f} ({sum(labels[x['olay_id']] == 'gercek' for x in top)}/5)")
    print(f"Doğal başlangıç oranı: {dogal_bas:.1%} | doğal bitiş oranı: {dogal_bit:.1%}")
    if baslar_sessiz:
        print(f"Klip başı/sonu ortalama sessizlik: {sum(baslar_sessiz)/len(baslar_sessiz):.2f}s / {sum(bitler_sessiz)/len(bitler_sessiz):.2f}s")
    else:
        print("Kenar sessizliği ölçülemedi (ffmpeg/ses dosyası gerekli).")
    print("Cümle ortası oranı yerine doğal sınır nedenleri vekil ölçü olarak kullanılıyor; Whisper segment hizası kayıtlı değil.")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--son", type=int, default=50, help="incelemeye alınacak son olay sayısı")
    ap.add_argument("--cikti", type=Path, default=ROOT / "review", help="HTML çıktı klasörü")
    ap.add_argument("--etiket", help="olay_id=gercek|sahte")
    ap.add_argument("--sebep", default="", help="kısa insan değerlendirmesi")
    ap.add_argument("--rapor", action="store_true", help="etiketli altın set özetini yaz")
    a = ap.parse_args()
    if a.etiket:
        key, sep, value = a.etiket.partition("=")
        if not sep or value not in ("gercek", "sahte", "incelenmedi"):
            ap.error("--etiket olay_id=gercek|sahte|incelenmedi biçiminde olmalı")
        etiketle(key, value, a.sebep)
    items = oku_olaylar()[:max(0, a.son)]
    if a.rapor:
        altin_raporu(oku_olaylar())
    else:
        for i, x in enumerate(items, 1):
            d, p = x["deger"], x["ps"]
            print(f"{i:>3}. {d.get('yayin_puani', 0):>5} {d.get('yayin_sinif','?')} {x['olay_id']}  {p.get('gercek_sure_sn','?')}sn  {p.get('baslangic_nedeni','?')} → {p.get('bitis_nedeni','?')}")
        indeks_yaz(items, a.cikti)
        print(f"HTML inceleme: {a.cikti / 'index.html'}")


if __name__ == "__main__":
    main()
