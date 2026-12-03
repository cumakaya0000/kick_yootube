"""Yerleşim sabitliği: durum geçişleri (dinleyici / tünel / yayıncı / olay sayısı / uyarılar / sınırlar) sayfaların ANA bölümlerini ve üst çubuk çiplerini
oynatmamalı (x, y, genişlik, yükseklik aynı kalır; yalnız metin değişebilir). Ayrıca aynı veriyle yenileme widget'ları yeniden yaratmamalı,
üst katman kartı dalgalanan durumda en çok 1 kez görünmeli. Sahte veri; gerçek servis/ağ yok."""
import dataclasses as dc
import time

import pytest
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QFrame, QWidget

SAYFALAR = ["ana", "olaylar", "olay_detay", "yayinci", "oto_edit", "youtube", "gecmis", "ayarlar"]
BOYUTLAR = [(1280, 720), (800, 600)]


ADLAR = {}


def _git(p, e):
    if e == "yayinci": p.gezin("yayinci", ad="rraenee")
    elif e == "olay_detay": p.gezin("olay_detay", olay=p.depo.olaylar[0])
    else: p.gezin(e)


def _yol(w, kok):
    y = []
    while w is not kok and w is not None:
        pr = w.parentWidget(); y.append(pr.children().index(w) if pr is not None else 0); w = pr
    return tuple(reversed(y))


def anlik(p, sayfa_widget):
    """{anahtar: (x, y, w, h)}: sayfadaki görünür büyük çerçeveler + üst çubuk çipleri (pencereye göre koordinat)."""
    s = {}
    ADLAR.clear()
    for k, c in p.cipler.items():
        if c.isVisible(): s[f"cip:{k}"] = (c.mapTo(p, c.rect().topLeft()).x(), c.mapTo(p, c.rect().topLeft()).y(), c.width(), c.height())
    for w in sayfa_widget.findChildren(QWidget):
        if not isinstance(w, (QFrame, QAbstractScrollArea)) or not w.isVisibleTo(sayfa_widget) or w.width() < 60 or w.height() < 24: continue
        y = _yol(w, sayfa_widget)
        if len(y) > 5: continue
        g = w.mapTo(p, w.rect().topLeft())
        ADLAR["w:" + ".".join(map(str, y))] = f"{type(w).__name__}#{w.objectName()}"
        s["w:" + ".".join(map(str, y))] = (g.x(), g.y(), w.width(), w.height())
    return s


def _durum(p, **k):
    d = p.depo.durum
    t = k.pop("tunel", None)
    if t is not None: k["tunel"] = dc.replace(d.tunel, **t) if d.tunel else None
    yd = k.pop("canli", None)
    if yd is not None:
        k["yayincilar"] = [dc.replace(y, canli=(yd and y.ad in ("rraenee", "burakoyunda"))) for y in d.yayincilar]
    n = dc.replace(d, **k)
    p.depo._durum_geldi(n)


def gecisler(p):
    """(ad, uygula) listesi; her biri durumu bir adım değiştirir."""
    from olayani import servis as S
    u = lambda **k: (lambda: _durum(p, **k))
    L = [("kapali", u(calisiyor=False, durum="kapali", mesaj="Dinleyici kapalı.", yayincilar=[], tunel={"durum": "kapali", "acik": False, "calisiyor": False})),
         ("aciliyor", u(calisiyor=True, durum="aciliyor", mesaj="Açılıyor…", adim="tunel", tunel={"durum": "aciliyor", "acik": False})),
         ("calisiyor", u(calisiyor=True, durum="calisiyor", mesaj="Çalışıyor.", adim="dinleme", tunel={"durum": "calisiyor", "acik": True, "calisiyor": True})),
         ("hata_gunluk_sinir", u(durum="hata", hata_mesaji="Cloudflare günlük ücretsiz sınırı doldu.", tunel={"durum": "hata", "acik": False, "hata_mesaji": "Cloudflare günlük ücretsiz sınırı doldu.", "mesaj": "Günlük sınır doldu."})),
         ("calisiyor2", u(durum="calisiyor", hata_mesaji=None, tunel={"durum": "calisiyor", "acik": True, "hata_mesaji": None, "mesaj": "Tünel açık."})),
         ("tunel_yeniden", u(tunel={"durum": "yeniden_aciliyor", "acik": False, "yeniden_acma_sayisi": 3})),
         ("tunel_calisiyor", u(tunel={"durum": "calisiyor", "acik": True})),
         ("yanit_vermiyor", u(durum="yanit_vermiyor", yanit_veriyor=False, mesaj="Dinleyici yanıt vermiyor.")),
         ("uyarilar", u(durum="calisiyor", yanit_veriyor=True, uyarilar=[S.Uyari(time.time(), "baglanti", "Bağlantı sorunu", "Birkaç mesaj kaybolmuş olabilir."),
                                                                         S.Uyari(time.time(), "sessizlik", "Sessizlik", "rraenee 2 dk sessiz.")])),
         ("uyarilar_yok", u(uyarilar=[])),
         ("yayinci_cevrimdisi", u(canli=False)),
         ("yayinci_canli", u(canli=True)),
         ("kapali_son", u(calisiyor=False, durum="kapali", yayincilar=[], tunel={"durum": "kapali", "acik": False}))]
    from arayuz import kesit_depo as KD
    from arayuz.ortak import sinirlar as SN

    def kesit(**k):
        def yap():
            yuzde = k.pop("yuzde", None)
            p.kesit.motor = KD.MotorDurumu(**k); p.kesit.kuyruk.aktif = {"yuzde": yuzde, "no": 1, "yayinci": "rraenee", "tarih": "2026-12-03", "puan": 9} if yuzde is not None else None
            p.kesit.motor_degisti.emit(); p.kesit.kuyruk_degisti.emit()
        return yap

    def onz(**k):
        return lambda: (p._onz_kullanim({"bugun_mb": 0, "sinir_mb": 0, **k}))
    L += [("kick_yok", u(calisiyor=True, durum="calisiyor", ag_durumu="yok")), ("kick_var", u(ag_durumu="dogrudan")),
          ("kesit_calisiyor", kesit(durum="calisiyor")), ("kesit_iniyor", kesit(durum="iniyor", yuzde=7)), ("kesit_iniyor100", kesit(durum="iniyor", yuzde=100)),
          ("kesit_engel", kesit(durum="bekliyor_engel", neden="engel3", engel_bitis=time.time() + 1700, ardisik_engel=1)),
          ("kesit_duraklatildi", kesit(durum="duraklatildi", neden="engel3", ardisik_engel=3)), ("kesit_disk", kesit(durum="duraklatildi", neden="disk")),
          ("kesit_hata", kesit(durum="hata", neden_metni="yt-dlp bulunamadı")), ("kesit_kapali", kesit(durum="kapali", neden="ayar")),
          ("sinir_acik", lambda: SN.ata(True)), ("onizleme_cok", onz(bugun_mb=2345, sinir_mb=5000)), ("onizleme_dolu", onz(bugun_mb=5000, sinir_mb=5000, doldu=True)),
          ("sinir_kapali", lambda: SN.ata(False)), ("onizleme_sifir", onz()),
          ("yayin_bilgisi_yok", lambda: p.depo._yayin_geldi({})), ("yayin_bilgisi_canli", lambda y=dict(p.depo.yayin): p.depo._yayin_geldi({a: dc.replace(b, canli=True, baslik="Uzun bir yayın başlığı " * 4, izleyici=123456) for a, b in y.items()})),
          ("yayin_bilgisi_cevrimdisi", lambda y=dict(p.depo.yayin): p.depo._yayin_geldi({a: dc.replace(b, canli=False) for a, b in y.items()}))]
    L.append(("olay_0", lambda: p.depo.olaylar_degisti.emit([]))); L.append(("olay_1", lambda: p.depo.olaylar_degisti.emit(p.depo.olaylar[:1])))
    L.append(("olay_cok", lambda: p.depo.olaylar_degisti.emit(list(p.depo.olaylar))))
    return L


@pytest.mark.parametrize("boyut", BOYUTLAR)
@pytest.mark.parametrize("sayfa", SAYFALAR)
def test_gecisler_yerlesimi_oynatmaz(pencere_yap, qtbot, sayfa, boyut):
    p = pencere_yap(boyut)
    _git(p, sayfa); qtbot.wait(1500)
    s = p.yigin.currentWidget()
    temel_olaylar = list(p.depo.olaylar)
    ilk = anlik(p, s)
    fark = []
    for ad, uygula in gecisler(p):
        uygula(); qtbot.wait(120); QApplication.processEvents()
        simdi = anlik(p, s)
        for k in set(ilk) & set(simdi):
            if ilk[k] != simdi[k]: fark.append(f"{ad}: {k} {ADLAR.get(k, '')} {ilk[k]} -> {simdi[k]}")
        for k in set(ilk) ^ set(simdi):
            if k.startswith("cip:"): fark.append(f"{ad}: {k} {'çıktı' if k in simdi else 'kayboldu'}")
    p.depo.olaylar_degisti.emit(temel_olaylar)
    assert not fark, f"{sayfa} {boyut}: {len(fark)} kayma\n" + "\n".join(fark[:25])


def test_ayni_veriyle_yenileme_widget_yaratmaz(pencere_yap, qtbot):
    p = pencere_yap((1280, 720)); p.gezin("ana"); qtbot.wait(400)
    ana = p.yigin.currentWidget()
    once = {id(w) for w in ana.findChildren(QWidget)} | {id(w) for w in p.cipler.values()}
    n0 = len(ana.findChildren(QWidget))
    for _ in range(6):
        p.depo._durum_geldi(p.depo.durum); p.depo._ist_geldi(p.depo.ist); qtbot.wait(80)
    sonra = {id(w) for w in ana.findChildren(QWidget)} | {id(w) for w in p.cipler.values()}
    assert once <= sonra and len(ana.findChildren(QWidget)) == n0, "aynı veriyle yenilemede widget yeniden yaratıldı"


def test_ust_katman_dalgalanan_durumda_en_cok_bir_kez(pencere_yap, qtbot, monkeypatch):
    p = pencere_yap((1280, 720)); k = p.ust_katman
    gorunme = []
    eski = k.git
    monkeypatch.setattr(k, "git", lambda d, *a, **kw: (gorunme.append(d), eski(d, *a, **kw))[1])
    for i in range(40):                                  # 2 dk'yı sıkıştır: hata <-> çalışıyor, her adım "3 sn"
        _durum(p, durum="hata" if i % 2 == 0 else "calisiyor", hata_mesaji="Bağlantı koptu" if i % 2 == 0 else None); qtbot.wait(30)
    assert gorunme.count("kart") <= 1, gorunme
