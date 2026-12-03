# Mantık cumakaya0000/kick (Apache-2.0) YouTube servislerinden uyarlanmıştır; kod yeniden yazılmıştır.
"""YouTube OAuth: loopback (127.0.0.1) InstalledAppFlow. client_secret ve refresh token YALNIZ anahtar deposunda
(sistem.gizli_*); dosya diske kopyalanmaz. Bağlantıyı kesmek yalnız yerel token'ı siler; YouTube'dan hiçbir şey silinmez."""
import json
import threading
from datetime import datetime

from .. import ag, sistem
from . import _ortak as o

_durum_dosyasi = lambda: o.klasor() / "hesap.json"      # noqa: E731  (kanal adı, bağlantı zamanı, durum; GİZLİ DEĞİL)
_baglan_is = {"calisiyor": False, "hata": None, "bitti": False}


def _http_proxy():
    try:
        return ag.proxy_adresi()
    except Exception:
        return None


def requests_oturumu():
    """ag.py'nin seçtiği proxy ile requests oturumu (OAuth token alışverişi için)."""
    import requests
    s = requests.Session()
    s.trust_env = False
    p = _http_proxy()
    if p:
        s.proxies = {"http": p, "https": p}
    return s


def httplib2_http():
    """ag.py'nin seçtiği proxy ile httplib2.Http (API çağrıları için)."""
    import httplib2
    p = _http_proxy()
    if not p:
        return httplib2.Http(timeout=60)
    h, port = ag.host_port(p)
    return httplib2.Http(proxy_info=httplib2.ProxyInfo(httplib2.socks.PROXY_TYPE_HTTP, h, port), timeout=60)


# ---------------------------------------------------------------- istemci gizlisi (client_secret.json)
def istemci_gizli_kaydet(json_yolu):
    """Kullanıcının seçtiği client_secret JSON'unu OKUYUP içeriği anahtar deposuna yazar (dosya kopyalanmaz). -> {'ok','neden'}"""
    try:
        veri = json.loads(open(json_yolu, encoding="utf-8").read())
    except (OSError, ValueError):
        return {"ok": False, "neden": "Dosya okunamadı ya da geçerli JSON değil."}
    ic = veri.get("installed") or veri.get("web")
    if not ic or not ic.get("client_id") or not ic.get("client_secret"):
        return {"ok": False, "neden": "Bu bir Google OAuth istemci dosyası değil (installed/web, client_id, client_secret yok)."}
    sistem.gizli_yaz(o.GIZLI_ISTEMCI, json.dumps({"installed": {
        "client_id": ic["client_id"], "client_secret": ic["client_secret"],
        "auth_uri": ic.get("auth_uri", "https://accounts.google.com/o/oauth2/auth"),
        "token_uri": ic.get("token_uri", "https://oauth2.googleapis.com/token"),
        "redirect_uris": ["http://localhost"]}}))
    return {"ok": True, "neden": ""}


def istemci_gizli_var_mi():
    return bool(sistem.gizli_oku(o.GIZLI_ISTEMCI))


def _istemci_gizli():
    s = sistem.gizli_oku(o.GIZLI_ISTEMCI)
    return json.loads(s) if s else None


# ---------------------------------------------------------------- bağlan / kes
def _durum_yaz(**alan):
    d = o.json_oku(_durum_dosyasi(), {})
    d.update(alan)
    o.json_yaz(_durum_dosyasi(), d)
    return d


def baglan(tarayici_ac=True, zaman_asimi=300, mesaj=None):
    """ENGELLER (kullanıcı tarayıcıda izin verene dek). Loopback 127.0.0.1, rastgele port. -> {'ok','neden'}.
    Arayüz bunu iş parçacığında çağırmalı: baglan_arka_planda()."""
    gizli = _istemci_gizli()
    if not gizli:
        return {"ok": False, "neden": "Önce Google istemci dosyasını (client_secret JSON) seç."}
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
        akis = InstalledAppFlow.from_client_config(gizli, o.KAPSAMLAR)
        p = _http_proxy()
        if p:
            akis.oauth2session.proxies = {"http": p, "https": p}
        cred = akis.run_local_server(host="127.0.0.1", port=0, open_browser=tarayici_ac, timeout_seconds=zaman_asimi,
                                     authorization_prompt_message=mesaj or "", success_message="Bağlandı. Bu sekmeyi kapatabilirsin.",
                                     access_type="offline", prompt="consent")
    except Exception as e:      # noqa
        return {"ok": False, "neden": "Bağlanılamadı: %s" % type(e).__name__}
    if not cred.refresh_token:
        return {"ok": False, "neden": "Google yenileme anahtarı vermedi; tekrar dene (izin ekranında onayla)."}
    sistem.gizli_yaz(o.GIZLI_YENILEME, cred.refresh_token)
    _durum_yaz(durum="bagli", baglanti_zamani=o.simdi().isoformat(timespec="seconds"), hata=None)
    try:
        from . import panel
        _durum_yaz(kanal_adi=panel.kanal_ozeti().get("kanal_adi"))
    except Exception:       # noqa
        pass
    return {"ok": True, "neden": ""}


def baglan_arka_planda(tarayici_ac=True):
    """Hemen döner; durum: baglan_isi() -> {'calisiyor','bitti','hata'}."""
    if _baglan_is["calisiyor"]:
        return False

    def _is():
        _baglan_is.update(calisiyor=True, bitti=False, hata=None)
        r = baglan(tarayici_ac)
        _baglan_is.update(calisiyor=False, bitti=True, hata=None if r["ok"] else r["neden"])
    threading.Thread(target=_is, daemon=True, name="youtube-baglan").start()
    return True


def baglan_isi():
    return dict(_baglan_is)


def baglantiyi_kes():
    """YALNIZ yerel refresh token silinir (istemci dosyası içeriği kalır). YouTube'a hiçbir istek gitmez; hiçbir şey silinmez."""
    sistem.gizli_sil(o.GIZLI_YENILEME)
    _durum_yaz(durum="bagli_degil", kanal_adi=None)
    return True


def istemci_gizlisini_sil():
    sistem.gizli_sil(o.GIZLI_ISTEMCI)
    return True


def yeniden_baglan_gerekli():
    return bool(o.json_oku(_durum_dosyasi(), {}).get("durum") == "yeniden_baglan")


def yeniden_baglan_isaretle(neden=""):
    _durum_yaz(durum="yeniden_baglan", hata=neden)


# ---------------------------------------------------------------- kimlik bilgisi / durum
def kimlik_bilgisi():
    """google.oauth2 Credentials (access token tazelenmiş). Bağlı değilse ya da token düşmüşse None
    (düşmüşse durum 'yeniden_baglan' olur)."""
    gizli, rt = _istemci_gizli(), sistem.gizli_oku(o.GIZLI_YENILEME)
    if not (gizli and rt):
        return None
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    ic = gizli["installed"]
    cred = Credentials(None, refresh_token=rt, token_uri=ic["token_uri"], client_id=ic["client_id"],
                       client_secret=ic["client_secret"], scopes=o.KAPSAMLAR)
    try:
        cred.refresh(Request(session=requests_oturumu()))
    except RefreshError:
        yeniden_baglan_isaretle("Google bağlantıyı reddetti (7 gün dolmuş ya da izin geri alınmış).")
        return None
    except Exception as e:      # ağ hatası: bağlantı düşmedi, sadece şimdi ulaşılamıyor
        o.log.warning("youtube token tazelenemedi (ağ?): %s", type(e).__name__)
        raise
    return cred


def durum():
    """-> {'bagli': bool, 'durum': 'bagli'|'bagli_degil'|'yeniden_baglan'|'taklit', 'taklit': bool, 'kanal_adi',
    'baglanti_gun': float|None, 'kalan_gun': float|None (Test modu 7 gün), 'istemci_gizli_var': bool, 'uyari': str|None}"""
    d = o.json_oku(_durum_dosyasi(), {})
    rt_var = bool(sistem.gizli_oku(o.GIZLI_YENILEME))
    st = d.get("durum") or ("bagli" if rt_var else "bagli_degil")
    if st == "bagli" and not rt_var:
        st = "bagli_degil"
    taklit = o.taklit_istendi()
    gun = None
    if d.get("baglanti_zamani") and st == "bagli":
        try:
            gun = round((o.simdi() - datetime.fromisoformat(d["baglanti_zamani"])).total_seconds() / 86400, 2)
        except ValueError:
            pass
    test_modu = o.ayar().get("test_modu", True)
    kalan = round(max(0.0, 7 - gun), 2) if (gun is not None and test_modu) else None
    uyari = None
    if st == "yeniden_baglan":
        uyari = "YouTube bağlantısı düştü. 'Yeniden bağlan' de."
    elif kalan is not None and kalan < 1.5:
        uyari = "Bağlantı yakında düşebilir (Test modu 7 gün). Gerekirse yeniden bağlan."
    return {"bagli": st == "bagli" or taklit, "durum": "taklit" if taklit else st, "taklit": taklit,
            "kanal_adi": d.get("kanal_adi"), "baglanti_gun": gun, "kalan_gun": kalan,
            "istemci_gizli_var": istemci_gizli_var_mi(), "uyari": uyari}
