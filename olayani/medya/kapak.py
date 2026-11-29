"""kapak.jpg (1080x1920) + kapak_kucuk.jpg (144x256): tepki anından kare."""
import json, os, subprocess
from pathlib import Path

from .arac import kesit_bilgisi, log, calistir

KUCUK = (144, 256)  # tasarim §16


def _json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return {}


def olay_sn_oku(klasor):
    """Kesit.mp4 içinde olay anı (sn) ya da None: kesit_durumu.json pencere/ofset, sonra meta.json."""
    klasor = Path(klasor)
    d = _json(klasor / "kesit_durumu.json")
    once = ((d.get("pencere") or {}).get("kesit") or {}).get("once_sn")
    if isinstance(once, (int, float)):
        return max(0.0, float(once) - float(d.get("gercek_baslangic_ofseti") or 0))
    for ad in ("kesit_durumu.json", "meta.json"):
        j = _json(klasor / ad)
        for k in ("olay_ofset_sn", "olay_an_sn", "kesitte_olay_sn"):
            if isinstance(j.get(k), (int, float)):
                return float(j[k])
    return None


def _an(klasor, sure):
    """(saniye, kaynak). Tepki -> kesitteki olay ofseti -> orta."""
    t = (_json(klasor / "uretim_medya.json").get("tepki") or {})
    if t.get("baslangic_sn") is not None:
        bas, bit = float(t["baslangic_sn"]), float(t.get("bitis_sn") or t["baslangic_sn"] + 1)
        return (bas + bit) / 2, "tepki"
    o = olay_sn_oku(klasor)
    if o is not None:
        return o, "olay_ofset"
    return sure / 2, "orta"


def _kare(kesit, an, hedef, gen, yuk, kalite):
    # ortadan 9:16 kırp, ölçekle; -frames:v 1, JPEG q 2 (yüksek)
    vf = f"crop='min(iw,ih*9/16)':'min(ih,iw*16/9)',scale={gen}:{yuk}:flags=lanczos,setsar=1"
    r = calistir(["ffmpeg", "-v", "error", "-nostdin", "-y", "-protocol_whitelist", "file", "-ss", f"{an:.3f}", "-f", "mov", "-i", str(kesit),
                        "-frames:v", "1", "-vf", vf, "-q:v", str(kalite), "-pix_fmt", "yuvj420p", "-f", "image2", str(hedef)], timeout=120)
    if r.returncode != 0 or not Path(hedef).is_file() or Path(hedef).stat().st_size < 500:
        raise RuntimeError(r.stderr.strip()[-200:] or "kare alınamadı")


def kapak_uret(klasor):
    klasor = Path(klasor)
    kesit = klasor / "kesit.mp4"
    out = {"kapak": None, "kapak_kucuk": None, "an_sn": None, "kaynak": None, "hata": None}
    try:
        b = kesit_bilgisi(kesit)
        if not b["video"]:
            raise RuntimeError("videoda görüntü akışı yok")
        an, kay = _an(klasor, b["sure_sn"])
        an = max(0.0, min(an, max(0.0, b["sure_sn"] - 0.1)))
        out["an_sn"], out["kaynak"] = round(an, 2), kay
        buyuk, kucuk = klasor / "kapak.jpg", klasor / "kapak_kucuk.jpg"
        iz = klasor / ".kapak_kaynak"
        try:
            onceki = iz.read_text().strip()
        except OSError:
            onceki = ""
        # tepki bilgisi sonradan geldiyse (önceki kaynak tepki değilse) yeniden üret
        if onceki == kay and all(p.is_file() and p.stat().st_mtime >= kesit.stat().st_mtime for p in (buyuk, kucuk)):
            out.update(kapak=str(buyuk), kapak_kucuk=str(kucuk), atlandi="zaten güncel")
            return out
        for hedef, (g, y), q in ((buyuk, (1080, 1920), 2), (kucuk, KUCUK, 3)):
            gec = hedef.with_name(hedef.stem + ".gecici.jpg")
            try:
                _kare(kesit, an, gec, g, y, q)
                os.replace(gec, hedef)
            finally:
                gec.unlink(missing_ok=True)
        iz.write_text(kay)
        out.update(kapak=str(buyuk), kapak_kucuk=str(kucuk))
    except Exception as e:
        out["hata"] = f"Kapak üretilemedi: {str(e)[:200]}"
        log(f"[kapak] {out['hata']}")
    return out
