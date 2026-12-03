"""3 Aralık: Kick hesabı kartı, kurulum denetimi, yayıncı ekle/çıkar onayı, tek sınır anahtarı, Tailscale kartı. Servis tamamen sahte (ağ/tarayıcı/pano yok)."""
import time
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit


def _yazilar(w):
    return " | ".join(l.text() for l in w.findChildren(QLabel) if l.text())


@pytest.fixture
def ks(pencere_yap, f2, modal_sahte, qtbot, monkeypatch, gercek_kok):
    """Sahte Kick servisi + açık Ayarlar sayfası. ks.d: durum sözlükleri, ks.c: çağrı listesi, ks.acilan: tarayıcıda açılan adresler."""
    sv = gercek_kok.sv
    modal_sahte.kur()
    st = SimpleNamespace(
        hesap={"bagli": False, "durum": "bagli_degil", "kullanici": "", "kapsam": "", "baglanti_zamani": None, "redirect_adresi": "http://localhost:8765/kick/geri",
               "kimlik_var": True, "baglaniyor": False, "hata": None, "panel_notu": ""},
        adimlar=[{"ad": "Kick anahtarları", "durum": "tamam", "aciklama": "kayıtlı", "yapilacak": "", "kopyala": "", "baglanti": ""},
                 {"ad": "Kick token", "durum": "tamam", "aciklama": "kabul", "yapilacak": "", "kopyala": "", "baglanti": ""},
                 {"ad": "Webhook adresi", "durum": "eksik", "aciklama": "adres yok", "yapilacak": "Dinleyiciyi başlat.", "kopyala": "https://x.test/kick/webhook", "baglanti": "https://kick.com/settings/developer"}],
        sinir={"acik": False}, ts={"kurulu": False, "calisiyor": False, "giris": "yok", "arka_uc": None, "giris_url": "", "adres": "", "webhook_url": "", "funnel_acik": False,
                                   "secili": False, "saglik": None, "kurulum_baglantisi": "", "kurulum": {"calisiyor": False, "yuzde": 0, "metin": "", "sonuc": None}},
        c=[], acilan=[], pano=[], funnel={"ok": True, "neden": "", "baglanti": ""}, sec={"ok": True, "neden": "", "webhook_url": "https://m.ts.net/kick/webhook", "kick_paneli": "https://kick.com/settings/developer", "not": ""},
        bagla={"ok": True, "url": "https://id.kick.com/x", "neden": ""}, anahtar={"ok": True, "neden": ""}, saglik="alici_var")

    def kay(ad, f):
        def g(*a, **k):
            st.c.append((ad, a)); return f(*a, **k)
        monkeypatch.setattr(sv, ad, g, raising=False)
    kay("kick_hesap_durumu", lambda: dict(st.hesap))
    kay("kick_bagla_baslat", lambda: (st.hesap.update(baglaniyor=True), dict(st.bagla))[1])
    kay("kick_bagla_iptal", lambda: st.hesap.update(baglaniyor=False))
    kay("kick_baglanti_kes", lambda: (st.hesap.update(bagli=False, durum="bagli_degil", kullanici=""), {"ok": True, "iptal_edildi": True})[1])
    kay("kick_kurulum_denetle", lambda disaridan=True: [dict(a) for a in st.adimlar])
    kay("kick_anahtar_kaydet", lambda i, s: dict(st.anahtar))
    kay("sinirlar_oku", lambda: dict(st.sinir))
    kay("sinirlar_ayarla", lambda a: (st.sinir.update(acik=bool(a)), dict(st.sinir))[1])
    kay("tailscale_durumu", lambda disaridan=False: dict(st.ts, saglik=(st.saglik if disaridan else None)))
    kay("tailscale_kur", lambda ilerleme=None: (st.ts.update(kurulu=True, calisiyor=True, giris="gerekli"), {"ok": True, "neden": ""})[1])
    kay("tailscale_giris_baslat", lambda: (st.ts.update(giris="tamam", arka_uc="Running", adres="https://m.ts.net", webhook_url="https://m.ts.net/kick/webhook"), {"ok": True, "url": "https://login.tailscale.com/a/x", "neden": ""})[1])
    kay("tailscale_funnel_ac", lambda: (st.ts.update(funnel_acik=True) if st.funnel["ok"] else None, dict(st.funnel))[1])
    kay("tailscale_sec", lambda: (st.ts.update(secili=True), dict(st.sec))[1])
    from arayuz.ortak import kick_kartlari as KK
    monkeypatch.setattr(KK, "tarayici_ac", lambda u: st.acilan.append(u) or True)
    monkeypatch.setattr(KK, "panoya", lambda m: st.pano.append(m))
    monkeypatch.setattr("arayuz.ekranlar.ayarlar_kick.D.sv", sv, raising=False)
    from arayuz.ortak import sinirlar as SN
    SN.ata(False)
    p = pencere_yap(); p.gezin("ayarlar"); s = p.sayfa("ayarlar")
    qtbot.waitUntil(lambda: bool(s.kayitli), timeout=10000); qtbot.wait(200)
    st.p, st.s, st.q, st.sv = p, s, qtbot, sv
    yield st
    SN.ata(False)


def _boyutlar(w, genis, yuksek):
    w.resize(genis, yuksek)


# ---------------------------------------------------------------- bölümler
def test_yeni_bolumler_var(ks):
    s = ks.s
    assert "kick" in s.nav and "sinirlar" in s.nav
    assert s.nav["kick"].text().strip() == "Kick" and s.nav["sinirlar"].text().strip() == "Sınırlar"


# ---------------------------------------------------------------- Kick hesabı
def test_hesap_bagli_degil_ve_redirect_kopyala(ks):
    s, q = ks.s, ks.q
    s.git("kick")
    q.waitUntil(lambda: "bağlı değil" in _yazilar(s.kick_hesap), timeout=5000)
    t = _yazilar(s.kick_hesap)
    assert "çalışır" in t and s.kick_hesap.b_baglan.text() == "Kick'e bağlan"
    assert s.kick_hesap.redirect.metin() == "http://localhost:8765/kick/geri"
    s.kick_hesap.redirect.dugme.click()
    assert QApplication.clipboard().text() == "http://localhost:8765/kick/geri"       # (KopyalaAlani ortak bileşen: gerçek pano)


def test_hesap_baglan_bekle_iptal_ve_bagli(ks):
    s, q, k = ks.s, ks.q, ks.s.kick_hesap
    s.git("kick"); q.waitUntil(lambda: k.b_baglan.isVisibleTo(k), timeout=5000)
    k.b_baglan.click()
    q.waitUntil(lambda: ks.acilan == ["https://id.kick.com/x"], timeout=5000)           # tarayıcı açıldı
    q.waitUntil(lambda: k.b_iptal.isVisibleTo(k) and "bekleniyor" in k.ad.text(), timeout=5000)
    k.b_iptal.click(); q.waitUntil(lambda: any(c[0] == "kick_bagla_iptal" for c in ks.c), timeout=5000)
    q.waitUntil(lambda: not k.b_iptal.isVisibleTo(k), timeout=5000)
    k.b_baglan.click(); q.waitUntil(lambda: k.b_iptal.isVisibleTo(k), timeout=5000)     # yeniden başlatılabilir
    ks.hesap.update(baglaniyor=False, bagli=True, durum="bagli", kullanici="deneme_hesap")
    q.waitUntil(lambda: k.b_kes.isVisibleTo(k) and k.ad.text() == "deneme_hesap" and "Bağlı" in k.durum.text(), timeout=6000)
    assert not k.b_baglan.isVisibleTo(k)


def test_hesap_hata_sade_turkce(ks):
    s, q, k = ks.s, ks.q, ks.s.kick_hesap
    ks.hesap.update(hata="redirect_uri mismatch")
    s.git("kick"); q.waitUntil(lambda: k.hata.isVisibleTo(k), timeout=5000)
    assert "Redirect URL" in k.hata.text()
    ks.hesap.update(hata=None); ks.bagla.update(ok=False, neden="Önce Kick Client ID ve Secret'ı kaydet.")
    k.yenile(); k.b_baglan.click(); q.waitUntil(lambda: "Client ID" in k.hata.text(), timeout=5000)


def test_hesap_baglantiyi_kes_onayli(ks, modal_sahte):
    s, q, k = ks.s, ks.q, ks.s.kick_hesap
    ks.hesap.update(bagli=True, durum="bagli", kullanici="deneme_hesap")
    s.git("kick"); q.waitUntil(lambda: k.b_kes.isVisibleTo(k), timeout=5000)
    modal_sahte.onay = False; k.b_kes.click(); q.wait(200)
    assert not any(c[0] == "kick_baglanti_kes" for c in ks.c)
    modal_sahte.onay = True; k.b_kes.click()
    q.waitUntil(lambda: any(c[0] == "kick_baglanti_kes" for c in ks.c), timeout=5000)
    q.waitUntil(lambda: k.b_baglan.isVisibleTo(k), timeout=6000)


# ---------------------------------------------------------------- kurulum denetimi
def test_kurulum_adimlari_ve_kopyala_ac(ks):
    s, q, d = ks.s, ks.q, ks.s.kick_denetim
    s.git("kick"); d.b_denetle.click()
    q.waitUntil(lambda: len(d.adimlar) == 3 and d.liste.count() == 3, timeout=5000)
    assert d.b_denetle.text() == "Yeniden denetle" and "1 adım eksik" in d.durum.text()
    t = _yazilar(d)
    assert "Dinleyiciyi başlat." in t
    son = d.liste.itemAt(2).widget()
    assert [b.text() for b in son._eylemler] == ["Kopyala", "Aç"]
    son._eylemler[0].click(); assert ks.pano[-1] == "https://x.test/kick/webhook"
    son._eylemler[1].click(); assert ks.acilan[-1] == "https://kick.com/settings/developer"
    assert not d.anahtar_kutu.isVisibleTo(d) and d.b_degistir.isVisibleTo(d)


def test_kurulum_anahtar_girme_gizli_ve_kaydet(ks):
    s, q, d = ks.s, ks.q, ks.s.kick_denetim
    ks.adimlar[0].update(durum="eksik", aciklama="Client ID / Secret yok.")
    ks.adimlar[1].update(durum="eksik")
    s.git("kick"); d.b_denetle.click()
    q.waitUntil(lambda: d.anahtar_kutu.isVisibleTo(d), timeout=5000)
    assert d.sec.echoMode() == QLineEdit.Password and not d.b_kaydet.isEnabled()
    d.cid.setText("abcdefghij"); d.sec.setText("gizli123456")
    ks.anahtar.update(ok=False, neden="Kick bu anahtarı kabul etmedi.")
    d.b_kaydet.click(); q.waitUntil(lambda: d.anahtar_hata.isVisibleTo(d), timeout=5000)
    assert "yeniden yapıştır" in d.anahtar_hata.text() and d.cid.text() == "abcdefghij"
    ks.anahtar.update(ok=True); ks.adimlar[0].update(durum="tamam"); ks.adimlar[1].update(durum="tamam")
    d.b_kaydet.click()
    q.waitUntil(lambda: d.cid.text() == "" and d.anahtar_tamam, timeout=6000)
    assert ("kick_anahtar_kaydet", ("abcdefghij", "gizli123456")) in ks.c
    assert "gizli123456" not in _yazilar(ks.s)


# ---------------------------------------------------------------- yayıncılar
def test_yayinci_ekle_onay_karti_ve_cikar(ks, f2, gercek_kok):
    s, q = ks.s, ks.q
    s.git("yayincilar")
    s.yay_giris.setText("https://kick.com/YeniKanal"); s.yay_ekle_d.click()
    q.waitUntil(lambda: s.yay_onay.isVisibleTo(s), timeout=6000)
    assert "Yenikanal" in s.yay_onay_ad.text() or "yenikanal" in s.yay_onay_ad.text().lower()
    assert "yenikanal" not in gercek_kok.sv.ayarlari_oku().yayincilar            # onaylanmadan eklenmez
    s.yay_onay_vazgec.click(); assert not s.yay_onay.isVisibleTo(s) and s.yay_giris.isEnabled()
    s.yay_ekle_d.click(); q.waitUntil(lambda: s.yay_onay.isVisibleTo(s), timeout=6000)
    s.yay_onay_ekle.click()
    q.waitUntil(lambda: "yenikanal" in s._yay_slug, timeout=8000)
    assert not s.yay_onay.isVisibleTo(s) and "yeniden başlat" not in s.yay_kart.findChildren(QLabel)[1].text().lower()
    s._yayinci_cikar("yenikanal")                                                  # onay modal_sahte: evet
    q.waitUntil(lambda: "yenikanal" not in s._yay_slug, timeout=8000)


# ---------------------------------------------------------------- sınırlar
def test_sinir_anahtari_alanlari_pasif_ve_metinler(ks):
    s, q = ks.s, ks.q
    from arayuz.ortak import sinirlar as SN
    s.git("sinirlar"); q.waitUntil(lambda: not s.sn_anahtar.isChecked() and "KAPALI" in s.sn_durum.text(), timeout=5000)
    assert not s.k_saat.isEnabled() and not s.gc_mb.isEnabled() and not s.gc_kisi.isEnabled() and not s.an_onz_sinir.isEnabled()
    s.git("kesit"); assert s.k_saat_sinirsiz.isVisibleTo(s) and "Sınırsız" in s.k_saat_sinirsiz.text()
    assert SN.saat_metni(10, 20) == "Bu saat 10 indirme"
    s.git("sinirlar"); s.sn_anahtar.setChecked(True)
    q.waitUntil(lambda: ks.sinir["acik"] and s.k_saat.isEnabled(), timeout=5000)
    assert s.gc_mb.isEnabled() and not s.k_saat_sinirsiz.isVisibleTo(s) and SN.saat_metni(10, 20) == "Bu saat 10/20 indirme"
    s.sn_anahtar.setChecked(False)
    q.waitUntil(lambda: not ks.sinir["acik"] and not s.k_saat.isEnabled(), timeout=5000)


def test_sinir_kapaliyken_onizleme_cipi_sinir_yazmaz(ks):
    p, q = ks.p, ks.q
    p._onz_ayar.update({"kapali": False, "gunluk_sinir_mb": 500}); p._onz_kul = {"bugun_mb": 480.0, "sinir_mb": 500, "doldu": True}
    p._onizleme_cipi_yaz(False)
    c = p.cipler["onizleme"]
    assert "sınır doldu" not in c.toolTip().lower().split("günlük")[0] and "kapalı (Ayarlar → Sınırlar)" in c.toolTip()


# ---------------------------------------------------------------- Tailscale
def test_tailscale_adimlari_uctan_uca(ks):
    s, q = ks.s, ks.q
    t = s.ts_kart
    s.git("baglanti"); q.waitUntil(lambda: t.satirlar[0].eylem(0) is not None and t.satirlar[0].eylem(0).text() == "İndir ve kur", timeout=5000)
    assert t.satirlar[1].property("durum") == "eksik" and not t.sonuc_kutu.isVisibleTo(t)
    assert "Cloudflare posta kutusu" in _yazilar(t)                                   # yedek görünür
    t.satirlar[0].eylem(0).click()
    q.waitUntil(lambda: t.satirlar[0].property("durum") == "tamam", timeout=8000)
    q.waitUntil(lambda: t.satirlar[1].eylem(0) is not None and t.satirlar[1].eylem(0).text() == "Giriş yap", timeout=6000)
    t.satirlar[1].eylem(0).click()
    q.waitUntil(lambda: ks.acilan[-1:] == ["https://login.tailscale.com/a/x"], timeout=5000)
    q.waitUntil(lambda: t.satirlar[1].property("durum") == "tamam", timeout=8000)
    # funnel: izin yok -> onay sayfası açılır, izin gelince kalan adımlar KENDİLİĞİNDEN ilerler
    ks.funnel.update(ok=False, neden="İzin gerekiyor.", baglanti="https://login.tailscale.com/f/funnel", izin_gerekli=True)
    q.waitUntil(lambda: t.satirlar[2].eylem(0) is not None, timeout=6000); t.satirlar[2].eylem(0).click()
    q.waitUntil(lambda: t.satirlar[2].property("durum") == "bekliyor" and ks.acilan[-1] == "https://login.tailscale.com/f/funnel", timeout=6000)
    q.waitUntil(lambda: [b.text() for b in t.satirlar[2]._eylemler] == ["Yeniden dene", "İzin sayfasını aç", "Bağlantıyı kopyala"], timeout=6000)
    d0 = t.satirlar[2].eylem(0); t.yenile(); q.wait(400); assert t.satirlar[2].eylem(0) is d0      # yenileme düğmeyi yeniden yaratmaz
    n = ks.acilan.count("https://login.tailscale.com/f/funnel")
    ks.ts.update(funnel_izni=True); ks.funnel.update(ok=True, baglanti="")                           # kullanıcı sayfada onayladı
    q.waitUntil(lambda: t.satirlar[2].property("durum") == "tamam", timeout=12000)
    q.waitUntil(lambda: t.satirlar[3].property("durum") == "tamam" or t.satirlar[4].property("durum") == "tamam", timeout=12000)
    assert ks.acilan.count("https://login.tailscale.com/f/funnel") == n                              # sayfa tekrar tekrar açılmaz
    q.waitUntil(lambda: ks.pano[-1:] == ["https://m.ts.net/kick/webhook"], timeout=6000)    # yeni adres panoda
    assert ks.acilan[-1] == "https://kick.com/settings/developer"                         # Kick paneli açıldı
    q.waitUntil(lambda: t.sonuc_kutu.isVisibleTo(t) and "bekleniyor" in t.ilk_et.text(), timeout=6000)
    ks.adimlar.append({"ad": "Son webhook", "durum": "tamam", "aciklama": "geldi", "yapilacak": "", "kopyala": "", "baglanti": ""})
    t._ilk_mesaj_yokla()
    q.waitUntil(lambda: "geldi ✓" in t.ilk_et.text(), timeout=6000)


def test_tailscale_windows_kurucu_ve_kota_kisayolu(ks, monkeypatch):
    s, q = ks.s, ks.q; t = s.ts_kart
    ks.ts.update(kurulum_baglantisi="https://tailscale.com/download/windows")
    monkeypatch.setattr(s, "_kick_kota_var", lambda: True); t._kota_al = lambda: True
    s.git("baglanti"); q.waitUntil(lambda: t.satirlar[0].eylem(0) is not None and t.satirlar[0].eylem(0).text() == "Kurucuyu aç", timeout=5000)
    t.satirlar[0].eylem(0).click(); assert ks.acilan[-1] == "https://tailscale.com/download/windows"
    q.waitUntil(lambda: t.kota_kutu.isVisibleTo(t), timeout=5000)
    assert "Sınırsız bağlantıya geç" in t.b_kota.text()
    t.b_kota.click()                                                                  # kısayol hata vermez, kartı gösterir


# ---------------------------------------------------------------- duyarlı + kesilme
@pytest.mark.parametrize("boyut", [(1280, 720), (1024, 640), (800, 600)])
def test_bolumler_duyarli(ks, boyut):
    p, s, q = ks.p, ks.s, ks.q
    p.resize(*boyut); q.wait(200)
    ks.hesap.update(bagli=True, durum="bagli", kullanici="cok_uzun_bir_kullanici_adi_deneme")
    for slug in ("kick", "sinirlar", "baglanti"):
        s.git(slug); q.wait(250)
        if slug == "kick":
            s.kick_denetim.denetle(); q.waitUntil(lambda: len(s.kick_denetim.adimlar) == 3, timeout=5000)
        sayfa = s.yigin.currentWidget()
        for b in sayfa.findChildren(__import__("PySide6.QtWidgets", fromlist=["QPushButton"]).QPushButton):
            if b.isVisibleTo(sayfa) and b.text():
                assert b.width() >= b.fontMetrics().horizontalAdvance(b.text()), (slug, b.text(), b.width())


def test_eski_okuma_sinir_anahtarini_geri_cevirmez():
    from arayuz.ortak import sinirlar as SN
    SN.ata(False)
    s = SN.surum(); SN.yazildi(); SN.ata(True)
    SN.okundu(False, s); assert SN.acik()                 # yazmadan önce başlamış okuma
    SN.okundu(False, SN.surum()); assert not SN.acik()    # güncel okuma
