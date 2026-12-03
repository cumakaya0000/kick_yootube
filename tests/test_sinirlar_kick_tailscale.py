"""3 Aralık: sınırlar anahtarı, Kick hesabı (OAuth PKCE), anahtar kaydı, Tailscale indirme, llama zip. Ağsız."""
import hashlib
import io
import os
import tarfile
import types
import zipfile

import pytest

from olayani import kick_hesap, kick_api, sinirlar, sistem
from olayani.tailscale import kur


@pytest.fixture
def kok(tmp_path, monkeypatch):
    (tmp_path / "config.yaml").write_text("yayincilar: [a]\n", encoding="utf-8")
    monkeypatch.setattr(kick_api, "KOK", tmp_path)
    monkeypatch.setenv("OLAYANI_KOK", str(tmp_path))
    depo = {}
    monkeypatch.setattr(sistem, "gizli_yaz", lambda a, v: depo.__setitem__(a, v) or "dosya")
    monkeypatch.setattr(sistem, "gizli_oku", lambda a: depo.get(a))
    monkeypatch.setattr(sistem, "gizli_sil", lambda a: depo.pop(a, None))
    monkeypatch.setattr(sistem, "kick_kimligi", lambda: ("cid12345", "sec12345"))
    return tmp_path, depo


def test_sinirlar_varsayilan_kapali_ve_ayarla(kok):
    assert sinirlar.acik() is False
    assert sinirlar.ayarla(True) is True
    assert sinirlar.acik() is True
    assert sinirlar.ayarla(False) is False


def test_motor_ve_gecmis_sinirlari(kok, monkeypatch):
    from olayani.kesit.motor import Motor
    ay = {"saatlik_sinir": 1, "gunluk_sinir_mb": 100}
    m = types.SimpleNamespace(saat_kullanim=lambda: 99, saat_deneme=lambda: 999, saat_klip_kullanim=lambda: 99, bugun_bayt=lambda: 10 ** 12)
    m.kesit_dolu = lambda a: Motor.kesit_dolu(m, a)
    assert not Motor.kesit_dolu(m, ay) and not Motor.klip_dolu(m, ay) and not Motor.gunluk_dolu(m, ay)
    sinirlar.ayarla(True)
    assert Motor.kesit_dolu(m, ay) and Motor.klip_dolu(m, ay) and Motor.gunluk_dolu(m, ay)
    from olayani.gecmis import ortak
    monkeypatch.setattr(ortak, "veri_bugun", lambda: {"tarama_mb": 10 ** 9})
    assert ortak.tarama_limit_doldu() is True
    sinirlar.ayarla(False)
    assert ortak.tarama_limit_doldu() is False


def test_pkce_ve_adres():
    v, c = kick_hesap.pkce_uret()
    assert c == __import__("base64").urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()
    u = kick_hesap.yetki_adresi("cid", c, "st")
    assert u.startswith("https://id.kick.com/oauth/authorize?") and "code_challenge_method=S256" in u
    assert "localhost%3A8765%2Fkick%2Fgeri" in u and "user%3Aread+channel%3Aread+events%3Asubscribe" in u


class _Yanit:
    def __init__(self, kod=200, j=None):
        self.status_code, self._j = kod, j or {}

    def json(self):
        return self._j


class _Oturum:
    def __init__(self):
        self.cagrilar = []

    def post(self, url, data=None, params=None, **k):
        self.cagrilar.append((url, data or params))
        if url.endswith("/token"):
            return _Yanit(200, {"access_token": "AT", "refresh_token": "RT2", "expires_in": 3600, "scope": "user:read"})
        return _Yanit(200)

    def get(self, url, **k):
        return _Yanit(200, {"data": [{"name": "birisi"}]})


def test_kod_degistir_yenile_kes(kok):
    _, depo = kok
    o = _Oturum()
    assert kick_hesap.kodu_degistir("kod", "ver", o) == "birisi"
    assert depo[kick_hesap.GIZLI_YENILEME] == "RT2" and kick_hesap.durum()["bagli"]
    assert o.cagrilar[0][1]["code_verifier"] == "ver" and o.cagrilar[0][1]["grant_type"] == "authorization_code"
    kick_hesap._erisim.update(token=None, bitis=0)
    assert kick_hesap.erisim_tokeni(o) == "AT"
    assert o.cagrilar[1][1]["grant_type"] == "refresh_token"
    r = kick_hesap.baglanti_kes(o)
    assert r["iptal_edildi"] and kick_hesap.GIZLI_YENILEME not in depo and not kick_hesap.durum()["bagli"]
    assert o.cagrilar[2][0].endswith("/oauth/revoke")


def test_anahtar_kaydet_izin_ve_koruma(kok, monkeypatch):
    tmp, _ = kok
    from olayani import servis_kurulum as sk, servis
    monkeypatch.setattr(sk, "KOK", tmp)
    monkeypatch.setattr(servis, "kick_anahtar_dogrula", lambda i, s: {"ok": True, "neden": ""})
    (tmp / ".env").write_text("DIGER=1\nKICK_CLIENT_ID=eski\n", encoding="utf-8")
    assert sk.kick_anahtar_kaydet("yenicid123", "yenisecret1")["ok"]
    t = (tmp / ".env").read_text()
    assert "DIGER=1" in t and "KICK_CLIENT_ID=yenicid123" in t and "KICK_CLIENT_SECRET=yenisecret1" in t and "eski" not in t
    assert os.name == "nt" or (os.stat(tmp / ".env").st_mode & 0o777) == 0o600
    monkeypatch.setattr(servis, "kick_anahtar_dogrula", lambda i, s: {"ok": False, "neden": "red"})
    assert not sk.kick_anahtar_kaydet("baskacid123", "baskasecret")["ok"] and "baskacid123" not in (tmp / ".env").read_text()


def _tgz(yol, uyeler):
    with tarfile.open(yol, "w:gz") as t:
        for ad, veri in uyeler:
            b = tarfile.TarInfo(ad)
            b.size = len(veri)
            t.addfile(b, io.BytesIO(veri))


def test_tailscale_guvenli_ac(tmp_path):
    _tgz(tmp_path / "ok.tgz", [("tailscale_1/tailscale", b"A"), ("tailscale_1/tailscaled", b"B"), ("tailscale_1/diger", b"C")])
    kur.guvenli_ac(tmp_path / "ok.tgz", tmp_path / "h")
    assert sorted(p.name for p in (tmp_path / "h").iterdir()) == ["tailscale", "tailscaled"]
    _tgz(tmp_path / "kotu.tgz", [("../kacak", b"x"), ("tailscale", b"A"), ("tailscaled", b"B")])
    with pytest.raises(RuntimeError):
        kur.guvenli_ac(tmp_path / "kotu.tgz", tmp_path / "h2")
    assert not (tmp_path / "kacak").exists()


class _Sahte:
    def __init__(self, veri, sha):
        self.veri, self.sha = veri, sha

    def get(self, url, stream=False, timeout=None):
        s = self

        class R:
            status_code = 200
            headers = {"Content-Length": str(len(s.veri))}
            text = s.sha + "  x.tgz\n"

            def raise_for_status(self):
                pass

            def json(self):
                return {"Tarballs": {"amd64": "tailscale_1_amd64.tgz", "arm64": "tailscale_1_arm64.tgz"}}

            def iter_content(self, n):
                yield s.veri

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass
        return R()


def test_tailscale_indir_sha(kok, tmp_path, monkeypatch):
    if sistem.WINDOWS:
        pytest.skip("Linux")
    _tgz(tmp_path / "p.tgz", [("t/tailscale", b"A"), ("t/tailscaled", b"B")])
    veri = (tmp_path / "p.tgz").read_bytes()
    monkeypatch.setattr(kur, "_mimari", lambda: "amd64")
    r = kur.indir(oturum=_Sahte(veri, hashlib.sha256(veri).hexdigest()))
    assert r["ok"] and (kur.klasor() / "tailscaled").exists()
    r = kur.indir(oturum=_Sahte(veri, "0" * 64))
    assert not r["ok"] and "sha256" in r["neden"]


def test_llama_secimi_ve_zip_kacagi(tmp_path, monkeypatch):
    from olayani.analiz import modeller as m
    assert m.LLAMA_WIN[0].endswith("win-vulkan-x64.zip") and len(m.LLAMA_WIN[2]) == 64 and "ubuntu" in m.LLAMA_LINUX[0]
    z = tmp_path / "k.zip"
    with zipfile.ZipFile(z, "w") as f:
        f.writestr("../kacak.txt", "x")
    with pytest.raises(m.IndirmeHatasi):
        m._zip_guvenli_ac(z, tmp_path / "bin")
    assert not (tmp_path / "kacak.txt").exists()
    z2 = tmp_path / "i.zip"
    with zipfile.ZipFile(z2, "w") as f:
        f.writestr("llama-server.exe", "x")
    m._zip_guvenli_ac(z2, tmp_path / "bin2")
    assert (tmp_path / "bin2" / "llama-server.exe").exists()


def test_funnel_izin_yoksa_onay_sayfasi_hemen_doner(monkeypatch):
    """3 Aralık: CLI onay beklerken 60 sn takılıyordu; artık komut hiç çalıştırılmadan onay adresi döner."""
    from olayani.tailscale import yonetici as y
    cagri = []
    durum = {"BackendState": "Running", "Self": {"DNSName": "m.x.ts.net.", "ID": "nABC", "CapMap": {"https://tailscale.com/cap/is-admin": None}}}
    monkeypatch.setattr(y, "durum_json", lambda: durum)
    monkeypatch.setattr(y, "funnel_yollari", lambda: [])
    monkeypatch.setattr(y, "cli", lambda *a, **k: (cagri.append(a), (0, ""))[1])
    r = y.funnel_ac()
    assert not r["ok"] and r["izin_gerekli"] and r["baglanti"] == "https://login.tailscale.com/f/funnel?node=nABC" and not cagri
    durum["Self"]["CapMap"].update({"funnel": None, "https": None})
    assert y.funnel_ac()["ok"] and cagri[0][0] == "funnel"


def test_cli_zaman_asimi_ham_hata_gostermez(monkeypatch):
    import subprocess as sp
    from olayani.tailscale import yonetici as y

    def patla(*a, **k):
        raise sp.TimeoutExpired(a[0], 60, output=b"To enable, visit: https://login.tailscale.com/f/funnel?node=x")
    monkeypatch.setattr(y.subprocess, "run", patla)
    k, c = y.cli("funnel")
    assert k == 124 and "timed out" not in c and "login.tailscale.com" in c
