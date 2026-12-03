"""Ekonomi değişiklikleri (arayüz, offscreen, servis taklit): ChatAkisi paketleme/500 sınırı, gizli sayfa ertelemesi, HizGrafigi 1 Hz,
bekçi bandı, locale, Ayarlar bellek eşiği, kesit_depo önbelleği/yoklama, bant sayacı."""
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication, QPushButton

from test_tam_ekran import SahteEkran, SahteMpv   # noqa: F401  (taklit mpv/ekran)

KOK = Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------------------------------- ChatAkisi
@pytest.fixture
def akis(pencere_yap, qtbot):
    """Gerçek mesaj nesneleriyle (Yayıncı Detay chat'inden) bağımsız bir ChatAkisi."""
    from arayuz.ortak.bilesenler import ChatAkisi
    p = pencere_yap(); p.yayinciya_git("rraenee"); s = p.sayfa("yayinci")
    qtbot.waitUntil(lambda: s.chat.mesaj_sayisi() > 0, timeout=10000)
    ornek = list(s.chat.model.l)
    a = ChatAkisi(); qtbot.addWidget(a); a.resize(400, 400); a.show(); qtbot.waitExposed(a)
    ekler = []
    a.model.rowsInserted.connect(lambda *_: ekler.append(a.model.rowCount()))
    def kopya(n, ek=""):
        import copy
        out = []
        for i in range(n):
            m = copy.copy(ornek[i % len(ornek)]); m.mesaj_id = f"{ek}t{i}-{time.monotonic()}"; out.append(m)
        return out
    return SimpleNamespace(a=a, kopya=kopya, ekler=ekler, q=qtbot)


def test_chat_siniri_500(akis):
    a, q = akis.a, akis.q
    assert a.model.en_cok == 500
    a.ekle(akis.kopya(700)); q.waitUntil(lambda: a.mesaj_sayisi() > 0, timeout=3000)
    assert a.mesaj_sayisi() == 500
    a.ekle(akis.kopya(100, "b")); q.wait(400)
    assert a.mesaj_sayisi() == 500
    assert len(a._tampon) == 0


def test_chat_150ms_paket_tek_seferde_toplu(akis):
    a, q = akis.a, akis.q
    assert a.PAKET_MS == 150 and a.t.interval() == 150
    for _ in range(5):
        a.ekle(akis.kopya(10)); q.wait(10)
    assert a.mesaj_sayisi() == 0 and a.t.isActive(), "paket süresi dolmadan eklenmemeli"
    q.waitUntil(lambda: a.mesaj_sayisi() > 0, timeout=1500)
    assert a.mesaj_sayisi() == 50 and akis.ekler == [50], f"tek toplu ekleme beklenirdi: {akis.ekler}"


def test_chat_bostayken_zamanlayici_durmus(akis):
    a, q = akis.a, akis.q
    assert not a.t.isActive()
    a.ekle(akis.kopya(5)); assert a.t.isActive()
    q.waitUntil(lambda: a.mesaj_sayisi() == 5, timeout=1500); q.wait(100)
    assert not a.t.isActive(), "iş bitince zamanlayıcı durmalı"


def test_chat_gorunmezken_eklenmez_gorununce_toplu(akis):
    a, q = akis.a, akis.q
    a.ekle(akis.kopya(3)); q.waitUntil(lambda: a.mesaj_sayisi() == 3, timeout=1500)
    akis.ekler.clear()
    a.hide(); a.ekle(akis.kopya(40, "g")); q.wait(500)
    assert a.mesaj_sayisi() == 3 and akis.ekler == [] and not a.t.isActive()
    a.ekle(akis.kopya(10, "h")); q.wait(300)
    assert a.mesaj_sayisi() == 3
    a.show(); q.waitUntil(lambda: a.mesaj_sayisi() > 3, timeout=1500)
    assert a.mesaj_sayisi() == 53 and akis.ekler == [53], akis.ekler


def test_chat_durakla_birikir_devamda_tek_paket(akis):
    a, q = akis.a, akis.q
    a.duraklat(True); a.ekle(akis.kopya(20)); q.wait(400)
    assert a.mesaj_sayisi() == 0 and len(a._tampon) == 20
    a.duraklat(False); assert a.mesaj_sayisi() == 20 and akis.ekler == [20]


# ------------------------------------------------------------------------------------------- gizli sayfa
def test_ana_ekran_gizliyken_durur_gorununce_bir_kez_yazar(pencere_yap, qtbot):
    p = pencere_yap(); s = p.sayfa("ana")
    assert s.isVisible() and s.t.isActive()
    n = []
    orj = s.k_mesaj.ayarla; s.k_mesaj.ayarla = lambda *a, **k: (n.append(1), orj(*a, **k))[1]
    p.gezin("olaylar"); qtbot.wait(100)
    assert not s.t.isActive(), "gizli sayfa saat tıklamamalı"
    n.clear(); s._yaz(); s._yaz(); qtbot.wait(2300)
    assert n == [], "gizliyken _yaz çizmemeli"
    p.gezin("ana"); qtbot.wait(100)
    assert len(n) == 1 and s.t.isActive(), f"görününce bir kez yenilenmeli: {len(n)}"


def test_yayinci_detay_gizliyken_durur_gorununce_bir_kez(pencere_yap, qtbot):
    p = pencere_yap(); p.yayinciya_git("rraenee"); s = p.sayfa("yayinci"); qtbot.wait(400)
    assert s.t.isActive()
    n = []
    orj = s.rozet.ayarla; s.rozet.ayarla = lambda *a, **k: (n.append(1), orj(*a, **k))[1]
    p.gezin("ana"); qtbot.wait(100)
    assert not s.t.isActive()
    n.clear(); s._yaz(); qtbot.wait(2300); assert n == []
    p.yayinciya_git("rraenee"); qtbot.wait(150)
    assert 1 <= len(n) <= 2 and s.t.isActive(), n          # sayfa açılışı kendi _yaz'ını da çağırır; 2 sn'lik sürekli yazım yok


def test_kucultme_donusunde_ertelenen_bir_kez_yenilenir(pencere_yap, qtbot):
    p = pencere_yap(); s = p.sayfa("ana"); qtbot.wait(200)
    n = []
    orj = s.k_mesaj.ayarla; s.k_mesaj.ayarla = lambda *a, **k: (n.append(1), orj(*a, **k))[1]
    p.showMinimized(); qtbot.wait(200)
    if not p.isMinimized():
        pytest.skip("offscreen küçültmeyi taklit etmiyor")
    n.clear(); s._yaz(); s._yaz()
    assert n == [] and s._kirli
    p.showNormal(); qtbot.wait(300)
    assert len(n) == 1, n


# ------------------------------------------------------------------------------------------- HizGrafigi
@pytest.fixture
def graf(qtbot):
    import numpy as np
    from arayuz.ortak.grafik import HizGrafigi
    g = HizGrafigi("buyuk"); qtbot.addWidget(g); g.resize(500, 250); g.show(); qtbot.waitExposed(g); qtbot.wait(100)
    cizim = []
    orj = g._veri_ata_; g._veri_ata_ = lambda *a: (cizim.append(1), orj(*a))[1]
    x = np.arange(0, 60.0)
    return SimpleNamespace(g=g, x=x, y=lambda k: np.full(60, float(k)), cizim=cizim, q=qtbot)


def test_grafik_ayni_veri_tekrar_cizilmez(graf):
    g = graf.g; g.veri_ata(graf.x, graf.y(1)); assert len(graf.cizim) == 1
    for _ in range(3): g.veri_ata(graf.x, graf.y(1))
    graf.q.wait(1300); assert len(graf.cizim) == 1


def test_grafik_1sn_icinde_ikinci_cagri_ertelenir(graf):
    g = graf.g; g.veri_ata(graf.x, graf.y(1)); assert len(graf.cizim) == 1
    t0 = time.monotonic(); g.veri_ata(graf.x, graf.y(2))
    assert len(graf.cizim) == 1, "1 sn içinde ikinci çizim hemen yapılmamalı"
    graf.q.waitUntil(lambda: len(graf.cizim) == 2, timeout=3000)
    assert time.monotonic() - t0 >= 0.8, "ertelenen çizim en az ~1 sn sonra yapılmalı"


def test_grafik_hemen_uygula(graf):
    g = graf.g; g.veri_ata(graf.x, graf.y(1)); g.veri_ata(graf.x, graf.y(2)); assert len(graf.cizim) == 1
    g.hemen_uygula(); assert len(graf.cizim) == 2


# ------------------------------------------------------------------------------------------- bekçi bandı
@pytest.fixture
def bk(pencere_yap, onz, qtbot, monkeypatch):
    from arayuz.ortak.canli_video import CanliVideo
    mp = SahteMpv(); ekranlar = []
    from test_tam_ekran import SahteEkran as SE
    def sahte_ac(self, a):
        e = SE(mp); self.ekran = e; ekranlar.append(e)
    monkeypatch.setattr(CanliVideo, "_mpv_ac", sahte_ac)
    cag = []
    p = pencere_yap(); k = p._onz_kopru; k.aktif = True
    monkeypatch.setattr(p.depo.sv, "onizleme_bekci_yeniden_ac", lambda: (cag.append(1), {"durdu": False})[1], raising=False)
    monkeypatch.setattr(p.depo.sv, "onizleme_bekci_durumu", lambda: {"durdu": False}, raising=False)
    monkeypatch.setattr(p.depo, "canli_mi", lambda ad: True)
    p.yayinciya_git("rraenee"); s = p.sayfa("yayinci"); qtbot.wait(500)
    return SimpleNamespace(p=p, k=k, s=s, ana=p.sayfa("ana"), ekranlar=ekranlar, cag=cag, q=qtbot)


def test_bekci_bandi_gosterir_gizler_dugme_ve_video_birakir(bk):
    q, k, s = bk.q, bk.k, bk.s
    assert s.bekci is bk.ana.bekci, "tek ortak bekçi bandı: ekranlar arası çift kart çıkmaz"
    assert not s.bekci.isVisible() and not bk.p.ust_katman.isVisible()
    q.waitUntil(lambda: bool(bk.ekranlar), timeout=5000)
    k._olay({"tur": "bekci_durdurdu", "rss_mb": 2048.0, "esik_mb": 1024.0}); q.wait(150)
    q.waitUntil(lambda: s.bekci.isVisible(), timeout=3000)                  # üst katmanda yüzer (sayfanın yerleşimine girmez)
    assert bk.p.ust_katman.isVisible()
    assert "1 GB" in s.bekci.yazi.text()
    assert all(e.silindi or e.birakildi for e in bk.ekranlar), "bekçi durdurunca mpv/GL bırakılmalı"
    assert s.video.ekran is None or s.video.ekran.silindi
    assert "Bellek" in s.video.panel.yaz.text()
    s.bekci.dugme.click(); q.waitUntil(lambda: bool(bk.cag), timeout=4000)
    assert not s.bekci.dugme.isEnabled()
    q.wait(1700)                       # bandın 1,5 sn'lik düğme zamanlayıcısı pencere silinmeden dolsun (bekci_bandi.py:30 korumasız)
    assert s.bekci.dugme.isEnabled()
    k._olay({"tur": "bekci_acildi", "rss_mb": 300.0, "esik_mb": 1024.0}); q.wait(150)
    assert not s.bekci.isVisible()


def test_bekci_bandi_ana_ekranda(bk):
    k, ana, q = bk.k, bk.ana, bk.q
    bk.p.gezin("ana"); q.wait(100)
    k._olay({"tur": "bekci_durdurdu", "rss_mb": 3000.0, "esik_mb": 2048.0}); q.wait(100)
    q.waitUntil(lambda: ana.bekci.isVisible(), timeout=3000); assert "2 GB" in ana.bekci.yazi.text()
    k._olay({"tur": "bekci_acildi"}); q.wait(100)
    assert not ana.bekci.isVisible()


# ------------------------------------------------------------------------------------------- locale
def test_locale_yama_c_yapar_ve_sayilar_turkce_kalir(qtbot):
    import locale
    from arayuz.giris import _yerel_ve_yama
    from arayuz.ortak import bicim as B
    eski = locale.setlocale(locale.LC_NUMERIC)
    try:
        try: locale.setlocale(locale.LC_NUMERIC, "tr_TR.UTF-8")
        except locale.Error: pytest.skip("tr_TR locale yok")
        assert locale.localeconv()["decimal_point"] == ","
        _yerel_ve_yama()
        assert locale.setlocale(locale.LC_NUMERIC) == "C" and locale.localeconv()["decimal_point"] == "."
        assert B.sayi(12480.5, 1) == "12.480,5"
    finally:
        locale.setlocale(locale.LC_NUMERIC, eski)


def test_main_sonrasi_lc_numeric_c_tr_ortaminda(tmp_path):
    kod = ("import os,sys,locale;sys.path.insert(0,%r);locale.setlocale(locale.LC_ALL,'');"
           "from arayuz.giris import main;a=main(['x','--taklit'],test=True);"
           "from arayuz.ortak import bicim as B;"
           "print('LOC',locale.setlocale(locale.LC_NUMERIC),B.sayi(12480.5,1),flush=True);os._exit(0)" % str(KOK))
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "OLAYANI_KOK": str(tmp_path), "LANG": "tr_TR.UTF-8", "LC_ALL": "tr_TR.UTF-8",
           "XDG_CONFIG_HOME": str(tmp_path / "cfg")}
    (tmp_path / "config.yaml").write_text((KOK / "config.yaml").read_text(encoding="utf-8") if (KOK / "config.yaml").exists() else "yayincilar: []\n", encoding="utf-8")
    r = subprocess.run([sys.executable, "-I", "-c", kod], capture_output=True, text=True, env=env, timeout=90)
    satir = [s for s in r.stdout.splitlines() if s.startswith("LOC")]
    assert satir and satir[0] == "LOC C 12.480,5", (r.stdout[-300:], r.stderr[-500:])


# ------------------------------------------------------------------------------------------- Ayarlar → Önizleme bekçi eşiği
@pytest.fixture
def ayar(pencere_yap, onz, f2, modal_sahte, qtbot):
    modal_sahte.kur()
    p = pencere_yap(); p.gezin("ayarlar"); s = p.sayfa("ayarlar")
    qtbot.waitUntil(lambda: bool(s.kayitli), timeout=10000); qtbot.wait(200)
    s.git("onizleme"); qtbot.wait(600)
    return SimpleNamespace(p=p, s=s, q=qtbot, onz=onz)


def test_ayar_bekci_varsayilan_1024(ayar):
    s = ayar.s
    assert s.onz_bekci.value() == 1024 and s._deger("onizleme.bekci_mb") == 1024 and not s.degisiklik_var()
    assert (s.onz_bekci.minimum(), s.onz_bekci.maximum()) == (0, 10_000_000)      # sessiz kıskaç yok


def test_ayar_bekci_arali_disi_hata_ve_kaydet_pasif(ayar):
    s, q = ayar.s, ayar.q
    h = s._onz_hata_et["bekci_mb"]
    for v in (100, 255, 32769):
        s.onz_bekci.setValue(v); q.wait(100)
        assert h.isVisibleTo(s) and "256 ile 32.768" in h.text() and not s.b_kaydet.isEnabled(), v
    s.onz_bekci.setValue(2048); q.wait(100)
    assert not h.isVisibleTo(s) and s.b_kaydet.isEnabled()


def test_ayar_bekci_dogal_aralikta_kiskac_sessiz_degil(ayar):
    s, q = ayar.s, ayar.q
    s.onz_bekci.setValue(100); q.wait(100)
    assert s.onz_bekci.value() == 100, "sessiz kıskaç olmamalı"
    h = s._onz_hata_et["bekci_mb"]
    assert h.isVisibleTo(s) and "256 ile 32.768 MB arasında olmalı" in h.text() and not s.b_kaydet.isEnabled()


def test_bekci_bandi_silinince_zamanlayici_patlamaz(pencere_yap, qtbot):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QEvent
    from arayuz.ortak.bekci_bandi import BekciBandi
    p = pencere_yap(); k = p._onz_kopru
    k.sv.onizleme_bekci_yeniden_ac = lambda: {"durdu": False}
    b = BekciBandi(k); qtbot.addWidget(b); b.show()
    b._ac(); b.deleteLater(); QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    qtbot.wait(1700)        # 1,5 sn'lik zamanlayıcı dolar; yakalanmamış istisna olmamalı (autouse fixture denetler)


def test_ayar_bekci_kaydet_alani(ayar):
    s, q, onz = ayar.s, ayar.q, ayar.onz
    s.onz_bekci.setValue(2048); q.wait(100)
    assert s.degisiklik_var() and s.b_kaydet.isEnabled()
    s.b_kaydet.click(); q.waitUntil(lambda: bool(onz.cagri("onizleme_ayar_kaydet")), timeout=8000)
    assert onz.cagri("onizleme_ayar_kaydet")[0][2] == {"bekci_mb": 2048}
    s.onz_bekci_sifirla.click(); q.wait(100)
    assert s.onz_bekci.value() == 1024


# ------------------------------------------------------------------------------------------- kesit_depo + bant
def test_kesit_depo_hazir_20sn_onbellek(monkeypatch):
    from arayuz import kesit_depo as KD
    assert KD._HAZIR_OMRU == 20.0
    KD.onbellek_temizle()
    say = {"hazir": 0, "iniyor": 0}
    def kd(o):
        say[o.ad] += 1
        return KD.KesitDurumu(tarih="2026-11-23", no=o.no, durum=o.ad)
    monkeypatch.setattr(KD, "kesit_durumu", kd)
    saat = [1000.0]
    monkeypatch.setattr(KD.time, "monotonic", lambda: saat[0])
    h = SimpleNamespace(olay_id="a", no=1, ad="hazir"); i = SimpleNamespace(olay_id="b", no=2, ad="iniyor")
    for _ in range(3): KD.kesit_durumlari([h, i])
    assert say == {"hazir": 1, "iniyor": 3}, say
    saat[0] += 19.9; KD.kesit_durumlari([h]); assert say["hazir"] == 1
    saat[0] += 0.2; KD.kesit_durumlari([h]); assert say["hazir"] == 2, "20 sn sonra yeniden okunmalı"
    KD.kesit_durumlari([i]); assert "a" not in KD._hazir_onbellek, "listeden düşen olay önbellekte kalmamalı"
    KD.onbellek_temizle()


def test_kesit_depo_kesit_al_ve_klip_tekrar_onbellegi_temizler(monkeypatch):
    from arayuz import kesit_depo as KD
    o = SimpleNamespace(olay_id="a", tarih="2026-11-23", no=1, kesit_durumu=None)
    monkeypatch.setattr(KD, "_var", lambda ad: (lambda *a, **k: {"reddedildi_nedeni": ""}))
    KD._hazir_onbellek["a"] = (time.monotonic(), object())
    KD.kesit_al(o); assert KD._hazir_onbellek == {}
    KD._hazir_onbellek["a"] = (time.monotonic(), object())
    KD.izleyici_klibi_tekrar(o, "izleyici_01.mp4"); assert KD._hazir_onbellek == {}


def test_kesit_depo_hizli_ata_2000_10000(pencere_yap):
    p = pencere_yap(); kd = p.kesit
    s0 = kd.hizli
    kd.hizli_ata(True); assert kd.t.interval() == 2000
    kd.hizli_ata(True); kd.hizli_ata(False); assert kd.t.interval() == 2000
    kd.hizli_ata(False); assert kd.t.interval() == 10000 and kd.hizli == s0


def test_bant_sayaci_bostayken_durmus(pencere_yap, qtbot):
    p = pencere_yap(); qtbot.wait(500)
    b = p.bant
    assert b._sayac_etiket is None and b._yesil_bitis == 0
    assert not b._sayac_t.isActive(), "iş yokken bant sayacı çalışmamalı"
