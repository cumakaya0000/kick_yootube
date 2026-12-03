"""olayani.medya oto edit: bosluk, altyazi, plan_kur, yuz_kamera, oto_edit_uret (sentetik 320x180 kesit), config varsayılanları, iptal.
Ağsız, GPU/whisper'sız (altyazı kapalı ya da kelimeler verilir)."""
import importlib
import json
import random
import shutil
import subprocess
import sys
import threading
import time

import pytest

FF = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
ffmpeg_var = pytest.mark.skipif(not FF, reason="ffmpeg yok")


def _m(ad):
    return importlib.import_module("olayani.medya." + ad)


def _ff(*a):
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *a], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def _probe(yol):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-show_entries", "format=duration",
                        "-of", "json", str(yol)], capture_output=True, text=True)
    j = json.loads(r.stdout)
    return j["streams"][0]["width"], j["streams"][0]["height"], float(j["format"]["duration"])


# ------------------------------------------------------------------ bosluk (saf hesap)
def test_sessiz_araliklar_min_sn_ve_kelime(kok):
    b = _m("bosluk")
    db = [-20.0] * 8 + [-60.0] * 12 + [-20.0] * 10           # 0.8-2.0 sn sessiz (adım 0.1); medyan yüksek kalır
    assert b.sessiz_araliklar([], 0.1, []) == []
    r = b.sessiz_araliklar(db, 0.1, [])
    assert r == [(0.8, 2.0)]
    assert b.sessiz_araliklar(db, 0.1, [], min_sn=1.5) == []                 # >= min_sn koşulu
    assert b.sessiz_araliklar(db, 0.1, [{"b": 1.0, "e": 1.2, "k": "ha"}]) == []   # ortada konuşma: kalan parça 0.8'den kısa
    assert b.sessiz_araliklar(db, 0.1, [{"b": 5.0, "e": 5.5, "k": "x"}]) == [(0.8, 2.0)]


def test_kesim_plani(kok):
    b = _m("bosluk")
    assert b.kesim_plani((0, 20), [(5, 8)], []) == [(0.0, 5.12), (7.88, 20.0)]
    t = b.kesim_plani((0, 20), [(5, 8)], [(6, 7)])                              # koru aralığı kesilmez
    assert (6.0, 7.0) in t and all(not (a < 6.5 < c and a < 5.5) for a, c in t)
    assert b.kesim_plani((0, 20), [(2, 12)], [], min_kalan=15) == [(0.0, 20.0)]     # min_kalan: kesim atlanır
    assert b.kesim_plani((0, 20), [(5, 5.6)], []) == [(0.0, 20.0)]                  # en_az_kesim 0.5
    t = b.kesim_plani((0, 20), [(5, 8)], [], kare=0.1)
    assert t[0][1] == pytest.approx(5.1) and t[1][0] == pytest.approx(7.9)
    assert b.kaynaktan_cikti([(0, 5), (8, 20)], 9.0) == pytest.approx(6.0) and b.kaynaktan_cikti([(0, 5), (8, 20)], 6.0) is None


# ------------------------------------------------------------------ altyazi
def _kel(*bas, sure=0.3, k="kelime"):
    return [{"b": b, "e": b + sure, "k": k} for b in bas]


def test_gruplar_2_4_kelime_ve_duraklama(kok):
    a = _m("altyazi")
    w = _kel(0.0, 0.35, 0.7, 1.05, 1.4, 1.75, 2.1) + _kel(5.0, 5.35)
    g = a.gruplar(w)
    for x in g:
        assert 1 <= len(x["metin"].split()) <= 4 and x["e"] > x["b"]
    assert sum(len(x["metin"].split()) for x in g) == 9
    assert any(x["b"] == 5.0 for x in g) and all(not (x["b"] < 5.0 < x["e"]) for x in g)      # duraklamada bölünür
    assert a.gruplar([]) == []


def test_ass_yaz_bicim(kok, tmp_path):
    a = _m("altyazi")
    p = a.ass_yaz(tmp_path / "a.ass", [{"b": 1.5, "e": 3.0, "metin": "merhaba\ndünya"}], 1080, 1920, 64, 1000)
    t = open(p, encoding="utf-8").read()
    assert t.startswith("[Script Info]") and "PlayResX: 1080" in t and "PlayResY: 1920" in t and "[Events]" in t
    assert "Dialogue: 0,0:00:01.50,0:00:03.00,Yazi,,0,0,0,,merhaba dünya" in t
    assert ",8,90,90,1000,1" in t                                    # Alignment 8, MarginV
    assert a._ass_sure(3725.5) == "1:02:05.50" and a._ass_sure(-1) == "0:00:00.00"


# ------------------------------------------------------------------ plan_kur
def _plan(oe, tohum=7):
    D, adim = 20.0, 0.1
    db = [-45.0] * 200
    for i in range(80, 90):
        db[i] = -10.0
    for i in range(20, 50):
        db[i] = -70.0                                            # 3 sn sessizlik
    tepki = {"baslangic_sn": 8.0, "bitis_sn": 9.5, "tepe_sn": 8.3}
    a = oe.ayar_birlestir()
    return oe.plan_kur(D, 1 / 30, tepki, 8.5, 8.3, db, adim, [], a, random.Random(tohum), 6)


def test_plan_kur_ayni_tohum_ayni_plan(kok):
    oe = _m("oto_edit")
    assert _plan(oe, 7) == _plan(oe, 7)
    assert _plan(oe, 7) != _plan(oe, 8)


def test_plan_kur_yapi(kok):
    oe = _m("oto_edit")
    p = _plan(oe)
    assert 1.0 <= p["kanca"]["sure"] <= 2.0 and p["kanca"]["kaynak"] == "neden_olay"
    assert p["ana"]["kesilen"]                                                   # sessizlik kesildi
    assert p["toplam"] == pytest.approx(p["kanca"]["sure"] + p["ana"]["sure"] + p["kuyruk"]["sure"], abs=0.01)
    assert all(b - a > 0 for a, b in p["ana"]["parcalar"])


def test_plan_kur_kancasiz_tepkiden(kok):
    oe = _m("oto_edit")
    a = oe.ayar_birlestir()
    p = oe.plan_kur(10.0, 1 / 30, {"baslangic_sn": 2.0, "bitis_sn": 3.0, "tepe_sn": 2.5}, None, None, [], 0.1, [], a, random.Random(1), 0)
    assert p["kanca"]["kaynak"] == "tepki" and p["ana"]["parcalar"] == [(0.0, 10.0)] and p["ana"]["kesilen"] == []


# ------------------------------------------------------------------ yuz_kamera
def test_kutu_coz(kok):
    y = _m("yuz_kamera")
    r = y.kutu_coz({"x": 0.1, "y": 0.1, "w": 0.3, "h": 0.3}, 1920, 1080)
    assert (r["x"], r["y"], r["w"], r["h"]) == (192, 108, 576, 324) and r["kaynak"] == "elle"
    assert y.kutu_coz({"x": 100, "y": 50, "w": 400, "h": 300}, 1920, 1080)["w"] == 400
    assert y.kutu_coz((100, 50, 400, 300), 1920, 1080)["h"] == 300
    for kotu in ({"x": 0, "y": 0, "w": 20, "h": 20}, {"x": 0, "y": 0, "w": 1900, "h": 1000}, {"x": 0, "y": 0}):
        with pytest.raises((ValueError, KeyError)):
            y.kutu_coz(kotu, 1920, 1080)
    with pytest.raises(ValueError):
        y.kutu_coz({"x": 0, "y": 0, "w": 20, "h": 20}, 1920, 1080)


@ffmpeg_var
def test_yuz_kamera_bul_testsrc_none(kok, tmp_path):
    y = _m("yuz_kamera")
    v = tmp_path / "t.mp4"
    _ff("-f", "lavfi", "-i", "testsrc=size=640x360:rate=10:duration=12", "-c:v", "libx264", "-preset", "ultrafast", "-g", "10", "-pix_fmt", "yuv420p", str(v))
    assert y.bul(v, 640, 360) is None
    assert y.bul(v, 360, 640) is None                                      # dikey kaynakta aranmaz


# ------------------------------------------------------------------ oto_edit_uret
@pytest.fixture(scope="module")
def ham_kesit(tmp_path_factory):
    if not FF:
        pytest.skip("ffmpeg yok")
    p = tmp_path_factory.mktemp("oe") / "kesit.mp4"
    _ff("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:duration=12", "-f", "lavfi", "-i", "sine=frequency=300:sample_rate=44100:duration=12",
        "-af", "volume='if(between(t,6,7.5),1.0,0.04)':eval=frame", "-c:v", "libx264", "-preset", "ultrafast", "-g", "25", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "64k", str(p))
    return p


@pytest.fixture
def klasor(kok, ham_kesit):
    k = kok.root / "output" / "2026-11-30" / "001_tstyay_00-10-00_puan6"
    k.mkdir(parents=True)
    shutil.copy(ham_kesit, k / "kesit.mp4")
    return k


AYAR = {"altyazi": {"aktif": False}, "yuz_ara": False, "preset": "ultrafast"}


@ffmpeg_var
def test_uret_1080x1920_atlandi_zorla(klasor, kok):
    oe = _m("oto_edit")
    ilerleme = []
    r = oe.oto_edit_uret(klasor, AYAR, ilerleme=lambda a, y: ilerleme.append((a, y)))
    assert r["durum"] == "tamam", r
    w, h, d = _probe(klasor / "oto_edit.mp4")
    assert (w, h) == (1080, 1920) and abs(d - r["sure_sn"]) < 1.0
    assert ilerleme[0][0] == "basliyor" and ilerleme[-1] == ("bitti", 100)
    j = json.loads((klasor / "oto_edit.json").read_text())
    assert j["durum"] == "tamam" and j["altyazi"]["durum"] == "kapalı" and j["yerlesim"]["yuz_kutusu_kaynak"] == "kapalı"
    assert not (klasor / "oto_edit.ass").exists() and not (klasor / "oto_edit.gecici.mp4").exists()
    assert (klasor / "kesit.mp4").is_file()
    r2 = oe.oto_edit_uret(klasor, AYAR)                                    # ikinci çağrı: güncel
    assert r2["durum"] == "atlandi" and "güncel" in r2.get("durum_not", "")
    assert oe.kuyruk_girisi(klasor, ayar=AYAR)["durum"] == "atlandi"


@ffmpeg_var
def test_uret_kesit_yok(kok, tmp_path):
    oe = _m("oto_edit")
    k = tmp_path / "bos"
    k.mkdir()
    r = oe.oto_edit_uret(k, AYAR)
    assert r["durum"] == "hata" and "kesit.mp4 yok" in r["hatalar"][0]
    assert oe.kuyruk_girisi(k)["durum"] == "atlandi"


@ffmpeg_var
def test_uret_iptal(klasor, kok):
    oe = _m("oto_edit")
    r = oe.oto_edit_uret(klasor, AYAR, iptal=lambda: True)
    assert r["durum"] == "iptal" and not (klasor / "oto_edit.json").exists() and not (klasor / "oto_edit.mp4").exists()
    assert (klasor / "kesit.mp4").is_file()
    ev = threading.Event()
    ev.set()
    assert oe.oto_edit_uret(klasor, AYAR, iptal=ev)["durum"] == "iptal"


# ------------------------------------------------------------------ config varsayılanları
def test_config_zoom_varsayilani_ve_ezme(kok):
    with open(kok.root / "config.yaml", "a", encoding="utf-8") as f:
        f.write("\noto_edit:\n  zoom: {aktif: false, bilinmeyen: 1}\n  kanca: [2, 3]\n  bosluk: {min_sn: \"kötü\"}\n")
    oe = _m("oto_edit")
    c = oe.config_varsayilani()
    assert c["zoom"] == {"aktif": False} and c["kanca_sn"] == [2.0, 3.0] and "bosluk" not in c         # türü uymayan ve bilinmeyen atılır
    a = oe.ayar_birlestir()
    assert a["zoom"]["aktif"] is False and a["zoom"]["oran"] == [0.05, 0.08] and a["kanca_sn"] == [2.0, 3.0]
    assert oe.ayar_birlestir({"zoom": {"aktif": True}})["zoom"]["aktif"] is True                   # çağrı config'i ezer


def test_config_yok_bos(kok):
    (kok.root / "config.yaml").unlink()
    assert _m("oto_edit").config_varsayilani() == {}


# ------------------------------------------------------------------ arac.alt_surec_calistir iptal
@pytest.mark.skipif(sys.platform.startswith("win"), reason="sleep komutu Windows'ta yok")
def test_alt_surec_iptal_event(kok):
    ar = _m("arac")
    ev = threading.Event()
    ar.iptal_ayarla(ev)
    threading.Timer(0.3, ev.set).start()
    t0 = time.time()
    try:
        with pytest.raises(ar.Iptal):
            ar.alt_surec_calistir(["sleep", "30"])
    finally:
        ar.iptal_ayarla(None)
    assert time.time() - t0 < 5


def test_altyazi_bellek_azken_model_acilmaz(kok, tmp_path, monkeypatch):
    a = _m("altyazi")
    from olayani import sistem
    from olayani.analiz import modeller
    (tmp_path / "kesit.mp4").write_bytes(b"x")
    monkeypatch.setattr(modeller, "yol", lambda ad: tmp_path)
    monkeypatch.setattr(sistem, "bos_bellek_mb", lambda: 1500)
    monkeypatch.setattr(a, "alt_surec_calistir", lambda *x, **k: pytest.fail("model açıldı"))
    kel, n = a.kelimeler_al(tmp_path / "kesit.mp4", tmp_path / "oto_edit_kelimeler.json")
    assert kel == [] and "bellek" in n


def test_altyazi_alt_sureci_kod_klasorunde_calisir(kok, tmp_path, monkeypatch):
    a = _m("altyazi")
    from olayani import sistem
    from olayani.analiz import modeller
    (tmp_path / "kesit.mp4").write_bytes(b"x")
    monkeypatch.setattr(modeller, "yol", lambda ad: tmp_path)
    monkeypatch.setattr(sistem, "bos_bellek_mb", lambda: 8000)
    g = {}

    def sahte(komut, **kw):
        g.update(kw, komut=komut)
        return 1, "", "x"
    monkeypatch.setattr(a, "alt_surec_calistir", sahte)
    a.kelimeler_al(tmp_path / "kesit.mp4", tmp_path / "oto_edit_kelimeler.json")
    assert g["cwd"] == str(sistem.KOD) == g["env"]["PYTHONPATH"] and g["durdur_bos_mb"] == 700


def test_yuz_kamera_tamami_ten_rengi_kutu_kabul_edilmez(kok):
    y = _m("yuz_kamera")
    assert 0.3 < y.TEN_EN_COK < 0.95
