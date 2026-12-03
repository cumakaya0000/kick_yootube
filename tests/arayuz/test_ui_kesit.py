"""Kesit arayüzü (F2/F3): Ayarlar→Kesit alanları + doğrulama, önerilen başlangıç payı, Oynatıcı "Asıl an burada", Olay Detay pencere
bilgisi, servis adı eksikliği, KuyrukKarti duman testi. Servis tarafı sahte; gerçek output/ ve dinleyiciye dokunulmaz."""
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QLabel

VARSAYILAN = dict(on_pay_sn=25, son_pay_sn=5, min_sure_sn=20, max_sure_sn=45, genis_on_sn=60, genis_son_sn=30, isaret_esigi=20)


def _metinler(w):
    return " ".join(l.text() for l in w.findChildren(QLabel) if l.text())


# ---------------------------------------------------------------- Ayarlar -> Kesit
@pytest.fixture
def kesit_ayar(gercek_kok, pencere_yap, f2, modal_sahte, qtbot, monkeypatch):
    modal_sahte.kur()
    # Geçici kökteki config kopyası kullanıcının elle ayarladığı değerleri taşıyabilir (ör. 24 sn pay): testler KARARLI varsayılanları bekler
    import re
    cfg = gercek_kok.root / "config.yaml"; t = cfg.read_text(encoding="utf-8")
    for ad, v in (("on_pay_sn", 25), ("son_pay_sn", 5), ("min_sure_sn", 20), ("max_sure_sn", 45), ("genis_on_sn", 60), ("genis_son_sn", 30), ("isaret_esigi", 20)):
        t = re.sub(rf"(?m)^(\s+{ad}:)\s*\S+", rf"\g<1> {v}", t)
    cfg.write_text(t, encoding="utf-8")
    from arayuz import kesit_depo as KD
    veri = {"on": {"isaret_sayisi": 12, "esik": 20, "onerilen_sn": None, "medyan_fark_sn": None}}
    monkeypatch.setattr(KD, "onerilen_on_pay", lambda y: dict(veri["on"]))
    p = pencere_yap(); p.gezin("ayarlar"); s = p.sayfa("ayarlar")
    qtbot.waitUntil(lambda: bool(s.kayitli), timeout=10000); qtbot.wait(300)
    s.git("kesit"); qtbot.wait(300)
    return SimpleNamespace(p=p, s=s, q=qtbot, KD=KD, veri=veri)


def test_kesit_varsayilan_alanlar(kesit_ayar):
    s = kesit_ayar.s
    assert s.k_onpay.deger() == 25 and s.k_sonpay.deger() == 5
    assert s.k_sure.deger() == (20, 45) and s.k_genis.deger() == (60, 30)
    assert s.k_esik.deger() == 20
    assert not s.degisiklik_var()
    assert s.nav["kesit"].isChecked()


def test_en_cok_kucuk_hata_ve_kaydet_pasif(kesit_ayar):
    s, q = kesit_ayar.s, kesit_ayar.q
    s.k_sure.ata((40, 30)); q.wait(100)
    assert s.degisiklik_var()
    h = s._kesit_hata_et["sure"]
    assert h.isVisibleTo(s) and h.text(), "en çok < en az için satır içi hata yok"
    assert not s.b_kaydet.isEnabled(), "geçersiz kesit ayarıyla Kaydet pasif olmalı"
    s.k_sure.ata((20, 45)); q.wait(100)
    assert not h.isVisibleTo(s) and not s.degisiklik_var()


def test_gecerli_kesit_ayari_kaydedilir(kesit_ayar, gercek_kok):
    s, q = kesit_ayar.s, kesit_ayar.q
    s.k_onpay.ata(33); s.k_esik.ata(30); q.wait(100)
    assert s.b_kaydet.isEnabled()
    s.b_kaydet.click(); q.waitUntil(lambda: not s.cubuk.isVisibleTo(s), timeout=8000)
    a = kesit_ayar.KD.kesit_ayarlari()
    assert a["on_pay_sn"] == 33 and a["isaret_esigi"] == 30, a
    assert "on_pay_sn: 33" in (gercek_kok.root / "config.yaml").read_text(encoding="utf-8")


def test_eski_ad_yeni_alana_cevrilir(gercek_kok, monkeypatch):
    from arayuz import kesit_depo as KD
    from olayani import servis as sv
    monkeypatch.setattr(KD.sv, "kesit_ayarlari_oku", lambda: {"kesit_once_sn": 40, "genis_once_sn": 70, "genis_sonra_sn": 35}, raising=False)
    a = KD.kesit_ayarlari()
    assert (a["on_pay_sn"], a["genis_on_sn"], a["genis_son_sn"]) == (40, 70, 35), a
    # yeni ad varsa eskisini ezmez
    monkeypatch.setattr(KD.sv, "kesit_ayarlari_oku", lambda: {"kesit_once_sn": 40, "on_pay_sn": 28}, raising=False)
    assert KD.kesit_ayarlari()["on_pay_sn"] == 28


def test_eski_ad_arayuzde_gorunur(pencere_yap, f2, modal_sahte, qtbot, monkeypatch):
    modal_sahte.kur()
    from arayuz import kesit_depo as KD
    monkeypatch.setattr(KD.sv, "kesit_ayarlari_oku", lambda: {"kesit_once_sn": 41, "genis_once_sn": 71, "genis_sonra_sn": 36}, raising=False)
    p = pencere_yap(); p.gezin("ayarlar"); s = p.sayfa("ayarlar")
    qtbot.waitUntil(lambda: bool(s.kayitli), timeout=10000); qtbot.wait(300)
    assert s.k_onpay.deger() == 41 and s.k_genis.deger() == (71, 36)
    assert not s.degisiklik_var()


def test_onerilen_esik_alti_metni(kesit_ayar):
    s, q = kesit_ayar.s, kesit_ayar.q
    slug = next(iter(s._oner_satir))
    q.waitUntil(lambda: "işaret" in s._oner_satir[slug][0].text(), timeout=6000)
    yazi, b = s._oner_satir[slug]
    assert yazi.text() == "12 / 20 işaret — öneri için 8 işaret daha"
    assert not b.isVisibleTo(s)


def test_onerilen_esik_ustu_ve_uygula_kalici_degil(kesit_ayar, gercek_kok):
    s, q, KD = kesit_ayar.s, kesit_ayar.q, kesit_ayar.KD
    kesit_ayar.veri["on"] = {"isaret_sayisi": 25, "esik": 20, "onerilen_sn": 31, "medyan_fark_sn": 31.0}
    s._oneri_yukle()
    slug = next(iter(s._oner_satir))
    q.waitUntil(lambda: s._oner_satir[slug][0].text().startswith("Önerilen"), timeout=6000)
    yazi, b = s._oner_satir[slug]
    assert yazi.text() == "Önerilen: 31 sn (şu an 25)" and b.isVisibleTo(s)
    onceki = (gercek_kok.root / "config.yaml").read_text(encoding="utf-8")
    b.click(); q.wait(100)
    assert s.k_onpay.deger() == 31
    assert s.degisiklik_var() and s.degisenler() == ["kesit.on_pay_sn"], "Uygula yalnız alanı doldurmalı"
    assert (gercek_kok.root / "config.yaml").read_text(encoding="utf-8") == onceki, "Uygula Kaydet'ten önce diske yazdı"
    assert KD.kesit_ayarlari()["on_pay_sn"] == 25
    assert not b.isVisibleTo(s)               # öneri = şu an → düğme gizlenir


def test_servis_adlari_eksik_cokmez(gercek_kok, monkeypatch):
    from arayuz import kesit_depo as KD
    for ad in ("an_isaretle", "an_isareti_sil", "an_isaretleri", "onerilen_on_pay"):
        monkeypatch.delattr(KD.sv, ad, raising=False)
    assert KD.isaret_destegi() is False
    with pytest.raises(Exception, match="henüz hazır değil"):
        KD.an_isaretle(SimpleNamespace(olay_id="x"), "kesit", 3.0)
    with pytest.raises(Exception, match="henüz hazır değil"):
        KD.an_isareti_sil(SimpleNamespace(olay_id="x"))
    assert KD.an_isareti(SimpleNamespace(olay_id="x")) is None
    d = KD.onerilen_on_pay("rraenee")
    assert d["isaret_sayisi"] == 0 and d["onerilen_sn"] is None


# ---------------------------------------------------------------- Oynatıcı
@pytest.fixture
def oynatici(qtbot, gercek_kok):
    from arayuz.ortak import tema
    from arayuz.ortak.oynatici import Oynatici
    from arayuz.kesit_depo import KesitDurumu
    from PySide6.QtWidgets import QApplication
    tema.font_kur(QApplication.instance()); QApplication.instance().setStyleSheet(tema.qss())
    o = Oynatici(); qtbot.addWidget(o); o.resize(700, 600); o.show()
    poz = {"ms": 21000}
    o.oynat = SimpleNamespace(duration=lambda: 30000, position=lambda: poz["ms"], stop=lambda: None, pause=lambda: None, setSource=lambda *a: None)
    o.d = KesitDurumu(tarih="2026-11-23", no=5)
    o._yol = "/x/kesit.mp4"
    return SimpleNamespace(o=o, poz=poz)


def test_an_dugmesi_sadece_kesit_genis_ve_yuklu_videoda(oynatici):
    o = oynatici.o
    for sekme, beklenen in (("kesit", True), ("genis", True), ("tepki", False), ("taslak", False)):
        o.sekme = sekme; o._an_dugme_durumu()
        assert o.b_an.isEnabled() is beklenen, sekme
    o.sekme = "kesit"
    o.oynat.duration = lambda: 0; o._an_dugme_durumu(); assert not o.b_an.isEnabled(), "video yüklenmemişken açık"
    o.oynat.duration = lambda: 30000; o._yol = ""; o._an_dugme_durumu(); assert not o.b_an.isEnabled()
    o._yol = "/x/kesit.mp4"; o._klip = "/x/klip.mp4"; o._an_dugme_durumu(); assert not o.b_an.isEnabled(), "izleyici klibi oynarken açık"


@pytest.mark.parametrize("sekme,dosya", [("kesit", "kesit"), ("genis", "kesit_genis")])
def test_an_istek_sinyali_konum_ve_dosya(oynatici, qtbot, sekme, dosya):
    o = oynatici.o; o.sekme = sekme; o._an_dugme_durumu()
    oynatici.poz["ms"] = 21345
    with qtbot.waitSignal(o.an_istek, timeout=2000) as sg:
        o.b_an.click()
    assert sg.args == [dosya, 21.34] or (sg.args[0] == dosya and abs(sg.args[1] - 21.345) < 0.01), sg.args


def test_an_onay_metni_cubuk_ve_geri_al(oynatici, qtbot):
    o = oynatici.o; o.sekme = "kesit"
    o.an_ata("kesit", 21.0, yeni=True)
    assert o.an_seridi.isVisibleTo(o)
    assert o.an_et.tam if hasattr(o.an_et, "tam") else True
    metin = getattr(o.an_et, "tam_metin", None) or o.an_et.text()
    assert "İşaretlendi: 0:21 — sıçramadan 4 sn önce" in metin, metin
    assert o.cubuk.an_sn == 21.0
    with qtbot.waitSignal(o.an_geri_istek, timeout=2000):
        o.an_geri.click()
    o.an_temizle()
    assert not o.an_seridi.isVisibleTo(o) and o.cubuk.an_sn == 0


def test_kayitli_isaret_asil_an_metni_ve_diger_sekme(oynatici):
    o = oynatici.o; o.sekme = "genis"
    o.an_ata("kesit", 21.0)
    assert o._an_yaz and o.cubuk.an_sn == 0, "kesit işareti Geniş sekmesinin çubuğuna çizilmemeli"
    metin = getattr(o.an_et, "tam_metin", None) or o.an_et.text()
    assert metin.startswith("Asıl an: 0:21") and "(Kesitte)" in metin, metin


def test_zaman_cubugu_an_cizimi(qtbot):
    from arayuz.ortak.oynatici import ZamanCubugu
    c = ZamanCubugu(); qtbot.addWidget(c); c.resize(400, 24); c.show()
    c.ata(30000, 0); c.isaret_ata(25, 0, an_sn=21)
    assert c.an_sn == 21.0 and ("an", 21.0) in c._isaretler()
    c.grab()          # çizim çökmesin
    c.isaret_ata(25, 0, an_sn=0)
    assert all(t != "an" for t, _ in c._isaretler())
    c.isaret_ata(25, 0, an_sn=99)          # süreden büyük: çizilmez
    assert all(t != "an" for t, _ in c._isaretler())


def test_oynatici_pencere_bilgisi(oynatici):
    from arayuz.kesit_depo import KesitDurumu
    o = oynatici.o
    gizli = lambda: not o.pencere_bilgi.isVisibleTo(o)
    o.d = KesitDurumu(); o._pencere_bilgisi_yaz(); assert gizli()
    o.d = KesitDurumu(pencere_sonuc={"bitis_nedeni": "tepki", "tepki_an_sn": 25, "kesit_bitis_sn": 30, "kesit_baslangic_sn": -25})
    o._pencere_bilgisi_yaz()
    assert not gizli()
    m = getattr(o.pencere_bilgi, "tam_metin", None) or o.pencere_bilgi.text()
    assert m.startswith("Bitiş: tepki + 5 sn") and "25 sn önce başlar" in m and "30 sn sonra biter" in m, m
    o.d = KesitDurumu(pencere_sonuc={"bitis_nedeni": "max_sure"}); o._pencere_bilgisi_yaz()
    assert "en çok süreye kısaltıldı" in (getattr(o.pencere_bilgi, "tam_metin", None) or o.pencere_bilgi.text())
    o.d = KesitDurumu(); o._pencere_bilgisi_yaz(); assert gizli()


# ---------------------------------------------------------------- Olay Detay: işaret akışı + servis eksik
@pytest.fixture
def detay_kesitli(pencere_yap, f2, modal_sahte, qtbot, gercek_kok):
    modal_sahte.kur()
    p = pencere_yap()
    o = next(x for x in p.depo.olaylar if x.no == 5)
    p.olay_ac(o); s = p.sayfa("olay_detay")
    qtbot.waitUntil(lambda: s.paket is not None, timeout=15000); qtbot.wait(300)
    return p, s, o, qtbot


def test_olay_detay_isaret_servis_cagrilari(detay_kesitli, monkeypatch):
    p, s, o, q = detay_kesitli
    from arayuz import kesit_depo as KD
    c = []
    monkeypatch.setattr(KD.sv, "an_isaretle", lambda oid, dosya, sn: (c.append(("isaretle", oid, dosya, sn)), {"video_sn": sn})[1], raising=False)
    monkeypatch.setattr(KD.sv, "an_isareti_sil", lambda oid: c.append(("sil", oid)), raising=False)
    monkeypatch.setattr(KD.sv, "an_isaretleri", lambda **k: [], raising=False)
    s.oynatici.an_istek.emit("kesit", 12.5)
    q.waitUntil(lambda: s.oynatici._an == ("kesit", 12.5), timeout=5000)
    assert c[0] == ("isaretle", KD.olay_kimligi(o), "kesit", 12.5)
    s.oynatici.an_geri_istek.emit()
    q.waitUntil(lambda: s.oynatici._an is None, timeout=5000)
    assert c[1] == ("sil", KD.olay_kimligi(o))


def test_olay_detay_isaret_servisi_yoksa_henuz_hazir_degil(detay_kesitli, monkeypatch):
    p, s, o, q = detay_kesitli
    from arayuz import kesit_depo as KD
    for ad in ("an_isaretle", "an_isareti_sil", "an_isaretleri"):
        monkeypatch.delattr(KD.sv, ad, raising=False)
    toast = []
    monkeypatch.setattr(type(s), "_toast", lambda self, tur, baslik, alt="", *a, **k: toast.append((tur, baslik, alt)), raising=False)
    s.oynatici.an_istek.emit("kesit", 3.0)
    q.wait(200)
    assert toast and "henüz hazır değil" in toast[0][2], toast
    assert s.oynatici._an is None
    s.oynatici.an_geri_istek.emit()
    q.waitUntil(lambda: len(toast) >= 2, timeout=5000)
    assert "henüz hazır değil" in toast[1][2], toast


# ---------------------------------------------------------------- KuyrukKarti
def _kart(p):
    from arayuz.ortak.kuyruk_karti import KuyrukKarti
    return p.sayfa("ana").findChildren(KuyrukKarti)


def test_kuyruk_karti_olusur_ve_sigar(pencere_yap, qtbot):
    p = pencere_yap((1280, 800))
    kartlar = _kart(p); assert len(kartlar) == 1, "Ana ekranda KuyrukKarti yok"
    k = kartlar[0]; q = qtbot
    q.waitUntil(lambda: p.kesit.hazir_mi, timeout=10000)
    k.guncelle(); q.wait(100)
    assert k.isVisibleTo(p.sayfa("ana")) and k.height() == 120
    ust = k.parentWidget()
    assert k.width() <= p.width(), "kart pencereden geniş"
    for w in k.findChildren(QLabel):
        if w.isVisibleTo(k) and w.text():
            sag = w.mapTo(k, w.rect().topRight()).x()
            assert sag <= k.width() + 1, f"taşma: {w.text()!r}"
    assert "ŞU AN İNEN" in _metinler(k) and "SIRADA" in _metinler(k)


def test_kuyruk_karti_bos_kuyruk_metni(pencere_yap, qtbot):
    from arayuz.kesit_depo import KuyrukOzeti, MotorDurumu
    p = pencere_yap(); k = _kart(p)[0]
    qtbot.waitUntil(lambda: p.kesit.hazir_mi, timeout=10000)
    p.kesit.t.stop()
    p.kesit.motor = MotorDurumu(durum="calisiyor"); p.kesit.kuyruk = KuyrukOzeti()
    k.guncelle(); qtbot.wait(50)
    m = _metinler(k)
    assert "Şu an inen kesit yok" in m and "Yeni olay yakalanınca otomatik başlar." in m, m
    assert k.sira_bos.isVisibleTo(k) and k.sira_bos.text().strip(), "boş kuyruk için metin yok"
    assert "Çalışıyor" in m or "0" in m
    p.kesit.motor = MotorDurumu(durum="kapali", neden="ayar"); k.guncelle(); qtbot.wait(50)
    assert "Otomatik kesit kapalı" in _metinler(k)


# ---------------------------------------------------------------- PencereDiyalogu + kesit_al kwargs
@pytest.fixture
def pen_dlg(detay_kesitli):
    from arayuz.ortak.kesit_kartlari import PencereDiyalogu
    from arayuz import kesit_depo as KD
    p, s, o, q = detay_kesitli
    d = PencereDiyalogu(s, o, s.kd.durum(o), KD.kesit_ayarlari())
    return d, s, o, q


def test_pencere_diyalogu_sonuc_yeni_adlar(pen_dlg):
    d, s, o, q = pen_dlg
    r = d.sonuc()
    assert set(r) == {"kesit", "genis", "kaydet", "on_pay_sn", "son_pay_sn", "min_sure_sn", "max_sure_sn", "genis_on_sn", "genis_son_sn"}, r
    assert r["kaydet"] is False and r["kesit"] and r["genis"]
    assert d.b_tamam.text() == "Kesitleri Al" and d.b_tamam.isEnabled()


def test_pencere_diyalogu_en_cok_kucuk_hata(pen_dlg):
    d, *_ = pen_dlg
    d.k["min_sure_sn"].setValue(60); d.k["max_sure_sn"].setValue(30)
    assert d.hata["kesit"].isVisibleTo(d) and not d.b_tamam.isEnabled()
    d.k["max_sure_sn"].setValue(60)
    assert not d.hata["kesit"].isVisibleTo(d) and d.b_tamam.isEnabled()


def test_pencere_diyalogu_genis_onu_baslangic_payindan_kisa(pen_dlg):
    d, *_ = pen_dlg
    d.k["on_pay_sn"].setValue(100); d.k["genis_on_sn"].setValue(40)
    assert d.hata["genis"].isVisibleTo(d) and not d.b_tamam.isEnabled()
    d.cb["genis"].setChecked(False)             # geniş kapalıysa kural uygulanmaz
    assert not d.hata["genis"].isVisibleTo(d) and d.b_tamam.isEnabled()


def test_pencere_akisi_kesit_al_kwargs_ve_ayara_yeni_adlar(detay_kesitli, monkeypatch):
    p, s, o, q = detay_kesitli
    from arayuz import kesit_depo as KD
    from arayuz.ortak import kesit_kartlari as KK
    cagri, kayit = [], []
    monkeypatch.setattr(KD.sv, "kesit_al", lambda tarih, no, yeniden=False, **k: (cagri.append((tarih, no, yeniden, k)), {"reddedildi_nedeni": ""})[1], raising=False)
    monkeypatch.setattr(KD, "kesit_ayarlari_kaydet", lambda ayar: kayit.append(dict(ayar)))
    monkeypatch.setattr(KD, "kesit_ayarlari", lambda: {**KD.VARSAYILAN_KESIT_AYAR, "kesit_once_sn": 99, "genis_once_sn": 99})

    def kabul(self):
        self.k["on_pay_sn"].setValue(40); self.kaydet.setChecked(True)
        from PySide6.QtWidgets import QDialog
        return QDialog.Accepted
    monkeypatch.setattr(KK.PencereDiyalogu, "exec", kabul)
    s._pencere_diyalogu()
    q.waitUntil(lambda: bool(cagri) and bool(kayit), timeout=6000)
    tarih, no, yeniden, k = cagri[0]
    assert no == 5 and set(k) == {"kesit", "genis", "on_pay_sn", "son_pay_sn", "min_sure_sn", "max_sure_sn", "genis_on_sn", "genis_son_sn"}, k
    assert k["on_pay_sn"] == 40 and k["min_sure_sn"] == 20 and k["max_sure_sn"] == 45
    eski = {"kesit_once_sn", "kesit_sonra_sn", "genis_once_sn", "genis_sonra_sn"}
    assert not (eski & set(kayit[0])), "ayara eski adlar yazılmış"
    assert kayit[0]["on_pay_sn"] == 40


# ---------------------------------------------------------------- varsayilan_pencere sırası, bitiş nedeni, elle kaynak
def test_varsayilan_pencere_sirasi():
    from arayuz.kesit_depo import KesitDurumu, varsayilan_pencere
    ayar = {"on_pay_sn": 30, "genis_on_sn": 70}
    assert varsayilan_pencere(None)["kesit"]["once_sn"] == 25
    assert varsayilan_pencere(None, ayar)["kesit"]["once_sn"] == 30                      # ayarlar > varsayılan
    d = KesitDurumu(pencere={"kesit": {"once_sn": 35, "sonra_sn": 12}})
    assert varsayilan_pencere(d, ayar)["kesit"]["once_sn"] == 35                         # istenen > ayarlar
    assert varsayilan_pencere(d, ayar)["genis"]["once_sn"] == 70
    d.pencere_sonuc = {"kesit_baslangic_sn": -41, "kesit_bitis_sn": 9}
    k = varsayilan_pencere(d, ayar)["kesit"]
    assert (k["once_sn"], k["sonra_sn"]) == (41, 9)                                      # gerçekleşen > istenen


def test_oynatici_chat_donmedi_metni(oynatici):
    from arayuz.kesit_depo import KesitDurumu
    o = oynatici.o
    o.d = KesitDurumu(pencere_sonuc={"bitis_nedeni": "chat_donmedi"}); o._pencere_bilgisi_yaz()
    assert o.pencere_bilgi.isVisibleTo(o)
    assert (getattr(o.pencere_bilgi, "tam_metin", None) or o.pencere_bilgi.text()) == "Bitiş: chat hâlâ yoğundu, en uzun kesit alındı"


def test_an_dugmesi_elle_kesitte_pasif(oynatici):
    from arayuz.kesit_depo import KesitDurumu
    o = oynatici.o; o.sekme = "kesit"
    o.d = KesitDurumu(kaynak="elle"); o._an_dugme_durumu()
    assert not o.b_an.isEnabled()
    assert o.b_an.toolTip() == "Elle eklenen kesitte zaman bilgisi yok; bu olayda işaretlenemez."
    o.d = KesitDurumu(kaynak="kick"); o._an_dugme_durumu()
    assert o.b_an.isEnabled()
