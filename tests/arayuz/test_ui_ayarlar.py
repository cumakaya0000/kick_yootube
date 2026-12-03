"""Ayarlar (F2): 10 bölüm, eşik doğrulama, Kaydet/Vazgeç, kaydedilmemiş uyarısı, yayıncı ekle (sahte doğrulama)."""
import pytest
from PySide6.QtWidgets import QLabel


@pytest.fixture
def ayar(pencere_yap, f2, modal_sahte, qtbot):
    modal_sahte.kur()
    p = pencere_yap(); p.gezin("ayarlar"); s = p.sayfa("ayarlar")
    qtbot.waitUntil(lambda: bool(s.kayitli), timeout=10000); qtbot.wait(300)
    return p, s, qtbot


def _esik(s, ad):
    return s._esik_satirlari[ad][2]


def test_on_bolum(ayar):
    p, s, q = ayar
    assert list(s.nav) == ["yayincilar", "tespit", "kesit", "onizleme", "gorseller", "bildirimler", "indirme", "baslangic", "ag", "tunel",
                         "baglanti", "kick", "sinirlar", "youtube", "gecmis", "kayit", "oto_edit", "hakkinda_b"]       # v3: 6 yeni bölüm + 3 Aralık: Kick, Sınırlar
    assert [b.text().strip() for b in s.nav.values()] == ["Yayıncılar", "Tespit", "Kesit", "Önizleme", "Görseller", "Bildirimler", "İndirme klasörleri", "Başlangıç", "Ağ", "Tünel ayrıntıları",
                                                         "Bağlantı", "Kick", "Sınırlar", "YouTube", "Geçmiş", "Kayıt", "Oto edit", "Hakkında"]
    for slug in s.nav:
        s.git(slug); q.wait(100)
        assert s.nav[slug].isChecked() and s.yigin.currentIndex() == list(s.nav).index(slug)
        assert [l for l in s.yigin.currentWidget().findChildren(QLabel) if l.text()], slug
    p.gezin("ayarlar", bolum="webhook"); assert s._aktif == "tunel"       # eski ad eşlemesi
    s._tunel_t.stop()


def test_degisiklik_kaydet_vazgec(ayar, gercek_kok):
    p, s, q = ayar
    s.git("tespit")
    assert not s.cubuk.isVisibleTo(s) and not s.degisiklik_var()
    k = _esik(s, "esik_kat"); eski = k.deger(); k.sp.setValue(4.5)
    assert s.degisenler() == ["tespit.esik_kat"] and s.cubuk.isVisibleTo(s) and s.b_kaydet.isEnabled()
    s.b_vazgec.click(); q.wait(100)
    assert k.deger() == eski and not s.cubuk.isVisibleTo(s)
    k.sp.setValue(4.5); s.b_kaydet.click()
    q.waitUntil(lambda: not s.cubuk.isVisibleTo(s), timeout=8000)
    cfg = (gercek_kok.root / "config.yaml").read_text(encoding="utf-8")
    assert "esik_kat: 4.5" in cfg, cfg[:400]
    assert "# " in cfg                              # yorumlar korunuyor
    assert gercek_kok.sv.ayarlari_oku().tespit["esik_kat"] == 4.5 and not s.degisiklik_var()


def test_esik_dogrulama_hatasi_gosterilir(ayar, gercek_kok):
    p, s, q = ayar
    s.git("tespit"); s.seg.secildi.emit(1); q.wait(100)          # Gelişmiş
    _esik(s, "taban_dk").sp.setValue(1)                          # taban_min_dk (3) > taban_dk (1): çapraz kural
    assert s.cubuk.isVisibleTo(s)
    onceki = (gercek_kok.root / "config.yaml").read_text(encoding="utf-8")
    s.b_kaydet.click()
    hata_et = s._esik_satirlari["taban_min_dk"][1]
    q.waitUntil(lambda: hata_et.isVisibleTo(s) and "büyük olamaz" in hata_et.text(), timeout=8000)
    assert (gercek_kok.root / "config.yaml").read_text(encoding="utf-8") == onceki, "geçersiz ayar diske yazılmış"
    assert s.cubuk.isVisibleTo(s), "hata sonrası değişiklik çubuğu kapanmamalı"
    # slider/spin aralık dışına çıkamaz: sınır değer kabul edilir, aşan kırpılır
    k = _esik(s, "esik_kat"); k.sp.setValue(9999); assert k.deger() == 50


@pytest.mark.xfail(strict=False, reason="HATA ayarlar.py:_tespit_dogrula -> servis.esikleri_dogrula çapraz kuralı (taban_min_dk>taban_dk) bilmiyor; hata ancak Kaydet'te çıkıyor (canlı doğrulama beklenir)")
def test_canli_capraz_dogrulama(ayar):
    p, s, q = ayar
    s.git("tespit"); s.seg.secildi.emit(1); _esik(s, "taban_dk").sp.setValue(1); q.wait(300)
    assert not s.b_kaydet.isEnabled() or s._esik_satirlari["taban_min_dk"][1].isVisibleTo(s)


def _diyalog_tikla(ad):
    """Modal 'Kaydedilmemiş değişiklikler' diyaloğunu (QDialog.exec) `ad` düğmesine basarak kapatır; asılmayı önler."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QDialog, QPushButton
    gorulen = []

    def bas():
        for d in QApplication.topLevelWidgets():
            if isinstance(d, QDialog) and d.isVisible():
                gorulen.append(" ".join(l.text() for l in d.findChildren(QLabel)))
                for b in d.findChildren(QPushButton):
                    if b.text().strip() == ad:
                        b.click(); return
        QTimer.singleShot(50, bas)
    QTimer.singleShot(50, bas)
    return gorulen


@pytest.mark.parametrize("dugme,kalir,korunur", [("İptal", "ayarlar", True), ("Vazgeç", "ana", False), ("Kaydet", "ana", False)])
def test_kaydedilmemis_degisiklikle_sayfa_degisince_soru(ayar, gercek_kok, dugme, kalir, korunur):
    p, s, q = ayar
    s.git("tespit"); _esik(s, "esik_kat").sp.setValue(5.0)
    assert s.kaydedilmemis()
    gorulen = _diyalog_tikla(dugme)
    p.gezin("ana"); q.wait(200)
    assert gorulen and "Kaydedilmemiş" in gorulen[0], f"soru çıkmadı: {gorulen}"
    if dugme == "Kaydet":
        pass
    else:
        assert p.mevcut == kalir
    if dugme == "Kaydet":   # kayıt bitince hedefe geçilir
        q.waitUntil(lambda: p.mevcut == "ana", timeout=8000)
        assert "esik_kat: 5.0" in (gercek_kok.root / "config.yaml").read_text(encoding="utf-8")
        return
    assert s.kaydedilmemis() == korunur


def test_yayinci_ekle_sahte_dogrulama(ayar, f2, gercek_kok):
    p, s, q = ayar
    s.git("yayincilar")
    s.yay_giris.setText("https://kick.com/YeniKanal"); s.yay_ekle_d.click()
    q.waitUntil(lambda: s.yay_onay.isVisibleTo(s), timeout=8000); s.yay_onay_ekle.click()          # 3 Aralık: önce avatar+ad onayı
    q.waitUntil(lambda: "yenikanal" in gercek_kok.sv.ayarlari_oku().yayincilar, timeout=8000)
    assert f2.cagri("yayinci_dogrula")[0][1][0].lower().endswith("yenikanal")
    q.waitUntil(lambda: "yenikanal" in s._yay_slug, timeout=6000)
    assert s.yay_giris.text() == "" and s.yay_giris.isEnabled() and not s.yay_onay.isVisibleTo(s)
    assert "yenikanal" in (gercek_kok.root / "config.yaml").read_text(encoding="utf-8")


def test_yayinci_bulunamadi_hatasi(ayar, f2, monkeypatch, gercek_kok):
    p, s, q = ayar; sv = gercek_kok.sv
    monkeypatch.setattr(sv, "yayinci_dogrula", lambda ad: sv.YayinciDogrulama(False, ad, hata=f"Kick'te '{ad}' adlı kanal bulunamadı."))
    s.git("yayincilar"); s.yay_giris.setText("yokboyle"); s.yay_ekle_d.click()
    q.waitUntil(lambda: s.yay_hata.isVisibleTo(s) and "bulunamadı" in s.yay_hata.text(), timeout=6000)
    assert "yokboyle" not in sv.ayarlari_oku().yayincilar and s.yay_ekle_d.text() == "Ekle"
    s.yay_giris.clear(); s.yay_ekle_d.click(); assert "yaz" in s.yay_hata.text()


def test_kaydet_hata_verirse_ayarlarda_kalinir(ayar, gercek_kok, monkeypatch):
    p, s, q = ayar; sv = gercek_kok.sv
    def hata(**k): raise sv.AyarHatasi("Deneme hatası")
    monkeypatch.setattr(sv, "ayarlari_kaydet", hata)
    s.git("tespit"); _esik(s, "esik_kat").sp.setValue(5.0)
    gorulen = _diyalog_tikla("Kaydet")
    p.gezin("ana"); q.wait(1500)
    assert gorulen and p.mevcut == "ayarlar" and s.kaydedilmemis()


def _ag_sonuc(s, q, sahte, monkeypatch, gercek_kok):
    monkeypatch.setattr(gercek_kok.sv, "ag_gecidi_algila", lambda: sahte)
    s.git("ag"); s.b_gecit.click()
    q.waitUntil(lambda: "●" in s.gecit_sonuc.text(), timeout=6000)
    return s.gecit_sonuc.text()


def test_ag_gecit_kontrol_metinleri(ayar, gercek_kok, monkeypatch):
    p, s, q = ayar; sv = gercek_kok.sv
    m = _ag_sonuc(s, q, sv.AgGecidi("10.0.0.1", "http://10.0.0.1:1080", True, "otomatik"), monkeypatch, gercek_kok)
    assert "Bulundu: http://10.0.0.1:1080" in m and "erişilebilir" in m
    m = _ag_sonuc(s, q, sv.AgGecidi("10.0.0.1", "http://10.0.0.1:1080", False, "otomatik"), monkeypatch, gercek_kok)
    assert "yanıt vermiyor" in m
    m = _ag_sonuc(s, q, sv.AgGecidi(None, None, False, None), monkeypatch, gercek_kok)
    assert "bulunamadı" in m


def test_proxy_otomatik_degisenlere_girer(ayar):
    p, s, q = ayar
    s.git("ag"); assert not s.degisiklik_var()
    s.an_otomatik.setChecked(not s.an_otomatik.isChecked())
    assert "ag.proxy_otomatik" in s.degisenler() or any("proxy_otomatik" in d for d in s.degisenler()), s.degisenler()
