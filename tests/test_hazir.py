"""Atılmaya hazır klasörü: hazırlama, liste, metin, yüklendi işareti, güvenli silme (yol kaçışı) — ağsız."""
import importlib
import json
import os

import pytest


@pytest.fixture
def hz(kok, monkeypatch):
    monkeypatch.setenv("OLAYANI_YOUTUBE_LLM", "0")
    h = importlib.import_module("olayani.hazir")
    olay = kok.root / "output" / "2026-12-01" / "003_burakoyunda_00-01-02_puan5"
    olay.mkdir(parents=True)
    (olay / "meta.json").write_text(json.dumps({"yayinci": "burakoyunda", "kick_saati": "2026-12-01T00:01:02+03:00"}), encoding="utf-8")
    (olay / "oto_edit.mp4").write_bytes(b"\x00" * 4096)
    (olay / "kesit.mp4").write_bytes(b"\x01" * 4096)
    (olay / "kapak.jpg").write_bytes(b"\xff\xd8kapak")
    return h, olay


def test_hazirla_ve_liste(hz):
    h, olay = hz
    r = h.hazirla(olay)
    d = h.kok() / "2026-12-01_3_burakoyunda"
    assert r["ad"] == "2026-12-01_3_burakoyunda" and r["yol"] == str(d) and r["yayinci"] == "burakoyunda" and r["olay_klasoru"] == str(olay)
    assert all((d / n).is_file() for n in ("video.mp4", "kapak.jpg", "baslik.txt", "aciklama.txt", "bilgi.json"))
    assert (d / "video.mp4").stat().st_ino == (olay / "oto_edit.mp4").stat().st_ino or (d / "video.mp4").read_bytes() == (olay / "oto_edit.mp4").read_bytes()
    assert r["baslik"].strip() and "Teşekkürler Burak Oyunda!" in r["aciklama"] and r["boyut"] == 4096 and r["yuklendi"] is False and r["guncel"] is True
    assert [x["ad"] for x in h.liste()] == [r["ad"]]
    assert (olay / "oto_edit.mp4").read_bytes() == b"\x00" * 4096 and (olay / "kesit.mp4").read_bytes() == b"\x01" * 4096


def test_metin_yuklendi_yeniden_hazirla(hz):
    h, olay = hz
    ad = h.hazirla(olay)["ad"]
    r = h.metin_guncelle(ad, "Yeni başlık\n", "Yeni açıklama")
    assert r["baslik"] == "Yeni başlık" and r["aciklama"] == "Yeni açıklama"
    assert h.yuklendi(ad, True)["yuklendi"] is True
    (olay / "oto_edit.mp4").write_bytes(b"\x07" * 5000)
    assert h.hazirla(olay)["yuklendi"] is True and h.liste()[0]["boyut"] == 5000      # işaret korunur, video güncellenir
    assert h.yuklendi(ad, False)["yuklendi"] is False


def test_video_yoksa(hz):
    h, olay = hz
    (olay / "oto_edit.mp4").unlink()
    with pytest.raises(FileNotFoundError):
        h.hazirla(olay)


def test_guncel_degil(hz):
    h, olay = hz
    ad = h.hazirla(olay)["ad"]
    os.utime(olay / "oto_edit.mp4", (1, 1))
    assert [x for x in h.liste() if x["ad"] == ad][0]["guncel"] is False


def test_kaldir_yalniz_hazir(hz, kok):
    h, olay = hz
    ad = h.hazirla(olay)["ad"]
    disarda = kok.root / "korunan"
    disarda.mkdir()
    (disarda / "dosya.txt").write_text("dokunma")
    for kotu in ("..", "../korunan", "/etc", "", "2026-12-01_3_x/../../korunan", None, "2026-12-01_3_a b", "..\\korunan"):
        with pytest.raises(ValueError):
            h.kaldir(kotu)
    (h.kok() / "2026-12-01_9_link").symlink_to(disarda, target_is_directory=True)
    with pytest.raises(ValueError):
        h.kaldir("2026-12-01_9_link")           # dışarıya giden bağ izlenmez
    assert (disarda / "dosya.txt").read_text() == "dokunma"
    assert h.kaldir(ad) is True and not (h.kok() / ad).exists() and olay.is_dir() and (olay / "oto_edit.mp4").is_file()
    assert h.kaldir(ad) is False


def test_ayni_dosya_iki_kez_hazirlaninca_gecici_kalmaz(hz):
    h, olay = hz[0], hz[1]
    h.hazirla(olay)
    yol = h.liste()[0]["yol"]
    h.hazirla(olay)
    import os
    assert "video.gecici" not in os.listdir(yol) and "video.mp4" in os.listdir(yol)
