"""Servis eki: Kick hesabı, kurulum sihirbazı, anahtar kaydı, Tailscale. servis.py bunları yeniden dışa açar. Qt'ye bağlı değil.
Şemalar: docs/servis_api.md -> 'Kick hesabı / kurulum / Tailscale'."""
import os
import re
import time

from . import kick_hesap, sistem
from .kick_api import KOK

PANEL = "https://kick.com/settings/developer"
_kur = {"calisiyor": False, "yuzde": 0, "metin": "", "sonuc": None}


def _servis():
    from . import servis
    return servis


# ---------------------------------------------------------------- Kick hesabı
def kick_hesap_durumu():
    """-> kick_hesap.durum() sözlüğü: bagli, durum (bagli|bagli_degil|yeniden_baglan), kullanici, kapsam, baglanti_zamani,
    redirect_adresi, kimlik_var, baglaniyor, hata, panel_notu. Hızlı, ağ yok."""
    return kick_hesap.durum()


def kick_bagla_baslat():
    """-> {'ok','url','neden'}. url'yi tarayıcıda aç; arka planda http://localhost:8765/kick/geri dinlenir. Bitişi kick_hesap_durumu() ile izle."""
    return kick_hesap.baglan_baslat()


def kick_bagla_iptal():
    """Süren "Kick'e bağlan" beklemesini bırakır (port serbest kalır). Hemen döner."""
    return kick_hesap.baglan_iptal()


def kick_baglanti_kes():
    """Token Kick'te iptal edilir (revoke) + yerelden silinir. -> {'ok','iptal_edildi'}. Ağ kullanır -> thread."""
    return kick_hesap.baglanti_kes()


# ---------------------------------------------------------------- anahtar kaydı
def _env_yolu():
    return (sistem.ayar_klasoru() if sistem.paketli_mi() else KOK) / ".env"


def kick_anahtar_kaydet(client_id, client_secret):
    """Önce Kick'e doğrulatır (kick_anahtar_dogrula), geçerliyse .env'e (0600) yazar; diğer satırlar korunur. Değerler loglanmaz.
    -> {'ok','neden'}"""
    client_id, client_secret = (client_id or "").strip(), (client_secret or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-.]{8,200}", client_id) or not re.fullmatch(r"[A-Za-z0-9_\-.]{8,200}", client_secret):
        return {"ok": False, "neden": "Client ID / Secret geçersiz karakter içeriyor ya da çok kısa."}
    r = _servis().kick_anahtar_dogrula(client_id, client_secret)
    if not r.get("ok"):
        return r
    yol = _env_yolu()
    try:
        satirlar = yol.read_text(encoding="utf-8").splitlines() if yol.exists() else []
    except OSError:
        satirlar = []
    yeni = {"KICK_CLIENT_ID": client_id, "KICK_CLIENT_SECRET": client_secret}
    cikti, gorulen = [], set()
    for s in satirlar:
        ad = s.split("=", 1)[0].strip()
        if ad in yeni and not s.lstrip().startswith("#"):
            cikti.append(f"{ad}={yeni[ad]}")
            gorulen.add(ad)
        else:
            cikti.append(s)
    cikti += [f"{a}={v}" for a, v in yeni.items() if a not in gorulen]
    gecici = yol.with_name(yol.name + ".yeni")
    fd = os.open(gecici, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(cikti) + "\n")
    os.replace(gecici, yol)
    try:
        os.chmod(yol, 0o600)
    except OSError:
        pass
    return {"ok": True, "neden": ""}


# ---------------------------------------------------------------- kurulum sihirbazı
def _adim(ad, durum, aciklama, yapilacak="", kopyala="", baglanti=""):
    return {"ad": ad, "durum": durum, "aciklama": aciklama, "yapilacak": yapilacak, "kopyala": kopyala, "baglanti": baglanti}


def kick_kurulum_denetle(disaridan=True):
    """Adım listesi [{ad, durum: tamam|eksik|hata, aciklama, yapilacak, kopyala, baglanti}]. Sırayla:
    1 Kick anahtarları (.env/anahtar deposu) · 2 Token alınıyor mu (ağ) · 3 Webhook adresi hazır mı · 4 Adres dışarıdan 200 veriyor mu
    (ağ, disaridan=False ile atlanır) · 5 Abonelikler tam mı · 6 Son gerçek webhook ne zaman geldi. Bloklayıcı (ağ) -> thread'de çağır."""
    s = _servis()
    adimlar = []
    k_id, k_gizli = sistem.kick_kimligi()
    if not (k_id and k_gizli):
        try:
            from .kick_api import env_oku
            e = env_oku()
            k_id, k_gizli = e.get("KICK_CLIENT_ID"), e.get("KICK_CLIENT_SECRET")
        except OSError:
            pass
    if k_id and k_gizli:
        adimlar.append(_adim("Kick anahtarları", "tamam", "Client ID ve Secret kayıtlı."))
        t = s.kick_anahtar_dogrula(k_id, k_gizli)
        adimlar.append(_adim("Kick token", "tamam" if t["ok"] else "hata",
                             "Kick anahtarları kabul ediyor." if t["ok"] else t["neden"],
                             "" if t["ok"] else "Anahtarları kick.com/settings/developer'dan kontrol edip yeniden kaydet.",
                             baglanti="" if t["ok"] else PANEL))
    else:
        adimlar.append(_adim("Kick anahtarları", "eksik", "Client ID / Secret yok.",
                             "Kick geliştirici panelinde uygulama oluştur, anahtarları buraya yapıştır.", baglanti=PANEL))
        adimlar.append(_adim("Kick token", "eksik", "Önce anahtarlar gerekli."))
    tun = s.tunel_durum()
    url = tun.webhook_url
    if url and tun.acik:
        adimlar.append(_adim("Webhook adresi", "tamam", "Adres hazır.", "Kick panelinde Webhook URL alanına aynen bu adres yazılı olmalı.", url, PANEL))
    else:
        adimlar.append(_adim("Webhook adresi", "eksik", "Tünel açık değil, adres yok.", "Dinleyiciyi başlat; adres oluşunca burada görünür."))
    if disaridan and url and tun.acik:
        try:
            r = s._oturum().get(url, timeout=15)
            ok = r.status_code == 200
            adimlar.append(_adim("Adres dışarıdan erişilebilir", "tamam" if ok else "hata",
                                 "Dışarıdan GET 200 döndü." if ok else f"Dışarıdan HTTP {r.status_code} döndü.",
                                 "" if ok else "Dinleyici açık mı? Tünel/Tailscale durumuna bak."))
        except Exception as e:      # noqa
            adimlar.append(_adim("Adres dışarıdan erişilebilir", "hata", f"Ulaşılamadı ({type(e).__name__}).",
                                 "İnternet/proxy ve tünel durumunu kontrol et."))
    else:
        adimlar.append(_adim("Adres dışarıdan erişilebilir", "eksik", "Denetlenemedi (adres yok ya da atlandı)."))
    try:
        from . import abonelik as ab
        a = ab.durum_oku()
    except Exception:      # noqa
        a = None
    if a and a.get("ok") and not a.get("eksik") and time.time() - a.get("zaman", 0) < 3 * max(a.get("aralik_sn", 600), 60):
        adimlar.append(_adim("Abonelikler", "tamam", "Bütün yayıncılar için chat aboneliği tam."))
    elif a and a.get("hata") == "webhook_kapali":
        adimlar.append(_adim("Abonelikler", "hata", "Kick panelinde webhook kapalı.", "Panelde 'Enable Webhooks' aç ve adresi yaz.", baglanti=PANEL))
    elif a:
        adimlar.append(_adim("Abonelikler", "hata", "Eksik ya da kontrol edilemedi: " + ", ".join(a.get("eksik") or []) or str(a.get("hata") or "")[:100],
                             "Dinleyici birkaç dakikada kendiliğinden yeniler."))
    else:
        adimlar.append(_adim("Abonelikler", "eksik", "Henüz abonelik kontrolü yapılmadı.", "Dinleyiciyi başlat."))
    son = s._son_chat_yazimi()
    if son and time.time() - son < 3600:
        adimlar.append(_adim("Son webhook", "tamam", f"{int((time.time() - son) / 60)} dk önce mesaj geldi."))
    elif son:
        adimlar.append(_adim("Son webhook", "eksik", f"Son mesaj {int((time.time() - son) / 3600)} saat önce (yayıncılar kapalı olabilir)."))
    else:
        adimlar.append(_adim("Son webhook", "eksik", "Henüz hiç webhook gelmedi.", "Kick panelinde adresi girdiysen bir yayıncı yazılana kadar bekle."))
    return adimlar


# ---------------------------------------------------------------- Tailscale
def tailscale_durumu(disaridan=False):
    """-> {'kurulu','calisiyor','giris': 'tamam'|'gerekli'|'yok','arka_uc','giris_url','adres','webhook_url','funnel_acik',
    'secili' (config tailscale mi),'saglik' ('alici_var'|'tunel_var'|'bozuk'|None; yalnız disaridan=True),'kurulum_baglantisi','kurulum'(ilerleme)}.
    disaridan=False hızlı (yerel CLI çağrıları)."""
    from .tailscale import kur, yonetici as y
    d = {"kurulu": kur.kurulu_mu(), "calisiyor": False, "giris": "yok", "arka_uc": None, "giris_url": "", "adres": "", "webhook_url": "",
         "funnel_acik": False, "funnel_izni": False, "izin_url": "", "secili": False, "saglik": None, "kurulum_baglantisi": kur.WINDOWS_KURUCU if sistem.WINDOWS else "",
         "kurulum": dict(_kur)}
    try:
        from .kick_api import ayar_oku
        d["secili"] = str((ayar_oku().get("tunel") or {}).get("saglayici") or "").lower() == "tailscale"
    except Exception:      # noqa
        pass
    if not d["kurulu"]:
        return d
    b = y.bilgi()
    d["arka_uc"], d["giris_url"] = b["arka_uc"], b["giris_url"]
    d["calisiyor"] = b["arka_uc"] is not None
    if b["arka_uc"] == "Running":
        d["giris"], d["adres"] = "tamam", b["adres"]
        d["webhook_url"] = b["adres"] + y.YOL if b["adres"] else ""
        d["funnel_izni"], d["izin_url"] = b.get("funnel_izni", False), b.get("izin_url", "")
        d["funnel_acik"] = y.funnel_yollari() == [y.YOL]
        if disaridan and d["adres"]:
            d["saglik"] = y.disaridan_kontrol(d["adres"])
    elif b["arka_uc"] is not None:
        d["giris"] = "gerekli"
    return d


def tailscale_kur(ilerleme=None):
    """Bloklayıcı (thread'de çağır). ilerleme(yuzde, metin). -> {'ok','neden','baglanti'?}. Linux: resmi paket, sha256 doğrulu, sudo yok."""
    from .tailscale import kur
    _kur.update(calisiyor=True, yuzde=0, metin="", sonuc=None)

    def ara(y, m):
        _kur.update(yuzde=y, metin=m)
        if ilerleme:
            ilerleme(y, m)
    try:
        r = kur.indir(ara)
    finally:
        _kur["calisiyor"] = False
    _kur["sonuc"] = r
    return r


def tailscale_giris_baslat():
    """-> {'ok','url','neden'}: url'yi tarayıcıda aç / QR göster. Giriş bitince tailscale_durumu()['giris']=='tamam'."""
    from .tailscale import yonetici
    return yonetici.giris_baslat()


def tailscale_funnel_ac():
    """Yalnız Funnel'ı açar (sağlayıcıyı değiştirmez). Bloklayıcı. -> {'ok','neden','baglanti'}"""
    from .tailscale import yonetici as y
    return y.funnel_ac()


def tailscale_sec():
    """Yalnız funnel adresi DIŞARIDAN 200 verdikten sonra sağlayıcıyı tailscale yapar (Cloudflare posta kutusu yedek olarak açık kalır).
    Bloklayıcı (ağ). -> {'ok','neden','webhook_url','kick_paneli','not'}"""
    from .tailscale import yonetici as y
    d = tailscale_durumu()
    if d["giris"] != "tamam":
        return {"ok": False, "neden": "Önce Tailscale girişini tamamla."}
    f = y.funnel_ac()
    if not f["ok"]:
        return {"ok": False, "neden": f["neden"], "baglanti": f["baglanti"]}
    if y.disaridan_kontrol(d["adres"]) != "alici_var":
        return {"ok": False, "neden": "Funnel adresi dışarıdan henüz 200 vermiyor (dinleyici açık mı? Funnel izni/HTTPS açık mı?)."}
    from . import config_yaz
    config_yaz.yaz(KOK / "config.yaml", "tunel", {"saglayici": "tailscale"})
    try:
        from . import tunel_servisi
        tunel_servisi.tutucu_yeniden_ac()
    except Exception:      # noqa
        pass
    return {"ok": True, "neden": "", "webhook_url": d["webhook_url"], "kick_paneli": PANEL,
            "not": "Kick panelinde Webhook URL'yi bu yeni adresle değiştir. İlk webhook gelene kadar eski (Cloudflare) yol açık kalır; sonra da yedek olarak sessizce kalır."}
