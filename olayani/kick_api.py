"""Resmi Kick Public API istemcisi (docs.kick.com). Belgelenmemiş uç nokta kullanmaz."""
import os
import time
from pathlib import Path

import requests
import yaml

from olayani import ag as _ag

# KOD = kodun durduğu klasör; KOK = veri/ayar/çıktı klasörü (testler için OLAYANI_KOK ile değiştirilebilir)
KOD = Path(__file__).resolve().parent.parent
KOK = Path(os.environ.get("OLAYANI_KOK") or KOD).resolve()
TOKEN_URL = "https://id.kick.com/oauth/token"
API = "https://api.kick.com/public/v1"


def ayar_oku():
    yol = KOK / "config.yaml"
    if not yol.exists():            # yeni kurulum: varsayılan ayarlar
        yol = Path(__file__).resolve().parent.parent / "paket" / "config.varsayilan.yaml"
    with open(yol, encoding="utf-8") as f:
        return yaml.safe_load(f)


def env_oku():
    degerler = {}
    try:
        satirlar = (KOK / ".env").read_text(encoding="utf-8").splitlines()
    except OSError:          # .env yoksa anahtarlar keyring/ortamdan gelir
        satirlar = []
    for satir in satirlar:
        satir = satir.strip()
        if satir and not satir.startswith("#") and "=" in satir:
            k, v = satir.split("=", 1)
            degerler[k.strip()] = v.strip().strip('"').strip("'")
    return degerler


class KickAPI:
    def __init__(self):
        ayar = ayar_oku()
        env = env_oku()
        self.client_id = env.get("KICK_CLIENT_ID") or os.environ.get("KICK_CLIENT_ID")
        self.client_secret = env.get("KICK_CLIENT_SECRET") or os.environ.get("KICK_CLIENT_SECRET")
        if not self.client_id or not self.client_secret:     # sihirbazın anahtar deposuna (keyring) yazdıkları
            from . import sistem
            k_id, k_gizli = sistem.kick_kimligi()
            self.client_id = self.client_id or k_id
            self.client_secret = self.client_secret or k_gizli
        if not self.client_id or not self.client_secret:
            raise SystemExit(".env içinde KICK_CLIENT_ID / KICK_CLIENT_SECRET boş.")
        self.s = _ag.oturum()   # proxy adresi her istekte tazelenir (IP değişirse kopmaz)
        self._token = None
        self._token_bitis = 0

    def token(self):
        if self._token and time.time() < self._token_bitis - 60:
            return self._token
        r = self.s.post(TOKEN_URL, data={
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self.client_secret,
        }, timeout=20)
        if r.status_code != 200:
            raise RuntimeError(f"Token alınamadı: HTTP {r.status_code} {r.text[:200]}")
        j = r.json()
        self._token = j["access_token"]
        self._token_bitis = time.time() + int(j.get("expires_in", 3600))
        return self._token

    def get(self, yol, params=None):
        r = self.s.get(f"{API}{yol}", params=params, timeout=20,
                       headers={"Authorization": f"Bearer {self.token()}"})
        r.raise_for_status()
        return r.json()

    def kanallar(self, sluglar):
        # Resmi: GET /channels?slug=a&slug=b (en fazla 50)
        return self.get("/channels", params=[("slug", s) for s in sluglar]).get("data", [])

    def _istek(self, yontem, yol, **kw):
        r = self.s.request(yontem, f"{API}{yol}", timeout=20,
                           headers={"Authorization": f"Bearer {self.token()}"}, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{yontem} {yol} → HTTP {r.status_code} {r.text[:300]}")
        return r.json() if r.content else {}

    def public_key(self):
        # Resmi: GET /public-key → webhook imzalarını doğrulamak için Kick'in PEM anahtarı
        return self.get("/public-key")["data"]["public_key"]

    def abonelikler(self):
        return self._istek("GET", "/events/subscriptions").get("data", [])

    def abone_ol(self, broadcaster_id, olaylar=("chat.message.sent",)):
        govde = {"broadcaster_user_id": int(broadcaster_id), "method": "webhook",
                 "events": [{"name": o, "version": 1} for o in olaylar]}
        return self._istek("POST", "/events/subscriptions", json=govde).get("data", [])

    def abonelik_sil(self, idler):
        if idler:
            self._istek("DELETE", "/events/subscriptions", params=[("id", i) for i in idler])
