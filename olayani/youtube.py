"""YouTube Shorts upload helpers. Per-event metadata and tokens stay under ignored data/youtube/."""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
import threading
import time
import webbrowser
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qs

import requests

KOK = Path(__file__).resolve().parent.parent
VERI = KOK / "data" / "youtube"
AYAR = VERI / "ayarlar.json"
TOKEN = VERI / "token.json"
KAPSAM = ("https://www.googleapis.com/auth/youtube.upload "
          "https://www.googleapis.com/auth/youtube.readonly "
          "https://www.googleapis.com/auth/youtube.force-ssl")
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_API = "https://www.googleapis.com/upload/youtube/v3"
_TOKEN_KILIT = threading.Lock()


def _json_oku(yol, varsayilan=None):
    try:
        return json.loads(Path(yol).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return varsayilan if varsayilan is not None else {}


def _json_yaz(yol, veri):
    yol = Path(yol); yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_suffix(yol.suffix + ".tmp")
    gecici.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
    gecici.replace(yol)


def ayarlari_oku():
    return _json_oku(AYAR, {"client_secret": "", "otomatik": False, "otomatik_gorunurluk": "private"})


def ayarlari_yaz(**degisiklik):
    ayar = ayarlari_oku(); ayar.update(degisiklik); _json_yaz(AYAR, ayar); return ayar


def olay_anahtari(olay):
    return f"{olay.tarih}/{int(olay.no)}"


def metadata_yolu(olay):
    return Path(olay.klasor_yolu) / "youtube.json"


def varsayilan_metadata(olay):
    tarih = str(olay.tarih)
    saat = str(getattr(olay, "saat", ""))[:5]
    slug = str(getattr(olay, "yayinci", "Yayın"))
    durum = getattr(olay, "kesit_durumu", None) or {}
    deger = ((durum.get("pencere_sonuc") or {}).get("degerlendirme") or {})
    kanca = str(deger.get("kanca_metni") or "").strip()
    en_cok = getattr(olay, "en_cok", None) or getattr(olay, "en_cok_yazilanlar", None) or []
    ilk = en_cok[0] if en_cok else None
    tepki = str((ilk.get("metin") or ilk.get("mesaj") or "") if isinstance(ilk, dict) else getattr(ilk, "metin", getattr(ilk, "mesaj", "")))[:32].strip()
    ozet = kanca or tepki or "Chat'in verdiği tepki"
    title = (f"{slug}: {ozet}")[:52].rstrip(" :–-·") + " #shorts"
    candidates = [title]
    if tepki:
        candidates.append((f"{slug}: {tepki} tepkisi")[:52].rstrip(" :–-·") + " #shorts")
    candidates.append((f"{slug} yayınında beklenmedik an")[:52].rstrip(" :–-·") + " #shorts")
    description = (f"{slug} kanalından kısa bir an. Kaynak: https://kick.com/{slug}\n"
                   f"Klip, {slug} yayınından alınmıştır. Yayıncıya aittir.\n\nTarih: {tarih} {saat}\n#shorts")
    return {"title": title, "title_candidates": list(dict.fromkeys(candidates))[:3],
            "hook_text": kanca[:80], "description": description,
            "privacy": "private", "thumbnail": "", "video_id": "", "status": "hazir",
            "tags": [], "category_id": "22", "language": "tr", "license": "youtube",
            "made_for_kids": False, "synthetic_media": False, "embeddable": True,
            "publish_at": "",
            "thumbnail_status": "bekliyor", "uploaded_at": "", "last_error": "", "session_url": ""}


def olaylari_listele(ek_anahtar=None):
    """Tüm olay tarihlerini servisten oku; arayüz bunu işçi iş parçacığında çağırır."""
    from . import servis
    sonuc = []
    for gun in servis.gunleri_listele():
        for olay in servis.olaylari_getir(gun):
            klasor = Path(olay.klasor_yolu)
            durum = (olay.kesit_durumu or {}).get("durum")
            if (klasor / "kesit.mp4").is_file() or (klasor / "youtube.json").is_file() or durum in ("kuyrukta", "iniyor", "isleniyor", "vod_bekleniyor") or olay_anahtari(olay) == ek_anahtar:
                sonuc.append(olay)
    return sorted(sonuc, key=lambda o: (
        -float((((o.kesit_durumu or {}).get("pencere_sonuc") or {}).get("degerlendirme") or {}).get("yayin_puani", -1)),
        -float(o.an), -int(o.no)))


def metadata_oku(olay):
    sonuc = varsayilan_metadata(olay); sonuc.update(_json_oku(metadata_yolu(olay), {}))
    kd = _json_oku(Path(olay.klasor_yolu) / "kesit_durumu.json", {}) or {}
    d = ((kd.get("pencere_sonuc") or {}).get("degerlendirme") or {})
    if d:
        sonuc.update(yayin_puani=d.get("yayin_puani"), yayin_sinif=d.get("yayin_sinif"),
                     yayin_gerekce=d.get("gerekce", ""), yayina_hazir=bool(d.get("yayina_hazir")))
    return sonuc


def metadata_yaz(olay, **degisiklik):
    veri = metadata_oku(olay); veri.update(degisiklik)
    veri["title"] = str(veri.get("title", ""))[:100]
    veri["description"] = str(veri.get("description", ""))[:5000]
    if veri.get("privacy") not in ("private", "unlisted", "public"): veri["privacy"] = "private"
    veri["tags"] = [str(x).strip()[:100] for x in (veri.get("tags") or []) if str(x).strip()][:500]
    if veri.get("license") not in ("youtube", "creativeCommon"): veri["license"] = "youtube"
    _json_yaz(metadata_yolu(olay), veri); return veri


def _proxy_session():
    s = requests.Session(); s.trust_env = False
    try:
        from . import ag
        p = ag.proxy_adresi()
        if p: s.proxies = {"http": p, "https": p}
    except Exception:
        pass
    return s


def _istemci_bilgisi():
    yol = ayarlari_oku().get("client_secret") or ""
    if not yol or not Path(yol).is_file():
        raise RuntimeError("Önce YouTube için Google OAuth masaüstü istemci JSON dosyasını seç.")
    ham = _json_oku(yol)
    c = ham.get("installed") or ham.get("web") or {}
    if not c.get("client_id") or not c.get("client_secret"):
        raise RuntimeError("Google istemci JSON dosyası geçerli değil (client_id/client_secret eksik).")
    return c


def baglan():
    """Google OAuth loopback flow; browser consent is always user-driven."""
    c = _istemci_bilgisi(); state = secrets.token_urlsafe(32); verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    alinan = {"code": "", "error": ""}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            if (q.get("state") or [""])[0] != state:
                alinan["error"] = "Google doğrulama durumu eşleşmedi."; govde = "Bağlantı doğrulanamadı. Uygulamaya dönüp tekrar dene."
            elif q.get("error"):
                alinan["error"] = (q["error"] or ["OAuth iptal edildi"])[0]; govde = "Bağlantı iptal edildi. Bu sekmeyi kapatabilirsin."
            else:
                alinan["code"] = (q.get("code") or [""])[0]; govde = "YouTube hesabı bağlandı. Bu sekmeyi kapatıp uygulamaya dönebilirsin."
            govde = f"<!doctype html><meta charset='utf-8'><title>Olay Anı</title><p>{escape(govde)}</p>".encode()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(govde))); self.end_headers(); self.wfile.write(govde)
        def log_message(self, *_): pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.timeout = 180
        redirect = f"http://127.0.0.1:{server.server_port}/oauth2callback"
        params = {"client_id": c["client_id"], "redirect_uri": redirect, "response_type": "code", "scope": KAPSAM,
                  "access_type": "offline", "prompt": "consent", "state": state,
                  "code_challenge": challenge, "code_challenge_method": "S256"}
        webbrowser.open(AUTH_URL + "?" + urlencode(params), new=2)
        deadline = time.time() + 180
        while not (alinan["code"] or alinan["error"]) and time.time() < deadline:
            server.handle_request()
    if alinan["error"]: raise RuntimeError("Google hesabı bağlanmadı: " + alinan["error"])
    if not alinan["code"]: raise RuntimeError("Google doğrulaması zaman aşımına uğradı.")
    with _proxy_session() as s:
        r = s.post(c.get("token_uri", TOKEN_URL), data={"client_id": c["client_id"], "client_secret": c["client_secret"],
                      "code": alinan["code"], "code_verifier": verifier, "redirect_uri": redirect, "grant_type": "authorization_code"}, timeout=30)
        r.raise_for_status(); token = r.json()
    token["expires_at"] = time.time() + int(token.get("expires_in", 3600))
    _json_yaz(TOKEN, token)
    return True


def bagli_mi():
    return TOKEN.is_file()


def kanal_bilgisi():
    """OAuth hesabındaki YouTube kanalının temel bilgilerini döndürür."""
    r = _api(f"{API}/channels?part=snippet,statistics&mine=true")
    items = r.json().get("items") or []
    if not items: raise RuntimeError("Bu Google hesabında erişilebilir bir YouTube kanalı bulunamadı.")
    x = items[0]; s = x.get("snippet", {}); n = x.get("statistics", {})
    return {"id": x.get("id", ""), "title": s.get("title", "YouTube kanalı"),
            "description": s.get("description", ""), "custom_url": s.get("customUrl", ""),
            "subscribers": n.get("subscriberCount", "0"), "videos": n.get("videoCount", "0"),
            "views": n.get("viewCount", "0")}


def _access_token():
    with _TOKEN_KILIT:
        token = _json_oku(TOKEN, {})
        if token.get("access_token") and float(token.get("expires_at", 0)) > time.time() + 60:
            return token["access_token"]
        refresh = token.get("refresh_token")
        if not refresh: raise RuntimeError("YouTube hesabı bağlı değil. Yeniden bağlan.")
        c = _istemci_bilgisi()
        with _proxy_session() as s:
            r = s.post(c.get("token_uri", TOKEN_URL), data={"client_id": c["client_id"], "client_secret": c["client_secret"],
                          "refresh_token": refresh, "grant_type": "refresh_token"}, timeout=30)
            r.raise_for_status(); yeni = r.json()
        token.update(yeni); token["expires_at"] = time.time() + int(yeni.get("expires_in", 3600)); _json_yaz(TOKEN, token)
        return token["access_token"]


def _api(istek, method="GET", **kw):
    headers = dict(kw.pop("headers", {}) or {}); headers["Authorization"] = "Bearer " + _access_token()
    with _proxy_session() as s:
        r = s.request(method, istek, headers=headers, timeout=kw.pop("timeout", 45), **kw)
        if not r.ok and r.status_code != 308:
            try: hata = r.json().get("error", {}).get("message", r.text[:300])
            except ValueError: hata = r.text[:300]
            raise RuntimeError(f"YouTube API ({r.status_code}): {hata}")
        return r


def yukle(olay, ilerleme=None):
    """Resumable videos.insert; metadata and upload session are saved beside the cut."""
    klasor = Path(olay.klasor_yolu); video = klasor / "kesit.mp4"
    if not video.is_file(): raise RuntimeError("Bu olay için kesit.mp4 hazır değil.")
    kd = _json_oku(klasor / "kesit_durumu.json", {}) or {}
    deger = ((kd.get("pencere_sonuc") or {}).get("degerlendirme") or {})
    if deger.get("yayin_sinif") != "A":
        raise RuntimeError(f"Bu kesit yayınlanmaya hazır değil ({deger.get('yayin_sinif', 'puanlanmamış')} sınıfı). Taslak olarak kalıyor.")
    veri = metadata_oku(olay); title = str(veri.get("title", "")).strip(); desc = str(veri.get("description", ""))
    if not title: raise RuntimeError("YouTube başlığı boş olamaz.")
    boyut = video.stat().st_size
    token = _access_token()
    sonuc = None; offset = 0; url = veri.get("session_url") or ""
    if url:
        with _proxy_session() as s:
            p = s.put(url, headers={"Authorization": "Bearer " + token, "Content-Length": "0", "Content-Range": f"bytes */{boyut}"}, data=b"", timeout=(15, 45))
        if p.status_code in (200, 201):
            sonuc = p.json()
        elif p.status_code == 308:
            ran = p.headers.get("Range", ""); offset = int(ran.rsplit("-", 1)[-1]) + 1 if ran else 0
        elif p.status_code in (404, 410):
            url = ""; veri["session_url"] = ""
        else:
            raise RuntimeError(f"YouTube yükleme oturumu yanıt vermedi ({p.status_code}).")
    if not url:
        category = str(veri.get("category_id") or "22")
        body = {"snippet": {"title": title[:100], "description": desc[:5000], "categoryId": category,
                            "defaultLanguage": str(veri.get("language") or "tr")[:10], "tags": veri.get("tags", [])},
                "status": {"privacyStatus": veri.get("privacy", "private"),
                           "selfDeclaredMadeForKids": bool(veri.get("made_for_kids", False)),
                           "containsSyntheticMedia": bool(veri.get("synthetic_media", False)),
                           "embeddable": bool(veri.get("embeddable", True)), "license": veri.get("license", "youtube")}}
        if veri.get("publish_at") and veri.get("privacy") == "private":
            body["status"]["publishAt"] = str(veri["publish_at"])
        r = _api(UPLOAD_API + "/videos?uploadType=resumable&part=snippet,status", method="POST", json=body,
                 headers={"X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(boyut)}, timeout=45)
        url = r.headers.get("Location")
        if not url: raise RuntimeError("YouTube yükleme oturumu başlatılamadı.")
        veri.update(status="yukleniyor", session_url=url, last_error=""); _json_yaz(metadata_yolu(olay), veri)
    parca = 8 * 1024 * 1024
    with video.open("rb") as f:
        while offset < boyut and sonuc is None:
            f.seek(offset); buf = f.read(min(parca, boyut - offset)); son = offset + len(buf) - 1
            try:
                r = _api(url, method="PUT", data=buf, headers={"Content-Type": "video/mp4", "Content-Length": str(len(buf)),
                          "Content-Range": f"bytes {offset}-{son}/{boyut}"}, timeout=(30, 180))
            except requests.RequestException:
                # Probe server progress after a dropped connection; do not restart a completed upload blindly.
                with _proxy_session() as s:
                    p = s.put(url, headers={"Authorization": "Bearer " + _access_token(), "Content-Length": "0", "Content-Range": f"bytes */{boyut}"}, data=b"", timeout=(15, 45))
                if p.status_code in (200, 201): sonuc = p.json(); break
                elif p.status_code == 308:
                    ran = p.headers.get("Range", ""); offset = int(ran.rsplit("-", 1)[-1]) + 1 if ran else 0
                    continue
                else: raise RuntimeError(f"YouTube yükleme bağlantısı koptu ({p.status_code}). Tekrar dene.")
            if r.status_code in (200, 201):
                sonuc = r.json(); break
            if r.status_code == 308:
                ran = r.headers.get("Range", ""); offset = int(ran.rsplit("-", 1)[-1]) + 1 if ran else son + 1
                if ilerleme: ilerleme(min(99, int(offset * 100 / boyut)))
                continue
            raise RuntimeError(f"YouTube yüklemesi başarısız ({r.status_code}).")
    if sonuc is None:
        # Upload accepted the final byte but the server hasn't sent its final response yet.
        with _proxy_session() as s:
            p = s.put(url, headers={"Authorization": "Bearer " + _access_token(), "Content-Length": "0", "Content-Range": f"bytes */{boyut}"}, data=b"", timeout=(15, 45))
        if p.status_code in (200, 201): sonuc = p.json()
        else: raise RuntimeError(f"YouTube yüklemesi tamamlanamadı ({p.status_code}). Tekrar dene.")
    if not sonuc.get("id"): raise RuntimeError("YouTube yüklemesi tamamlandı ancak video kimliği dönmedi.")

    veri.update(status="yuklendi", video_id=sonuc.get("id", ""), uploaded_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
                session_url="", thumbnail_status="bekliyor", last_error="")
    _json_yaz(metadata_yolu(olay), veri)
    if ilerleme: ilerleme(100)
    return veri


def kapak_yukle(olay):
    """A Shorts thumbnail is uploaded only after YouTube reports processing succeeded."""
    veri = metadata_oku(olay); video_id = veri.get("video_id")
    if not video_id: raise RuntimeError("YouTube video kimliği bulunamadı.")
    kapak = Path(veri.get("thumbnail") or (Path(olay.klasor_yolu) / "kapak.jpg"))
    if not kapak.is_file(): raise RuntimeError("Kapak fotoğrafı bulunamadı.")
    if kapak.stat().st_size > 50 * 1024 * 1024: raise RuntimeError("YouTube kapağı 50 MB sınırını aşıyor.")
    durum = _api(API + f"/videos?part=processingDetails&id={video_id}").json()
    items = durum.get("items") or []
    if not items: raise RuntimeError("YouTube videosu bulunamadı.")
    isleme = (items[0].get("processingDetails") or {}).get("processingStatus")
    if isleme == "failed": raise RuntimeError("YouTube videoyu işleyemedi; kapak yüklenemedi.")
    if isleme != "succeeded":
        veri["thumbnail_status"] = "isleniyor"; _json_yaz(metadata_yolu(olay), veri); return False
    mime = "image/png" if kapak.suffix.lower() == ".png" else "image/jpeg"
    with kapak.open("rb") as f:
        _api(UPLOAD_API + "/thumbnails/set?" + urlencode({"videoId": video_id}), method="POST", data=f.read(),
             headers={"Content-Type": mime, "Content-Length": str(kapak.stat().st_size)}, timeout=(30, 120))
    veri["thumbnail_status"] = "yuklendi"; _json_yaz(metadata_yolu(olay), veri); return True


def olayi_sil(olay):
    """Yüklenmiş video varsa YouTube'dan kaldır, sonra olayın tüm yerel verisini sil."""
    # UI objects can be stale if the event folder was updated/renamed after the list was loaded.
    # Resolve the current disk record by stable date + number before reading metadata or deleting remotely.
    from . import servis
    if isinstance(olay, dict): tarih, no = olay.get("tarih"), olay.get("no")
    else: tarih, no = getattr(olay, "tarih", None), getattr(olay, "no", None)
    if not tarih or no is None:
        raise RuntimeError("Silinecek olayın tarih/sıra bilgisi bulunamadı.")
    olay = next((x for x in servis.olaylari_getir(tarih) if int(x.no) == int(no)), None)
    if olay is None:
        raise RuntimeError("Silinecek olay artık kayıtlı değil; listeyi yenile.")
    veri = metadata_oku(olay)
    video_id = str(veri.get("video_id") or "").strip()
    if veri.get("status") == "yuklendi" and video_id:
        try:
            _api(API + "/videos", method="DELETE", params={"id": video_id}, timeout=45)
        except RuntimeError as e:
            if "(404)" not in str(e):
                raise
    return servis.olayi_sil(olay)

