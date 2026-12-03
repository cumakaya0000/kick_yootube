"""Medya paketi: kesit.mp4 -> tepki.mp4, ses_ham, ses_kurgu.wav, taslak.mp4.

Giriş noktası: kesit_isle(klasor, ilerleme=None) -> dict
Yardımcılar:   kesit_bilgisi(yol), mp4_mu_gecerli(yol)
"""
import json, os, time
from pathlib import Path

from . import ses as _ses, taslak as _taslak, tepki as _tepki
from .kapak import kapak_uret, olay_sn_oku
from .kesim import segmentlerden_kes, dogrula
from .ayar import AYAR, ayar_al
from .arac import kesit_bilgisi, log, mp4_mu_gecerli

def oto_edit_uret(*a, **k):
    """Bkz. olayani.medya.oto_edit.oto_edit_uret (tembel içe aktarma)."""
    from .oto_edit import oto_edit_uret as _f
    return _f(*a, **k)


__all__ = ["oto_edit_uret", "kesit_isle", "kesit_bilgisi", "mp4_mu_gecerli", "AYAR", "segmentlerden_kes", "dogrula", "kapak_uret"]


def _simdi():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _guncel(hedef, *kaynaklar):
    h = Path(hedef)
    return h.is_file() and all(h.stat().st_mtime >= Path(k).stat().st_mtime for k in kaynaklar if Path(k).exists())


def _yaz_json(yol, d):
    gecici = Path(str(yol) + ".gecici")
    gecici.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(gecici, yol)


def kesit_isle(klasor, ilerleme=None, ayar=None):
    klasor = Path(klasor)
    a = ayar_al(ayar)
    t_basla = time.time()
    sonuc = {"durum": "uretiliyor", "baslangic": _simdi(), "tepki": None, "ses_ham": None, "ses_kurgu": None,
             "taslak": None, "kapak": None, "hatalar": [], "sure_sn": None}
    jyol = klasor / "uretim_medya.json"

    def bildir(adim, yuzde):
        if ilerleme:
            try:
                ilerleme(adim, int(yuzde))
            except Exception:
                pass
        sonuc["adim"], sonuc["yuzde"] = adim, int(yuzde)
        try:
            _yaz_json(jyol, sonuc)
        except OSError:
            pass

    def hata(adim, e):
        log(f"[{adim}] HATA: {e}")
        sonuc["hatalar"].append(f"{adim}: {e}")

    kesit = klasor / "kesit.mp4"
    bildir("basliyor", 0)
    if not kesit.is_file():
        hata("kesit", "kesit.mp4 yok")
        return _bitir(sonuc, jyol, t_basla, bildir)
    try:
        bilgi = kesit_bilgisi(kesit)
        if not bilgi["video"]:
            raise RuntimeError("videoda görüntü akışı yok")
        sonuc["kaynak"] = bilgi
    except Exception as e:
        hata("kesit_bilgisi", e)
        return _bitir(sonuc, jyol, t_basla, bildir)
    ses = bilgi["ses"]
    sure = bilgi["sure_sn"]
    log(f"kesit_isle başladı: {klasor} {bilgi['video']['genislik']}x{bilgi['video']['yukseklik']} {bilgi['video']['fps']:.2f}fps {sure}sn")

    def alt(bas, son):
        return lambda y: bildir(alt.ad, bas + (son - bas) * y / 100)

    def calis(ad, hedef_ad, bas, son, fonk, *kaynaklar):
        """Geçici adla üret, doğrula, atomik adlandır. Güncel çıktı varsa atlar."""
        hedef = klasor / hedef_ad
        if _guncel(hedef, kesit, *kaynaklar) and (not hedef_ad.endswith(".mp4") or mp4_mu_gecerli(hedef)):
            bildir(ad, son)
            return {"yol": str(hedef), "atlandi": "zaten güncel"}
        p = Path(hedef_ad)
        gecici = klasor / f"{p.stem}.gecici{p.suffix}"
        alt.ad = ad
        try:
            ek = fonk(str(gecici), alt(bas, son)) or {}
            if hedef_ad.endswith(".mp4") and not mp4_mu_gecerli(gecici):
                raise RuntimeError("üretilen dosya doğrulanamadı")
            os.replace(gecici, hedef)
            bildir(ad, son)
            return {"yol": str(hedef), "boyut_bayt": hedef.stat().st_size, **ek}
        except Exception as e:
            gecici.unlink(missing_ok=True)
            hata(ad, e)
            return None

    # 1) tepki analizi
    tepki_bilgi = None
    bildir("tepki_analiz", 3)
    try:
        if not ses:
            tepki_bilgi = {"baslangic_sn": 0.0, "bitis_sn": round(min(sure, a["tepki"]["sure_sn"]), 2), "enerji_db": None,
                           "not": "kesitte ses yok; tepki ilk saniyelerden alındı"}
        else:
            db = _tepki.enerji_serisi(kesit, a["tepki"]["adim_sn"])
            tepki_bilgi = _tepki.tepki_bul(db, a["tepki"]["adim_sn"], a["tepki"]["sure_sn"], a["tepki"]["onceki_sn"],
                                           a["tepki"]["sicrama_agirlik"], a["tepki"]["onset_pay_sn"])
        tepki_bilgi["zaman_uyumu"] = _tepki.uyum_kontrol(klasor, tepki_bilgi, a["uyum_tolerans_sn"])
    except Exception as e:
        hata("tepki_analiz", e)
    if tepki_bilgi:
        def f_tepki(g, il):
            k = _tepki.tepki_kes(str(kesit), g, tepki_bilgi["baslangic_sn"], tepki_bilgi["bitis_sn"],
                                 a["tepki"]["crf"], a["tepki"]["preset"], il)
            return {"ses": k}
        r = calis("tepki", "tepki.mp4", 8, 25, f_tepki)
        sonuc["tepki"] = {**tepki_bilgi, **(r or {"yol": None})}
        if r and ses is None:
            sonuc["tepki"]["uyari"] = "ses yok"

    # 2) ses_ham
    if ses:
        ext = _ses.ham_uzanti(ses["codec"])
        r = calis("ses_ham", "ses_ham" + ext, 25, 35, lambda g, il: _ses.ham_kes(str(kesit), g, il, sure) or
                  {"codec": ses["codec"], "kanal": ses["kanal"], "ornekleme": ses["ornekleme"],
                   "not": "yeniden kodlanmadan kopya" + ("" if ext == ".m4a" else f" (kaynak {ses['codec']}, {ext})")})
        sonuc["ses_ham"] = r
        r = calis("ses_kurgu", "ses_kurgu.wav", 35, 45, lambda g, il: _ses.kurgu_yaz(
            str(kesit), g, a["ses_kurgu"]["ornekleme"], a["ses_kurgu"]["codec"], il, sure) or
            {"codec": a["ses_kurgu"]["codec"], "ornekleme": a["ses_kurgu"]["ornekleme"], "kanal": ses["kanal"]})
        sonuc["ses_kurgu"] = r
    else:
        sonuc["ses_ham"] = sonuc["ses_kurgu"] = {"yol": None, "atlandi": "kesitte ses akışı yok"}

    # 3) taslak
    if tepki_bilgi:
        pngler = sorted((klasor / "yorumlar").glob("*.png")) if (klasor / "yorumlar").is_dir() else []
        ozet = {}

        def f_taslak(g, il):
            ozet.update(_taslak.uret(str(kesit), g, bilgi, tepki_bilgi, klasor / "yorumlar", a["taslak"], il))
            return ozet
        r = calis("taslak", "taslak.mp4", 45, 98, f_taslak, *pngler)
        sonuc["taslak"] = r
    # işaretler (oynatıcı zaman çubuğu)
    try:
        ol = olay_sn_oku(klasor)
        sonuc["olay_sn"] = None if ol is None else round(min(ol, sure), 2)
        sonuc["tepki_sn"] = round(tepki_bilgi["baslangic_sn"], 2) if tepki_bilgi else None
        tz = sonuc.get("taslak") or {}
        if tz.get("bolumler_kaynak"):
            ad = {"A": "tepki", "B": "olay", "C": "tepki_yorum"}
            g = a["taslak"]["gecis_sn"]
            t, liste = 0.0, []
            for k in "ABC":
                s0, s1 = tz["bolumler_kaynak"][k]
                liste.append({"ad": ad[k], "bas_sn": round(t, 2), "bit_sn": round(t + s1 - s0, 2),
                              "baslangic_sn": round(t, 2), "bitis_sn": round(t + s1 - s0, 2)})
                t += s1 - s0 - g
            tz["bolumler"] = liste
            b0 = tz["bolumler_kaynak"]["B"][0]
            ol_t = sonuc["olay_sn"]
            tz["olay_sn"] = round(liste[1]["bas_sn"] + ol_t - b0, 2) if ol_t is not None and b0 <= ol_t <= tz["bolumler_kaynak"]["B"][1] else 0.0
            tz["tepki_sn"] = liste[2]["bas_sn"]
    except Exception as e:
        hata("isaretler", e)
    # 4) kapak (tepki anından; tepki bulunduktan sonra)
    bildir("kapak", 99)
    try:
        _yaz_json(jyol, sonuc)  # kapak_uret tepki bilgisini buradan okur
        sonuc["kapak"] = kapak_uret(klasor)
        if sonuc["kapak"].get("hata"):
            hata("kapak", sonuc["kapak"]["hata"])
    except Exception as e:
        hata("kapak", e)
    return _bitir(sonuc, jyol, t_basla, bildir)


def _bitir(sonuc, jyol, t_basla, bildir):
    sonuc["sure_sn"] = round(time.time() - t_basla, 1)
    sonuc["durum"] = "hata" if sonuc["hatalar"] else "tamam"
    sonuc["bitis"] = _simdi()
    bildir("bitti" if not sonuc["hatalar"] else "hata", 100)
    log(f"kesit_isle bitti durum={sonuc['durum']} sure={sonuc['sure_sn']}s hatalar={sonuc['hatalar']}")
    return sonuc
