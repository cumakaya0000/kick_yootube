"""6: durum (sahte) değişince arayüz yoklamada güncellenir: kapalı/açılıyor/çalışıyor/hata + tünel adresi bandı."""
import time

import pytest

from PySide6.QtWidgets import QLabel


def _gecici_adres(sv, monkeypatch, saglayici="ngrok"):
    """Gerçek veri kopyası posta (sabit adres) olduğundan, "adres değişti" sınanırken sağlayıcı posta dışına çevrilir (posta: bant hiç çıkmaz)."""
    monkeypatch.setattr(sv, "baglanti_durumu", lambda *a, **k: {"saglayici": saglayici, "sabit_mi": saglayici in ("posta", "ngrok"), "adres": "https://x.trycloudflare.com/kick/webhook",
                                                            "tunel_acik": True, "abonelik_ok": True, "uyari_turu": None, "panelde_guncelle": None}, raising=False)


@pytest.fixture
def durumlu(pencere_yap, gercek_kok, qtbot, monkeypatch):
    sv = gercek_kok.sv
    _gecici_adres(sv, monkeypatch)
    kutu = {"d": sv.durum_oku()}
    monkeypatch.setattr(sv, "durum_oku", lambda *a, **k: kutu["d"])
    p = pencere_yap()

    def ayarla(**kw):
        kutu["d"] = _durum(sv, **kw)
        p.depo.t_durum.timeout.emit()          # 2,5 sn'lik yoklamayı beklemeden tetikle (ama gerçek yoklama yolundan)
    return p, ayarla, qtbot


def _durum(sv, durum="kapali", adres_degisti=False, tunel="calisiyor", hata=None, adim=None):
    t = time.time()
    return sv.DinleyiciDurumu(
        calisiyor=durum != "kapali", yanit_veriyor=True, durum=durum, mesaj="", pid=1 if durum != "kapali" else None,
        adim=adim, baslangic_zamani=t - 120 if durum == "calisiyor" else None, hata_mesaji=hata,
        yeniden_deneme_sn=30 if hata else None,
        tunel=sv.TunelDurumu(True, tunel, "", acik=tunel == "calisiyor", son_saglik=sv.SaglikTesti(t, True)),
        adres=sv.AdresDurumu("https://x.trycloudflare.com/kick/webhook", "https://eski.trycloudflare.com/kick/webhook" if adres_degisti else "https://x.trycloudflare.com/kick/webhook",
                             adres_degisti, True, onay_zamani=t - 600, adres_degisti_zamani=t if adres_degisti else None),
        yayincilar=[sv.YayinciDurumu(ad=a) for a in ("elraenn", "rraenee")])


def _bekle(qtbot, fn, sn=6):
    qtbot.waitUntil(fn, timeout=sn * 1000)


def test_durum_dongusu_cip_ve_serit(durumlu):
    p, ayarla, qtbot = durumlu; ana = p.sayfa("ana"); c = p.cipler["dinleyici"]
    assert c._m == "Kapali".replace("a", "ı", 1) or c._m == "Kapalı"
    for durum, cip, serit, kw in (("aciliyor", "Açılıyor", "AÇILIYOR", {"adim": "abonelik"}), ("calisiyor", "Dinliyor", "DİNLİYOR", {}),
                                  ("hata", "Hata", "HATA", {"hata": "Kick abonelik hatası"}), ("kapali", "Kapalı", "DİNLENMİYOR", {})):
        ayarla(durum=durum, **kw)
        _bekle(qtbot, lambda: p.depo.durum.durum == durum)
        _bekle(qtbot, lambda: c._m.startswith(cip) and ana.durum_et.text() == serit, 4)
        assert p.alt_a.text() != ""
    ayarla(durum="hata", hata="Kick abonelik hatası"); _bekle(qtbot, lambda: p.depo.durum.durum == "hata")
    _bekle(qtbot, lambda: "Kick abonelik hatası" in ana.alt_et.text() and ana.alt_kutu.isVisibleTo(ana), 4)
    assert "30 sn" in ana.alt_et.text()


def test_cip_etiketleri_genis_pencerede(pencere_yap, gercek_kok, qtbot, monkeypatch):
    """1920 genişlikte (dar değil) çipler tam etiket gösterir; 1280'de 'istatistik' çipi (Bugün … mesaj) devreye girer ya da "⋯" menüsüne taşınır."""
    sv = gercek_kok.sv; monkeypatch.setattr(sv, "durum_oku", lambda *a, **k: _durum(sv, "kapali"))
    p = pencere_yap((1920, 1080)); C = p.cipler
    assert C["dinleyici"]._m == "Kapalı" and C["kick"]._m == "Kick · Dinlenmiyor"
    assert C["mesaj"]._m.startswith("Bugün ") and C["mesaj"]._m.endswith(" mesaj") and C["kayip"]._m.startswith("Kayıp mesaj ")
    assert C["mesaj"].isVisibleTo(p) and C["kayip"].isVisibleTo(p) and not C["istatistik"].isVisibleTo(p)
    p.resize(1280, 800); qtbot.wait(1200)
    # v3.8: dar pencerede İstatistik çipi sığmazsa "⋯" menüsüne girer (menüde tam metinle); sığarsa çip olarak kalır
    assert C["istatistik"]._m.startswith("Bugün ") and not C["kayip"].isVisibleTo(p) and not C["mesaj"].isVisibleTo(p)
    assert C["istatistik"].isVisibleTo(p) or p.daha.isVisibleTo(p)


def test_acilis_adimlari_gorunur(durumlu):
    p, ayarla, qtbot = durumlu; ana = p.sayfa("ana")
    ayarla(durum="aciliyor", adim="abonelik"); _bekle(qtbot, lambda: p.depo.durum.durum == "aciliyor")
    _bekle(qtbot, lambda: "Kick aboneliği" in ana.alt_et.text(), 4)
    assert "✓ Tünel" in ana.alt_et.text() and "◔ Kick aboneliği" in ana.alt_et.text()


def test_dinleyici_dugmesi_servis_cagirir(durumlu, servis_sahte):
    p, ayarla, qtbot = durumlu
    p.dinleme_degistir(); qtbot.wait(500)
    assert ("baslat", ()) in servis_sahte.cagrilar or any(a == "baslat" for a, _ in servis_sahte.cagrilar), servis_sahte.cagrilar


def test_tunel_adresi_degisince_bant_ve_cip(durumlu):
    p, ayarla, qtbot = durumlu; ana = p.sayfa("ana")
    assert not p.bant.isVisible() if hasattr(p, "bant") else True
    ayarla(durum="calisiyor", adres_degisti=True); _bekle(qtbot, lambda: p.depo.durum.adres.degisti)
    _bekle(qtbot, lambda: p.cipler["tunel"]._ton == "uyari" and "adres" in p.cipler["tunel"].toolTip().lower(), 4)
    assert hasattr(p, "bant"), "uyarı bandı (bant.py) pencereye eklenmemiş"
    _bekle(qtbot, lambda: p.bant.isVisible(), 4)
    yazilar = " ".join(l.text() for l in p.bant.findChildren(QLabel))
    assert "adres" in yazilar.lower(), yazilar
    assert not any(b.text().lower() in ("kapat", "x", "×") for b in p.bant.findChildren(__import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton)), "bant kapatılamaz olmalı"
    assert "Adres değişti" in " ".join(l.text() for l in ana.findChildren(QLabel) if l.isVisibleTo(ana))
    ayarla(durum="calisiyor", adres_degisti=False); _bekle(qtbot, lambda: not p.depo.durum.adres.degisti)
    _bekle(qtbot, lambda: p.cipler["tunel"]._ton == "canli", 4)


def test_tunel_hata_ve_kapali(durumlu):
    p, ayarla, qtbot = durumlu
    ayarla(durum="calisiyor", tunel="hata"); _bekle(qtbot, lambda: p.depo.durum.tunel.durum == "hata")
    _bekle(qtbot, lambda: p.cipler["tunel"]._ton == "hata", 4)
    ayarla(durum="calisiyor", tunel="kapali"); _bekle(qtbot, lambda: p.depo.durum.tunel.durum == "kapali")
    # v3.8: kapalı bağlantı bordo (hata tonu) + "✕ Bağlantı · kapalı"; çalışırken Kick mesajı gelmez
    _bekle(qtbot, lambda: p.cipler["tunel"]._ton == "hata" and p.cipler["tunel"]._m.endswith("kapalı"), 4)


def test_baglanti_sorunu_toast(durumlu, gercek_kok, monkeypatch):
    p, ayarla, qtbot = durumlu
    def patla(*a, **k): raise RuntimeError("disk okunamadı")
    monkeypatch.setattr(gercek_kok.sv, "durum_oku", patla)
    gorulen = []; p.depo.baglanti_sorunu.connect(gorulen.append)
    p.depo.t_durum.timeout.emit(); _bekle(qtbot, lambda: bool(gorulen), 4)
    assert gorulen[0]       # Türkçe mesaj gösterildi, uygulama çökmedi


def test_cloudflare_gunluk_sinir_bant_ve_cip(durumlu, gercek_kok):
    """Cloudflare günlük ücretsiz sınırı dolunca: çip + kapatılamaz bant servisin mesajını gösterir, 'Kick adresini güncelle' DEMEZ."""
    p, ayarla, qtbot = durumlu; sv = gercek_kok.sv
    msg = "Cloudflare'in günlük ücretsiz sınırı doldu, chat gelmiyor. 03:00'de kendiliğinden devam eder."
    d = _durum(sv, "hata", adres_degisti=True, tunel="hata", hata="x")
    d.tunel.hata_mesaji = msg; d.tunel.mesaj = msg
    from PySide6.QtWidgets import QPushButton
    p.depo.durum = d; p.bant.guncelle(d); p._cipleri_yaz(zorla=True); qtbot.wait(100)
    assert msg in p.cipler["tunel"].toolTip() and "günlük sınır" in p.cipler["tunel"]._m and p.cipler["tunel"]._ton == "hata"
    yazilar = " ".join(l.text() for l in p.bant.findChildren(QLabel) if l.isVisibleTo(p.bant))
    assert msg in yazilar and "Kick" not in yazilar.replace("Kick'in", ""), yazilar
    assert not any("güncelledim" in b.text().lower() or "kick panelini" in b.text().lower() for b in p.bant.findChildren(QPushButton))
    assert not any(b.text().lower() in ("kapat", "x", "×") for b in p.bant.findChildren(QPushButton)), "bant kapatılamaz olmalı"


def test_kirmizi_bant_800x600_ust_katmanda_tasmaz(pencere_yap, gercek_kok, qtbot, monkeypatch):
    """Adres değişti uyarısı artık yerleşime girmeyen üst katmanda: 800x600'de pencerenin içinde kalır, üst çubuğu örtmez, kapatılamaz (yalnız küçültülür)."""
    sv = gercek_kok.sv; _gecici_adres(sv, monkeypatch); monkeypatch.setattr(sv, "durum_oku", lambda *a, **k: _durum(sv, "calisiyor", adres_degisti=True))
    p = pencere_yap((800, 600)); qtbot.waitUntil(lambda: p.bant.isVisible(), timeout=5000); qtbot.wait(300)
    k = p.ust_katman; g = k.geometry()
    assert p.rect().contains(g), (g, p.rect())
    assert g.top() >= p.cipler["dinleyici"].mapTo(p, p.cipler["dinleyici"].rect().bottomLeft()).y(), "üst çubuk düğmeleri örtülmemeli"
    from PySide6.QtWidgets import QPushButton
    assert not any(b.text().lower() in ("kapat", "x", "×") for b in p.bant.findChildren(QPushButton))
