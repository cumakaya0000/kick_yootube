"""VOD'dan yalnız gereken aralığın SESİ. Kick master'ında audio-only varyant YOK (2026-11-26 doğrulandı) →
en düşük video varyantının (160p, ~230 kbps) segmentleri indirilir, `ffmpeg -vn -c:a copy` ile ses çıkar.
Kibar kullanım/proxy/doğrulama olayani.kesit.kaynak ile aynı (<=1 istek/sn, 403/429 → Engel)."""
import re
import shutil
import tempfile
from pathlib import Path

from ..kesit import kaynak
from ..medya import arac

VOD_RE = re.compile(r"^https://kick\.com/[0-9A-Za-z_-]{1,40}/videos/[0-9a-f-]{36}\Z")


def vod_bilgi(vod_url):
    """-> {'baslangic_unix', 'sure', 'baslik', 'formatlar': [(yukseklik, fps, id, url)]} (yüksekten alçağa)."""
    if not VOD_RE.match(vod_url):
        raise kaynak.Gecici("Geçersiz VOD adresi.", "bilinmiyor")
    with kaynak._ydl() as y:
        info = y.extract_info(vod_url, download=False)
    f = kaynak.formatlar(vod_url, "hepsi")
    return {"baslangic_unix": float(info.get("timestamp") or 0), "sure": float(info.get("duration") or 0),
            "baslik": info.get("title") or "", "formatlar": f}


def ses_indir(vod_url, bas_sn, bit_sn, hedef, iptal=lambda: False):
    """VOD başından bas_sn..bit_sn aralığının sesini hedef (.m4a) dosyasına yazar (yeniden kodlamadan).
    -> {'bayt_indirilen','sure','hedef','kalite','segment'}"""
    bilgi = vod_bilgi(vod_url)
    kal = bilgi["formatlar"][-1]                      # en düşük video varyantı
    sess = kaynak.oturum()
    segs, _ = kaynak.playlist_oku(sess, kal[3], vod=True)
    if not segs:
        raise kaynak.VodYok("Playlist boş.")
    t0 = segs[0].bas
    sec = kaynak.secim(segs, t0 + bas_sn, t0 + bit_sn)
    if not sec:
        raise kaynak.VodYok("İstenen aralıkta segment yok.")
    hedef = Path(hedef)
    hedef.parent.mkdir(parents=True, exist_ok=True)
    hiz, toplam = kaynak.Hiz(), 0
    with tempfile.TemporaryDirectory(prefix="vodses_", dir=hedef.parent) as td:
        td = Path(td)
        for s in sec:
            toplam += kaynak.segment_indir(sess, s, td / f"{s.idx:06d}.ts", 0, hiz, iptal)
        liste = td / "liste.txt"
        liste.write_text("".join(f"file '{p.name}'\n" for p in sorted(td.glob("*.ts"))))
        tmp = td / "ses.m4a"
        r = arac.calistir(["ffmpeg", "-nostdin", "-v", "error", "-f", "concat", "-safe", "0",
                          "-i", str(liste), "-vn", "-c:a", "copy", "-y", str(tmp)], timeout=300, rss_mb=1500)
        if r.returncode != 0 or not tmp.is_file():
            raise kaynak.Gecici("ffmpeg ses çıkaramadı.", "dosya_bozuk")
        shutil.move(str(tmp), hedef)
    sure = sec[-1].bit - sec[0].bas
    return {"bayt_indirilen": toplam, "sure": sure, "hedef": str(hedef), "kalite": kal[2], "segment": len(sec),
            "vod_ofset_bas": sec[0].bas - t0}


def kare_indir(vod_url, sn_listesi, hedef_dizin, genislik=384):
    """VOD başından verilen saniyelerdeki (en düşük kalite, 160p) kareleri hedef_dizin/vod_NN.jpg olarak yazar.
    Yalnız ilgili segmentler inilir (segment başına ~300 KB). -> {'kareler': [(sn, yol)], 'bayt_indirilen'}"""
    bilgi = vod_bilgi(vod_url)
    kal = bilgi["formatlar"][-1]
    sess = kaynak.oturum()
    segs, _ = kaynak.playlist_oku(sess, kal[3], vod=True)
    if not segs:
        raise kaynak.VodYok("Playlist boş.")
    t0, hiz, toplam, kareler = segs[0].bas, kaynak.Hiz(), 0, []
    hedef_dizin = Path(hedef_dizin)
    hedef_dizin.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="vodkare_", dir=hedef_dizin) as td:
        td = Path(td)
        for i, sn in enumerate(sn_listesi, 1):
            sec = kaynak.secim(segs, t0 + sn, t0 + sn + 0.01)
            if not sec:
                continue
            s = sec[0]
            ts = td / f"{s.idx:06d}.ts"
            if not ts.exists():
                toplam += kaynak.segment_indir(sess, s, ts, 0, hiz, lambda: False)
            yol = hedef_dizin / f"vod_{i:02d}.jpg"
            r = arac.calistir(["ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "1", "-ss", f"{max(0.0, sn - (s.bas - t0)):.2f}",
                              "-i", str(ts), "-frames:v", "1", "-vf", f"scale={int(genislik)}:-2", "-q:v", "4", str(yol)], timeout=60, rss_mb=1500)
            if r.returncode == 0 and yol.is_file():
                kareler.append((float(sn), str(yol)))
    return {"kareler": kareler, "bayt_indirilen": toplam}
