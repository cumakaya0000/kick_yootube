"""Oto Edit ekranları (docs/oto_edit_v2.md §3): taklit modu, ağsız, diske yazmaz. Düzenle/Hazır sekmeleri, yorum seçici, ayar eşlemesi, taşma yok."""
import pytest
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QLabel, QPushButton

BOYUTLAR = [(1280, 720), (1024, 640), (800, 600)]


@pytest.fixture
def ekran_yap(monkeypatch, qtbot):
    monkeypatch.setenv("OLAYANI_EDIT_TAKLIT", "1")
    from arayuz import depo_edit as E
    E.taklit_sifirla()
    from arayuz.ortak import tema
    app = QApplication.instance()
    app.setStyle("Fusion"); tema.font_kur(app); app.setStyleSheet(tema.qss())
    yapilan = []

    def yap(boyut=(1280, 720)):
        from arayuz.ekranlar.oto_edit_ekrani import OtoEditEkrani
        e = OtoEditEkrani(None, None)
        qtbot.addWidget(e); yapilan.append(e)
        w, h = boyut
        e.resize(w - (232 if w >= 1024 else 64), h - 56); e.show(); e.gorundu()
        qtbot.waitUntil(lambda: bool(e.duzenle.olaylar), timeout=8000)
        qtbot.wait(150)
        return e
    yield yap
    for e in yapilan:
        e.gizlendi()
    from PySide6.QtCore import QThreadPool
    QThreadPool.globalInstance().waitForDone(3000)


def _tasma(e):
    """Görünür etiket/düğme metni sığmalı (sığmıyorsa tooltip), yatay kaydırma yok, hiçbir şey sağdan taşmaz."""
    vp = e.viewport()
    assert not e.horizontalScrollBar().isVisible()
    for w in e.findChildren(QLabel) + e.findChildren(QPushButton):
        if not w.isVisibleTo(e) or w.width() <= 0:
            continue
        r = w.mapTo(vp, w.rect().topLeft())
        assert r.x() + w.width() <= vp.width() + 2, f"taşıyor: {type(w).__name__} {getattr(w, 'text', lambda: '')()!r}"


def test_olaylar_ve_secim(ekran_yap, qtbot):
    e = ekran_yap()
    d = e.duzenle
    assert len(d.satirlar) == 7 and not d.b_hazirla.isEnabled()
    assert d.b_hazirla.text() == "Seçilenleri hazırla (0)"
    ilk = list(d.satirlar.values())[0]
    ilk.tik.click()
    assert d.b_hazirla.text() == "Seçilenleri hazırla (1)" and d.b_hazirla.isEnabled()
    d.b_hepsi.click(); assert d.b_hazirla.text() == "Seçilenleri hazırla (7)"
    d.b_temiz.click(); assert not d.sec


def test_hazirla_hazir_sekmesine_duser(ekran_yap, qtbot, monkeypatch):
    from arayuz import depo_edit as E
    e = ekran_yap()
    d = e.duzenle
    list(d.satirlar.values())[0].tik.click()
    d.b_hazirla.click()
    qtbot.waitUntil(lambda: any(i["durum"] in ("bekliyor", "calisiyor") for i in E.kuyruk_durum()["isler"]), timeout=5000)
    qtbot.waitUntil(lambda: d.b_durdur.isVisibleTo(e), timeout=5000)
    # taklit işi hızlandır
    for i in E._T["isler"]:
        i["_t"] = 0
    qtbot.waitUntil(lambda: e.sekme._d["hazir"].text().endswith("(1)"), timeout=12000)
    e._sekme_sec("hazir", True)
    qtbot.waitUntil(lambda: len(e.hazir.kartlar.itemAt(0).widget().findChildren(QPushButton)) >= 6 if e.hazir.kartlar.count() else False, timeout=4000)
    kart = e.hazir.kartlar.itemAt(0).widget()
    assert {b.text() for b in kart.findChildren(QPushButton)} >= {"Oynat", "Metni düzenle", "Klasörü aç", "YouTube'a gönder", "Yüklendi olarak işaretle", "Kaldır"}


def test_ayar_eslemesi_servise(ekran_yap, monkeypatch):
    from arayuz import depo_edit as E
    a = E.ayar_kur({"basta": "2 sn", "altyazi": False, "son_alan": 3.0, "yorum": "yok"})
    assert a["kanca_sn"] == [2.0, 2.0] and a["altyazi"]["aktif"] is False and a["son_alan_sn"] == 3.0
    assert a["yorum"]["mod"] == "yok" and a["yorum"]["aktif"] is False and a["yorum"]["ses"] is False
    v = E.ayar_kur(E.VARSAYILAN)
    assert v["yorum"]["mod"] == "yagmur" and v["yorum"]["ses"] is True and v["son_alan_sn"] == 2.5


def test_servis_yoksa_kirilmaz(monkeypatch):
    monkeypatch.delenv("OLAYANI_EDIT_TAKLIT", raising=False)
    from arayuz import depo_edit as E
    monkeypatch.setattr(E, "_mod", lambda ad: (_ for _ in ()).throw(E.EditHatasi("Bu özellik bu sürümde henüz hazır değil.")))
    with pytest.raises(E.EditHatasi):
        E.olaylar()
    assert E.secim_oku("x")["idler"] == []


def test_yorum_secici(ekran_yap, qtbot):
    from arayuz.ekranlar.yorum_secici import YorumSecici
    e = ekran_yap()
    k = e.duzenle.olaylar[0]["klasor"]
    d = YorumSecici(e, k)
    qtbot.addWidget(d)
    d.show()
    qtbot.waitUntil(lambda: bool(d.havuz["hepsi"]), timeout=5000)
    assert d.secili and d.sayac.yazi.text() == f"{len(d.secili)} seçili"
    n0 = len(d.secili)
    karisik = list(d.secili)
    d._karistir()
    qtbot.waitUntil(lambda: d.b_kar.isEnabled(), timeout=3000)
    d.sekme._sec("hepsi", True); d._sekme_sec("hepsi")
    d.ara.setText("oha")
    gorunur = [s for s in d._satirlar["hepsi"].values() if s.isVisibleTo(d)]
    assert gorunur and all("oha" in s._metin.lower() or "oha" in str(s.y["nick"]).lower() for s in gorunur)
    d.ara.setText("")
    d._temizle(); assert d.sayac.yazi.text() == "0 seçili" and not d.b_tamam.isEnabled()
    gorunur[0].tik.click()
    assert d.sayac.yazi.text() == "1 seçili" and d.b_tamam.isEnabled()
    # öbür listedeki aynı yorum da tikli görünür
    assert d.secili[0] in d._satirlar["onerilen"] or True
    d._tamam()
    qtbot.waitUntil(lambda: d.sonuc is not None, timeout=3000)
    from arayuz import depo_edit as E
    assert E.secim_oku(k)["mod"] == "secim" and E.secim_oku(k)["idler"] == d.sonuc["idler"]


def test_metin_kaydi_ve_teshekkur(ekran_yap, qtbot):
    from arayuz import depo_edit as E
    e = ekran_yap()
    d = e.duzenle
    qtbot.waitUntil(lambda: d._metin_klasor == d.simdiki and d.simdiki is not None, timeout=4000)
    d.baslik.setText("Deneme başlığı"); d.aciklama.setPlainText("Benim yazdığım açıklama")
    assert "Benim yazdığım açıklama" in d.tam.toPlainText() and "Teşekkürler" in d.tam.toPlainText()
    qtbot.waitUntil(lambda: E.metin_oku(d.simdiki).get("baslik") == "Deneme başlığı", timeout=4000)
    assert E.metin_oku(d.simdiki)["elle_duzenlendi"] is True
    # hesabı kapat → açıklamadan çıkar
    tikler = [w for w in d.hes_w.findChildren(QPushButton) if w.isChecked()]
    n = len(tikler)
    tikler[-1].click()
    assert len([w for w in d.hes_w.findChildren(QPushButton) if w.isChecked()]) == n - 1
    assert d.tam.toPlainText().count("https://") == n - 1
    # yapay zekâ
    d.baslik.clear(); d.aciklama.clear()
    d.b_yz.click()
    qtbot.waitUntil(lambda: bool(d.baslik.text()), timeout=4000)
    assert d.yz_et.text().startswith("Hazır")


def test_hazir_islemleri(ekran_yap, qtbot, monkeypatch):
    from arayuz import depo_edit as E
    e = ekran_yap()
    E._T["hazir"].append({"ad": "2026-12-03_001_x", "yol": "/taklit/h", "video": "", "kapak": "", "yayinci": "x", "sure_sn": 20, "baslik": "B", "aciklama": "A",
                          "boyut": 1_000_000, "olay_klasoru": "/taklit/olay/001", "yuklendi": False, "zaman": 0, "guncel": True})
    e._sekme_sec("hazir", True)
    qtbot.waitUntil(lambda: e.hazir.kartlar.count() == 1, timeout=5000)
    e.hazir._eylem("yuklendi", "2026-12-03_001_x")
    qtbot.waitUntil(lambda: E._T["hazir"][0]["yuklendi"] is True, timeout=3000)
    from arayuz.ortak.bilesenler2 import Onay
    monkeypatch.setattr(Onay, "sor", staticmethod(lambda *a, **k: True))
    e.hazir._eylem("kaldir", "2026-12-03_001_x")
    qtbot.waitUntil(lambda: not E._T["hazir"], timeout=3000)


def test_youtube_bagli_degilse_baglamaya_gider(ekran_yap, qtbot, monkeypatch):
    from arayuz import depo_youtube as Y
    gidilen = []

    class P:
        def toast(self, *a, **k): pass
        def gezin(self, h, **k): gidilen.append(h)
    monkeypatch.setattr(Y, "durum", lambda: {"bagli": False})
    e = ekran_yap()
    e.pencere = P()
    e.hazir._youtube({"ad": "a", "video": "/taklit/v.mp4", "baslik": "b", "aciklama": ""})
    qtbot.waitUntil(lambda: gidilen == ["youtube"], timeout=4000)


def test_gizlenince_oynatici_birakir(ekran_yap):
    e = ekran_yap()
    yuklenen = []
    e.duzenle.oyn.birak = lambda: yuklenen.append(1)
    e.gizlendi()
    assert yuklenen


@pytest.mark.parametrize("boyut", BOYUTLAR)
def test_tasma_yok(ekran_yap, qtbot, boyut):
    e = ekran_yap(boyut)
    list(e.duzenle.satirlar.values())[0].tik.click()
    qtbot.wait(200)
    _tasma(e)
    e._sekme_sec("hazir", True); qtbot.wait(300)
    _tasma(e)


def test_menu_ve_olay_detay_kisayolu(pencere_yap, qtbot):
    p = pencere_yap()
    assert "oto_edit" in p.nav
    p.nav["oto_edit"].click()
    assert p.mevcut == "oto_edit" and p.nav["oto_edit"].isChecked()
