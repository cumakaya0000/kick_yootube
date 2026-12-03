"""Geçmiş yayın tarama (B6). Önce YALNIZ SES (160p varyantın sesi, parça parça), ucuz ilk geçiş (ses sinyali + varsa data/chat_logs),
sonra olayani.analiz.birlesik.degerlendir yalnız iyi adaylarda (Whisper + yerel LLM; iş bitince bellekten çıkar), yayıncı başına en iyi
5-10 an için en iyi kalitede kesit.mp4 + normal olay klasörü (olaylar.numara_ver/meta_yaz). Günlük veri sınırı: ortak.tarama_limit_doldu.
Tek iş; düşük öncelik; iptal() True olunca (canlı yayın / indirme / durdur) en yakın güvenli noktada durur, kaldığı yerden sürer.
Taranmış VOD kaydı: data/gecmis/taranan.json."""
import logging
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from .. import olaylar
from .. import bellek as _bellek
# ağır modüller (numpy/PIL/whisper zinciri) yalnız tarama gerçekten çalışınca yüklenir: kesit servisi boştayken küçük kalsın
birlesik = _bellek.tembel("olayani.analiz.birlesik")
chat_sinyal = _bellek.tembel("olayani.analiz.chat_sinyal")
puan_m = _bellek.tembel("olayani.analiz.puan")
ses_sinyal = _bellek.tembel("olayani.analiz.ses_sinyal")
from ..kesit import kaynak
from ..medya import arac
from . import indir, liste as lst, ortak

log = logging.getLogger("olayani.gecmis.tarama")
ARA = ortak.DIZIN / "tarama"
KAYIT = ortak.DIZIN / "olaylar.json"       # "<uuid>:<sn>" -> olay klasörü (aynı an iki kez açılmasın)
ON_SN, SON_SN = 25, 10                      # kesit penceresi: tepeden önce / sonra (+ keyframe payı segment sınırından gelir)


class Dur(Exception):
    pass


def durum_yaz(**alan):
    d = ortak.oku(ortak.TARAMA_DURUM, {}) or {}
    d.update(alan, guncelleme=time.time())
    d["veri"] = ortak.veri_bugun()
    ortak.yaz(ortak.TARAMA_DURUM, d)


def taranan():
    return ortak.oku(ortak.TARANAN, {}) or {}


def _vodlar(slug, gun):
    """Taranacak VOD'lar: son `gun` günde başlayan, bitmiş (canlı değil), >10 dk, taranmamış. Yeniden eskiye."""
    sinir = time.time() - gun * 86400
    tm = taranan()
    return [k for k in lst.liste_getir(slug)["kayitlar"] if k["baslangic"] >= sinir and not k["canli"] and k["sure"] >= 600
            and k["uuid"] not in tm]


# ---------------------------------------------------------------- ses parçası
def _ses_taklit(hedef, sure):
    """Ağsız: kısa gürültü + ortada gürültülü patlama (ses tepesi 'sure*0.45' civarı)."""
    t = sure * 0.45
    r = arac.calistir(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                      f"aevalsrc='0.03*sin(2*PI*220*t)+if(between(t,{t},{t + 2}),0.8*sin(2*PI*880*t),0)':d={sure}:s=16000",
                      "-c:a", "aac", "-y", str(hedef)], timeout=120)
    if r.returncode != 0:
        raise kaynak.Gecici("taklit ses üretilemedi")
    return 0


def _ses_parca(sess, segs, t0, bas, bit, hedef, iptal):
    """VOD bas..bit sn'nin sesini hedef .m4a'ya yazar. -> (bayt, gerçek_başlangıç_vod_sn, süre)"""
    sec = kaynak.secim(segs, t0 + bas, t0 + bit)
    if not sec:
        raise kaynak.VodYok("Aralıkta segment yok.")
    hiz, bayt = kaynak.Hiz(), 0
    with tempfile.TemporaryDirectory(prefix="tarama_", dir=hedef.parent) as td:
        td = Path(td)
        for s in sec:
            if iptal():
                raise Dur()
            n = kaynak.segment_indir(sess, s, td / f"{s.idx:06d}.ts", 0, hiz, iptal)
            bayt += n
            ortak.veri_ekle(n, "tarama")
        (td / "l.txt").write_text("".join(f"file '{s.idx:06d}.ts'\n" for s in sec))
        r = arac.calistir(["ffmpeg", "-nostdin", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(td / "l.txt"), "-vn",
                          "-c:a", "copy", "-y", str(td / "s.m4a")], timeout=900, rss_mb=1500)
        if r.returncode != 0 or not (td / "s.m4a").is_file():
            raise kaynak.Gecici("ffmpeg ses çıkaramadı.", "dosya_bozuk")
        shutil.move(str(td / "s.m4a"), hedef)
    return bayt, sec[0].bas - t0, sec[-1].bit - sec[0].bas


def _pencere_kes(parca, parca_bas, tepe, hedef):
    """Parça sesinden tepe-25..tepe+10 penceresini (VOD sn) keser (-c:a copy)."""
    bas = max(0.0, tepe - ON_SN - parca_bas)
    r = arac.calistir(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{bas:.2f}", "-i", str(parca), "-t", str(ON_SN + SON_SN),
                      "-vn", "-c:a", "copy", "-y", str(hedef)], timeout=120)
    return r.returncode == 0 and hedef.is_file() and hedef.stat().st_size > 500


# ---------------------------------------------------------------- 1. aşama: ucuz geçiş
def _ucuz_puan(slug, kayit, tepe_vod_sn, bilesen):
    """Ses bileşeni + (varsa) o saatteki kendi chat kaydımız -> (puan 0-100 gerekçeli, chat_var)"""
    sn = None
    try:
        sn = chat_sinyal.pencere_sinyali(slug, kayit["baslangic"] + tepe_vod_sn)
    except Exception:
        sn = None
    p = puan_m.puan(chat=sn["bilesen"] if sn else None, ses=bilesen)
    return p, bool(sn)


def vod_ucuz_tara(kayit, iptal, parca_dk):
    """VOD'u parça parça (yalnız ses) tarar. -> {'adaylar': [...], 'parca_biten': n, 'toplam_parca': n, 'tamam': bool}. Kaldığı yerden sürer
    (data/gecmis/tarama/<uuid>.json)."""
    slug, uid = kayit["yayinci"], kayit["uuid"]
    ARA.mkdir(parents=True, exist_ok=True)
    yol = ARA / f"{uid}.json"
    ara = ortak.oku(yol, {}) or {"adaylar": [], "biten": 0}
    sure = kayit["sure"]
    parca = parca_dk * 60
    n = max(1, int(-(-sure // parca)))
    segs = sess = t0 = None
    while ara["biten"] < n:
        if iptal():
            raise Dur()
        if ortak.tarama_limit_doldu():
            ara["limit"] = True
            ortak.yaz(yol, ara)
            raise Dur()
        i = ara["biten"]
        bas, bit = i * parca, min(sure, (i + 1) * parca)
        durum_yaz(durum="taraniyor", yayinci=slug, vod=uid, baslik=kayit["baslik"], parca=i + 1, toplam_parca=n, asama="ses")
        gec = ARA / f"{uid[:8]}_ses.m4a"
        try:
            if ortak.taklit():
                _ses_taklit(gec, min(120.0, bit - bas))
                p_bas, p_sure = bas, min(120.0, bit - bas)
            else:
                if segs is None:
                    fm = indir.formatlar(kayit["url"], kayit.get("master_url", ""))
                    sess = kaynak.oturum()
                    segs, _ = kaynak.playlist_oku(sess, fm[-1][3], vod=True)     # en düşük video varyantı (ses kopyalanır)
                    if not segs:
                        raise kaynak.VodYok("Playlist boş.")
                    t0 = segs[0].bas
                _, p_bas, p_sure = _ses_parca(sess, segs, t0, bas, bit, gec, iptal)
            oz = ses_sinyal.ozet(gec, 0.0, None, n=6)
            for a in oz["adaylar"]:
                tepe = p_bas + a["saniye"]
                pen = ARA / f"{uid[:8]}_{int(tepe)}.m4a"
                if not _pencere_kes(gec, p_bas, tepe, pen):
                    continue
                p, chat_var = _ucuz_puan(slug, kayit, tepe, a["bilesen"])
                ara["adaylar"].append({"vod_sn": round(tepe, 1), "ses_puan": a["puan"], "bilesen": a["bilesen"], "ucuz": p["puan"],
                                       "gerekce": p["gerekce"], "chat_var": chat_var, "pencere": str(pen)})
        finally:
            gec.unlink(missing_ok=True)
        ara["biten"] += 1
        ortak.yaz(yol, ara)
    ara["adaylar"].sort(key=lambda a: a["ucuz"], reverse=True)
    return {"adaylar": ara["adaylar"], "parca_biten": ara["biten"], "toplam_parca": n, "tamam": True}


# ---------------------------------------------------------------- 2-3. aşama
def _asil_olay(slug, kayit, aday, sonuc, ad, iptal):
    """Kesit + olay klasörü. -> klasör yolu (kesit hatalıysa da klasör kalır, meta'da hata yazar)."""
    sn = aday["vod_sn"]
    c = {"yayinci": slug, "tur": "gecmis_ses", "an": kayit["baslangic"] + sn, "tepe_an": kayit["baslangic"] + sn,
         "bitis": kayit["baslangic"] + sn + SON_SN, "guc": sonuc["puan"] / 10.0, "z": None, "normal": None, "tepe_hiz": 0.0,
         "pencere_mesaj": 0, "en_cok": [], "klip_sayisi": 0, "klip_linkleri": [],
         "yayin_baslangic": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(kayit["baslangic"])) + "+00:00", "vod_sn": sn}
    var = olaylar.bilinen_klasor(c, 60)
    yarim = var and olaylar.bilinen_klasor(c, 1) == var and not (var / "kesit.mp4").exists()      # kendi yarıda kalan indirmesi → sürdür
    if var and not yarim:       # aynı an zaten olay: canlıda bulunan ya da daha yüksek puanlı kesitin ÜSTÜNE YAZMA
        log.info("an zaten var, atlandı: %s %.0f -> %s", slug, sn, var.name)
        return None
    gun, no, k = olaylar.numara_ver(c, 60)
    olaylar.meta_yaz(k, gun, no, c, None)
    kesit_meta = {"durum": "hata", "kaynak": "gecmis_vod"}
    try:
        s = indir.aralik_indir(kayit["url"], kayit.get("master_url", ""), max(0, sn - ON_SN), sn + SON_SN, k / "kesit.mp4",
                               ortak.DIZIN / "parca" / f"tarama_{kayit['uuid'][:8]}_{int(sn)}", 0, None, iptal, veri_tur="tarama")
        kesit_meta = {"durum": "hazir", "kaynak": "gecmis_vod", "kalite": s["kalite"], "sure": s["sure"],
                      "pencere_sonuc": {"kesit_baslangic_epoch": kayit["baslangic"] + s["vod_ofset_bas"]}, "gercek_baslangic_ofseti": 0.0}
    except kaynak.Iptal:
        raise Dur()
    except Exception as e:
        kesit_meta["hata"] = str(e)[:150]
        log.warning("kesit indirilemedi (%s %s): %s", slug, sn, e)
    birlesik._meta_guncelle(k, {"kesit": kesit_meta, "gecmis": {"vod_uuid": kayit["uuid"], "vod_url": kayit["url"], "vod_sn": sn,
                                                               "ucuz_puan": aday["ucuz"], "chat_var": aday["chat_var"]}})
    ortak.yaz(k / "kesit_durumu.json", {"durum": "hazir" if kesit_meta["durum"] == "hazir" else "hata", "yuzde": 100, "kaynak": "gecmis_vod",
                                        "kalite": kesit_meta.get("kalite", ""), "hata": kesit_meta.get("hata", "")})
    ad["klasor"] = k
    try:
        birlesik.klasore_yaz(ad)
    except Exception as e:
        log.warning("neden_olay yazılamadı: %s", e)
    if kesit_meta["durum"] == "hazir":
        try:
            from .. import uretim_kancasi
            uretim_kancasi.kesit_baslat(k)       # tepki.mp4, ses, taslak, PDF'ler (ayrı süreç)
        except Exception as e:
            log.info("üretim zinciri başlatılamadı: %s", e)
    return k


def yayinci_tara(slug, iptal, ayar_=None, olcum=None):
    """Bir yayıncının taranmamış VOD'larını tarar, en iyi anları olay klasörlerine döker. -> özet dict."""
    a = ayar_ or ortak.ayar()
    vodlar = _vodlar(slug, a["tarama_gun"])
    ozet = {"yayinci": slug, "vod": len(vodlar), "olay": [], "durdu": ""}
    if not vodlar:
        return ozet
    tum, tamam_vod = [], []
    try:
        for kayit in vodlar:
            r = vod_ucuz_tara(kayit, iptal, a["parca_dk"])
            tamam_vod.append(kayit)
            tum += [(kayit, ad) for ad in r["adaylar"]]
        tum.sort(key=lambda x: x[1]["ucuz"], reverse=True)
        kayit_o = ortak.oku(KAYIT, {}) or {}
        sec = [(k, ad) for k, ad in tum if f"{k['uuid']}:{int(ad['vod_sn'])}" not in kayit_o][:a["aday_sayisi"]]
        if sec:
            if iptal():
                raise Dur()
            durum_yaz(durum="taraniyor", yayinci=slug, asama="degerlendirme", aday=len(sec))
            adaylar = [{"kimlik": f"{slug}/{k['uuid'][:8]}/{int(ad['vod_sn'])}", "yayinci": slug, "an": k["baslangic"] + ad["vod_sn"],
                        "ses": Path(ad["pencere"]), "video": None, "kare_kaynak": None, "meta": None, "ofset_sn": 0.0,
                        "sure": float(ON_SN + SON_SN), "klasor": None, **({"segmentler": []} if ortak.taklit() else {})} for k, ad in sec]
            with _bellek.agir_is("gecmis tarama"):
                birlesik.degerlendir(adaylar, log_=log.info, llm_kullan=False if ortak.taklit() else None, olcum=olcum)
            _bellek.buda()
            sirali = sorted(zip(sec, adaylar), key=lambda x: x[1]["sonuc"]["puan"], reverse=True)[:a["en_iyi_an"]]
            for (k, ad), cad in sirali:
                if iptal():
                    raise Dur()
                if ortak.tarama_limit_doldu():
                    ozet["durdu"] = "limit"
                    raise Dur()
                durum_yaz(durum="taraniyor", yayinci=slug, asama="kesit", aday=len(sirali))
                klasor = _asil_olay(slug, k, ad, cad["sonuc"], cad, iptal)
                kayit_o[f"{k['uuid']}:{int(ad['vod_sn'])}"] = str(klasor or "")
                ortak.yaz(KAYIT, kayit_o)
                if klasor is None:
                    continue
                ozet["olay"].append({"klasor": str(klasor), "vod_uuid": k["uuid"], "vod_sn": ad["vod_sn"], "puan": cad["sonuc"]["puan"],
                                     "gerekce": cad["sonuc"]["gerekce"]})
        tm = taranan()
        for k in tamam_vod:
            tm[k["uuid"]] = {"yayinci": slug, "zaman": time.time(), "baslik": k["baslik"], "olay_sayisi": len(ozet["olay"])}
            (ARA / f"{k['uuid']}.json").unlink(missing_ok=True)
        ortak.yaz(ortak.TARANAN, tm)
        for k in tamam_vod:                 # yalnız biten yayınların parçaları; başka yayıncının yarım taramasına dokunma
            for p in ARA.glob(f"{k['uuid'][:8]}_*.m4a"):
                p.unlink(missing_ok=True)
    except Dur:
        ozet["durdu"] = ozet["durdu"] or "durduruldu"
    return ozet


def tara(iptal=lambda: False, sluglar=None):
    """Sırayla her yayıncıyı tarar (tek iş). -> [özet]. Veri sınırı dolarsa ya da iptal() True olursa durur."""
    from .. import sistem
    sistem.kendini_dusuk_oncelige_al()
    a = ortak.ayar()
    sonuc = []
    for slug in sluglar or a["yayincilar"]:
        if iptal():
            break
        if ortak.tarama_limit_doldu():
            durum_yaz(durum="limit", mesaj="Günlük tarama veri sınırına ulaşıldı; yarın sürer.")
            break
        try:
            o = yayinci_tara(slug, iptal, a)
        except (kaynak.Engel,) as e:
            ortak.Kibar().engel(str(e))
            durum_yaz(durum="bekliyor_engel", mesaj="Kick engel verdi; bir süre beklenecek.")
            break
        except Exception as e:
            log.exception("tarama hatası %s", slug)
            o = {"yayinci": slug, "hata": str(e)[:150], "olay": []}
        sonuc.append(o)
    if not iptal():
        durum_yaz(durum="bosta", asama="", mesaj="", son_ozet=sonuc[-5:])
    return sonuc
