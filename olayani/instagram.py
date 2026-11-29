"""Instagram Reels publishing via Meta's Facebook Login publishing flow."""
from __future__ import annotations

import json
import shutil
import secrets
import subprocess
import threading
import time
import webbrowser
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

import requests

KOK = Path(__file__).resolve().parent.parent
VERI = KOK / "data" / "instagram"
AYAR = VERI / "ayarlar.json"
TOKEN = VERI / "hesap.json"
API = "https://graph.facebook.com/v27.0"
AUTH = "https://www.facebook.com/v27.0/dialog/oauth"
TOKEN_URL = "https://graph.facebook.com/v27.0/oauth/access_token"
KAPSAM = "instagram_basic,instagram_content_publish,pages_read_engagement"
_KILIT = threading.Lock()


def _oku(yol, varsayilan=None):
    try:
        return json.loads(Path(yol).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return varsayilan if varsayilan is not None else {}


def _yaz(yol, veri):
    yol = Path(yol); yol.parent.mkdir(parents=True, exist_ok=True)
    tmp = yol.with_suffix(yol.suffix + ".tmp")
    tmp.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(yol)


def ayarlari_oku():
    return _oku(AYAR, {"app_id": "", "app_secret": "", "redirect_uri": "http://localhost:8765/oauth/callback"})


def ayarlari_yaz(**degisiklik):
    x = ayarlari_oku(); x.update(degisiklik); _yaz(AYAR, x); return x


def bagli_mi():
    return bool(_oku(TOKEN, {}).get("instagram_user_id"))


def hesap():
    return _oku(TOKEN, {})


def olay_anahtari(olay): return f"{olay.tarih}/{int(olay.no)}"


def metadata_yolu(olay): return Path(olay.klasor_yolu) / "instagram.json"


def metadata_oku(olay):
    varsayilan = {"caption": f"{olay.yayinci} yayınından yakalanan an.\n\n#kick #kesit",
                  "music_note": "", "audio_mode": "keep", "share_to_feed": True,
                  "ai_generated": False, "thumb_offset": 0, "status": "hazir",
                  "container_id": "", "media_id": "", "permalink": "", "last_error": ""}
    varsayilan.update(_oku(metadata_yolu(olay), {})); return varsayilan


def metadata_yaz(olay, **degisiklik):
    x = metadata_oku(olay); x.update(degisiklik)
    x["caption"] = str(x.get("caption", ""))[:2200]
    x["music_note"] = str(x.get("music_note", ""))[:200]
    x["audio_mode"] = x.get("audio_mode") if x.get("audio_mode") in ("keep", "mix", "replace", "mute") else "keep"
    _yaz(metadata_yolu(olay), x); return x


def _istek(method, url, token=None, **kw):
    headers = dict(kw.pop("headers", {}) or {})
    if token: headers["Authorization"] = "Bearer " + token
    r = requests.request(method, url, headers=headers, timeout=kw.pop("timeout", 60), **kw)
    if not r.ok:
        try: msg = r.json().get("error", {}).get("message", r.text[:400])
        except ValueError: msg = r.text[:400]
        raise RuntimeError(f"Meta API ({r.status_code}): {msg}")
    return r


def baglan():
    cfg = ayarlari_oku(); app_id = str(cfg.get("app_id", "")).strip(); secret = str(cfg.get("app_secret", "")).strip()
    redirect = str(cfg.get("redirect_uri", "")).strip()
    if not app_id or not secret: raise RuntimeError("Önce Instagram ayarlarından Meta App ID ve App Secret gir.")
    if not redirect.startswith("http://localhost:") and not redirect.startswith("http://127.0.0.1:"):
        raise RuntimeError("Masaüstü OAuth yönlendirmesi localhost adresi olmalı; Meta panelindeki adresle birebir eşleştir.")
    u = urlparse(redirect)
    if u.path != "/oauth/callback" or not u.port: raise RuntimeError("Yönlendirme adresi port içermeli ve /oauth/callback ile bitmeli.")
    state = secrets.token_urlsafe(24); result = {"code": "", "error": ""}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            if (q.get("state") or [""])[0] != state: result["error"] = "OAuth state doğrulaması başarısız."
            elif q.get("error"): result["error"] = (q.get("error_description") or q["error"])[0]
            else: result["code"] = (q.get("code") or [""])[0]
            msg = "Instagram hesabı bağlandı. Bu sekmeyi kapatabilirsin." if result["code"] else "Bağlantı tamamlanamadı. Uygulamaya dön."
            body = f"<!doctype html><meta charset='utf-8'><title>Olay Anı</title><p>{escape(msg)}</p>".encode()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
        def log_message(self, *_): pass

    try:
        server = HTTPServer((u.hostname, u.port), Handler); server.timeout = 180
    except OSError as e: raise RuntimeError(f"OAuth geri dönüş portu açılamadı: {e}") from e
    params = {"client_id": app_id, "redirect_uri": redirect, "response_type": "code", "scope": KAPSAM, "state": state}
    webbrowser.open(AUTH + "?" + urlencode(params), new=2)
    deadline = time.time() + 180
    with server:
        while not (result["code"] or result["error"]) and time.time() < deadline: server.handle_request()
    if result["error"]: raise RuntimeError("Instagram bağlantısı başarısız: " + result["error"])
    if not result["code"]: raise RuntimeError("Instagram OAuth zaman aşımına uğradı.")
    short = _istek("GET", TOKEN_URL, params={"client_id": app_id, "client_secret": secret, "redirect_uri": redirect, "code": result["code"]}).json()
    long = _istek("GET", TOKEN_URL, params={"grant_type": "fb_exchange_token", "client_id": app_id, "client_secret": secret, "fb_exchange_token": short["access_token"]}).json()
    user_token = long["access_token"]
    me = _istek("GET", API + "/me", user_token, params={"fields": "id,name"}).json()
    pages = _istek("GET", API + "/me/accounts", user_token, params={"fields": "id,name,access_token,instagram_business_account{id,username}", "limit": 100}).json().get("data", [])
    matches = [(p, p.get("instagram_business_account") or {}) for p in pages if p.get("instagram_business_account", {}).get("id")]
    if not matches: raise RuntimeError("Bu Facebook hesabında bağlı Instagram profesyonel hesabı bulunamadı. Instagram hesabını bir Facebook Sayfasına bağla.")
    if len(matches) > 1:
        # Avoid publishing to an arbitrary account; user must disambiguate in the UI.
        _yaz(TOKEN, {"user_token": user_token, "user_name": me.get("name", ""), "accounts": [{"page_id": p["id"], "page_name": p.get("name", ""), "page_token": p.get("access_token", ""), "instagram_user_id": ig["id"], "username": ig.get("username", "")} for p, ig in matches]})
    else:
        p, ig = matches[0]
        _yaz(TOKEN, {"user_token": user_token, "user_name": me.get("name", ""), "page_id": p["id"], "page_name": p.get("name", ""), "page_token": p.get("access_token", ""), "instagram_user_id": ig["id"], "username": ig.get("username", "")})
    return hesap()


def hesap_sec(instagram_user_id):
    x = hesap(); secilen = next((a for a in x.get("accounts", []) if a.get("instagram_user_id") == instagram_user_id), None)
    if not secilen: raise RuntimeError("Instagram hesabı listede bulunamadı.")
    x.update(secilen); x.pop("accounts", None); _yaz(TOKEN, x); return x


def reels_yukle(olay, ilerleme=None):
    with _KILIT:
        account = hesap(); ig_id = account.get("instagram_user_id"); token = account.get("page_token")
        if not ig_id or not token: raise RuntimeError("Instagram hesabı bağlı değil.")
        source = Path(olay.klasor_yolu) / "kesit.mp4"
        if not source.is_file(): raise RuntimeError("Bu olayın kesit.mp4 dosyası hazır değil.")
        meta = metadata_oku(olay); caption = meta.get("caption", "").strip()
        if not caption: raise RuntimeError("Instagram açıklaması boş olamaz.")
        video = _ses_hazirla(source, meta)
        size = video.stat().st_size
        if size <= 0: raise RuntimeError("Kesit dosyası boş.")
        if ilerleme: ilerleme(5)
        body = {"media_type": "REELS", "upload_type": "resumable", "caption": caption,
                "share_to_feed": "true" if meta.get("share_to_feed", True) else "false",
                "thumb_offset": max(0, int(meta.get("thumb_offset", 0))) * 1000,
                "access_token": token}
        if meta.get("ai_generated"): body["is_ai_generated"] = "true"
        # The API only offers a cover_url for a publicly hosted image. For local clips use thumb_offset.
        container = meta.get("container_id")
        if not container:
            container = _istek("POST", f"{API}/{ig_id}/media", token, data=body, timeout=60).json().get("id")
            if not container: raise RuntimeError("Meta video yükleme oturumu açamadı.")
            metadata_yaz(olay, status="yukleniyor", container_id=container, last_error="")
        if ilerleme: ilerleme(10)
        with video.open("rb") as f:
            _istek("POST", f"https://rupload.facebook.com/ig-api-upload/v27.0/{container}", timeout=(30, 300),
                   headers={"Authorization": "OAuth " + token, "offset": "0", "file_size": str(size), "Content-Type": "application/octet-stream"}, data=f)
        if ilerleme: ilerleme(75)
        for _ in range(30):
            state = _istek("GET", f"{API}/{container}", token, params={"fields": "status_code"}, timeout=30).json().get("status_code")
            if state in ("FINISHED", "PUBLISHED"): break
            if state in ("ERROR", "EXPIRED"): raise RuntimeError(f"Instagram video işlemesi başarısız: {state}")
            time.sleep(2)
        else: raise RuntimeError("Instagram video işlemesi zaman aşımına uğradı; Yenile/Tekrar dene.")
        if ilerleme: ilerleme(90)
        result = _istek("POST", f"{API}/{ig_id}/media_publish", token, data={"creation_id": container}, timeout=90).json()
        media = result.get("id")
        if not media: raise RuntimeError("Instagram yanıtında yayın kimliği yok.")
        link = ""
        try: link = _istek("GET", f"{API}/{media}", token, params={"fields": "permalink"}).json().get("permalink", "")
        except Exception: pass
        metadata_yaz(olay, status="yuklendi", media_id=media, permalink=link, container_id="", uploaded_at=time.strftime("%Y-%m-%dT%H:%M:%S"), last_error="")
        if ilerleme: ilerleme(100)
        return metadata_oku(olay)


def _ses_hazirla(source, meta):
    """Copy/compose the selected audio track without modifying the original event cut."""
    mode = meta.get("audio_mode", "keep"); track = Path(meta.get("music_file", "")) if meta.get("music_file") else None
    if mode == "keep": return source
    if mode in ("mix", "replace") and (not track or not track.is_file()):
        raise RuntimeError("Müzikle karıştırma/değiştirme için önce geçerli bir müzik dosyası seç.")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg: raise RuntimeError("Ses düzenleme için ffmpeg gerekli; uygulama kurulumunu/ffmpeg'i kontrol et.")
    out = source.parent / "instagram_yukleme.mp4"; tmp = source.parent / "instagram_yukleme.tmp.mp4"
    cmd = [ffmpeg, "-nostdin", "-v", "error", "-y", "-i", str(source)]
    if mode == "mute": cmd += ["-map", "0:v:0", "-c:v", "copy", "-an"]
    else:
        cmd += ["-stream_loop", "-1", "-i", str(track)]
        if mode == "mix":
            cmd += ["-filter_complex", "[0:a:0][1:a:0]amix=inputs=2:duration=first:dropout_transition=2[a]", "-map", "0:v:0", "-map", "[a]", "-c:a", "aac", "-b:a", "192k", "-c:v", "copy", "-shortest"]
        else:
            cmd += ["-map", "0:v:0", "-map", "1:a:0", "-c:a", "aac", "-b:a", "192k", "-c:v", "copy", "-shortest"]
    cmd += ["-movflags", "+faststart", str(tmp)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=1200)
        if p.returncode: raise RuntimeError((p.stderr or "ffmpeg ses düzenleme hatası").strip()[-800:])
        tmp.replace(out)
    except subprocess.TimeoutExpired as e:
        try: tmp.unlink(missing_ok=True)
        except OSError: pass
        raise RuntimeError("Ses düzenleme 20 dakikada tamamlanmadı.") from e
    except Exception:
        try: tmp.unlink(missing_ok=True)
        except OSError: pass
        raise
    return out
