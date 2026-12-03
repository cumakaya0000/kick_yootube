"""1-2: açılış, pencere ölçüleri, menü, durum çipleri, gezinme, kısayollar (Qt uyarısı/istisna conftest'te denetlenir)."""
from PySide6.QtCore import Qt


def test_acilis(pencere_yap):
    p = pencere_yap()
    assert p.windowTitle() == "Olay Anı"
    assert (p.minimumWidth(), p.minimumHeight()) == (800, 600)
    assert set(p.nav) == {"ana", "olaylar", "oto_edit", "youtube", "gecmis", "ayarlar"} and p.nav["ana"].isChecked()
    assert set(p.cipler) == {"dinleyici", "tunel", "kick", "mesaj", "kayip", "istatistik", "kesit", "onizleme"}
    for k, c in p.cipler.items():
        assert c._m.strip(), f"çip {k} boş"
    assert p.baslik.text() == "Ana Ekran"
    import yaml
    from conftest import AYAR_KAYNAK
    assert len(p.yay_satir) == len(yaml.safe_load(AYAR_KAYNAK.read_text(encoding="utf-8"))["yayincilar"])


def test_min_boyut_zorlanir(pencere_yap):
    p = pencere_yap((900, 500))
    assert p.width() >= 800 and p.height() >= 600


def test_gezin_hepsi(pencere_yap, qtbot):
    p = pencere_yap()
    o = p.depo.olaylar[0]
    for hedef, kw, baslik in (("olaylar", {}, "Olaylar"), ("ayarlar", {}, "Ayarlar"), ("yayinci", {"ad": "rraenee"}, "Ana Ekran"),
                              ("olay_detay", {"olay": o}, "Olaylar"), ("ana", {}, "Ana Ekran")):
        p.gezin(hedef, **kw); qtbot.wait(200)
        assert p.mevcut == hedef and p.yigin.currentWidget() is p.sayfa(hedef)
        assert p.baslik.text() == baslik, (hedef, p.baslik.text())
    p.gezin("olay_detay", tarih=o.tarih, no=o.no); assert p.mevcut == "olay_detay"


def test_gezin_gecersiz_olay_istisna_atmaz(pencere_yap):
    p = pencere_yap()
    p.gezin("olay_detay", tarih="1999-01-01", no=7)
    assert p.mevcut == "ana"
    p.gezin("yok_boyle_sayfa"); assert p.mevcut == "ana"


def test_kisayollar_ve_geri(pencere_yap, qtbot):
    p = pencere_yap(); p.activateWindow(); p.setFocus(); qtbot.wait(100)
    qtbot.keyClick(p, Qt.Key_2, Qt.ControlModifier); assert p.mevcut == "olaylar"
    qtbot.keyClick(p, Qt.Key_3, Qt.ControlModifier); assert p.mevcut == "oto_edit"
    qtbot.keyClick(p, Qt.Key_4, Qt.ControlModifier); assert p.mevcut == "youtube"
    qtbot.keyClick(p, Qt.Key_5, Qt.ControlModifier); assert p.mevcut == "gecmis"
    qtbot.keyClick(p, Qt.Key_6, Qt.ControlModifier); assert p.mevcut == "ayarlar"
    qtbot.keyClick(p, Qt.Key_1, Qt.ControlModifier); assert p.mevcut == "ana"
    qtbot.keyClick(p, Qt.Key_Left, Qt.AltModifier); assert p.mevcut == "ayarlar"
    qtbot.keyClick(p, Qt.Key_Left, Qt.AltModifier); assert p.mevcut == "gecmis"


def test_geri_yayinci_detaydan(pencere_yap):
    p = pencere_yap(); p.yayinciya_git("rraenee"); assert p.geri.isVisibleTo(p)
    p.geri_git(); assert p.mevcut == "ana"


def test_menu_tiklama(pencere_yap):
    p = pencere_yap()
    p.nav["olaylar"].click(); assert p.mevcut == "olaylar" and p.nav["olaylar"].isChecked()
    p.yay_satir["rraenee"].click(); assert p.mevcut == "yayinci" and p.mevcut_param["ad"] == "rraenee"
