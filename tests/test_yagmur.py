"""olayani.medya.yagmur + oto_edit yağmur modu. Ağsız, küçük sahte videolar/PNG'ler (gerçek output/ kopyalanmaz)."""
import importlib
import json
import random
import shutil
import subprocess

import pytest
from PIL import Image, ImageChops, ImageDraw

FF = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
ffmpeg_var = pytest.mark.skipif(not FF, reason="ffmpeg yok")
BOY = [(400, 104), (620, 104), (880, 164), (300, 104), (700, 104), (520, 104), (450, 104)]


def _m(ad):
    return importlib.import_module("olayani.medya." + ad)


def _ff(*a):
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *a], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def _png_uret(klasor, boyutlar, onek="y"):
    klasor.mkdir(parents=True, exist_ok=True)
    out = []
    for i, (w, h) in enumerate(boyutlar):
        im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((0, 0, w - 1, h - 1), 18, fill=(20, 20, 24, 230))
        d.rectangle((20, 30, w - 20, h - 30), fill=(60 + i * 20, 200, 120, 255))
        p = klasor / f"{i+1:02d}_{onek}{i}.png"
        im.save(p)
        out.append(p)
    return out


# ---------------------------------------------------------------- plan (saf)
def test_plan_ayni_tohum_ayni_plan_ve_alanlar():
    y = _m("yagmur")
    a, b, c = y.plan(BOY, 2.5, 5), y.plan(BOY, 2.5, 5), y.plan(BOY, 2.5, 6)
    assert a == b and a != c
    for l in a:
        assert {"i", "t", "x", "y", "aci", "olcek"} <= set(l) and 0 <= l["i"] < len(BOY)


def test_plan_zamanlama_ve_dolu_ekran():
    y = _m("yagmur")
    l = y.plan(BOY, 2.5, 3)
    t = [x["t"] for x in l]
    assert t == sorted(t) and 0.1 <= t[0] <= 0.2                       # ilk yorum ~0,15 sn
    assert 2.5 * 0.7 <= t[-1] <= 2.5 * 0.86                              # ekran sürenin ~%85'inde dolu
    gap = [b - a for a, b in zip(t, t[1:])]
    assert sum(gap[:5]) / 5 > 3 * (sum(gap[-20:]) / 20)                  # aralık giderek kısalır
    assert y.kaplama(l, BOY) >= 0.90


def test_plan_ilk_yorumlar_en_az_025_sn_gorunur():
    y = _m("yagmur")
    for tohum in range(4):
        l = y.plan(BOY, 2.5, tohum)
        mk = [y._maske(x["x"], x["y"], BOY[x["i"]][0], BOY[x["i"]][1], x["olcek"], x["aci"], 1080, 1920) for x in l]
        for j in range(8):
            for k in range(j + 1, len(l)):
                if l[k]["t"] - l[j]["t"] < 0.25:
                    assert y._say(ImageChops.multiply(mk[j], mk[k])) == 0, (tohum, j, k)


def test_plan_aci_yon_ve_cesitlilik():
    y = _m("yagmur")
    l = y.plan(BOY, 2.5, 11)
    acilar = [x["aci"] for x in l]
    assert sum(1 for a in acilar if abs(a) <= 18.1) >= 0.5 * len(l)
    assert any(abs(a) >= 25 for a in acilar)                              # çapraz yatık olanlar da var
    assert {"sag", "sol", "ust", "alt", "capraz"} <= {x["yon"] for x in l}  # beş yönden de gelir
    assert len({x["i"] for x in l}) == len(BOY)                           # hepsi kullanılır


def test_plan_ayni_png_art_arda_gelmez_ve_yan_yana_degil():
    y = _m("yagmur")
    boy = (BOY * 3)[:20]                                                     # gerçek kullanımda 16-40 yorum seçilir
    for tohum in range(5):
        l = y.plan(boy, 2.5, tohum)
        for k in range(len(l)):
            for b in l[k + 1:k + 3]:
                assert l[k]["i"] != b["i"]
        for k, a in enumerate(l):
            for b in l[k + 1:k + 13]:                                        # birbirine yakın gelenlerden aynı yorum yan yana (üst üste/yanda) olmaz
                if a["i"] == b["i"]:
                    w = boy[a["i"]][0]
                    assert not (abs(a["y"] - b["y"]) < 120 and abs(a["x"] - b["x"]) < w * 0.5)


def test_plan_dolsun_false_ve_bos():
    y = _m("yagmur")
    assert len(y.plan(BOY, 2.5, 1, dolsun=False)) == len(BOY)
    assert y.plan([], 2.5, 1) == []


def test_plan_merkez_ekran_icinde():
    y = _m("yagmur")
    for l in y.plan(BOY, 2.5, 4):
        assert 0 <= l["x"] <= 1080 and 0 <= l["y"] <= 1920


# ---------------------------------------------------------------- ses / önizleme / katman
def test_ses_uret_wav(tmp_path):
    import wave
    y = _m("yagmur")
    p = y.ses_uret([{"t": 0.2}, {"t": 0.5}], tmp_path / "t.wav", 1.0)
    with wave.open(p) as w:
        assert w.getframerate() == 48000 and w.getnchannels() == 2 and abs(w.getnframes() - 48000) <= 1
        ham = w.readframes(w.getnframes())
    assert max(ham) > 0 and any(ham[9600 * 4:9600 * 4 + 400])             # 0,2 sn'de tıklama var


def test_onizleme_tek_kare(tmp_path):
    import time
    y = _m("yagmur")
    pn = _png_uret(tmp_path / "p", BOY)
    t = time.time()
    y.onizleme(pn, tmp_path / "o.png", 3)
    assert Image.open(tmp_path / "o.png").size == (540, 960) and time.time() - t < 2.0


@ffmpeg_var
def test_katman_uret_saydam_ve_dolu(tmp_path):
    y = _m("yagmur")
    pn = _png_uret(tmp_path / "p", BOY)
    r = y.katman_uret(pn, tmp_path / "k.mov", 1.5, "25/1", 2)
    assert r["adet"] >= 10 and r["kaplama"] >= 0.8
    pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-show_entries", "format=duration", "-of", "json",
                         str(tmp_path / "k.mov")], capture_output=True, text=True)
    j = json.loads(pr.stdout)
    kodlar = {s["codec_name"] for s in j["streams"]}
    assert "qtrle" in kodlar and "pcm_s16le" in kodlar and abs(float(j["format"]["duration"]) - 1.5) < 0.2
    assert not (tmp_path / "k.mov.tak.wav").exists()
    _ff("-i", str(tmp_path / "k.mov"), "-vf", "select=eq(n\\,0),alphaextract", "-frames:v", "1", str(tmp_path / "ilk.png"))
    assert max(Image.open(tmp_path / "ilk.png").convert("L").getdata()) == 0       # ilk kare tamamen saydam


# ---------------------------------------------------------------- oto_edit entegrasyon
@pytest.fixture(scope="module")
def ham(tmp_path_factory):
    if not FF:
        pytest.skip("ffmpeg yok")
    p = tmp_path_factory.mktemp("yg") / "kesit.mp4"
    _ff("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:duration=12", "-f", "lavfi", "-i", "sine=frequency=300:sample_rate=44100:duration=12",
        "-af", "volume='if(between(t,6,7.5),1.0,0.04)':eval=frame", "-c:v", "libx264", "-preset", "ultrafast", "-g", "25", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "64k", str(p))
    return p


@pytest.fixture
def olay(kok, ham):
    k = kok.root / "output" / "2026-12-03" / "001_tstyg_00-10-00_puan6"
    k.mkdir(parents=True)
    shutil.copy(ham, k / "kesit.mp4")
    _png_uret(k / "yorumlar" / "yagmur", BOY)
    return k


AYAR = {"altyazi": {"aktif": False}, "yuz_ara": False, "preset": "ultrafast"}


def _sure(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return float(r.stdout)


def test_varsayilanlar_ve_eski_aktif_false(kok):
    oe = _m("oto_edit")
    a = oe.ayar_birlestir()
    assert a["kanca_kaynak"] == "tepki" and a["son_alan_sn"] == 2.5
    assert a["yorum"]["mod"] == "yagmur" and a["yorum"]["ses"] is True and a["yorum"]["dolsun"] is True and a["yorum"]["tohum"] is None
    assert oe.ayar_birlestir({"yorum": {"aktif": False}})["yorum"]["mod"] == "yok"
    assert oe.ayar_birlestir({"yorum": {"mod": "sirali"}})["yorum"]["mod"] == "sirali"
    assert oe.ayar_birlestir({"yorum": {"mod": "saçma"}})["yorum"]["mod"] == "yagmur"
    assert oe.ayar_birlestir({"son_alan_sn": 99})["son_alan_sn"] == 6.0 and oe.ayar_birlestir({"son_alan_sn": -1})["son_alan_sn"] == 0.0


def test_plan_son_alan_sabit_ve_kaynak_surer(kok):
    oe = _m("oto_edit")
    a = oe.ayar_birlestir()
    t = {"baslangic_sn": 4.0, "bitis_sn": 5.0, "tepe_sn": 4.3}
    p = oe.plan_kur(20.0, 1 / 30, t, None, None, [], 0.1, [], a, random.Random(1), 8)
    assert p["kuyruk"]["sure"] == 2.5 and p["kuyruk"]["bas"] == 4.0 and p["kuyruk"]["mod"] == "yagmur"   # 1 sn'lik tepki, 2,5 sn doğal sürer
    t2 = {"baslangic_sn": 19.0, "bitis_sn": 20.0, "tepe_sn": 19.3}
    p2 = oe.plan_kur(20.0, 1 / 30, t2, None, None, [], 0.1, [], a, random.Random(1), 8)
    assert p2["kuyruk"]["bas"] == 17.5 and p2["kuyruk"]["sure"] == 2.5                                    # kaynak sonunda geri alınır, donuk kare yok
    a0 = oe.ayar_birlestir({"son_alan_sn": 0})
    p0 = oe.plan_kur(20.0, 1 / 30, t, None, None, [], 0.1, [], a0, random.Random(1), 8)
    assert p0["kuyruk"]["sure"] == 0 and p0["toplam"] == pytest.approx(p0["kanca"]["sure"] + p0["ana"]["sure"], abs=0.01)
    ay = oe.ayar_birlestir({"yorum": {"mod": "sirali"}})                                                  # eski alt alta: yoruma göre uzar
    ps = oe.plan_kur(20.0, 1 / 30, t, None, None, [], 0.1, [], ay, random.Random(1), 8)
    assert ps["kuyruk"]["sure"] > 4.0


def test_plan_kanca_tepki_sessiz_baslamaz(kok):
    oe = _m("oto_edit")
    a = oe.ayar_birlestir()
    db = [-50.0] * 200
    for i in range(100, 112):
        db[i] = -12.0                                                   # 10,0 sn'de ani patlama
    t = {"baslangic_sn": 9.75, "bitis_sn": 11.25, "tepe_sn": 10.0}
    p = oe.plan_kur(20.0, 1 / 30, t, None, None, db, 0.1, [], a, random.Random(2), 0)
    assert p["kanca"]["kaynak"] == "tepki" and 9.7 <= p["kanca"]["bas"] <= 10.0


@ffmpeg_var
def test_uret_yagmur_varsayilan(olay, kok):
    oe = _m("oto_edit")
    r = oe.oto_edit_uret(olay, AYAR)
    assert r["durum"] == "tamam", r
    y = r["yorum_yagmuru"]
    assert y["adet"] >= 10 and y["kaplama"] >= 0.7 and y["son_alan_sn"] == 2.5
    assert [b["ad"] for b in r["bolumler"]] == ["kanca", "olay", "son_alan"] and r["kanca"]["kaynak"] == "tepki"
    k = r["bolumler"][2]
    assert k["cikti_bit"] - k["cikti_bas"] == pytest.approx(2.5, abs=0.01)
    assert abs(_sure(olay / "oto_edit.mp4") - r["sure_sn"]) < 0.8
    assert r["yorumlar"] and r["yorumlar"][0]["dusus_sn"] >= k["cikti_bas"]
    assert not list(olay.glob("*.gecici*")) and (olay / "kesit.mp4").is_file()
    assert json.loads((olay / "oto_edit.json").read_text())["yorum_yagmuru"]["adet"] == y["adet"]


@ffmpeg_var
def test_uret_yok_ve_son_alan_0(olay, kok):
    oe = _m("oto_edit")
    r = oe.oto_edit_uret(olay, {**AYAR, "yorum": {"mod": "yok"}})
    k = r["bolumler"][2]
    assert r["durum"] == "tamam" and r["yorum_yagmuru"] is None and k["cikti_bit"] - k["cikti_bas"] == pytest.approx(2.5, abs=0.01)
    r0 = oe.oto_edit_uret(olay, {**AYAR, "son_alan_sn": 0})
    assert r0["durum"] == "tamam" and r0["bolumler"][2]["cikti_bit"] == r0["bolumler"][2]["cikti_bas"]


@ffmpeg_var
def test_uret_png_yoksa_yok_moduna_duser(olay, kok):
    shutil.rmtree(olay / "yorumlar")
    r = _m("oto_edit").oto_edit_uret(olay, AYAR)
    assert r["durum"] == "tamam" and r["yorum_yagmuru"] is None and any("PNG" in u for u in r["uyarilar"])


@ffmpeg_var
def test_uret_sirali_eski_mod(olay, kok):
    _png_uret(olay / "yorumlar", BOY[:3], "s")
    r = _m("oto_edit").oto_edit_uret(olay, {**AYAR, "yorum": {"mod": "sirali"}})
    assert r["durum"] == "tamam" and r["yorum_yagmuru"] is None and len(r["yorumlar"]) == 3


def test_tepki_bul_kesit_basini_ve_aralik(kok):
    t = _m("tepki")
    db = [-60.0] + [-25.0] * 40 + [-10.0] * 10 + [-25.0] * 100
    assert t.tepki_bul(db, 0.1)["tepe_sn"] >= 2.0                      # kesit başındaki sessizlikten "sıçrama" sahte tepe olmaz
    db2 = [-30.0] * 300
    db2[30:45] = [-12.0] * 15
    db2[200:215] = [-8.0] * 15
    assert t.tepki_bul(db2, 0.1)["tepe_sn"] == pytest.approx(20.0, abs=0.5)
    assert t.tepki_bul(db2, 0.1, aralik=(0.0, 10.0))["tepe_sn"] == pytest.approx(3.0, abs=0.8)
    assert t.tepki_bul(db2, 0.1, aralik=(100.0, 110.0))["tepe_sn"] >= 2.0       # aralıkta aday yok: yine de çalışır


@ffmpeg_var
def test_gecici_katman_hata_ve_iptalde_silinir(olay, kok, monkeypatch):
    oe = _m("oto_edit")
    yg = _m("yagmur")
    gecici = olay / "oto_edit.yagmur.gecici.mov"

    def patla(*a, **k):
        raise RuntimeError("kodlama patladı")

    monkeypatch.setattr(oe, "kodla_calistir", patla)
    r = oe.oto_edit_uret(olay, AYAR)
    assert r["durum"] == "hata" and not gecici.exists() and not list(olay.glob("*.gecici*"))
    monkeypatch.undo()
    gercek = yg.katman_uret

    def katman_sonra_iptal(*a, **k):
        gercek(*a, **k)
        raise oe.Iptal()

    monkeypatch.setattr(yg, "katman_uret", katman_sonra_iptal)
    r = oe.oto_edit_uret(olay, AYAR)
    assert r["durum"] == "iptal" and not gecici.exists() and not (olay / "oto_edit.mp4").exists()


@ffmpeg_var
def test_toplam_sure_shorts_siniri(olay, kok):
    r = _m("oto_edit").oto_edit_uret(olay, {**AYAR, "son_alan_sn": 6})
    assert r["durum"] == "tamam" and r["sure_sn"] <= 60
