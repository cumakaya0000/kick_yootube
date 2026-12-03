"""Olaylar sayfası (F2): gerçek veri kopyası, sahte servis yan etkileri."""
import json

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QLabel


@pytest.fixture
def sayfa(pencere_yap, f2, modal_sahte, qtbot):
    modal_sahte.kur()
    p = pencere_yap(); p.gezin("olaylar")
    s = p.sayfa("olaylar")
    qtbot.waitUntil(lambda: len(s.tum) == 5, timeout=10000)
    s._sekme_sec("tumu")           # v3: varsayılan sekme "Videoluk" (puanı yüksekler); bu testler bütün olayları dener
    qtbot.waitUntil(lambda: len(s.gorunen) == 5, timeout=10000)
    return p, s, qtbot


def _bekle_n(qtbot, s, n):
    qtbot.waitUntil(lambda: len(s.gorunen) == n, timeout=6000)


def test_tablo_ve_alt_ozet(sayfa):
    p, s, q = sayfa
    assert s.yigin.currentIndex() == 1 and s.gorunum == "tablo"
    assert "5 olay" in s.alt_ozet.text() and "1 sahte" in s.alt_ozet.text() and "4 etiketsiz" in s.alt_ozet.text()
    assert s.tablo.satir_h() > 0


def test_kart_tablo_gecisi(sayfa):
    p, s, q = sayfa
    s.filtre.gor_kart.click(); q.waitUntil(lambda: s.yigin.currentIndex() == 2, timeout=3000)
    q.waitUntil(lambda: len(s._kartlar) == 5, timeout=5000)
    assert s.gorunum == "kart"
    s.filtre.gor_tablo.click(); q.waitUntil(lambda: s.yigin.currentIndex() == 1, timeout=3000)


def test_filtre_tarih(sayfa):
    p, s, q = sayfa
    s.filtre.tarih_ata("dun"); q.waitUntil(lambda: len(s.gorunen) == 0 and s.yigin.currentWidget() is s.bos_yer, timeout=6000)
    s.filtre.tarih_ata("7"); _bekle_n(q, s, 5)
    s.filtre.tarih_ata("tumu"); _bekle_n(q, s, 5)
    s.filtre.tarih_ata("bugun"); _bekle_n(q, s, 5)


def test_filtre_yayinci_etiket_puan(sayfa):
    p, s, q = sayfa; f = s.filtre
    f._yayinci_sec("elraenn", True); _bekle_n(q, s, 0)
    f._yayinci_sec("elraenn", False); f._yayinci_sec("rraenee", True); _bekle_n(q, s, 5)
    f._yayinci_sec("rraenee", False)
    f._etiket_sec("etiketsiz"); _bekle_n(q, s, 4)
    f._etiket_sec("sahte"); _bekle_n(q, s, 1)
    f._etiket_sec("gercek"); _bekle_n(q, s, 0)
    f._etiket_sec(None); _bekle_n(q, s, 5)
    f.d.puan_min = 10.0; f._yenile(); f.degisti.emit(); _bekle_n(q, s, 1)
    assert s.gorunen[0].puan >= 10
    f.d.puan_min = 0.0; f.d.puan_max = 3.3; f._yenile(); f.degisti.emit(); _bekle_n(q, s, 1)
    assert all(o.puan <= 3.3 for o in s.gorunen)
    f.temizle(); q.wait(300)
    assert len(s.gorunen) == 5 and not f.aktif_filtre_var()


def test_arama(sayfa):
    p, s, q = sayfa
    s.filtre.ara.setText("hg")
    q.waitUntil(lambda: 0 < len(s.gorunen) < 5, timeout=8000)
    assert any(o.no == 2 for o in s.gorunen)           # #002 en çok yazılan: "hg ×17"
    s.filtre.ara.setText("buboyleyazilmazasla123")
    q.waitUntil(lambda: len(s.gorunen) == 0, timeout=8000)
    assert s.yigin.currentWidget() is s.bos_yer
    s.filtre.temizle_arama(); _bekle_n(q, s, 5)


def test_siralama(sayfa):
    p, s, q = sayfa
    s.filtre.sirala("puan_cok"); q.wait(200)
    pu = [o.puan for o in s.gorunen]; assert pu == sorted(pu, reverse=True) and pu[0] > 50
    s.filtre.sirala("puan_az"); q.wait(200)
    pu = [o.puan for o in s.gorunen]; assert pu == sorted(pu)
    s.filtre.sirala("eski"); q.wait(200)
    an = [o.an for o in s.gorunen]; assert an == sorted(an)
    s.filtre.sirala("yeni"); q.wait(200)
    an = [o.an for o in s.gorunen]; assert an == sorted(an, reverse=True)


def test_filtre_cubugu_1280de_tek_satir(sayfa):
    p, s, q = sayfa; f = s.filtre
    assert (p.width(), p.height()) == (1280, 800)
    ogeler = [f.ara, f.b_tarih, f.b_yayinci, f.b_etiket, f.b_puan, f.b_sira, f.gor_tablo, f.gor_kart]
    assert all(o.isVisibleTo(f) for o in ogeler)
    ys = {o.mapTo(f, o.rect().center()).y() for o in ogeler}
    assert max(ys) - min(ys) <= 4, f"filtre çubuğu tek satır değil: {sorted(ys)}"
    assert max(o.mapTo(f, o.rect().topRight()).x() for o in ogeler) <= f.width()


@pytest.mark.parametrize("boyut", [(1280, 800), (1920, 1080)], ids=lambda b: f"{b[0]}x{b[1]}")
def test_sutun_basliklari_kesilmiyor(pencere_yap, f2, modal_sahte, qtbot, boyut):
    modal_sahte.kur()
    p = pencere_yap(boyut); p.gezin("olaylar"); s = p.sayfa("olaylar")
    qtbot.waitUntil(lambda: len(s.tum) == 5, timeout=10000); s._sekme_sec("tumu")           # v3: varsayılan sekme "Videoluk"
    qtbot.waitUntil(lambda: len(s.gorunen) == 5, timeout=10000); qtbot.wait(300)
    k, liste = s.baslik_w._basliklar()
    fm = QFontMetrics(s.baslik_w.font()); f = fm
    from arayuz.ortak import tema as T
    f = QFontMetrics(T.font(12, 600))
    kesilen = []
    for ad, metin, _ in liste:
        x, w = k[ad]
        if f.horizontalAdvance(metin) > w + 2:
            kesilen.append((metin, w))
    assert not kesilen, kesilen
    # sütunlar birbirine binmiyor ve alana sığıyor
    ara = sorted(k.values())
    for (x1, w1), (x2, w2) in zip(ara, ara[1:]):
        assert x1 + w1 <= x2 + 1, (x1, w1, x2)
    assert ara[-1][0] + ara[-1][1] <= s.tablo.viewport().width() + 1


def _etiket_dosyasi(kok):
    f = kok / "data/etiketler.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.exists() else []


def test_etiket_gercek_sahte_geri_al(sayfa, gercek_kok, modal_sahte):
    p, s, q = sayfa
    ol = next(o for o in s.gorunen if o.etiket is None)
    n0 = len(_etiket_dosyasi(gercek_kok.root))
    s._etiket_istegi(ol, "gercek")
    q.waitUntil(lambda: next(o for o in s.tum if o.olay_id == ol.olay_id).etiket == "gercek", timeout=6000)
    kayit = _etiket_dosyasi(gercek_kok.root)
    assert len(kayit) == n0 + 1 and "gercek" in json.dumps(kayit[-1]), kayit[-1]
    modal_sahte.sebep = "Bot/spam"
    s._etiket_istegi(ol, "sahte")
    q.waitUntil(lambda: next(o for o in s.tum if o.olay_id == ol.olay_id).etiket == "sahte", timeout=6000)
    yeni = next(o for o in s.tum if o.olay_id == ol.olay_id)
    assert yeni.sebep == "Bot/spam"
    kayit = _etiket_dosyasi(gercek_kok.root)
    assert len(kayit) == n0 + 2 and "Bot/spam" in json.dumps(kayit[-1], ensure_ascii=False)
    assert any("Geri al" in b.text() for b in p.merkez.toasts.liste[-1].findChildren(__import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton)), "toast'ta Geri al yok"
    s._geri_al(ol)
    q.waitUntil(lambda: next(o for o in s.tum if o.olay_id == ol.olay_id).etiket is None, timeout=6000)
    kayit = _etiket_dosyasi(gercek_kok.root)
    assert len(kayit) == n0 + 3, "geri al (kaldırma) kaydı etiketler.jsonl'e yazılmadı"
    # servis okumasıyla da tutarlı
    assert next(o for o in gercek_kok.sv.olaylari_getir(ol.tarih) if o.no == ol.no).etiket is None


def test_sahte_vazgecilirse_etiketlenmez(sayfa, modal_sahte, gercek_kok):
    p, s, q = sayfa
    ol = next(o for o in s.gorunen if o.etiket is None); n0 = len(_etiket_dosyasi(gercek_kok.root))
    modal_sahte.sebep = None
    s._etiket_istegi(ol, "sahte"); q.wait(500)
    assert len(_etiket_dosyasi(gercek_kok.root)) == n0 and next(o for o in s.tum if o.olay_id == ol.olay_id).etiket is None


def test_satira_cift_tik_detay(sayfa):
    p, s, q = sayfa
    s.tablo.olayAcildi.emit(s.gorunen[0]); assert p.mevcut == "olay_detay"


def test_klasoru_ac_servisi_cagirir(sayfa, servis_sahte):
    p, s, q = sayfa
    ol = s.gorunen[0]; servis_sahte.cagrilar.clear()
    s._klasor(ol)
    q.waitUntil(lambda: any(c[0] == "klasoru_ac" for c in servis_sahte.cagrilar), timeout=6000)
    assert str(ol.klasor_yolu) in [str(x) for x in servis_sahte.cagrilar[-1][1]]


def test_uzun_sahte_sebep_kesilmeden_kaydedilir(sayfa, modal_sahte, gercek_kok):
    p, s, q = sayfa
    ol = next(o for o in s.gorunen if o.etiket is None)
    uzun = ("Çok uzun bir sebep: raid sonrası gelen toplu karşılama. " * 6).strip()
    assert len(uzun) > 250
    modal_sahte.sebep = uzun
    s._etiket_istegi(ol, "sahte")
    q.waitUntil(lambda: next(o for o in s.tum if o.olay_id == ol.olay_id).etiket == "sahte", timeout=6000)
    assert next(o for o in s.tum if o.olay_id == ol.olay_id).sebep == uzun
    assert uzun in json.dumps(_etiket_dosyasi(gercek_kok.root)[-1], ensure_ascii=False)
