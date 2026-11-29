"""Profil fotoğrafı arayüzü (offscreen, ağsız): kart, görsel yardımcıları, Yayıncı Detay paneli."""
import dataclasses

import pytest
from PIL import Image


def _resim(yol, bicim, boyut=(64, 48)):
    Image.new("RGB", boyut, (200, 30, 90)).save(yol, bicim); return str(yol)


def _kart(p, ad="rraenee"):
    return p.sayfa("ana").kartlar[ad]


def _yi_ayarla(p, ad, **kw):
    d = p.depo; d.ist.yayincilar = [dataclasses.replace(y, **kw) if y.ad == ad else y for y in d.ist.yayincilar]


def test_kart_avatar_cevrimdisi_dolu_bos_none(pencere_yap, tmp_path):
    p = pencere_yap(); k = _kart(p)
    assert not p.depo.canli_mi("rraenee")
    _yi_ayarla(p, "rraenee", avatar_yol=_resim(tmp_path / "a.png", "PNG")); k.guncelle()
    assert k.kucuk.av is not None
    _yi_ayarla(p, "rraenee", avatar_yol=""); k.guncelle()
    assert k.kucuk.av is None


def test_kart_canliyken_avatar_yok(pencere_yap, tmp_path):
    p = pencere_yap(); k = _kart(p)
    _yi_ayarla(p, "rraenee", avatar_yol=_resim(tmp_path / "a.png", "PNG"), canli=True); k.guncelle()
    assert p.depo.canli_mi("rraenee") and k.kucuk.av is None


def test_webp_png_okunur_bozuk_none(tmp_path, qtbot):
    from arayuz.ortak.avatar_gorsel import avatar_oku
    for ad, b in (("a.webp", "WEBP"), ("a.png", "PNG")):
        pm = avatar_oku(_resim(tmp_path / ad, b)); assert pm is not None and not pm.isNull()
    boz = tmp_path / "boz.webp"; boz.write_bytes(b"bu resim degil")
    assert avatar_oku(str(boz)) is None
    assert avatar_oku("") is None and avatar_oku(str(tmp_path / "yok.png")) is None


def test_avatar_sahne_onbellek(tmp_path, qtbot):
    from arayuz.ortak.avatar_gorsel import avatar_oku, avatar_sahne
    av = avatar_oku(_resim(tmp_path / "a.png", "PNG"))
    s1 = avatar_sahne(av, 300, 120)
    assert s1 is avatar_sahne(av, 300, 120) and avatar_sahne(av, 200, 120) is not s1
    assert avatar_sahne(None, 300, 120) is None


def test_detay_cevrimdisi_panel_avatar(pencere_yap, qtbot, tmp_path):
    p = pencere_yap()
    _yi_ayarla(p, "rraenee", avatar_yol=_resim(tmp_path / "a.webp", "WEBP"))
    p.yayinciya_git("rraenee"); s = p.sayfa("yayinci")
    v = s.video                       # köprü testte pasif (aktif=False): çevrimdışı yolunu doğrudan çalıştır
    v.kanal = "rraenee"; v._cevrimdisi_goster()
    assert v.panel._av is not None
    _yi_ayarla(p, "rraenee", avatar_yol=""); v._cevrimdisi_goster()
    assert v.panel._av is None
