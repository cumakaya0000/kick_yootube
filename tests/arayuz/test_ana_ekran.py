"""3: Ana Ekran gerçek veri kopyasıyla (dinleyici kapalı)."""
import re
import time

import pytest
from PySide6.QtWidgets import QLabel

YASAK = [re.compile(r"veri yok", re.I), re.compile(r"^[—–-]$"), re.compile(r"\b0 msj/dk\b"), re.compile(r"^None$|\bnan\b|^0 mesaj/dk$", re.I)]


def etiketler(w):
    return [l for l in w.findChildren(QLabel) if l.isVisibleTo(w) and l.text().strip()]


def _bugun_veri_var(sv):
    d = sv.bugun()
    import os
    return any((sv.KOK / "data/chat_logs").glob(f"*/{d}.jsonl")) if hasattr(sv, "KOK") else True


def _cfg_yayincilar():
    import yaml
    from tests.conftest import GERCEK_KOK
    return yaml.safe_load((GERCEK_KOK / "config.yaml").read_text(encoding="utf-8"))["yayincilar"]


def test_bos_metin_yok(pencere_yap, qtbot):
    p = pencere_yap(); ana = p.sayfa("ana")
    bulunan = [l.text() for l in etiketler(ana) for y in YASAK if y.search(l.text().strip())]
    assert not bulunan, bulunan
    assert len(ana.kartlar) == len(_cfg_yayincilar())
    for ad, k in ana.kartlar.items():
        for l in etiketler(k):
            assert not any(y.search(l.text().strip()) for y in YASAK), (ad, l.text())


def test_bugun_mesaj_sayisi_diskle_tutarli(pencere_yap, gercek_kok):
    p = pencere_yap(); sv = gercek_kok.sv
    gunluk = gercek_kok.root / "data/chat_logs"
    gercek = sum(sum(1 for s in f.read_text(encoding="utf-8").splitlines() if s.strip())
                 for f in gunluk.glob(f"*/{__import__('time').strftime('%Y-%m-%d')}.jsonl"))
    ist = sv.istatistik_oku()
    if gercek == 0:
        pytest.skip("veri kopyası bugüne ait değil (kayıt başka günün)")
    assert ist.genel.mesaj_bugun_disk == gercek                      # servis = dosya satırı
    assert p.depo.ist.genel.mesaj_bugun_disk == ist.genel.mesaj_bugun_disk
    ana = p.sayfa("ana")
    assert ana.k_mesaj.findChildren(QLabel) and any(f"{gercek:,}".replace(",", ".") == l.text() for l in etiketler(ana.k_mesaj)), \
        [l.text() for l in etiketler(ana.k_mesaj)]
    kartlar = {y.ad: y.bugun_mesaj for y in ist.yayincilar}
    assert sum(kartlar.values()) == gercek


def test_kart_mesaj_sayilari_gorunur(pencere_yap, gercek_kok):
    p = pencere_yap(); ana = p.sayfa("ana"); ist = gercek_kok.sv.istatistik_oku()
    for y in ist.yayincilar:
        if y.bugun_mesaj:
            yazi = " ".join(l.text() for l in etiketler(ana.kartlar[y.ad]))
            assert f"{y.bugun_mesaj:,}".replace(",", ".") in yazi, (y.ad, yazi)


def test_grafikler_dolu(pencere_yap):
    from arayuz.ortak.grafik import HizGrafigi
    p = pencere_yap(); ana = p.sayfa("ana")
    ist = p.depo.ist
    dolu = {y.ad for y in ist.yayincilar if y.bugun_mesaj}
    if not dolu:
        pytest.skip("kayıtlı chat verisi bugüne ait değil (veri 2026-11-23); 'bugün' grafiği gerçek veriyle sınanamaz")
    for ad in dolu:
        z, v, n = p.depo.hiz_serisi(ad, "bugun")
        assert len(v) > 1 and sum(v) > 0, ad
    for ad in dolu:
        g = ana.kartlar[ad].graf
        assert g.isVisibleTo(ana), ad
        x, y = g.egri.getData()
        egri_dolu = x is not None and len(x) > 1 and float(max(y)) > 0
        cubuk_dolu = g.bar is not None and len(g.bar.opts["height"]) > 0 and float(max(g.bar.opts["height"])) > 0
        assert egri_dolu or (cubuk_dolu and any(h > 0 for h in g.bar.opts["height"])), f"{ad} kart grafiği boş"
        if cubuk_dolu:   # veri olan saatte çubuk, boş saat minimum çizgi olmalı
            assert len({round(float(h), 6) for h in g.bar.opts["height"]}) > 1, f"{ad}: bütün çubuklar eşit (veri yansımıyor)"


def test_son_anlar_seridi_5_olay(pencere_yap):
    from arayuz.ortak.kartlar import MiniOlayKarti
    p = pencere_yap(); ana = p.sayfa("ana")
    kartlar = [k for k in ana.findChildren(MiniOlayKarti) if k.isVisibleTo(ana)]
    assert len(p.depo.olaylar) == 5 and len(kartlar) == 5
    assert not ana.anlar_bos.isVisibleTo(ana)


def test_kart_tiklayinca_yayinci(pencere_yap):
    p = pencere_yap(); ana = p.sayfa("ana"); ana.kartlar["rraenee"].ac.emit("rraenee")
    assert p.mevcut == "yayinci"

