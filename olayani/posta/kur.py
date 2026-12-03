"""Posta kutusunu kullanıcının Cloudflare hesabına kurar (resmi REST API; wrangler/node gerekmez).

kur(anahtar=None, ilerleme=None) -> {"adres", "hesap"}.  Anahtar ve kutu parolası işletim sisteminin anahtar deposunda; .env/depoya girmez.
"""
import json
import logging
import re
import secrets
import time
from pathlib import Path

import requests

from .. import ag, sistem
from .. import durum as dr

log = logging.getLogger("posta")
API = "https://api.cloudflare.com/client/v4"
# Yetkileri hazır dolu gelen anahtar sayfası (Cloudflare'in belgelediği 'user token URL'): yalnız Workers yazma + hesap adı okuma.
ANAHTAR_SAYFASI = ("https://dash.cloudflare.com/profile/api-tokens?permissionGroupKeys="
                   "%5B%7B%22key%22%3A%22workers_scripts%22%2C%22type%22%3A%22edit%22%7D%2C"
                   "%7B%22key%22%3A%22account_settings%22%2C%22type%22%3A%22read%22%7D%5D&accountId=%2A&zoneId=all&name=Olay%20Ani")
BETIK = "olay-ani-posta"
SINIF, GOC = "Kutu", "v1"
ANAHTAR_ADI, GIZLI_ADI = "CLOUDFLARE_API_TOKEN", "OLAYANI_POSTA_GIZLI"
DOSYA = dr.DURUM_KLASORU / "posta.json"
YOL = "/kick/webhook"
WORKER = Path(__file__).with_name("worker.js")


class PostaHatasi(RuntimeError):
    """Kullanıcıya gösterilecek Türkçe hata."""


def ayar():
    d = dr.json_oku(DOSYA)
    return d if isinstance(d, dict) and d.get("adres") else {}


def kurulu():
    return bool(ayar() and sistem.gizli_oku(GIZLI_ADI))


def _oturum(anahtar):
    s = ag.oturum()
    s.headers["Authorization"] = f"Bearer {anahtar}"
    return s


def _cagir(s, yontem, yol, **k):
    try:
        r = s.request(yontem, API + yol, timeout=45, **k)
    except requests.RequestException as e:
        raise PostaHatasi(f"Cloudflare'e bağlanılamadı ({type(e).__name__}). İnternetini kontrol edip tekrar dene.")
    try:
        j = r.json()
    except ValueError:
        raise PostaHatasi(f"Cloudflare beklenmeyen yanıt verdi (HTTP {r.status_code}).")
    if r.ok and j.get("success", True):
        return j.get("result")
    kod = [e.get("code") for e in j.get("errors") or []]
    if r.status_code in (401, 403) or 9109 in kod or 10000 in kod or 6003 in kod:
        raise PostaHatasi("Cloudflare anahtarı geçersiz ya da yetkisi eksik. Uygulamadaki Kur düğmesinin açtığı sayfadan yeni anahtar oluştur.")
    raise PostaHatasi("Cloudflare: " + "; ".join(str(e.get("message", ""))[:120] for e in j.get("errors") or [{"message": f"HTTP {r.status_code}"}]))


def _alt_alan(s, hesap):
    """Hesabın <ad>.workers.dev adı; hiç yoksa rastgele bir ad alınır."""
    try:
        r = _cagir(s, "GET", f"/accounts/{hesap}/workers/subdomain")
        if r and r.get("subdomain"):
            return r["subdomain"]
    except PostaHatasi as e:
        if "anahtarı geçersiz" in str(e):
            raise
    ad = "oa-" + secrets.token_hex(5)
    _cagir(s, "PUT", f"/accounts/{hesap}/workers/subdomain", json={"subdomain": ad})
    return ad


def kur(anahtar=None, ilerleme=lambda m: None, kick_anahtari=None, bekle=90):
    anahtar = (anahtar or sistem.gizli_oku(ANAHTAR_ADI) or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_\-]{30,200}", anahtar):
        raise PostaHatasi("Anahtar eksik görünüyor. Cloudflare'de oluşturulan anahtarın tamamını yapıştır.")
    s = _oturum(anahtar)
    ilerleme("Cloudflare hesabı bulunuyor…")
    hesaplar = _cagir(s, "GET", "/accounts") or []
    if not hesaplar:
        raise PostaHatasi("Bu anahtarla hesap bulunamadı. Uygulamadaki Kur düğmesinin açtığı sayfadan yeni anahtar oluştur.")
    hesap = hesaplar[0]["id"]
    if kick_anahtari is None:
        from ..kick_api import KickAPI
        kick_anahtari = KickAPI().public_key()
    gizli = sistem.gizli_oku(GIZLI_ADI) or secrets.token_urlsafe(32)
    ilerleme("Posta kutusu kuruluyor…")
    alt = _alt_alan(s, hesap)
    var = any(x.get("id") == BETIK for x in _cagir(s, "GET", f"/accounts/{hesap}/workers/scripts") or [])
    meta = {"main_module": "worker.js", "compatibility_date": "2025-06-01",
            "bindings": [{"type": "durable_object_namespace", "name": "KUTU", "class_name": SINIF},
                         {"type": "secret_text", "name": "GIZLI", "text": gizli},
                         {"type": "plain_text", "name": "KICK_ANAHTAR", "text": kick_anahtari}]}
    if not var:
        meta["migrations"] = {"new_tag": GOC, "new_sqlite_classes": [SINIF]}
    _cagir(s, "PUT", f"/accounts/{hesap}/workers/scripts/{BETIK}", files={
        "metadata": (None, json.dumps(meta), "application/json"),
        "worker.js": ("worker.js", WORKER.read_bytes(), "application/javascript+module")})
    _cagir(s, "POST", f"/accounts/{hesap}/workers/scripts/{BETIK}/subdomain", json={"enabled": True})
    adres = f"https://{BETIK}.{alt}.workers.dev"
    ilerleme("Adres deneniyor…")
    son = time.time() + bekle
    while True:
        try:
            r = ag.oturum().get(adres + YOL, timeout=15)
            if r.status_code == 200 and r.text == "ok":
                break
        except requests.RequestException:
            pass
        if time.time() > son:
            raise PostaHatasi("Kutu kuruldu ama adres henüz yanıt vermiyor; birkaç dakika sonra tekrar dene.")
        time.sleep(4)
    sistem.gizli_yaz(GIZLI_ADI, gizli)       # yalnız her şey çalışınca kaydet
    sistem.gizli_yaz(ANAHTAR_ADI, anahtar)
    dr.atomik_yaz(DOSYA, {"adres": adres, "webhook_url": adres + YOL, "kuruldu": time.time()})
    log.info("posta kutusu hazır: %s", adres)
    return {"adres": adres, "webhook_url": adres + YOL, "hesap": hesaplar[0].get("name", "")}
