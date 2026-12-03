"""Otomatik kurulum modülü: özet doğrulama, arşiv açma, paket komutu, Windows Tailscale kurucusu. Ağsız."""
import hashlib
import io
import tarfile

import pytest

from olayani import kurulum_oto as K
from olayani import sistem


class _R:
    def __init__(self, veri=b"", j=None, text=""):
        self.veri, self._j, self.text, self.headers, self.status_code = veri, j, text, {"Content-Length": str(len(veri))}, 200
    def raise_for_status(self): pass
    def json(self): return self._j
    def iter_content(self, n): yield self.veri
    def __enter__(self): return self
    def __exit__(self, *a): pass


class _S:
    def __init__(self, yollar): self.y = yollar
    def get(self, url, **k): return next(v for u, v in self.y.items() if url.endswith(u))


def test_ozeti_olmayan_dosya_kurulmaz():
    s = _S({"latest": _R(j={"assets": [{"name": "cloudflared-linux-amd64", "browser_download_url": "u", "size": 1}]})})
    with pytest.raises(RuntimeError): K._github("a/b", "latest", r"cloudflared-linux-amd64", s)


@pytest.mark.skipif(sistem.WINDOWS, reason="Linux aracı")
def test_cloudflared_indirir_dogrular(tmp_path, monkeypatch):
    monkeypatch.setattr(K, "klasor", lambda: tmp_path); monkeypatch.setattr(K, "_mimari", lambda: "amd64")
    v = b"#!/bin/sh\n"
    s = _S({"latest": _R(j={"assets": [{"name": "cloudflared-linux-amd64", "browser_download_url": "http://x/cf", "size": len(v), "digest": "sha256:" + hashlib.sha256(v).hexdigest()}]}), "/cf": _R(v)})
    assert K.kur("cloudflared", oturum=s)["ok"] and (tmp_path / "cloudflared").read_bytes() == v
    assert (tmp_path / "cloudflared").stat().st_mode & 0o100


@pytest.mark.skipif(sistem.WINDOWS, reason="Linux aracı")
def test_bozuk_ozet_reddedilir(tmp_path, monkeypatch):
    monkeypatch.setattr(K, "klasor", lambda: tmp_path); monkeypatch.setattr(K, "_mimari", lambda: "amd64")
    s = _S({"latest": _R(j={"assets": [{"name": "cloudflared-linux-amd64", "browser_download_url": "http://x/cf", "size": 3, "digest": "sha256:" + "0" * 64}]}), "/cf": _R(b"abc")})
    r = K.kur("cloudflared", oturum=s)
    assert not r["ok"] and not (tmp_path / "cloudflared").exists()


@pytest.mark.skipif(sistem.WINDOWS, reason="Linux aracı")
def test_ffmpeg_arsivden_yalniz_iki_dosya(tmp_path, monkeypatch):
    monkeypatch.setattr(K, "klasor", lambda: tmp_path / "a"); (tmp_path / "a").mkdir()
    ars = tmp_path / "f.tar.xz"
    with tarfile.open(ars, "w:xz") as t:
        for ad in ("k/bin/ffmpeg", "k/bin/ffprobe", "k/bin/ffplay", "../kotu/bin/ffmpegx"):
            i = tarfile.TarInfo(ad); i.size = 2; t.addfile(i, io.BytesIO(b"ok"))
    monkeypatch.setattr(K, "_mimari", lambda: "amd64"); monkeypatch.setattr(K, "_indir", lambda *a: ars)
    K._ffmpeg(None, lambda *a: None)
    assert sorted(p.name for p in (tmp_path / "a").iterdir()) == ["ffmpeg", "ffprobe"]


@pytest.mark.parametrize("kimlik,ilk", [(" arch  ", "pacman"), (" ubuntu debian ", "apt-get"), (" fedora  ", "dnf"), (" gentoo  ", None)])
def test_paket_komutu(monkeypatch, kimlik, ilk):
    monkeypatch.setattr(K, "_os_kimlik", lambda: kimlik)
    assert (K.sistem_paketi_komutu() or [None])[0] == ilk


def test_pkexec_onaysiz_anlasilir_hata(monkeypatch):
    monkeypatch.setattr(sistem, "WINDOWS", False); monkeypatch.setattr(K.shutil, "which", lambda a: "/usr/bin/pkexec")
    monkeypatch.setattr(K, "_os_kimlik", lambda: " arch "); monkeypatch.setattr(K.subprocess, "run", lambda *a, **k: type("R", (), {"returncode": 126, "stdout": "", "stderr": ""})())
    r = K.kur("sistem"); assert not r["ok"] and "Onay" in r["neden"]


@pytest.mark.parametrize("kod,tamam", [(0, True), (1602, False)])
def test_windows_tailscale_msi(tmp_path, monkeypatch, kod, tamam):
    from olayani.tailscale import kur as T
    v = b"MSI"; calisan = []
    monkeypatch.setattr(T.sistem, "WINDOWS", True); monkeypatch.setattr(T, "klasor", lambda: tmp_path); monkeypatch.setattr(T, "_mimari", lambda: "amd64")
    monkeypatch.setattr(T, "ikili", lambda ad="tailscale": ("C:/ts.exe" if calisan and kod == 0 else None))
    monkeypatch.setattr(T, "_yonetici_calistir", lambda d, a: (calisan.append((d, a)), kod)[1])
    s = _S({"mode=json": _R(j={"MSIs": {"amd64": "tailscale-setup-1.2.3-amd64.msi"}}), ".msi.sha256": _R(text=hashlib.sha256(v).hexdigest()), ".msi": _R(v)})
    r = T.indir(oturum=s)
    assert r["ok"] is tamam and calisan[0][0] == "msiexec.exe" and not list(tmp_path.glob("*.msi"))


def test_windows_tailscale_bozuk_msi_calistirilmaz(tmp_path, monkeypatch):
    from olayani.tailscale import kur as T
    calisan = []
    monkeypatch.setattr(T.sistem, "WINDOWS", True); monkeypatch.setattr(T, "klasor", lambda: tmp_path); monkeypatch.setattr(T, "_mimari", lambda: "amd64"); monkeypatch.setattr(T, "ikili", lambda ad="tailscale": None)
    monkeypatch.setattr(T, "_yonetici_calistir", lambda *a: calisan.append(a))
    s = _S({"mode=json": _R(j={"MSIs": {"amd64": "tailscale-setup-1.2.3-amd64.msi"}}), ".msi.sha256": _R(text="0" * 64), ".msi": _R(b"x")})
    assert not T.indir(oturum=s)["ok"] and calisan == []
