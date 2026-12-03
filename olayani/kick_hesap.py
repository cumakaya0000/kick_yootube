"""Kick hesabı bağlama: OAuth 2.1 Authorization Code + PKCE (resmi: docs.kick.com / KickDevDocs generating-tokens-oauth2-flow).
Yetki: id.kick.com/oauth/authorize, token: id.kick.com/oauth/token, iptal: id.kick.com/oauth/revoke.
Geri dönüş adresi SABİT: http://localhost:8765/kick/geri  -> Kick geliştirici panelinde uygulamanın Redirect URL alanına AYNEN kayıtlı olmalı.
Kapsam en az: user:read channel:read events:subscribe. Refresh token yalnız anahtar deposunda (sistem.gizli_*).
Chat dinleme App Access Token ile aynen sürer; hesap bağlı olmasa da her şey çalışır."""
import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qs

from . import ag, kick_api, sistem

log = logging.getLogger("kick_hesap")
YETKI_URL = "https://id.kick.com/oauth/authorize"
TOKEN_URL = "https://id.kick.com/oauth/token"
IPTAL_URL = "https://id.kick.com/oauth/revoke"
KULLANICI_URL = "https://api.kick.com/public/v1/users"
PORT = 8765
GERI_YOL = "/kick/geri"
GERI_ADRESI = f"http://localhost:{PORT}{GERI_YOL}"
KAPSAM = "user:read channel:read events:subscribe"
GIZLI_YENILEME = "kick_hesap_yenileme"
ZAMAN_ASIMI = 300
_is = {"calisiyor": False, "bitti": False, "hata": None, "dur": None}
_kilit = threading.Lock()
_erisim = {"token": None, "bitis": 0.0}


def _dosya() -> Path:
    p = sistem.veri_klasoru() / "data" / "kick_hesap"
    p.mkdir(parents=True, exist_ok=True)
    return p / "hesap.json"


def _oku():
    try:
        return json.loads(_dosya().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _yaz(**alan):
    d = {**_oku(), **alan}
    y = _dosya()
    t = y.with_suffix(".tmp")
    t.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(t, y)
    return d


def _kimlik():
    k_id, k_gizli = sistem.kick_kimligi()
    if not (k_id and k_gizli):
        env = kick_api.env_oku()
        k_id, k_gizli = env.get("KICK_CLIENT_ID"), env.get("KICK_CLIENT_SECRET")
    return k_id, k_gizli


def pkce_uret():
    """-> (verifier, challenge). S256."""
    v = secrets.token_urlsafe(64)[:96]
    c = base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()
    return v, c


def yetki_adresi(client_id, challenge, state):
    return YETKI_URL + "?" + urlencode({"response_type": "code", "client_id": client_id, "redirect_uri": GERI_ADRESI,
                                        "scope": KAPSAM, "code_challenge": challenge, "code_challenge_method": "S256", "state": state})


def _token_al(oturum, **form):
    r = oturum.post(TOKEN_URL, data=form, timeout=20)
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code}")
    j = r.json()
    if not j.get("access_token"):
        raise RuntimeError("erişim anahtarı yok")
    return j


def _sakla(j):
    if j.get("refresh_token"):
        sistem.gizli_yaz(GIZLI_YENILEME, j["refresh_token"])
    _erisim.update(token=j["access_token"], bitis=time.time() + int(j.get("expires_in") or 3600) - 60)


def kodu_degistir(kod, verifier, oturum=None):
    """Yetki kodunu token'a çevirir, saklar, kullanıcı adını okur. Dönüş: kullanıcı adı ('' olabilir)."""
    oturum = oturum or ag.oturum()
    k_id, k_gizli = _kimlik()
    j = _token_al(oturum, grant_type="authorization_code", client_id=k_id, client_secret=k_gizli,
                  redirect_uri=GERI_ADRESI, code_verifier=verifier, code=kod)
    _sakla(j)
    ad = ""
    try:
        r = oturum.get(KULLANICI_URL, headers={"Authorization": "Bearer " + j["access_token"]}, timeout=20)
        if r.status_code == 200:
            v = (r.json().get("data") or [{}])[0]
            ad = v.get("name") or ""
    except Exception:       # noqa  (ad alınamazsa bağlantı yine geçerli)
        pass
    _yaz(durum="bagli", kullanici=ad, kapsam=j.get("scope") or KAPSAM, baglanti_zamani=time.time(), hata=None)
    return ad


def erisim_tokeni(oturum=None):
    """Geçerli kullanıcı erişim anahtarı (gerekirse yenilenir; Kick yeni refresh token da verir). Bağlı değilse None."""
    if _erisim["token"] and time.time() < _erisim["bitis"]:
        return _erisim["token"]
    rt = sistem.gizli_oku(GIZLI_YENILEME)
    if not rt:
        return None
    k_id, k_gizli = _kimlik()
    try:
        j = _token_al(oturum or ag.oturum(), grant_type="refresh_token", client_id=k_id, client_secret=k_gizli, refresh_token=rt)
    except RuntimeError as e:
        if "400" in str(e) or "401" in str(e):
            sistem.gizli_sil(GIZLI_YENILEME)
            _yaz(durum="yeniden_baglan", hata="Kick bağlantıyı reddetti; yeniden bağlan.")
        return None
    except Exception as e:      # noqa  ağ: bağlantı düşmedi
        log.warning("kick token yenilenemedi (ağ?): %s", type(e).__name__)
        return None
    _sakla(j)
    return j["access_token"]


class _Isleyici(BaseHTTPRequestHandler):
    sonuc = None        # {'kod','state'} ya da {'hata'}

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        if u.path != GERI_YOL:
            self.send_response(404); self.end_headers(); return
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        type(self).sonuc = {"kod": q.get("code"), "state": q.get("state"), "hata": q.get("error")}
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write("<meta charset=utf-8><body style='font-family:sans-serif'>Bağlandı. Bu sekmeyi kapatabilirsin.".encode())


def _bekle(state, verifier, oturum, zaman_asimi, dur):
    """Yerel dinleyici (yalnız 127.0.0.1): tek geri dönüşü bekler, state'i doğrular, token alır. -> (ok, neden)"""
    _Isleyici.sonuc = None
    try:
        sunucu = HTTPServer(("127.0.0.1", PORT), _Isleyici)
    except OSError:
        return False, f"{PORT} numaralı yerel port kullanımda; başka bir bağlantı denemesi açık olabilir."
    sunucu.timeout = 1
    bitis = time.time() + zaman_asimi
    try:
        while _Isleyici.sonuc is None and time.time() < bitis and not dur.is_set():
            sunucu.handle_request()
    finally:
        sunucu.server_close()
    s = _Isleyici.sonuc
    if not s:
        return False, "Zaman aşımı: Kick'te izin verilmedi."
    if s.get("hata") or not s.get("kod"):
        return False, "Kick izni reddedildi."
    if not s.get("state") or not hmac.compare_digest(str(s["state"]), state):
        return False, "Güvenlik denetimi (state) tutmadı; tekrar dene."
    try:
        kodu_degistir(s["kod"], verifier, oturum)
    except Exception as e:      # noqa
        return False, "Anahtar alınamadı (%s). Redirect URL panelde kayıtlı mı?" % type(e).__name__
    return True, ""


def durum():
    """-> {'bagli','durum': 'bagli'|'bagli_degil'|'yeniden_baglan','kullanici','kapsam','baglanti_zamani','redirect_adresi',
    'kimlik_var','baglaniyor','hata','panel_notu'}"""
    d = _oku()
    var = bool(sistem.gizli_oku(GIZLI_YENILEME))
    st = d.get("durum") or "bagli_degil"
    if st == "bagli" and not var:
        st = "bagli_degil"
    k_id, k_gizli = _kimlik()
    return {"bagli": st == "bagli", "durum": st, "kullanici": d.get("kullanici") or "", "kapsam": d.get("kapsam") or "",
            "baglanti_zamani": d.get("baglanti_zamani"), "redirect_adresi": GERI_ADRESI, "kimlik_var": bool(k_id and k_gizli),
            "baglaniyor": _is["calisiyor"], "hata": _is["hata"] or d.get("hata"),
            "panel_notu": f"Kick geliştirici panelinde uygulamanın Redirect URL alanına şunu ekle: {GERI_ADRESI}"}


def baglan_baslat(oturum=None, zaman_asimi=ZAMAN_ASIMI):
    """-> {'ok','url','neden'}. url'yi tarayıcıda aç; arka planda geri dönüş dinlenir (durum(): baglaniyor/hata)."""
    k_id, k_gizli = _kimlik()
    if not (k_id and k_gizli):
        return {"ok": False, "url": "", "neden": "Önce Kick Client ID ve Secret'ı kaydet (kurulum sihirbazı)."}
    with _kilit:
        if _is["calisiyor"]:
            return {"ok": False, "url": "", "neden": "Bağlantı zaten bekleniyor."}
        _is.update(calisiyor=True, bitti=False, hata=None, dur=threading.Event())
    verifier, challenge = pkce_uret()
    state = secrets.token_urlsafe(24)

    def is_():
        try:
            ok, neden = _bekle(state, verifier, oturum, zaman_asimi, _is["dur"])
            _is["hata"] = None if ok else neden
        finally:
            _is.update(calisiyor=False, bitti=True)
    threading.Thread(target=is_, daemon=True, name="kick-baglan").start()
    return {"ok": True, "url": yetki_adresi(k_id, challenge, state), "neden": ""}


def baglan_iptal():
    if _is.get("dur"):
        _is["dur"].set()


def baglanti_kes(oturum=None):
    """Refresh token'ı Kick'te iptal eder (revoke) ve yerelden siler. Ağ hatası olsa da yerel silinir. -> {'ok','iptal_edildi'}"""
    rt = sistem.gizli_oku(GIZLI_YENILEME)
    iptal = False
    if rt:
        try:
            r = (oturum or ag.oturum()).post(IPTAL_URL, params={"token": rt, "token_hint_type": "refresh_token"},
                                             headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=15)
            iptal = r.status_code == 200
        except Exception:       # noqa
            pass
    sistem.gizli_sil(GIZLI_YENILEME)
    _erisim.update(token=None, bitis=0.0)
    _yaz(durum="bagli_degil", kullanici="", hata=None)
    return {"ok": True, "iptal_edildi": iptal}
