"""Altın örnek ölçümü: Whisper ve LLM tek tek (aynı anda iki model yok), nice/ionice altında.
Kullanım:  ionice -c3 nice -n19 .venv/bin/python -m olayani.analiz.olcum [whisper|llm|hepsi]"""
import json
import subprocess
import sys
import time

from ..kick_api import KOK
from . import _olcum, llm, modeller, transkript

KLASOR = KOK / "data/analiz/altin/burakoyunda_01a1f05a"
VOD_BAS_SN = 2 * 3600 + 48 * 60 + 14            # ses.m4a VOD 2:48:14'te başlıyor


def sure_ses(yol):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(yol)],
                                capture_output=True, text=True).stdout)


def whisper_olc():
    ses = KLASOR / "ses.m4a"
    sonuc = {"vram_once_mb": _olcum.vram_mb()}
    with _olcum.VramIzleyici() as v:
        t0 = time.time()
        m = transkript.yukle()
        sonuc["yukleme_sn"] = round(time.time() - t0, 2)
        t1 = time.time()
        seg = transkript.cozumle(m, ses, VOD_BAS_SN)
        sonuc["islem_sn"] = round(time.time() - t1, 2)
        sonuc["ses_sn"] = round(sure_ses(ses), 1)
        sonuc["gercek_zaman_kati"] = round(sonuc["ses_sn"] / sonuc["islem_sn"], 1)
        sonuc["rss_tepe_mb"] = _olcum.tepe_rss_mb()
        m = None
        transkript.bosalt(m)
    time.sleep(1.5)
    sonuc.update(vram_tepe_mb=v.tepe, vram_fark_tepe_mb=v.fark, vram_sonra_mb=_olcum.vram_mb(), segment=len(seg))
    transkript.yaz(seg, KLASOR / "transkript.txt")
    return sonuc


def llm_olc():
    metin = (KLASOR / "transkript.txt").read_text(encoding="utf-8")
    sonuc = {"vram_once_mb": _olcum.vram_mb()}
    with _olcum.VramIzleyici() as v:
        s = llm.Sunucu()
        sonuc["yukleme_sn"] = round(s.baslat(), 2)
        try:
            cikti, olc = llm.degerlendir(s, metin, "Chat kaydı yok.")
            sonuc["rss_tepe_mb"] = _olcum.tepe_rss_mb(s.pid())
        finally:
            s.durdur()
    time.sleep(2)
    sonuc.update(olc)
    sonuc.update(vram_tepe_mb=v.tepe, vram_fark_tepe_mb=v.fark, vram_sonra_mb=_olcum.vram_mb())
    (KLASOR / "llm.json").write_text(json.dumps({"sonuc": cikti, "olcum": sonuc}, ensure_ascii=False, indent=2), encoding="utf-8")
    return cikti, sonuc


if __name__ == "__main__":
    modeller.dusuk_oncelik()
    ne = sys.argv[1] if len(sys.argv) > 1 else "hepsi"
    if ne in ("whisper", "hepsi"):
        print("WHISPER", json.dumps(whisper_olc(), ensure_ascii=False))
    if ne in ("llm", "hepsi"):
        print("LLM", json.dumps(llm_olc(), ensure_ascii=False))
