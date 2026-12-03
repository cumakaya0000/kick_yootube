"""Aday an için düşük çözünürlüklü kareler (LLM görsel girdisi). Veri/disk: kare başına ~15-30 KB."""
from pathlib import Path

from ..medya import arac


def kare_zamanlari(sure, vurgu_sn=None, n=5):
    """n kare zamanı (kesit içi sn): vurgu anının (ses/chat tepesi) çevresinde yoğun, kesit başı/sonu da dahil."""
    n = max(1, min(6, int(n)))
    if sure <= 0:
        return [0.0]
    v = sure * 0.6 if vurgu_sn is None else max(0.0, min(sure, vurgu_sn))
    ofs = {1: [0], 2: [-3, 1], 3: [-6, -1, 3], 4: [-9, -4, -1, 3], 5: [-12, -6, -2, 0.5, 4], 6: [-14, -8, -4, -1.5, 0.5, 4]}[n]
    z = sorted({round(max(0.3, min(sure - 0.3, v + o)), 2) for o in ofs})
    return z


def kareler_cikar(video, zamanlar, hedef_dizin, genislik=384, onek="kare"):
    """video: yerel mp4/ts. -> [(sn, yol)] (başarısız kareler atlanır). Tek iş parçacıklı, düşük öncelik (arac.calistir)."""
    hedef_dizin = Path(hedef_dizin)
    hedef_dizin.mkdir(parents=True, exist_ok=True)
    sonuc = []
    for i, t in enumerate(zamanlar, 1):
        yol = hedef_dizin / f"{onek}_{i:02d}.jpg"
        r = arac.calistir(["ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "1", "-ss", f"{t:.2f}", "-i", str(video),
                           "-frames:v", "1", "-vf", f"scale={int(genislik)}:-2", "-q:v", "4", str(yol)], timeout=60, rss_mb=1500)
        if r.returncode == 0 and yol.is_file() and yol.stat().st_size > 500:
            sonuc.append((t, str(yol)))
    return sonuc
