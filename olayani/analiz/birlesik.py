"""Birleşik değerlendirme: aday anda KARELER + Whisper transkripti + chat sinyali + ses sinyali -> LLM (Gemma 3 4B, görsel) ->
puan 0-100, gerekçe, kesit içi tam saniye, kanca. Son puan = sinyal puanı ile LLM puanının ağırlıklı ortalaması (config analiz.son).
Model yoksa/çökerse sinyal puanıyla devam (hata log'a, sessizce). Hiçbir an elenmez; yalnız puan/sıra.
Sıra: Whisper yüklenir -> hepsi çözülür -> bellekten çıkar -> llama-server (görsel) -> hepsi değerlendirilir -> kapanır (GPU'da tek model).
Komut satırı: python -m olayani.analiz.birlesik [gun YYYY-AA-GG | klasor YOL... | altin] [--yeniden]"""
import gc
import json
import logging
import os
import re
import sys
import time
from pathlib import Path

from .. import sistem
from ..kick_api import KOK, ayar_oku
from . import _olcum, chat_sinyal, gorsel, llm, modeller, ornekler, puan, ses_sinyal, transkript

log = logging.getLogger("olayani.analiz")
DURUM = KOK / "data" / "analiz" / "durum.json"
ALTIN = KOK / "data" / "analiz" / "altin" / "burakoyunda_01a1f05a"
VARSAYILAN = {"son": {"sinyal": 0.4, "llm": 0.6}, "son_chatsiz": {"sinyal": 0.25, "llm": 0.75}, "ornek_kullan": True, "videoluk_esik": 50, "kare_sayisi": 5, "kare_genislik": 384, "llm_kullan": True,
              "min_bos_mb": 4000, "bellek_bekle_dk": 120, "durdur_bos_mb": 700}
EMOTE = re.compile(r"\[emote:\d+:([^\]]+)\]")


def ayar():
    a = json.loads(json.dumps(VARSAYILAN))
    try:
        ham = ayar_oku().get("analiz") or {}
        for k in ("videoluk_esik", "kare_sayisi", "kare_genislik", "llm_kullan", "min_bos_mb", "bellek_bekle_dk", "durdur_bos_mb"):
            if k in ham:
                a[k] = ham[k]
        a["son"].update({k: float(v) for k, v in (ham.get("son") or {}).items() if k in a["son"]})
        a["son_chatsiz"].update({k: float(v) for k, v in (ham.get("son_chatsiz") or {}).items() if k in a["son_chatsiz"]})
        a["ornek_kullan"] = bool(ham.get("ornek_kullan", True))
    except Exception:
        pass
    return a


def son_puan(sinyal, llm_puani, agirlik=None, chat_var=True):
    """Ağırlıklı ortalama; llm_puani None ise yalnız sinyal. chat_var=False (chat kaydı yok): LLM payı artar (config analiz.son_chatsiz);
    sinyal puanı zaten yalnız mevcut sinyallere göre hesaplanır (eksik veri düşük puan DEĞİL)."""
    if llm_puani is None:
        return round(float(sinyal), 1)
    a = ayar()
    w = agirlik or (a["son"] if chat_var else a["son_chatsiz"])
    ws, wl = max(0.0, w["sinyal"]), max(0.0, w["llm"])
    if ws + wl <= 0:
        return round(float(sinyal), 1)
    return round((ws * float(sinyal) + wl * float(llm_puani)) / (ws + wl), 1)


# ---------------------------------------------------------------- aday hazırlığı
def olaydan_aday(klasor):
    """Olay klasörü -> aday dict (kesit.mp4 yoksa None: değerlendirme için ses/görüntü yok; chat-only için chat_adayi)."""
    klasor = Path(klasor)
    meta = json.loads((klasor / "meta.json").read_text(encoding="utf-8"))
    kesit = klasor / "kesit.mp4"
    sira = klasor.parent / "sira.json"
    an = None
    try:
        an = next(o["an"] for o in json.loads(sira.read_text())["olaylar"] if o["no"] == meta.get("sira_no"))
    except Exception:
        pass
    return {"kimlik": f"{klasor.parent.name}/{klasor.name}", "klasor": klasor, "meta": meta, "yayinci": meta.get("yayinci"), "an": an,
            "video": kesit if kesit.is_file() else None, "ses": kesit if kesit.is_file() else None, "kare_kaynak": kesit if kesit.is_file() else None,
            "ofset_sn": 0.0}


def _kesit_t0(aday):
    """Kesit dosyasının 0. saniyesinin unix zamanı (kesit_baslangic_epoch + gerçek başlangıç ofseti)."""
    k = (aday["meta"] or {}).get("kesit") or {}
    ps = k.get("pencere_sonuc") or {}
    if ps.get("kesit_baslangic_epoch"):
        return ps["kesit_baslangic_epoch"] + (k.get("gercek_baslangic_ofseti") or 0.0)
    return (aday["an"] - 25) if aday.get("an") else None


def _sure(yol):
    import subprocess
    try:
        return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(yol)],
                                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30).stdout)
    except Exception:
        return 0.0


def _chat_ozeti(aday, sn):
    meta = aday.get("meta") or {}
    if not sn:
        return None
    h = sn["ham"]
    gruplar = ", ".join(f'"{EMOTE.sub(r"\1", g["mesaj"])[:40]}" x{g["adet"]}' for g in (meta.get("en_cok_yazilanlar") or [])[:5])
    return (f"{h.get('mesaj', 0)} mesaj, hız normalin {h.get('hiz_kat', 0):.1f} katı; en çok yazılanlar: {gruplar or 'yok'}; "
            f"rutin mesaj oranı %{sn['bilesen']['rutin'] * 100:.0f}.")


def sinyalleri_hesapla(aday):
    """Chat + ses sinyali ve sinyal puanı. -> aday içine yazar: chat, chat_ozeti, ses, ses_ozeti, sinyal."""
    sn = None
    t0 = _kesit_t0(aday)
    if aday.get("yayinci") and aday.get("an"):
        try:
            sn = chat_sinyal.pencere_sinyali(aday["yayinci"], aday["an"])
        except Exception as e:
            log.warning("chat sinyali alınamadı: %s", e)
    ses_b, tepe, ses_ozeti = None, None, None
    if aday.get("ses"):
        try:
            oz = ses_sinyal.ozet(aday["ses"], 0.0, None, n=3)
            if oz["adaylar"]:
                en = oz["adaylar"][0]
                ses_b, tepe = en["bilesen"], en["saniye"]
                ses_ozeti = (f"en güçlü ses anı kesitin {tepe:.0f}. saniyesi (ani yükselme z={en['bilesen']['yukselme']:.1f}, "
                             f"bağırma z={en['bilesen']['bagirma']:.1f}).")
        except Exception as e:
            log.warning("ses sinyali alınamadı: %s", e)
    p = puan.puan(chat=sn["bilesen"] if sn else None, ses=ses_b)
    aday.update(chat=sn, chat_ozeti=_chat_ozeti(aday, sn), ses_bilesen=ses_b, ses_tepe=tepe, ses_ozeti=ses_ozeti, sinyal=p, kesit_t0=t0)
    return p


# ---------------------------------------------------------------- toplu değerlendirme
HALUSINASYON = re.compile(r"altyaz[ıi]|izlediğiniz için|abone ol|iyi seyirler|amara\.org|www\.|\.com", re.I)


def temiz_segmentler(segmentler):
    """Whisper'ın sessizlikte uydurduğu bilinen kalıpları (altyazı/abone ol/teşekkürler...) atar; ayrıca art arda tekrarları."""
    out = []
    for s in segmentler:
        if HALUSINASYON.search(s["metin"]) and len(s["metin"]) < 60:
            continue
        if out and out[-1]["metin"] == s["metin"]:
            continue
        out.append(s)
    return out


KAHKAHA = re.compile(r"\b(?:a?ha(?:ha)+h*|ah+a+h+a*|he+he+(?:he)*|ihi+h*|kkk+)\b", re.I)
UNLEM_TEPKI = re.compile(r"\b(?:oha+|vay+|yok art[ıi]k|bu ne|allah[ıi]m|aman+|ulan|lan|hadi ya|inanam[ıi]yorum|ne ya)\b", re.I)


def transkript_sinyali(segmentler):
    """Konuşma içeriğinden 0-1: kahkaha (ahaha/hehe), ünlem ve şaşkınlık kelimeleri (oha/vay/yok artık/lan). Konuşma yoksa None."""
    if not segmentler:
        return None
    k = sum(len(KAHKAHA.findall(s["metin"])) for s in segmentler)
    u = sum(1 for s in segmentler if "!" in s["metin"])
    t = sum(len(UNLEM_TEPKI.findall(s["metin"])) for s in segmentler)
    return min(1.0, 0.5 * min(1.0, k / 3) + 0.25 * min(1.0, u / 6) + 0.25 * min(1.0, t / 4))


def _llm_metni(ad, once=15, sonra=8):
    """LLM'e giden konuşma: ses zirvesi biliniyorsa onun çevresi (asıl an orada); değilse tamamı."""
    segs, tepe = ad.get("segmentler") or [], ad.get("ses_tepe")
    if tepe is None or not segs or (ad.get("sure") or 0) <= once + sonra + 5:
        return _serit(segs, 0.0)
    pen = [s for s in segs if tepe - once <= s["bas"] <= tepe + sonra]
    return (f"(Kesitin en yüksek sesli anı {tepe:.0f}. saniye; asıl an büyük olasılıkla burada. Aşağıda {max(0, tepe - once):.0f}-{tepe + sonra:.0f}. "
            f"saniyeler arası konuşma:)\n" + _serit(pen, 0.0)) if pen else _serit(segs, 0.0)


def _serit(segmentler, ofset=0.0):
    return "\n".join(f"[{int(s['bas'] - ofset)} sn] {s['metin']}" for s in segmentler)


def degerlendir(adaylar, log_=print, llm_kullan=None, kare_sayisi=None, olcum=None):
    """adaylar: dict listesi (kimlik, klasor?, meta?, yayinci?, an?, ses, video?, kare_kaynak?, kareler?, transkript_segmentleri?, ofset_sn).
    -> her aday için sonuç dict (yerinde `sonuc` anahtarı da eklenir). olcum: dict (süre/bellek/VRAM yazılır)."""
    a = ayar()
    llm_kullan = a["llm_kullan"] if llm_kullan is None else llm_kullan
    kare_sayisi = a["kare_sayisi"] if kare_sayisi is None else kare_sayisi
    olc = olcum if olcum is not None else {}
    modeller.dusuk_oncelik()
    for ad in adaylar:
        ad["sure"] = ad.get("sure") or (_sure(ad["ses"]) if ad.get("ses") else 0.0)
        sinyalleri_hesapla(ad)
    # 1) Whisper (GPU), sonra bellekten çık
    need = [ad for ad in adaylar if ad.get("ses") and ad.get("segmentler") is None]
    if need:
        try:
            with _olcum.VramIzleyici() as v:
                t0 = time.time()
                m = transkript.yukle()
                olc["whisper_yukleme_sn"] = round(time.time() - t0, 1)
                t1 = time.time()
                for ad in need:
                    try:
                        kel = [] if ad.get("klasor") and Path(ad["ses"]).parent == Path(ad["klasor"]) and \
                            Path(ad["ses"]).stem in ("kesit", "ses_ham", "ses_kurgu") else None
                        ad["segmentler"] = temiz_segmentler(transkript.cozumle(m, ad["ses"], 0.0, **({} if kel is None else {"kelimeler": kel})))
                        if kel:      # altyazı için ikinci kez whisper açılmasın
                            ad["kelimeler"] = kel
                    except Exception as e:
                        log.warning("transkript başarısız (%s): %s", ad["kimlik"], e)
                        ad["segmentler"] = []
                olc["whisper_islem_sn"] = round(time.time() - t1, 1)
                olc["whisper_ses_sn"] = round(sum(ad["sure"] for ad in need), 1)
                m = None
                transkript.bosalt(m)
                gc.collect()
            olc["whisper_vram_tepe_mb"], olc["whisper_vram_fark_mb"] = v.tepe, v.fark
            olc["rss_whisper_mb"] = _olcum.tepe_rss_mb()
        except Exception as e:
            log.warning("Whisper kullanılamadı, transkript yok: %s", e)
            for ad in need:
                ad["segmentler"] = ad.get("segmentler") or []
    for ad in adaylar:      # transkript bileşeni sinyal puanına girer (chat/ses ile birlikte)
        ts = transkript_sinyali(ad.get("segmentler"))
        if ts is not None:
            ad["sinyal"] = puan.puan(chat=ad["chat"]["bilesen"] if ad.get("chat") else None, ses=ad.get("ses_bilesen"), transkript=ts)
            ad["transkript_sinyali"] = round(ts, 3)
    for ad in adaylar:      # LLM aşamasındaki örnekler için transkriptler hemen önbelleğe (leave-one-out ornekler.ornek_metni)
        if ad.get("segmentler"):
            try:
                ornekler.kaydet(ad["kimlik"], segmentler=ad["segmentler"][:60], tepe=ad.get("ses_tepe"), sure=ad.get("sure"))
            except Exception as e:
                log.warning("transkript önbelleği yazılamadı: %s", e)
    # 2) Kareler (CPU, ffmpeg)
    for ad in adaylar:
        if ad.get("kareler") is None:
            zam = gorsel.kare_zamanlari(ad["sure"], ad.get("ses_tepe"), kare_sayisi)
            try:
                ad["kareler"] = gorsel.kareler_cikar(ad["kare_kaynak"], zam, ad["klasor"] / ".kareler" if ad.get("klasor") else Path("/tmp") / "kareler",
                                                     a["kare_genislik"]) if ad.get("kare_kaynak") else []
            except Exception as e:
                log.warning("kare çıkarılamadı (%s): %s", ad["kimlik"], e)
                ad["kareler"] = []
    # 3) LLM (GPU) — hata olursa sinyal puanıyla devam
    llm_hata = None
    if llm_kullan:
        sunucu = llm.Sunucu(gorsel=any(ad["kareler"] for ad in adaylar))
        try:
            with _olcum.VramIzleyici() as v:
                olc["llm_yukleme_sn"] = round(sunucu.baslat(), 1)
                t1 = time.time()
                for ad in adaylar:
                    try:
                        metin = _llm_metni(ad)
                        k = ad["kareler"]
                        sonuc, ol = llm.degerlendir_birlesik(sunucu, [y for _, y in k], [t for t, _ in k], metin, ad.get("chat_ozeti"),
                                                             ad.get("ses_ozeti"), ad["sure"],
                                                             ornekler=ornekler.ornek_metni(ad["kimlik"]) if a["ornek_kullan"] else "")
                        if not llm.kanca_iyi_mi(sonuc.get("kanca")):
                            try:
                                yeni = llm.kanca_duzelt(sunucu, ad.get("yayinci"), metin, sonuc.get("neden"))
                                sonuc["kanca_ilk"], sonuc["kanca"] = sonuc.get("kanca"), yeni or sonuc.get("kanca")
                            except Exception as e:
                                log.warning("kanca iyileştirilemedi (%s): %s", ad["kimlik"], e)
                        ad["llm"], ad["llm_olcum"] = sonuc, ol
                    except Exception as e:
                        log.warning("LLM değerlendirmesi başarısız (%s): %s", ad["kimlik"], e)
                        ad["llm"] = None
                olc["llm_islem_sn"] = round(time.time() - t1, 1)
                olc["rss_llama_mb"] = _olcum.tepe_rss_mb(sunucu.pid())
        except Exception as e:
            llm_hata = str(e)[:200]
            log.warning("LLM kullanılamadı, yalnız sinyal puanı: %s", e)
        finally:
            sunucu.durdur()
        if "v" in locals():
            olc["llm_vram_tepe_mb"], olc["llm_vram_fark_mb"] = v.tepe, v.fark
    for ad in adaylar:
        ad.setdefault("llm", None)
        ad["sonuc"] = _sonuc(ad, llm_hata)
        try:    # transkript + sinyal bileşenleri + LLM çıktısı: örnekler ve ağsız kabul kontrolü için
            ornekler.kaydet(ad["kimlik"], segmentler=(ad.get("segmentler") or [])[:60], tepe=ad.get("ses_tepe"), sure=ad.get("sure"),
                            chat=ad["chat"]["bilesen"] if ad.get("chat") else None, ses=ad.get("ses_bilesen"),
                            transkript_sinyali=ad.get("transkript_sinyali"), llm=ad.get("llm"), sinyal_puani=ad["sinyal"]["puan"])
        except Exception as e:
            log.warning("önbellek yazılamadı: %s", e)
        log_(f"{ad['kimlik']}: sinyal {ad['sinyal']['puan']:.0f} llm {ad['sonuc']['llm_puani']} -> {ad['sonuc']['puan']}")
    return [ad["sonuc"] for ad in adaylar]


def _sonuc(ad, llm_hata=None):
    sin = ad["sinyal"]["puan"]
    L = ad.get("llm")
    lp = None if not L else float(L["puan"])
    chat_var = ad.get("chat") is not None
    son = son_puan(sin, lp, chat_var=chat_var)
    saniye = L["saniye"] if L else ad.get("ses_tepe")
    gerekce = (L["neden"] if L else ad["sinyal"]["gerekce"]).strip()
    if not chat_var:
        gerekce += " (Chat kaydı yok; ses, görüntü ve transkriptle değerlendirildi.)"
    kanca = (L["kanca"] if L else "").strip()
    segs = ad.get("segmentler") or []
    return {"puan": son, "sinyal_puani": round(sin, 1), "llm_puani": lp, "videoluk": son >= ayar()["videoluk_esik"],
            "gerekce": gerekce, "sinyal_gerekcesi": ad["sinyal"]["gerekce"], "saniye": None if saniye is None else round(float(saniye), 1),
            "kanca": kanca, "bilesen": ad["sinyal"]["bilesen"], "llm_alt": (L or {}).get("alt"), "transkript_sinyali": ad.get("transkript_sinyali"), "kare_sayisi": len(ad.get("kareler") or []),
            "konusma_var": bool(segs), "chat_var": chat_var, "llm_kullanildi": bool(L), "llm_hata": llm_hata, "hesap_zamani": int(time.time()),
            "sure": round(ad.get("sure") or 0, 1)}


# ---------------------------------------------------------------- olay klasörüne yazma
def _meta_guncelle(klasor, alanlar):
    yol = Path(klasor) / "meta.json"
    m = json.loads(yol.read_text(encoding="utf-8"))
    m.update(alanlar)
    g = yol.with_name(f"meta.json.{os.getpid()}.tmp")
    g.write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(g, yol)


def _mmss(sn):
    return f"{int(sn) // 60}:{int(sn) % 60:02d}"


def klasore_yaz(ad):
    """neden_olay.json/.txt, transkript.txt, hook.txt, meta.json['video_degeri'] (varsa mevcut dosyaların üstüne yazar)."""
    k, s = Path(ad["klasor"]), ad["sonuc"]
    (k / "neden_olay.json").write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    satir = [f"Video değeri: {s['puan']:.0f}/100" + (" (videoluk)" if s["videoluk"] else ""),
             f"  sinyal puanı {s['sinyal_puani']:.0f}" + (f", yorum puanı {s['llm_puani']:.0f}" if s["llm_puani"] is not None else ", yorum analizi yok"),
             "", "Neden olay?", s["gerekce"] or "—"]
    if s["saniye"] is not None:
        satir += ["", f"Asıl an: kesitin {_mmss(s['saniye'])} ({s['saniye']:.0f}. sn)"]
    if s["kanca"]:
        satir += ["", f"Kanca: {s['kanca']}"]
    (k / "neden_olay.txt").write_text("\n".join(satir) + "\n", encoding="utf-8")
    if ad.get("segmentler") is not None:
        (k / "transkript.txt").write_text("\n".join(f"[{_mmss(x['bas'])}] {x['metin']}" for x in ad["segmentler"]) + "\n", encoding="utf-8")
    if ad.get("kelimeler"):
        (k / "oto_edit_kelimeler.json").write_text(json.dumps({"kelimeler": ad["kelimeler"]}, ensure_ascii=False), encoding="utf-8")
    if s["kanca"]:
        (k / "hook.txt").write_text(s["kanca"] + "\n", encoding="utf-8")
    _meta_guncelle(k, {"video_puani": s["puan"], "video_degeri": {kk: s[kk] for kk in ("puan", "sinyal_puani", "llm_puani", "videoluk", "saniye",
                                                                                        "hesap_zamani")}})
    d = k / ".kareler"
    if d.is_dir():
        import shutil
        shutil.rmtree(d, ignore_errors=True)


def olay_klasorlerini_degerlendir(klasorler, yeniden=False, log_=print, **kw):
    """Klasörler için toplu değerlendirme ve yazma. kesit.mp4'ü olmayan olay: yalnız chat sinyaliyle puanlanır (kare/ses/transkript yok).
    -> [(klasor, sonuc)]"""
    adaylar = []
    for kl in klasorler:
        kl = Path(kl)
        try:
            if not yeniden and (kl / "neden_olay.json").is_file():
                v = json.loads((kl / "neden_olay.json").read_text(encoding="utf-8"))
                if v.get("llm_kullanildi") or not (kl / "kesit.mp4").is_file():
                    continue
            adaylar.append(olaydan_aday(kl))
        except Exception as e:
            log.warning("olay okunamadı (%s): %s", kl, e)
    if not adaylar:
        return []
    olc = kw.pop("olcum", None)
    degerlendir(adaylar, log_=log_, olcum=olc, **kw)
    cikti = []
    for ad in adaylar:
        try:
            klasore_yaz(ad)
            cikti.append((ad["klasor"], ad["sonuc"]))
        except Exception as e:
            log.warning("sonuç yazılamadı (%s): %s", ad["kimlik"], e)
    return cikti


def durum_yaz(**alan):
    try:
        DURUM.parent.mkdir(parents=True, exist_ok=True)
        eski = {}
        try:
            eski = json.loads(DURUM.read_text())
        except (OSError, ValueError):
            pass
        eski.update(alan, guncelleme=int(time.time()), pid=os.getpid())
        DURUM.write_text(json.dumps(eski, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def gun_klasorleri(gun):
    kok = KOK / "output" / gun
    return sorted(p for p in kok.iterdir() if p.is_dir() and (p / "meta.json").is_file()) if kok.is_dir() else []


def main(argv):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    yeniden = "--yeniden" in argv
    arg = [x for x in argv if not x.startswith("--")]
    if not arg or arg[0] == "gun":
        gun = arg[1] if len(arg) > 1 else time.strftime("%Y-%m-%d")
        klasorler = gun_klasorleri(gun)
    else:
        klasorler = [Path(x) for x in arg[1:]] if arg[0] == "klasor" else []
    from ..kilit import Kilit
    kilit = Kilit(DURUM.with_name("birlesik.kilit"))
    DURUM.parent.mkdir(parents=True, exist_ok=True)
    if not kilit.al():
        log.info("başka bir değerlendirme çalışıyor, çıkılıyor")
        return
    durum_yaz(durum="calisiyor", toplam=len(klasorler), islenen=0, hata=None, baslangic=int(time.time()))
    a = ayar()
    if not sistem.bellek_bekle(a["min_bos_mb"], a["bellek_bekle_dk"] * 60):
        durum_yaz(durum="hata", hata="Boş bellek az olduğu için ertelendi; sonra yeniden denenebilir.")
        return

    def bellek_azaldi():      # bilgisayar kilitlenmesin: model süreçleriyle birlikte kapan (sonuçlar olay olay yazılır, iş yeniden denenebilir)
        durum_yaz(durum="hata", hata="Bellek azaldığı için durduruldu; sonra yeniden denenebilir.")
        for p in sistem.alt_surecler(os.getpid()):
            try:
                os.kill(p, 9)
            except OSError:
                pass
        os._exit(3)
    sistem.bellek_bekcisi(a["durdur_bos_mb"], bellek_azaldi)
    try:
        from .. import bellek
        with bellek.agir_is("degerlendirme"):
            r = olay_klasorlerini_degerlendir(klasorler, yeniden=yeniden)
        durum_yaz(durum="bitti", islenen=len(r))
    except Exception as e:
        durum_yaz(durum="hata", hata=str(e)[:200])
        raise


if __name__ == "__main__":
    main(sys.argv[1:])
