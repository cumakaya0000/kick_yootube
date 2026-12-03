"""Olay Detay (F2): başlık, ±60 sn chat, en çok yazılanlar (emote hapı), dosya listesi, kesit ekle, yorum yenileme, 1280x800 yerleşimi."""
import re

import pytest
from PySide6.QtWidgets import QLabel, QPushButton

HAM_EMOTE = re.compile(r"\[emote:|(?<![0-9]):[A-Za-z_][A-Za-z0-9_]+:")


KESIT_DOSYALARI = ("kesit.mp4", "kesit_genis.mp4", "tepki.mp4", "ses_ham.m4a", "ses_kurgu.wav", "taslak.mp4", "kapak.jpg",
                   "kesit_durumu.json", "uretim_medya.json")


def olay_kesitsiz(kok, no=5):
    """Geçici kopyada #no olayının klasöründen kesit/medya dosyalarını siler: test gerçek verinin anlık durumundan bağımsız olur."""
    import shutil
    for k in kok.glob(f"output/*/{no:03d}_*"):
        for ad in KESIT_DOSYALARI:
            (k / ad).unlink(missing_ok=True)
        shutil.rmtree(k / "klipler", ignore_errors=True)


@pytest.fixture
def detay(pencere_yap, f2, modal_sahte, qtbot, gercek_kok):
    modal_sahte.kur()
    olay_kesitsiz(gercek_kok.root)
    p = pencere_yap()
    o = next(x for x in p.depo.olaylar if x.no == 5)       # #005 rraenee, puan 50,7, emote ağırlıklı
    p.olay_ac(o); s = p.sayfa("olay_detay")
    qtbot.waitUntil(lambda: s.paket is not None, timeout=15000); qtbot.wait(500)
    return p, s, o, qtbot


def test_baslik_alanlari(detay):
    p, s, o, q = detay
    assert s.no_et.text() == "#005" and s.yay_ad.text().startswith("RRaenee")
    assert s.zaman_et.text() == f"{o.tarih} · {o.saat}"
    assert "50" in s.puan.text() and s.puan.text().endswith("x"), s.puan.text()
    assert s.puan_alt.text().startswith("normalin")
    assert s.vod_et.text().startswith("VOD'da") and re.search(r"\d+:\d\d", s.vod_et.text())
    assert s.b_kesit.text() == "Elle kesit ekle"   # fixture kesitsiz hazırlar
    assert o.etiket == "sahte" and s.b_gercek.isVisibleTo(s) and not s.b_sahte.isVisibleTo(s)   # kopyada #005 zaten 'sahte'
    assert "Sahte" in " ".join(l.text() for l in s.etiket_cip_yer.findChildren(QLabel))
    assert p.baslik.text() == "Olaylar" and "#005" in p.yol_et.text()
    assert s.b_once.isEnabled() and not s.b_sonra.isEnabled()        # #005 günün son olayı


def test_chat_pm60_ve_olay_cizgisi(detay):
    p, s, o, q = detay
    satirlar = s.chat.model.l
    olay_satirlari = [i for i, v in enumerate(satirlar) if v[0] == "olay"]
    assert len(olay_satirlari) == 1, "olay anı çizgisi yok/çoklu"
    msg = [v[1] for v in satirlar if v[0] == "msg"]
    assert len(msg) > 5
    assert all(o.an - 61 <= m.zaman <= o.an + 61 for m in msg), "pencere ±60 sn dışına taşıyor"
    i = olay_satirlari[0]
    onceki = [v for v in satirlar[:i] if v[0] == "msg"]; sonraki = [v for v in satirlar[i + 1:] if v[0] == "msg"]
    assert all(m[1].zaman < o.an for m in onceki) and all(m[1].zaman >= o.an for m in sonraki)
    assert "mesaj" in s.chat.alt.text()


def test_en_cok_yazilanlar_emote_hapi(detay):
    p, s, o, q = detay
    from arayuz.ekranlar.olay_detay import _EnCokSatiri
    satirlar = s.encok_b.findChildren(_EnCokSatiri)
    assert 1 <= len(satirlar) <= 10
    for sat in satirlar:
        for l in sat.findChildren(QLabel):
            assert not HAM_EMOTE.search(l.text()), f"ham emote metni görünüyor: {l.text()!r}"
    # ilk grup bir emote: pill olarak (kısa, 20 px yüksek etiket) görünmeli
    pill = [l for l in satirlar[0].findChildren(QLabel) if l.height() == 20 and l.text() and not l.text().startswith(("×", "#"))]
    assert pill, ("emote hapı (20 px pill) yok", [(l.text(), l.height()) for l in satirlar[0].findChildren(QLabel)])
    assert not any(l.text().startswith("[") for l in pill)


def test_dosya_listesi_12_kalem(detay):
    p, s, o, q = detay
    sat = s.dosya.satirlar
    assert len(sat) == 12 and list(sat) == ["chat_tam.pdf", "en_cok_yazilanlar.pdf", "yorumlar", "meta.json", "kesit.mp4", "kesit_genis.mp4",
                                           "kapak.jpg", "tepki.mp4", "ses_ham.m4a", "ses_kurgu.wav", "taslak.mp4", "klipler"]
    durum = {k: v for k, v in s.dosya.satirlar.items()}
    ds = s.paket.dosya
    assert ds is not None and {k.ad for k in ds.kalemler} >= set(sat)
    for k in ds.kalemler:
        assert k.durum in ("var", "yok", "uretiliyor", "hata")
    var = {k.ad for k in ds.kalemler if k.durum == "var"}
    assert {"chat_tam.pdf", "en_cok_yazilanlar.pdf", "meta.json"} <= var
    assert "kesit.mp4" not in var                        # fixture kesit dosyalarını sildi
    yazilar = " ".join(l.text() for l in s.dosya.findChildren(QLabel))
    assert "Hazır" in yazilar and "Kesit bekleniyor" in yazilar, yazilar


def test_kesit_ekle_servisi_cagirir(detay, f2, tmp_path):
    p, s, o, q = detay
    klip = tmp_path / "klip.mp4"; klip.write_bytes(b"\0" * 2048)
    s.birak.dosyaSecildi.emit(str(klip))
    q.waitUntil(lambda: bool(f2.cagri("kesit_ekle")), timeout=6000)
    ad, a, k = f2.cagri("kesit_ekle")[0]
    assert a[1] == str(klip) and (a[0].no == 5 if hasattr(a[0], "no") else a[0][1] == 5)
    assert (a[2] if len(a) > 2 else k.get("degistir", False)) in (False, None)


def test_yorum_sadece_bunu_degistir(detay, f2):
    p, s, o, q = detay
    kutular = s.yorum_b.findChildren(__import__("arayuz.ekranlar.olay_detay", fromlist=["YorumKutu"]).YorumKutu)
    assert len(kutular) >= 1, "gerçek kopyada yorum görselleri yok"
    kutular[1 if len(kutular) > 1 else 0].shuf.click()
    q.waitUntil(lambda: bool(f2.cagri("yorumlari_yenile")), timeout=6000)
    ad, a, k = f2.cagri("yorumlari_yenile")[0]
    sadece = a[1] if len(a) > 1 else k.get("sadece")
    assert sadece == [2 if len(kutular) > 1 else 1], sadece
    s.yorum_b.yenileIstegi.emit(); q.waitUntil(lambda: len(f2.cagri("yorumlari_yenile")) == 2, timeout=6000)
    a2, k2 = f2.cagri("yorumlari_yenile")[1][1:]
    assert (a2[1] if len(a2) > 1 else k2.get("sadece")) is None


def test_etiket_butonlari_ve_geri_al(detay, modal_sahte, gercek_kok):
    p, s, o, q = detay
    o3 = next(x for x in p.depo.olaylar if x.no == 3); p.olay_ac(o3)
    q.waitUntil(lambda: s.paket is not None and s.olay.no == 3 and s.paket.olay.no == 3, timeout=10000); q.wait(300)
    assert s.olay.etiket is None
    s._etiketle("sahte")
    q.waitUntil(lambda: s.olay.etiket == "sahte", timeout=6000)
    assert s.olay.sebep == "Raid"
    s._etiket_kaldir(); q.waitUntil(lambda: s.olay.etiket is None, timeout=6000)


def test_1280x800_chat_ilk_ekranda(detay):
    p, s, o, q = detay
    assert (p.width(), p.height()) == (1280, 800)
    vp = s.viewport(); y = s.chat.mapTo(vp, s.chat.rect().topLeft()).y()
    gorunen = min(vp.height(), y + s.chat.height()) - max(0, y)
    assert 0 <= y < vp.height() - 150 and gorunen >= 150, f"chat ilk ekranda görünmüyor: y={y} vp={vp.height()} gorunen={gorunen}"


def test_olay_detay_taramasi_ham_emote(detay):
    p, s, o, q = detay
    kotu = [l.text() for l in s.findChildren(QLabel) if l.isVisibleTo(s) and HAM_EMOTE.search(l.text())]
    assert not kotu, kotu


def test_klasoru_ac_servisi_cagirir(detay, servis_sahte):
    p, s = detay[:2] if isinstance(detay, tuple) else (detay, None)
    servis_sahte.cagrilar.clear()
    sayfa = p.sayfa("olay_detay"); sayfa.b_klasor.click()
    import time; t = time.time()
    while time.time() - t < 6 and not any(c[0] == "klasoru_ac" for c in servis_sahte.cagrilar):
        __import__("PySide6.QtWidgets", fromlist=["QApplication"]).QApplication.processEvents(); time.sleep(0.02)
    assert any(c[0] == "klasoru_ac" for c in servis_sahte.cagrilar)
