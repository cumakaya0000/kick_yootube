"""Kabul ölçümü: altın örnek (Burak Oyunda VOD 01a1f05a, 2:49:15-2:49:23) + mevcut olay kesitleri birlikte puanlanır, sıralama basılır.
Kullanım:  python -m olayani.analiz.altin_olcum [--llm-yok] [--kare N] [--en-fazla N]
Altın örnek kareleri yoksa VOD'dan 160p (yalnız ilgili segmentler) alınır; VOD'a ulaşılamazsa kareler olmadan (ses+transkript) değerlendirilir."""
import json
import sys
import time

from ..kick_api import KOK
from . import birlesik, gorsel, ses_sinyal, vod_ses

KLASOR = birlesik.ALTIN
VOD_URL = "https://kick.com/burakoyunda/videos/01a1f05a-6778-7797-b997-9f986c1e17a6"
VOD_BAS_SN = 2 * 3600 + 48 * 60 + 14        # ses.m4a'nın VOD'daki başlangıcı
ALTIN_BAS, ALTIN_BIT = 2 * 3600 + 49 * 60 + 15, 2 * 3600 + 49 * 60 + 23


def altin_aday(kare_sayisi=5, log=print):
    ses = KLASOR / "ses.m4a"
    sure = birlesik._sure(ses)
    ad = {"kimlik": "ALTIN burakoyunda VOD 2:49:15-2:49:23", "klasor": None, "meta": {}, "yayinci": None, "an": None, "video": None,
          "ses": ses, "kare_kaynak": None, "ofset_sn": VOD_BAS_SN, "sure": sure}
    oz = ses_sinyal.ozet(ses, 0.0, None, n=3)
    tepe = oz["adaylar"][0]["saniye"] if oz["adaylar"] else None
    zam = gorsel.kare_zamanlari(sure, tepe, kare_sayisi)
    d = KLASOR / "kareler"
    kareler = sorted(d.glob("vod_*.jpg")) if d.is_dir() else []
    if len(kareler) < len(zam):
        try:
            r = vod_ses.kare_indir(VOD_URL, [VOD_BAS_SN + t for t in zam], d)
            log(f"altın kareler VOD'dan alındı: {len(r['kareler'])} kare, {r['bayt_indirilen'] / 1e6:.2f} MB")
            kareler = sorted(d.glob("vod_*.jpg"))
        except Exception as e:
            log(f"VOD karesi alınamadı ({str(e)[:80]}); altın örnek karesiz değerlendirilecek.")
    ad["kareler"] = [(t, str(k)) for t, k in zip(zam, kareler)] if len(kareler) >= len(zam) else []
    return ad


def calistir(llm_kullan=True, kare_sayisi=5, en_fazla=12):
    adaylar = [altin_aday(kare_sayisi)]
    for gun in sorted((KOK / "output").iterdir()):
        for k in birlesik.gun_klasorleri(gun.name):
            if (k / "kesit.mp4").is_file() and len(adaylar) <= en_fazla:
                adaylar.append(birlesik.olaydan_aday(k))
    olc = {}
    t0 = time.time()
    birlesik.degerlendir(adaylar, llm_kullan=llm_kullan, kare_sayisi=kare_sayisi, olcum=olc)
    olc["toplam_sn"] = round(time.time() - t0, 1)
    sira = sorted(adaylar, key=lambda a: -a["sonuc"]["puan"])
    for i, a in enumerate(sira, 1):
        s = a["sonuc"]
        print(f"{i:2d}. {s['puan']:5.1f} (sinyal {s['sinyal_puani']:.0f}, llm {s['llm_puani']}) {a['kimlik'][:48]:48s} an={s['saniye']} | {s['gerekce'][:70]}")
    altin = next(i for i, a in enumerate(sira, 1) if a["kimlik"].startswith("ALTIN"))
    print(f"ALTIN SIRA: {altin}/{len(sira)}")
    print(json.dumps(olc, ensure_ascii=False))
    a = adaylar[0]
    print("ALTIN llm:", json.dumps(a.get("llm"), ensure_ascii=False), "| kare:", len(a["kareler"]))
    return sira, olc


def kabul(ilk=3, havuz_sonu=None):
    """AĞSIZ/GPU'SUZ kabul: önbellekteki (aday_onbellek.json) sinyal bileşenleri + LLM çıktılarıyla güncel ağırlıklarla yeniden puanlar;
    altın örnek ilk `ilk` içinde mi? -> (ok, sira, toplam, tablo). Önbellek yoksa/altın yoksa (False, None, 0, []).
    havuz_sonu "YYYY-AA-GG": yalnız o güne kadarki canlı olaylar + altın (sabit havuz; önbellek her yayında büyüdüğü için gerileme
    testi bununla çalışır). None: bütün önbellek (güncel kalite ölçüsü)."""
    from . import ornekler, puan
    onb = ornekler.oku()
    satir = []
    for k, c in onb.items():
        if not c.get("llm") or "sinyal_puani" not in c:
            continue
        if havuz_sonu and k != ornekler.ALTIN_ANAHTAR and not (len(k) > 10 and k[10] == "|" and k[:10] <= havuz_sonu):
            continue
        p = puan.puan(chat=c.get("chat"), ses=c.get("ses"), transkript=c.get("transkript_sinyali"))["puan"]
        satir.append((birlesik.son_puan(p, c["llm"]["puan"], chat_var=c.get("chat") is not None), k, p, c["llm"]["puan"]))
    satir.sort(reverse=True)
    sira = next((i for i, (_, k, _, _) in enumerate(satir, 1) if k == ornekler.ALTIN_ANAHTAR), None)
    return (sira is not None and sira <= ilk), sira, len(satir), satir


if __name__ == "__main__":
    arg = sys.argv[1:]
    if "--kabul" in arg:
        ok, sira, n, tablo = kabul(havuz_sonu=arg[arg.index("--havuz-sonu") + 1] if "--havuz-sonu" in arg else None)
        for i, (sp, k, sin, lp) in enumerate(tablo[:8], 1):
            print(f"{i:2d}. {sp:5.1f} (sinyal {sin:.0f}, llm {lp}) {k}")
        print(f"ALTIN SIRA: {sira}/{n} -> {'KABUL' if ok else 'RED'}")
        raise SystemExit(0 if ok else 1)
    calistir(llm_kullan="--llm-yok" not in arg, kare_sayisi=int(arg[arg.index("--kare") + 1]) if "--kare" in arg else 5,
             en_fazla=int(arg[arg.index("--en-fazla") + 1]) if "--en-fazla" in arg else 12)
