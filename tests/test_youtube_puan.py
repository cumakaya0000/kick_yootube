import json
from types import SimpleNamespace

import pytest

from olayani import youtube


def test_baslik_adaylari_kisa_ve_kredi_icerir(tmp_path):
    olay = SimpleNamespace(tarih="2026-12-03", saat="14:20", yayinci="yayinci", puan=4,
                           klasor_yolu=str(tmp_path), kesit_durumu={"pencere_sonuc": {"degerlendirme": {"kanca_metni": "Beklenmedik kurtarış"}}})
    m = youtube.varsayilan_metadata(olay)
    assert "yayinci" in m["title"] and len(m["title"]) <= 60
    assert 1 <= len(m["title_candidates"]) <= 3
    assert "https://kick.com/yayinci" in m["description"]


@pytest.mark.parametrize("sinif", [None, "B", "C"])
def test_a_sinifi_disindaki_video_yuklenemez(tmp_path, monkeypatch, sinif):
    olay = SimpleNamespace(klasor_yolu=str(tmp_path))
    (tmp_path / "kesit.mp4").write_bytes(b"video")
    d = {"pencere_sonuc": {"degerlendirme": {}}}
    if sinif:
        d["pencere_sonuc"]["degerlendirme"]["yayin_sinif"] = sinif
    (tmp_path / "kesit_durumu.json").write_text(json.dumps(d), encoding="utf-8")
    monkeypatch.setattr(youtube, "_access_token", lambda: pytest.fail("OAuth erişilmemeli"))
    with pytest.raises(RuntimeError, match="Taslak"):
        youtube.yukle(olay)
