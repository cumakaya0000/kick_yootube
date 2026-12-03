"""Oto Edit kuyruğu: sırayla işleme, iptal, kalıcılık, olay listesi (ağsız; medya ve yorum işleri sahte)."""
import importlib
import json
import threading
import time

import pytest


def _olay(kok, no, yayinci, puan=None, gun="2026-12-01", kesit=True):
    d = kok.root / "output" / gun / ("%03d_%s_00-01-02_puan5" % (no, yayinci))
    d.mkdir(parents=True)
    (d / "meta.json").write_text(json.dumps({"yayinci": yayinci, "sira_no": no, "kick_saati": gun + "T00:01:02+03:00"}), encoding="utf-8")
    if kesit:
        (d / "kesit.mp4").write_bytes(b"\x01" * 100)
    if puan is not None:
        (d / "neden_olay.json").write_text(json.dumps({"puan": puan, "videoluk": puan >= 50}), encoding="utf-8")
    return d


@pytest.fixture
def eq(kok, monkeypatch):
    monkeypatch.setenv("OLAYANI_YOUTUBE_LLM", "0")
    sistem = importlib.import_module("olayani.sistem")
    monkeypatch.setattr(sistem, "bos_bellek_mb", lambda: 8000)
    e = importlib.import_module("olayani.edit_kuyrugu")
    oe = importlib.import_module("olayani.medya.oto_edit")
    yh = importlib.import_module("olayani.uretim.yorum_havuz")
    monkeypatch.setattr(yh, "otomatik_sec", lambda k, n=16, t=None: [])
    olaylar = importlib.import_module("olayani.olaylar")
    monkeypatch.setattr(olaylar, "CIKTI", kok.root / "output")
    e._test = type("T", (), {"oe": oe, "kok": kok})
    return e


def _bekle(e, kosul, sn=15):
    t = time.time()
    while time.time() - t < sn:
        if kosul(e.durum()):
            return True
        time.sleep(0.05)
    return False


def _sahte_edit(monkeypatch, e, bekle=None, cagrilar=None):
    def uret(klasor, ayar=None, ilerleme=None, iptal=None):
        if cagrilar is not None:
            cagrilar.append((str(klasor), ayar))
        if ilerleme:
            ilerleme("kodlama", 50)
        if bekle:
            bekle.wait(10)
        if iptal is not None and iptal.is_set():
            return {"durum": "iptal", "hatalar": []}
        (klasor / "oto_edit.mp4").write_bytes(b"\x02" * 300)
        (klasor / "oto_edit.json").write_text(json.dumps({"durum": "tamam"}), encoding="utf-8")
        return {"durum": "tamam", "hatalar": []}
    monkeypatch.setattr(e._test.oe, "oto_edit_uret", uret)


def test_sirayla_isler_ve_hazirlar(eq, kok, monkeypatch):
    a, b = _olay(kok, 1, "elraenn"), _olay(kok, 2, "rraenee")
    c = []
    _sahte_edit(monkeypatch, eq, cagrilar=c)
    gorulen = []
    eq.dinle(lambda d: gorulen.append(d))
    assert eq.ekle([a, b], ayar={"zoom": {"aktif": False}}) == 2 and eq.ekle([a]) in (0, 1)
    assert _bekle(eq, lambda d: len(d["isler"]) >= 2 and all(i["durum"] == "tamam" for i in d["isler"]))
    assert [x[0] for x in c][:2] == [str(a), str(b)] and c[0][1]["zoom"] == {"aktif": False} and c[0][1]["yorum"]["mod"] == "yagmur"
    hz = importlib.import_module("olayani.hazir")
    assert {x["ad"] for x in hz.liste()} == {"2026-12-01_1_elraenn", "2026-12-01_2_rraenee"}
    assert gorulen and any(g["calisiyor"] for g in gorulen)
    assert eq.temizle() >= 2 and eq.durum()["isler"] == []


def test_hata_ve_kesit_yok(eq, kok, monkeypatch):
    k = _olay(kok, 5, "elraenn", kesit=False)
    _sahte_edit(monkeypatch, eq)
    eq.ekle([k])
    assert _bekle(eq, lambda d: d["isler"] and d["isler"][0]["durum"] == "hata")
    assert "kesit.mp4" in eq.durum()["isler"][0]["hata"]


def test_iptal(eq, kok, monkeypatch):
    a, b = _olay(kok, 1, "elraenn"), _olay(kok, 2, "rraenee")
    tut = threading.Event()
    _sahte_edit(monkeypatch, eq, bekle=tut)
    eq.ekle([a, b])
    assert _bekle(eq, lambda d: d["isler"] and d["isler"][0]["durum"] == "calisiyor")
    assert eq.iptal(b) is True and eq.iptal("/yok/boyle") is False
    assert eq.iptal(a) is True              # çalışan: iptal olayı
    tut.set()
    assert _bekle(eq, lambda d: [i["durum"] for i in d["isler"]] == ["iptal", "iptal"])
    assert not (a / "oto_edit.mp4").exists()


def test_kalicilik(eq, kok, monkeypatch):
    a = _olay(kok, 1, "elraenn")
    p = kok.root / "data" / "edit_kuyrugu.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"isler": [{"klasor": str(a), "ayar": None, "metin": True, "durum": "calisiyor", "adim": "x", "yuzde": 40, "hata": ""},
                                        {"klasor": "/x", "durum": "saçma"}, "bozuk"]}), encoding="utf-8")
    d = eq.durum()
    assert [i["durum"] for i in d["isler"]] == ["bekliyor"] and d["isler"][0]["yuzde"] == 0      # yarım kalan yeniden bekler
    _sahte_edit(monkeypatch, eq)
    assert eq.baslat() is True
    assert _bekle(eq, lambda d: d["isler"][0]["durum"] == "tamam")
    assert json.loads(p.read_text())["isler"][0]["durum"] == "tamam"


def test_olaylar_listesi(eq, kok):
    _olay(kok, 1, "elraenn", puan=30)
    k2 = _olay(kok, 2, "rraenee", puan=80)
    _olay(kok, 3, "pintipanda")                                       # puansız -> sonda
    _olay(kok, 4, "elraenn", puan=99, kesit=False)                    # kesiti yok -> listede yok
    _olay(kok, 1, "burakoyunda", puan=10, gun="2026-11-30")
    (k2 / "kapak.jpg").write_bytes(b"x")
    (k2 / "oto_edit.mp4").write_bytes(b"x")
    (k2 / "oto_edit.json").write_text(json.dumps({"durum": "tamam"}), encoding="utf-8")
    l = eq.olaylar_listesi()
    assert [x["yayinci"] for x in l] == ["rraenee", "elraenn", "burakoyunda", "pintipanda"]
    assert set(l[0]) == {"klasor", "tarih", "no", "yayinci", "saat", "puan", "videoluk", "etiket", "edit", "hazir", "kapak", "sure_sn"}
    assert l[0]["edit"] is True and l[0]["videoluk"] is True and l[0]["kapak"].endswith("kapak.jpg") and l[0]["saat"] == "00:01:02" and l[-1]["puan"] is None
    assert l[1]["edit"] is False and l[1]["hazir"] is False
    assert [x["yayinci"] for x in eq.olaylar_listesi(1)] == ["rraenee", "elraenn", "pintipanda"]


def test_atlandi_basari_sayilir(eq, kok, monkeypatch):
    a = _olay(kok, 1, "elraenn")
    (a / "oto_edit.mp4").write_bytes(b"\x02" * 300)
    monkeypatch.setattr(eq._test.oe, "oto_edit_uret", lambda *x, **y: {"durum": "atlandi", "durum_not": "güncel", "hatalar": []})
    eq.ekle([a])
    assert _bekle(eq, lambda d: d["isler"] and d["isler"][0]["durum"] == "tamam")
    assert importlib.import_module("olayani.hazir").liste()[0]["yayinci"] == "elraenn"


def _metin_duzen(monkeypatch, bos=8000, sunucu_durdur_sn=0.0):
    ym = importlib.import_module("olayani.yayin_metni")
    sistem = importlib.import_module("olayani.sistem")
    monkeypatch.setattr(sistem, "bos_bellek_mb", lambda: bos)
    olaylar = []

    class S:
        port = 1

        def durdur(self):
            olaylar.append("sunucu_kapandi")
            time.sleep(sunucu_durdur_sn)

    def uret(k, **kw):
        if kw.get("llm"):
            olaylar.append("metin:" + k.name[:3])
        return {"durum": "yazildi"}
    monkeypatch.setattr(ym, "llm_hazir_mi", lambda: True)
    monkeypatch.setattr(ym, "sunucu_ac", lambda: olaylar.append("sunucu_acildi") or S())
    monkeypatch.setattr(ym, "uret", uret)
    return olaylar


def test_metinler_en_sonda_tek_acilis(eq, kok, monkeypatch):
    a, b = _olay(kok, 1, "elraenn"), _olay(kok, 2, "rraenee")
    olaylar = _metin_duzen(monkeypatch)

    def uret(klasor, ayar=None, ilerleme=None, iptal=None):
        olaylar.append("video:" + klasor.name[:3])
        (klasor / "oto_edit.mp4").write_bytes(b"\x02" * 10)
        return {"durum": "tamam", "hatalar": []}
    monkeypatch.setattr(eq._test.oe, "oto_edit_uret", uret)
    eq.ekle([a, b])
    assert _bekle(eq, lambda d: "sunucu_kapandi" in olaylar)
    assert olaylar == ["video:001", "video:002", "sunucu_acildi", "metin:001", "metin:002", "sunucu_kapandi"]


def test_bellek_azsa_yapay_zeka_acilmaz(eq, kok, monkeypatch):
    a = _olay(kok, 1, "elraenn")
    olaylar = _metin_duzen(monkeypatch, bos=3000)
    _sahte_edit(monkeypatch, eq)
    eq.ekle([a])
    assert _bekle(eq, lambda d: d["isler"] and d["isler"][0]["durum"] == "tamam" and not d["calisiyor"])
    assert olaylar == [] and len(importlib.import_module("olayani.hazir").liste()) == 1       # video hazır, yapay zekâ açılmadı


def test_model_kapanirken_gelen_is_kaybolmaz(eq, kok, monkeypatch):
    a, b = _olay(kok, 1, "elraenn"), _olay(kok, 2, "rraenee")
    olaylar = _metin_duzen(monkeypatch, sunucu_durdur_sn=1.0)
    _sahte_edit(monkeypatch, eq)
    eq.ekle([a])
    assert _bekle(eq, lambda d: "sunucu_kapandi" in olaylar)
    eq.ekle([b])                  # işçi modeli kapatırken geldi
    assert _bekle(eq, lambda d: len(d["isler"]) == 2 and all(i["durum"] == "tamam" for i in d["isler"]), 20)


def test_kullanici_secimi_videoya_girer_ve_ezilmez(tmp_path, monkeypatch):
    """Arayüzün 'Ben seçeceğim' seçimi servise ulaşır; otomatik seçim onu ezmez; 'Yağmur' seçilince otomatik kullanılır."""
    from arayuz import depo_edit as E
    from olayani import edit_kuyrugu as ek
    from olayani.uretim import yorum_havuz as yh
    monkeypatch.delenv("OLAYANI_EDIT_TAKLIT", raising=False)
    cizilen = []
    monkeypatch.setattr(yh, "gorseller", lambda k, idler: cizilen.append(list(idler)) or ["x.png"])
    monkeypatch.setattr(yh, "otomatik_sec", lambda k, adet=16, tohum=None: ["0" * 10])
    secim = [c * 10 for c in "ab"]
    monkeypatch.setattr(yh, "ID_RE", __import__("re").compile(r"^[0-9a-f]{10}$"))
    E.secim_yaz(str(tmp_path), mod="secim", idler=secim, tohum=7)
    assert E.secim_oku(str(tmp_path))["mod"] == "secim"
    a = ek.yorum_hazirla(tmp_path, E.ayar_kur({"yorum": "secim"}))
    assert cizilen[-1] == secim and a["yorum"]["mod"] == "yagmur" and a["yorum"]["tohum"] == 7 and "secili" not in a["yorum"]
    ek.yorum_hazirla(tmp_path, E.ayar_kur({"yorum": "yagmur"}))
    assert cizilen[-1] == ["0" * 10] and yh.secim_oku(tmp_path)["idler"] == secim
    n = len(cizilen)
    assert ek.yorum_hazirla(tmp_path, E.ayar_kur({"yorum": "yok"}))["yorum"]["mod"] == "yok" and len(cizilen) == n


def test_bellek_bitince_yeniden_dener(tmp_path, monkeypatch):
    from olayani import edit_kuyrugu as ek, hazir
    from olayani.medya import oto_edit
    (tmp_path / "kesit.mp4").write_bytes(b"x")
    say = []

    def uret(k, ayar, ilerleme, iptal):
        say.append(1)
        if len(say) < 3:
            return {"durum": "hata", "hatalar": ["hata: bellek (oto_edit) yetersiz"]}
        (tmp_path / "oto_edit.mp4").write_bytes(b"v")
        return {"durum": "tamam"}
    monkeypatch.setattr(oto_edit, "oto_edit_uret", uret)
    monkeypatch.setattr(ek, "BELLEK_ARA_SN", [0])
    monkeypatch.setattr(ek, "_bellek_bekle", lambda i: None)
    monkeypatch.setattr(ek, "yorum_hazirla", lambda k, a=None: {})
    monkeypatch.setattr(ek, "_guncelle", lambda i, **a: i.update(a))
    monkeypatch.setattr(hazir, "hazirla", lambda k: {})
    ek._IPTAL.clear()
    i = {"klasor": str(tmp_path), "ayar": None, "metin": False, "durum": "calisiyor", "adim": "", "yuzde": 0, "hata": ""}
    ek._calistir(i)
    assert len(say) == 3 and i["durum"] == "tamam"
