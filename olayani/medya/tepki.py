"""Tepki anı tespiti (ses enerjisi) + tepki.mp4 kesimi."""
import array, json, math, re, subprocess
from datetime import datetime
from pathlib import Path

from .arac import ffmpeg_calistir, log, calistir, video_kodlayici, kodla_calistir


def enerji_serisi(yol, adim=0.1, ornekleme=16000):
    """Mono 16 kHz çözüp her `adim` sn için dB (dBFS, güç ortalaması) listesi döner."""
    r = calistir(["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file", "-f", "mov", "-i", str(yol), "-map", "0:a:0", "-vn", "-ac", "1",
                        "-ar", str(ornekleme), "-f", "s16le", "-"], ikili=True, timeout=600)
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("ses çözülemedi: " + r.stderr.decode(errors="ignore")[-200:])
    s = array.array("h")
    s.frombytes(r.stdout[: len(r.stdout) // 2 * 2])
    n = int(ornekleme * adim)
    out = []
    for i in range(0, len(s) - n + 1, n):
        kar = s[i:i + n]
        ms = sum(x * x for x in kar) / n
        out.append(10 * math.log10(ms / 1073741824 + 1e-10))  # 32768^2 = 2^30
    return out


def tepki_bul(db, adim=0.1, sure=1.5, onceki=3.0, agirlik=0.8, onset_pay=0.25, bas_min_sn=2.0, aralik=None):
    """En yüksek ve ani artışlı `sure` sn'lik pencereyi bulur. Sürekli yüksek müzik düşük puan alır
    (puan = pencere seviyesi + ağırlık * önceki saniyelere göre artış).
    bas_min_sn: kesit başındaki ilk saniyeler aday olmaz (öncesi yok, sessizlikten "sıçrama" sahte çıkar).
    aralik: (a, b) sn; verilirse tepe yalnız bu aralıkta aranır (olay anı çevresi); aday yoksa tüm kesite bakılır."""
    n = len(db)
    w = max(1, int(round(sure / adim)))
    if n <= w:
        return {"baslangic_sn": 0.0, "bitis_sn": round(n * adim, 2), "enerji_db": round(max(db), 1) if db else None,
                "artis_db": 0.0, "puan": None, "not": "kesit tepki süresinden kısa"}
    p = [10 ** (x / 10) for x in db]
    ps = [0.0]
    for x in p:
        ps.append(ps[-1] + x)
    medyan_genel = sorted(db)[n // 2]
    en = None
    for i in range(0, n - w + 1):
        if i * adim < bas_min_sn and n * adim > bas_min_sn + 3 * sure:
            continue
        if aralik and not (aralik[0] <= i * adim <= aralik[1]):
            continue
        seviye = 10 * math.log10(max((ps[i + w] - ps[i]) / w, 1e-10))
        k = max(0, i - int(onceki / adim))
        onc = sorted(db[k:i])[len(db[k:i]) // 2] if i - k >= 3 else medyan_genel
        artis = max(0.0, seviye - onc)
        puan = seviye + agirlik * artis
        if en is None or puan > en[0] + 1e-9:
            en = (puan, i, seviye, artis)
    if en is None and aralik:     # aralıkta aday yok: aralıksız yeniden bak
        return tepki_bul(db, adim, sure, onceki, agirlik, onset_pay, bas_min_sn, None)
    puan, i, seviye, artis = en
    bas = max(0.0, i * adim - onset_pay)
    return {"baslangic_sn": round(bas, 2), "bitis_sn": round(min(n * adim, bas + sure), 2),
            "tepe_sn": round(i * adim, 2), "enerji_db": round(seviye, 1), "artis_db": round(artis, 1),
            "puan": round(puan, 1)}


def _saniye(s):
    h, m, sn = (int(x) for x in s.split(":"))
    return h * 3600 + m * 60 + sn


def uyum_kontrol(klasor, tepki, tolerans):
    """meta.json (tepe_saati) + kesit_bekliyor.txt (önerilen başlangıç saati) ile zaman tutarlılığı."""
    d = {"durum": "bilinmiyor", "aciklama": "kesitin gerçek zamanı bilinmiyor"}
    try:
        meta = json.loads((Path(klasor) / "meta.json").read_text(encoding="utf-8"))
        tepe = meta.get("tepe_saati") or meta.get("kick_saati")
        txt = Path(klasor) / "kesit_bekliyor.txt"
        bas = None
        if meta.get("kesit_baslangic_saati"):
            bas = datetime.fromisoformat(meta["kesit_baslangic_saati"])
            bas = _saniye(bas.strftime("%H:%M:%S"))
        elif txt.exists():
            for satir in txt.read_text(encoding="utf-8").splitlines():
                if re.search(r"[Öö]nerilen kesit ba[sş]lang", satir):
                    m = re.search(r":\s*(\d{2}:\d{2}:\d{2})\b", satir)
                    if m:
                        bas = _saniye(m.group(1))
                        break
        if tepe and bas is not None:
            t = _saniye(datetime.fromisoformat(tepe).strftime("%H:%M:%S"))
            beklenen = (t - bas) % 86400
            fark = tepki["baslangic_sn"] - beklenen
            d = {"durum": "tutarli" if abs(fark) <= tolerans else "tutarsiz", "beklenen_sn": beklenen,
                 "bulunan_sn": tepki["baslangic_sn"], "fark_sn": round(fark, 1),
                 "aciklama": "chat tepe saati ile ses tepkisi farkı (kesit başlangıcı kesit_bekliyor.txt'ye göre)"}
    except Exception as e:
        d["aciklama"] += f" ({e})"
    return d


def tepki_kes(kesit, hedef, bas, bitis, crf=17, preset="veryfast", ilerle=None):
    """Kare doğruluğu için libx264 CRF; ses kopya (olmazsa AAC 256k). Çözünürlük/fps değişmez."""
    sure = round(bitis - bas, 3)
    def temel(nv):
        return (["-ss", f"{bas:.3f}", "-f", "mov", "-i", kesit, "-t", f"{sure:.3f}", "-map", "0:v:0", "-map", "0:a:0?"]
                + video_kodlayici(crf, preset, nv) + ["-fps_mode", "passthrough"])
    son = ["-movflags", "+faststart", "-f", "mp4", hedef]
    try:
        kodla_calistir(lambda nv: temel(nv) + ["-c:a", "copy"] + son, "tepki", sure, ilerle)
        return "ses kopya"
    except RuntimeError as e:
        if "bellek" in str(e):
            raise
        log(f"[tepki] ses kopyası olmadı, AAC 256k: {e}")
        kodla_calistir(lambda nv: temel(nv) + ["-c:a", "aac", "-b:a", "256k"] + son, "tepki", sure, ilerle)
        return "AAC 256k (kopya mümkün değildi)"
