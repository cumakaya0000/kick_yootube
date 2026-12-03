"""servis.py'nin eki (yeni işler ayrı dosyada; servis.py bunları `from .servis_ek import ...` ile yeniden dışa açar).
Qt'ye bağlı DEĞİL, ağ KULLANMAZ (yalnız diskteki durum dosyaları) — arayüz 2 sn'de bir çağırabilir.
Şemalar: docs/servis_api.md → "Bağlantı" ve "Geçmiş yayınlar" bölümleri.

  baglanti_durumu()        tünel sağlayıcısı, adres, proxy, son webhook, abonelik, uyarı (HEDEF E)
  chat_bosluklari(gun)     tünel kopmalarında kaçan chat aralıkları (data/chat_bosluklari.jsonl)
  ngrok_anahtari_kaydet()  'sabit adres için ngrok anahtarı gir' alanı (anahtar deposuna yazar)
  gecmis_servislerini_baslat()  HEDEF B işçilerini (indirme, boşta tarama, canlı kayıt izleyici) başlatır + yarım kayıtları kurtarır
"""
import logging
import time
from pathlib import Path

from . import abonelik as abonelik_mod
from . import adres as adres_mod
from . import bosluk as bosluk_mod
from . import durum as dr
from . import tunel_saglayici as tsg
from . import sistem
from . import tunel_servisi as tunel_mod

log = logging.getLogger("servis_ek")
ABONELIK_ESKI_CARPAN = 2.5       # son abonelik kontrolü aralığın bu katından eskiyse "bilinmiyor"


def _dinleyici_durumu(eski_sn=30):
    d = dr.json_oku(dr.DURUM_DOSYASI)
    if not isinstance(d, dict) or time.time() - (d.get("yazildi") or 0) > eski_sn:
        return None
    return d


def ngrok_anahtari_kaydet(anahtar):
    """ngrok authtoken'ını işletim sisteminin anahtar deposuna yazar (dosyaya/loga düz yazılmaz). Sonra `tunel_yeniden_ac()` çağır:
    tutucu cloudflared yedeğinden ngrok'a (sabit adres) geçer. Geçersiz biçimde ValueError (Türkçe mesaj). Dönüş: depo adı."""
    return tsg.ngrok_anahtari_kaydet(anahtar)


def ngrok_anahtari_var_mi():
    return bool(tsg.ngrok_anahtari())


def sabit_adres_kur(anahtar, ilerleme=None):
    """Cloudflare anahtarıyla sabit webhook adresini kurar (posta kutusu) ve tüneli ona geçirir. AĞ KULLANIR (arka planda çağır).
    -> {'adres','webhook_url','hesap'}; hata: posta.kur.PostaHatasi (Türkçe mesaj). Anahtar yalnız anahtar deposuna yazılır."""
    from .posta import kur
    r = kur.kur(anahtar, ilerleme or (lambda m: None))
    try:
        r["gecis"] = sabit_adrese_gec()
    except Exception as e:      # noqa
        log.warning("tünel sabit adrese geçirilemedi (yeniden başlayınca geçer): %s", e)
        r["gecis"] = {"tamam": False, "neden": "hata"}
    return r


def _eski_kod_mu(pid):
    """Süreç, kodun son değişikliğinden önce mi başlamış? (Öyleyse sabit adresi tanımıyordur.)"""
    bas = sistem.surec_baslangic(pid) if pid else None
    if not bas:
        return False
    k = Path(__file__).parent
    yeni = max(f.stat().st_mtime for f in (k / "webhook.py", k / "tunel_servisi.py", k / "tunel_saglayici.py",
                                           k / "posta" / "saglayici.py", k / "posta" / "istemci.py"))
    return bas < yeni


def sabit_adrese_gec(son_mesaj_sn=600):
    """Kurulu sabit adresi devreye sokar; eski kodla çalışan dinleyici/tünel varsa onları yeniden başlatır (chat o sırada kutuda bekler).
    Yayın varken ve mesajlar akıyorken dokunmaz. BLOKLAYICI → thread. -> {'tamam': bool, 'neden': None|'kurulu_degil'|'canli'|'durmadi'}"""
    from . import servis
    from .posta import kur
    if not kur.kurulu():
        return {"tamam": False, "neden": "kurulu_degil"}
    din, tut = servis.surec_bul(), tunel_mod.tutucu_pid()
    eski_din, eski_tut = bool(din and _eski_kod_mu(din.pid)), bool(tut and _eski_kod_mu(tut))
    if not (eski_din or eski_tut):
        if tut:
            tunel_mod.tutucu_yeniden_ac()
        else:
            tunel_mod.tutucu_baslat()
        return {"tamam": True, "neden": None}
    dd = _dinleyici_durumu() if din else None
    if dd and any(y.get("canli") for y in dd.get("yayincilar", [])):
        son = max([y.get("son_mesaj_zamani") or 0 for y in dd["yayincilar"]], default=0)
        if time.time() - son < son_mesaj_sn:
            return {"tamam": False, "neden": "canli"}
    if eski_din and not servis.durdur().durdu:
        return {"tamam": False, "neden": "durmadi"}
    try:
        if eski_tut and not tunel_mod.tutucu_durdur():
            return {"tamam": False, "neden": "durmadi"}
        tunel_mod.tutucu_baslat()
    finally:                                # tünelde sorun olsa da dinleyici kapalı kalmasın
        if eski_din:
            servis.baslat()
    return {"tamam": True, "neden": None}


def sabit_adres_durumu():
    """Hızlı, ağ yok: {'kurulu': bool, 'webhook_url': str|None}."""
    from .posta import kur
    return {"kurulu": kur.kurulu(), "webhook_url": kur.ayar().get("webhook_url")}


def baglanti_durumu():
    """Hızlı, ağ yok. Dönüş (sözlük):
      saglayici        'posta' (sabit adres) | 'ngrok' | 'cloudflared' | None (tutucu çalışmıyor)
      adres            tam webhook adresi ('https://.../kick/webhook') ya da None
      sabit_mi         True: adres yeniden başlatmada değişmez (ngrok)
      proxy            {'var': bool, 'adres': 'http://host:port'|None}  (tünelin kullandığı çıkış)
      son_webhook_sn   en son webhook mesajından beri sn (None = dinleyici kapalı / hiç mesaj yok)
      abonelik_ok      True/False/None (None = henüz kontrol yok ya da bilgi eski)
      uyari            Türkçe tek cümle ya da None (en önemli sorun)
      ---- ek alanlar
      uyari_turu       None | 'ngrok_anahtar' | 'panelde_guncelle' | 'tunel_yok' | 'tunel_hata' | 'abonelik' | 'webhook_sessiz' | 'imza'
      panelde_guncelle Kick panelinde Webhook URL'ye girilmesi gereken TAM adres ya da None (arayüz kırmızı bandı)
      ngrok_anahtar_gerekli True: sabit adres için ngrok anahtarı girilmeli (şu an yedekte)
      yedek_neden      cloudflared'de olmanın nedeni ya da None
      tunel_acik       bool · taklit bool · eski_adres · adres_degisti_zamani
      abonelik         {'zaman','ok','eksik':[slug],'hata','art_arda_hata'} ya da None
      kopma_bugun      bugün tünel kopma/geçiş sayısı · bosluk_bugun bugün kaydedilen chat boşluğu sayısı
      kayip_toplam, imza_hatasi, tekrar   sayaçlar (olası kayıp / imza hatası / ayıklanan tekrar)
      gecis_sayisi     proxy/ağ değişimiyle tünelin kontrollü yeniden başlatılma sayısı
    """
    t = tunel_mod.durum_oku() or {}
    pid = tunel_mod.tutucu_pid()
    din = _dinleyici_durumu()
    ab = abonelik_mod.durum_oku()
    ab_ok = None
    if ab and time.time() - (ab.get("zaman") or 0) <= max(60, (ab.get("aralik_sn") or 600)) * ABONELIK_ESKI_CARPAN:
        ab_ok = bool(ab.get("ok")) and not ab.get("eksik")
    adres = t.get("webhook_url") if pid else None
    acik = bool(pid and t.get("acik"))
    onayli = (dr.json_oku(adres_mod.DOSYA) or {}).get("adres") if adres_mod.DOSYA.exists() else None
    panelde = adres if (adres and adres != onayli) else None
    son_sn = None
    sayac = {}
    if din:
        sayac = din.get("sayac") or {}
        son = max([y.get("son_mesaj_zamani") or 0 for y in din.get("yayincilar", [])], default=0)
        son_sn = round(time.time() - son, 1) if son else None
    bugun = time.strftime("%Y-%m-%d")
    try:
        bos = len(bosluk_mod.oku(bugun))
    except Exception:      # noqa
        bos = 0
    kopma = sum(1 for k in t.get("kopmalar") or [] if time.strftime("%Y-%m-%d", time.localtime(k.get("bas") or 0)) == bugun)
    ang = bool(t.get("ngrok_anahtar_gerekli"))
    uyari = tur = None
    if not pid:
        uyari, tur = "Tünel tutucu çalışmıyor; webhook adresi yok.", "tunel_yok"
    elif t.get("durum") == "hata":
        uyari, tur = (t.get("hata_mesaji") or "Tünel açılamadı."), "tunel_hata"
    elif panelde:
        uyari, tur = f"Kick panelinde Webhook URL'yi şuna çevir: {panelde}", "panelde_guncelle"
    elif ang:
        uyari, tur = "Sabit adres kurulmadı: Ayarlar → Bağlantı → Sabit adres (bir kez, sonra adres değişmez).", "ngrok_anahtar"
    elif ab_ok is False:
        eksik = ", ".join((ab or {}).get("eksik") or [])
        uyari, tur = ("Kick aboneliği eksik" + (f" ({eksik})" if eksik else "") + "; yeniden eklenmeye çalışılıyor."), "abonelik"
    elif sayac.get("imza_hatasi"):
        uyari, tur = f"{sayac['imza_hatasi']} mesajın imzası doğrulanamadı (atıldı).", "imza"
    return {
        "saglayici": t.get("saglayici") if pid else None, "adres": adres, "sabit_mi": bool(t.get("sabit_mi")) if pid else False,
        "proxy": t.get("proxy") or {"var": False, "adres": None},
        "son_webhook_sn": son_sn, "abonelik_ok": ab_ok, "uyari": uyari,
        "uyari_turu": tur, "panelde_guncelle": panelde, "ngrok_anahtar_gerekli": ang, "yedek_neden": t.get("yedek_neden"),
        "tunel_acik": acik, "taklit": bool(t.get("taklit")), "eski_adres": t.get("eski_adres"),
        "adres_degisti_zamani": t.get("adres_degisti_zamani"),
        "abonelik": ab, "kopma_bugun": kopma, "bosluk_bugun": bos,
        "kayip_toplam": int(t.get("kayip_toplam") or 0), "imza_hatasi": int(sayac.get("imza_hatasi") or 0),
        "tekrar": int(sayac.get("tekrar") or 0), "gecis_sayisi": int(t.get("gecis_sayisi") or 0),
    }


def chat_bosluklari(gun=None):
    """Tünel kopması/geçişinde kaçmış olabilecek chat aralıkları. gun 'YYYY-AA-GG' (varsayılan bugün, Kick/Türkiye saati).
    Dönüş: [{'yayinci','baslangic','bitis','sure_sn','baslangic_saat','neden'}] eskiden yeniye; yoksa []."""
    if gun is None:
        from .tespit import TR
        from datetime import datetime
        gun = datetime.now(TR).strftime("%Y-%m-%d")
    return bosluk_mod.oku(gun)


# ---------------------------------------------------------------- HEDEF B (geçmiş yayınlar) bağlama
def gecmis_servislerini_baslat():
    """Kalıcı SERVİS SÜRECİNDE (olayani.kesit_servisi) çağrılır: önce yarım canlı kayıtları kurtarır, sonra indirme işçisini,
    boşta taramayı (ayarda kapalıysa bekler) ve canlı kayıt izleyicisini başlatır. Her biri iş parçacığı; hata → log, diğerlerini
    ETKİLEMEZ; chat dinlemeyi etkilemez. Dönüş: {'kurtarilan': [...], 'indir': bool, 'bosta': bool, 'kayit': bool}."""
    from .gecmis import api as g
    sonuc = {"kurtarilan": [], "indir": False, "bosta": False, "kayit": False}
    for ad, fn, anahtar in (("kurtar", g.kurtar, "kurtarilan"), ("indirme", g.indir_baslat, "indir"),
                            ("boşta tarama", g.bosta_baslat, "bosta"), ("kayıt izleyici", g.kayit_izle_baslat, "kayit")):
        try:
            r = fn()
            sonuc[anahtar] = r if anahtar == "kurtarilan" else bool(r)
        except Exception as e:      # noqa
            log.warning("%s başlatılamadı: %s", ad, e)
    log.info("geçmiş yayın servisleri: %s", sonuc)
    return sonuc
