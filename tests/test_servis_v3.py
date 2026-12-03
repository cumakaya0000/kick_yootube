"""servis.py v3: olaylari_puana_gore, olay_nedeni, video_degeri_*, config_ayar_yaz / config_yaz (ağsız, geçici kök, gerçek süreç yok)."""
import json
import subprocess

import pytest

from conftest import CONFIG


def _olay(kok, gun, no, yayinci="tstyay", puan=5.0, video=None, kesit=False):
    gk = kok.root / "output" / gun
    kl = gk / f"{no:03d}_{yayinci}_00-{no:02d}-00_puan{int(puan)}"
    kl.mkdir(parents=True, exist_ok=True)
    sp = gk / "sira.json"
    s = json.loads(sp.read_text()) if sp.exists() else {"olaylar": []}
    s["olaylar"].append({"no": no, "an": 1768046400.0 + no})
    sp.write_text(json.dumps(s))
    (kl / "meta.json").write_text(json.dumps({"sira_no": no, "yayinci": yayinci, "kick_saati": f"{gun}T15:{no:02d}:00+03:00", "guc_puani": puan,
                                              "olay_id": f"{yayinci}_{gun}_00-{no:02d}-00"}), encoding="utf-8")
    if video is not None:
        (kl / "neden_olay.json").write_text(json.dumps({"puan": video, "gerekce": f"g{no}", "saniye": 12.5, "kanca": f"k{no}"}), encoding="utf-8")
    if kesit:
        (kl / "kesit.mp4").write_bytes(b"x")
    return kl


@pytest.fixture
def agac(kok):
    _olay(kok, "2026-11-29", 1, puan=9, video=30)
    _olay(kok, "2026-11-30", 1, puan=3, video=80)
    _olay(kok, "2026-11-30", 2, puan=7, video=None)          # değerlendirilmemiş, güç yüksek
    _olay(kok, "2026-11-30", 3, puan=2, video=55)
    _olay(kok, "2026-11-30", 4, puan=1, video=None)
    return kok


def _no(r):
    return [(d["olay"].tarih, d["olay"].no) for d in r]


def test_puana_gore_tek_gun_sira(agac):
    r = agac.sv.olaylari_puana_gore(gun="2026-11-30")
    assert _no(r) == [("2026-11-30", 1), ("2026-11-30", 3), ("2026-11-30", 2), ("2026-11-30", 4)]   # değerlendirilmemişler sonda, güce göre
    assert [d["degerlendirildi"] for d in r] == [True, True, False, False]
    assert r[0]["gerekce"] == "g1" and r[0]["saniye"] == 12.5 and r[0]["kanca"] == "k1"
    assert r[2]["video_puani"] is None and r[2]["videoluk"] is False


def test_puana_gore_hicbir_olay_elenmez_ve_videoluk(agac):
    tum = agac.sv.olaylari_puana_gore(gun="2026-11-30")
    assert len(tum) == 4
    v = agac.sv.olaylari_puana_gore(gun="2026-11-30", sadece_videoluk=True)       # eşik 50
    assert _no(v) == [("2026-11-30", 1), ("2026-11-30", 3)] and all(d["videoluk"] for d in v)


def test_puana_gore_gunler(agac):
    sv = agac.sv
    liste = sv.olaylari_puana_gore(gunler=["2026-11-29", "2026-11-30", "2026-11-29"])
    assert len(liste) == 5 and _no(liste)[0] == ("2026-11-30", 1) and _no(liste)[-1][1] == 4 and ("2026-11-29", 1) in _no(liste)
    assert len(sv.olaylari_puana_gore(gunler="hepsi")) == 5
    assert {t for t, _ in _no(sv.olaylari_puana_gore(gunler=1))} == {"2026-11-30"}        # son 1 gün
    assert len(sv.olaylari_puana_gore(gunler=2)) == 5 and sv.olaylari_puana_gore(gunler=0) == []
    assert _no(sv.olaylari_puana_gore(gunler=["2026-11-29"])) == [("2026-11-29", 1)]
    with pytest.raises(sv.AyarHatasi):
        sv.olaylari_puana_gore(gunler="dun")


def test_puana_gore_yayinci_suzgeci(agac):
    _olay(agac, "2026-11-30", 5, yayinci="tstdiger", puan=4, video=60)
    r = agac.sv.olaylari_puana_gore(gun="2026-11-30", yayinci="tstdiger")
    assert _no(r) == [("2026-11-30", 5)]


def test_olay_nedeni(agac):
    n = agac.sv.olay_nedeni("2026-11-30", 1)
    assert n["puan"] == 80 and n["kanca"] == "k1"
    assert agac.sv.olay_nedeni("2026-11-30", 2) is None
    with pytest.raises(agac.sv.ServisHatasi):
        agac.sv.olay_nedeni("2026-11-30", 99)


def test_video_degeri_durumu(kok):
    sv = kok.sv
    assert sv.video_degeri_durumu() == {"durum": "yok"}
    d = kok.root / "data" / "analiz"
    d.mkdir(parents=True)
    (d / "durum.json").write_text(json.dumps({"durum": "calisiyor", "pid": 999999, "toplam": 3}), encoding="utf-8")
    r = sv.video_degeri_durumu()
    assert r["durum"] == "hata" and "kapandı" in r["hata"]
    (d / "durum.json").write_text(json.dumps({"durum": "bitti", "pid": 999999}), encoding="utf-8")
    assert sv.video_degeri_durumu()["durum"] == "bitti"


def test_video_degeri_hesapla_sira(agac, monkeypatch):
    sv = agac.sv
    basladi = []
    monkeypatch.setattr(sv, "_vd_baslat", lambda a, y: basladi.append((a, y)) or 4242)
    monkeypatch.setattr(sv, "_vd_mesgul", lambda: False)
    assert sv.video_degeri_hesapla("2026-11-30", sira=1) == 4242 and basladi[0][0][0] == "klasor"
    monkeypatch.setattr(sv, "_vd_mesgul", lambda: True)
    monkeypatch.setattr(sv.threading, "Thread", lambda **k: type("T", (), {"start": lambda s: None})())      # sıra iş parçacığı başlamasın
    try:
        assert sv.video_degeri_hesapla("2026-11-30", sira=3) == "kuyrukta"
        assert sv.video_degeri_hesapla("2026-11-30", sira=3) == "kuyrukta"
        assert len(sv._VD_SIRA) == 1                          # aynı olay iki kez sıraya girmez
        assert len(basladi) == 1
    finally:
        sv._VD_SIRA.clear()
        sv._VD_IS_PARCACIGI[0] = None


def test_video_degeri_hesapla_hatalar(agac, monkeypatch):
    sv = agac.sv
    monkeypatch.setattr(sv, "_vd_baslat", lambda a, y: pytest.fail("süreç başlatılmamalı"))
    with pytest.raises(sv.AyarHatasi):
        sv.video_degeri_hesapla("bugün")
    with pytest.raises(sv.AyarHatasi):
        sv.video_degeri_hesapla("2026-11-30", sira="1")
    with pytest.raises(sv.ServisHatasi):
        sv.video_degeri_hesapla("2026-11-30", sira=77)


def test_video_degeri_hesapla_gun_tek_surec(kok, monkeypatch):
    sv = kok.sv
    monkeypatch.setattr(sv, "_vd_baslat", lambda a, y: (a, y))
    assert sv.video_degeri_hesapla("2026-11-30", yeniden=True) == (["gun", "2026-11-30"], True)
    d = kok.root / "data" / "analiz"
    d.mkdir(parents=True)
    (d / "durum.json").write_text(json.dumps({"durum": "calisiyor", "pid": __import__("os").getpid()}), encoding="utf-8")
    assert sv.video_degeri_hesapla("2026-11-30") == __import__("os").getpid()          # çalışıyorsa yenisi başlamaz


def test_vd_baslat_popen_sahte(kok, monkeypatch):
    sv = kok.sv
    kayit = {}

    class P:
        pid = 31337

        def poll(self):
            return None
    monkeypatch.setattr(sv.subprocess, "Popen", lambda cmd, **k: kayit.update(cmd=cmd, env=k["env"]) or P())
    assert sv._vd_baslat(["gun", "2026-11-30"], True) == 31337
    assert "olayani.analiz.birlesik" in kayit["cmd"] and "--yeniden" in kayit["cmd"] and kayit["env"]["OLAYANI_KOK"] == str(kok.root)
    assert sv._vd_mesgul() is True
    sv._VD_SON[0] = None


# ------------------------------------------------------------------ config_yaz
def _cfg(kok):
    return (kok.root / "config.yaml").read_text(encoding="utf-8")


def test_config_yaz_yorum_korunur(kok):
    r = kok.sv.config_ayar_yaz("tespit", esik_kat=4.5, yeni_alan="x")
    assert set(r["yazilan"]) == {"esik_kat", "yeni_alan"} and r["bolum"] == "tespit"
    t = _cfg(kok)
    assert "esik_kat: 4.5" in t and "# eşik yorumu korunmalı" in t.replace("  ", " ") or "eşik yorumu korunmalı" in t
    assert "# proxy yorumu korunmalı" in t and "yeni_alan: x" in t and "min_mesaj: 20" in t


def test_config_yaz_none_siler(kok):
    r = kok.sv.config_ayar_yaz("tespit", min_mesaj=None, olmayan=None)
    assert r["silinen"] == ["min_mesaj"] and r["yazilan"] == []
    assert "min_mesaj" not in _cfg(kok) and "taban_dk: 10" in _cfg(kok)


def test_config_yaz_ic_ice_ve_yeni_bolum(kok):
    sv = kok.sv
    sv.config_ayar_yaz("oto_edit.zoom", aktif=False, oran=1.2)
    sv.config_ayar_yaz("liste_bolum", sira=[1, 2, 3], sozluk={"a": 1})
    from olayani import kick_api
    c = kick_api.ayar_oku()
    assert c["oto_edit"]["zoom"] == {"aktif": False, "oran": 1.2} and c["liste_bolum"]["sira"] == [1, 2, 3] and c["liste_bolum"]["sozluk"] == {"a": 1}
    assert c["yayincilar"] == ["tstyay", "tstdiger"]


def test_config_yaz_gecersiz(kok):
    sv = kok.sv
    for kotu in ("", "a b", "x/../y", "ağ;rm"):
        with pytest.raises(sv.AyarHatasi):
            sv.config_ayar_yaz(kotu, a=1)
    r = sv.config_ayar_yaz("tespit", nesne=object(), tamam=1)
    assert r["atlanan"] == ["nesne"] and r["yazilan"] == ["tamam"]
    assert _cfg(kok).count("\ntespit:") == 1


def test_config_yaz_dogrudan_kopya(tmp_path):
    from olayani import config_yaz
    p = tmp_path / "c.yaml"
    p.write_text(CONFIG, encoding="utf-8")
    y, s, a = config_yaz.yaz(p, "dinleyici", {"tespit_sn": 30, "canli_tespit": None})
    assert y == ["tespit_sn"] and s == ["canli_tespit"] and a == []
    assert "tespit_sn: 30" in p.read_text(encoding="utf-8") and not (tmp_path / "c.yaml.tmp").exists()
    with pytest.raises(ValueError):
        config_yaz.yaz(p, "kötü bölüm!", {"a": 1})
    y, s, a = config_yaz.yaz(p, "dinleyici", {"tespit_sn": 1, "baska": 2}, izinli={"tespit_sn"})
    assert y == ["tespit_sn"] and a == ["baska"]
