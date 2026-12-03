"""Sabit adres (posta kutusu): gecikmeli mesaj kabulü, istemci teslimi/onayı, Cloudflare kurulumu (taklit), sağlayıcı seçimi. Ağsız (yalnız 127.0.0.1)."""
import os
import base64
import json
import sys
import threading
import time
from datetime import datetime, timezone

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa


@pytest.fixture(scope="module")
def ozel():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _pem(ozel):
    return ozel.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()


def _istek(ozel, mid, yas_sn, posta=None):
    t = time.time() - yas_sn
    ts = datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    g = json.dumps({"message_id": mid, "content": "oha", "created_at": ts, "sender": {"username": "n"},
                    "broadcaster": {"channel_slug": "tstyay"}}).encode()
    im = base64.b64encode(ozel.sign(f"{mid}.{ts}.".encode() + g, padding.PKCS1v15(), hashes.SHA256())).decode()
    b = {"Kick-Event-Message-Id": mid, "Kick-Event-Message-Timestamp": ts, "Kick-Event-Signature": im, "Kick-Event-Type": "chat.message.sent"}
    if posta:
        b["X-Olayani-Posta"] = posta
    return b, g, t


@pytest.fixture
def posta(kok, monkeypatch):
    from olayani.posta import istemci, kur
    monkeypatch.setattr(istemci, "YEREL_ANAHTAR", kok.root / "data" / "durum" / "posta_yerel")
    monkeypatch.setattr(kur, "DOSYA", kok.root / "data" / "durum" / "posta.json")
    depo = {}
    monkeypatch.setattr(kur.sistem, "gizli_oku", lambda ad: depo.get(ad))
    monkeypatch.setattr(kur.sistem, "gizli_yaz", lambda ad, v: depo.__setitem__(ad, v))
    return type("P", (), {"i": istemci, "k": kur, "depo": depo, "kok": kok})


class Yazici:
    def __init__(self):
        self.k = []

    def yaz(self, slug, kayit, zaman=None):
        self.k.append((slug, kayit, zaman))


def test_gecikmeli_mesaj_yalniz_yerel_parolayla(posta, ozel):
    from olayani import webhook as w
    anahtar = posta.i.yerel_anahtar()
    assert os.name == "nt" or oct(posta.i.YEREL_ANAHTAR.stat().st_mode)[-3:] == "600"
    y = Yazici()
    a = w.Alici(_pem(ozel), y, 0)
    a.isle(*_istek(ozel, "a1", 7200)[:2])                       # eski + parola yok → red
    a.isle(*_istek(ozel, "a2", 7200, "yanlis")[:2])             # eski + yanlış parola → red
    assert y.k == [] and a.istatistik["eski_zaman"] == 2
    b, g, t = _istek(ozel, "a3", 7200, anahtar)
    a.isle(b, g)
    a.isle(b, g)                                                # kutu yeniden gönderirse tekrar ayıklanır
    (slug, kayit, zaman), = y.k
    assert kayit["gecikmeli"] and abs(zaman - t) < 2 and a.istatistik["tekrar"] == 1
    assert a.son_mesaj == {} and 7200 < a.gecikmeli_pencere() < 9000       # canlı sayaçlar bozulmaz, tespit geriye bakar
    a.isle(*_istek(ozel, "a4", 49 * 3600, anahtar)[:2])         # 48 saatten eski → red
    a.isle(*_istek(ozel, "a5", 2, anahtar)[:2])                 # taze mesaj normal akış
    assert len(y.k) == 2 and "gecikmeli" not in y.k[1][1] and "tstyay" in a.son_mesaj


def test_gecikmeli_mesaj_kendi_gununun_dosyasina(posta, tmp_path):
    from olayani import webhook as w
    y = w.JSONLYazici(tmp_path / "chat")
    t = datetime(2026, 11, 30, 23, 59).timestamp()
    y.yaz("tstyay", {"a": 1}, zaman=t)
    assert (tmp_path / "chat" / "tstyay" / "2026-11-30.jsonl").exists()


def test_istemci_teslim_onay_ve_alici_kapaliyken_bekleme(posta, monkeypatch):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from websockets.sync.server import serve
    onaylar, gelen, kapali = [], [], threading.Event()
    kapali.set()

    class H(BaseHTTPRequestHandler):
        def do_POST(s):
            g = s.rfile.read(int(s.headers["Content-Length"]))
            kod = 503 if kapali.is_set() else 200
            if kod == 200:
                gelen.append((s.headers["Kick-Event-Message-Id"], s.headers["X-Olayani-Posta"], g.decode()))
            s.send_response(kod); s.send_header("Content-Length", "0"); s.end_headers()

        def log_message(s, *a):
            pass
    yerel = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=yerel.serve_forever, daemon=True).start()

    def kutu(ws):
        assert ws.request.headers["Authorization"] == "Bearer gz"
        ws.send(json.dumps({"t": "m", "l": [{"s": i, "b": {"Kick-Event-Message-Id": f"k{i}"}, "g": "ğ😂"} for i in (1, 2)]}))
        ws.send(json.dumps({"t": "sayfa"}))
        for v in ws:
            if v == "ping":
                ws.send("pong")
            else:
                onaylar.append(json.loads(v))
    sv = serve(kutu, "127.0.0.1", 0)
    threading.Thread(target=sv.serve_forever, daemon=True).start()
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")      # ortamdaki proxy yerel bağlantıyı bozmamalı
    c = posta.i.Istemci(f"http://127.0.0.1:{sv.socket.getsockname()[1]}", "gz", f"http://127.0.0.1:{yerel.server_port}", proxy_fn=lambda: None)
    try:
        c.baslat()
        time.sleep(1.2)
        assert c.bagli and gelen == [] and onaylar == []         # alıcı kapalı: onay YOK → kutu saklar
        kapali.clear()
        son = time.time() + 10
        while time.time() < son and not any(o.get("sayfa") for o in onaylar):
            time.sleep(0.05)
        assert [g[0] for g in gelen] == ["k1", "k2"] and gelen[0][1] == posta.i.yerel_anahtar() and gelen[0][2] == "ğ😂"
        assert onaylar[-1] == {"onay": 2, "sayfa": True}
    finally:
        c.kapat(); sv.shutdown(); yerel.shutdown(); yerel.server_close()
    assert not c.calisiyor_mu()


class _Yanit:
    def __init__(self, sonuc=None, kod=200, metin="", hata=None):
        self.status_code, self.ok, self.text = kod, kod < 400, metin
        self._j = {"success": kod < 400, "result": sonuc, "errors": [{"code": hata, "message": "x"}] if hata else []}

    def json(self):
        return self._j


class _CF:
    def __init__(self, betik_var=False, yetkisiz=False):
        self.headers, self.cagri, self.betik_var, self.yetkisiz = {}, [], betik_var, yetkisiz

    def request(self, y, url, **k):
        yol = url.split("/v4", 1)[1]
        self.cagri.append((y, yol, k))
        if self.yetkisiz:
            return _Yanit(kod=403, hata=10000)
        if yol == "/accounts":
            return _Yanit([{"id": "H", "name": "ben"}])
        if yol.endswith("/workers/subdomain"):
            return _Yanit({"subdomain": "benim"})
        if yol.endswith("/workers/scripts"):
            return _Yanit([{"id": "olay-ani-posta"}] if self.betik_var else [])
        return _Yanit({})

    def get(self, url, **k):
        return _Yanit(metin="ok")


@pytest.mark.parametrize("betik_var", [False, True])
def test_kur(posta, monkeypatch, betik_var):
    cf = _CF(betik_var)
    monkeypatch.setattr(posta.k.ag, "oturum", lambda: cf)
    assert not posta.k.kurulu()
    r = posta.k.kur("A" * 40, kick_anahtari="PEM")
    assert r["webhook_url"] == "https://olay-ani-posta.benim.workers.dev/kick/webhook" and posta.k.kurulu()
    meta = json.loads(next(k for y, _, k in cf.cagri if y == "PUT")["files"]["metadata"][1])
    assert ("migrations" in meta) == (not betik_var)            # yeniden kurulumda birikmiş mesajlar silinmez / göç tekrarlanmaz
    assert "A" * 40 not in posta.k.DOSYA.read_text() and posta.depo["OLAYANI_POSTA_GIZLI"] not in posta.k.DOSYA.read_text()
    g = posta.depo["OLAYANI_POSTA_GIZLI"]
    posta.k.kur(kick_anahtari="PEM")                            # kayıtlı anahtarla yeniden: parola ve adres aynı
    assert posta.depo["OLAYANI_POSTA_GIZLI"] == g


def test_kur_hatalari_kaydetmez(posta, monkeypatch):
    monkeypatch.setattr(posta.k.ag, "oturum", lambda: _CF(yetkisiz=True))
    with pytest.raises(posta.k.PostaHatasi, match="eksik görünüyor"):
        posta.k.kur("kisa", kick_anahtari="PEM")
    with pytest.raises(posta.k.PostaHatasi, match="yeni anahtar oluştur"):
        posta.k.kur("B" * 40, kick_anahtari="PEM")
    assert posta.depo == {} and not posta.k.kurulu()


def test_saglayici_secimi(posta, monkeypatch):
    from olayani import tunel_saglayici as ts
    monkeypatch.delenv("OLAYANI_TUNEL_TAKLIT", raising=False)
    monkeypatch.setattr(ts, "ngrok_anahtari", lambda: "var")
    class Cf:
        ad = "cloudflared"
        def __init__(self, port): pass
    s, b = ts.sec({"saglayici": "otomatik"}, Cf)
    assert s.ad == "cloudflared" and b["ngrok_anahtar_gerekli"]           # ücretsiz ngrok (20.000 istek/ay) kendiliğinden seçilmez
    monkeypatch.setattr(ts, "posta_kurulu", lambda: True)
    s, b = ts.sec({"saglayici": "otomatik"}, Cf)
    assert s.ad == "posta" and s.sabit and not b["ngrok_anahtar_gerekli"]
    assert ts.sec({"saglayici": "cloudflared"}, Cf)[0].ad == "cloudflared"


def test_worker_kurallari():
    from olayani.posta import kur
    js = kur.WORKER.read_text()
    assert "imzaDogru" in js and "timingSafeEqual" in js and kur.SINIF in js


@pytest.mark.parametrize("eski,canli,beklenen", [(True, False, "yeniden"), (True, True, "canli"), (False, True, "sinyal")])
@pytest.mark.parametrize("tutucu_durur", [True, False])
def test_sabit_adrese_gec(posta, monkeypatch, eski, canli, beklenen, tutucu_durur):
    import time
    from types import SimpleNamespace as N
    from olayani import servis, servis_ek as e
    is_ = []
    monkeypatch.setattr(posta.k, "kurulu", lambda: True)
    monkeypatch.setattr(servis, "surec_bul", lambda: N(pid=11))
    monkeypatch.setattr(servis, "durdur", lambda: is_.append("dur") or N(durdu=True))
    monkeypatch.setattr(servis, "baslat", lambda: is_.append("bas"))
    monkeypatch.setattr(e.tunel_mod, "tutucu_pid", lambda: 12)
    monkeypatch.setattr(e.tunel_mod, "tutucu_durdur", lambda: is_.append("tutucu_durdur") or tutucu_durur)
    for ad in ("tutucu_baslat", "tutucu_yeniden_ac"):
        monkeypatch.setattr(e.tunel_mod, ad, lambda ad=ad: is_.append(ad) or True)
    monkeypatch.setattr(e, "_eski_kod_mu", lambda pid: eski)
    monkeypatch.setattr(e, "_dinleyici_durumu", lambda: {"yayincilar": [{"canli": canli, "son_mesaj_zamani": time.time() - 5}]})
    r = e.sabit_adrese_gec()
    if beklenen == "canli":
        assert r == {"tamam": False, "neden": "canli"} and is_ == []      # akan yayına dokunulmaz
    elif beklenen == "sinyal":
        assert r["tamam"] and is_ == ["tutucu_yeniden_ac"]
    elif tutucu_durur:
        assert r["tamam"] and is_ == ["dur", "tutucu_durdur", "tutucu_baslat", "bas"]
    else:
        assert r["neden"] == "durmadi" and is_ == ["dur", "tutucu_durdur", "bas"]     # dinleyici kapalı kalmaz


def test_proxy_adresi_metin(posta, monkeypatch):
    """Proxy websockets'e (url, kaynak, ağ geçidi) üçlüsü değil, yalnız adres metni olarak gider."""
    from olayani import ag
    from olayani.posta import istemci, saglayici
    monkeypatch.setattr(ag, "secili", lambda *a, **k: ("clash", "http://127.0.0.1:7897"))
    assert saglayici.PostaKutusu()._proxy() == "http://127.0.0.1:7897"
    gelen = {}
    def sahte(url, **k):
        gelen.update(k, url=url)
        raise ConnectionError
    monkeypatch.setattr(istemci, "connect", sahte)
    with pytest.raises(ConnectionError):
        istemci.Istemci("https://x.workers.dev", "g")._bir_baglanti()
    assert gelen["proxy"] == "http://127.0.0.1:7897" and gelen["url"] == "wss://x.workers.dev/baglan"
