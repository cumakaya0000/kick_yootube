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


def _sabit_bugun_kaydi(kok, gun, n=7):
    """Canlı kayıt (yayın sürerken dosya büyür) testi oynatmasın: bugünün chat kayıtları geçici kökte SABİT n satırlık kopyayla değiştirilir."""
    import json, shutil as _sh
    klasor = kok / "data/chat_logs"
    sablon = next((l for f in sorted(klasor.glob("*/*.jsonl")) for l in f.read_text(encoding="utf-8").splitlines()[:1] if l.strip()), None)
    if sablon is None:
        return
    import datetime as _dt
    onceki = (_dt.date.fromisoformat(gun) - _dt.timedelta(days=1)).isoformat()      # Türkiye gününün ilk 3 saati önceki UTC dosyasındadır
    for g in (gun, onceki):
        for f in klasor.glob(f"*/{g}.jsonl"):
            f.unlink()
    (klasor / "elraenn").mkdir(parents=True, exist_ok=True)
    satirlar = []
    for i in range(n):
        v = json.loads(sablon); v["mesaj_id"] = f"SABIT{i:04d}"; v["veri"]["message_id"] = f"00000000-0000-4000-8000-{i:012d}"; zt = __import__("time").strftime("%Y-%m-%dT%H:%M:%S", __import__("time").gmtime(__import__("time").time() - 30 + i)); v["alindi"] = zt + ".000+00:00"; v["kick_zaman"] = zt + "Z"; v["veri"]["created_at"] = zt + "+00:00"
        satirlar.append(json.dumps(v, ensure_ascii=False))
    (klasor / "elraenn" / f"{gun}.jsonl").write_text("\n".join(satirlar) + "\n", encoding="utf-8")


def test_bugun_mesaj_sayisi_diskle_tutarli(pencere_yap, gercek_kok):
    sv = gercek_kok.sv; gun = __import__("time").strftime("%Y-%m-%d")      # istatistik gerçek bugünü sayar (conftest yalnız sv.bugun'u sabitler); kayıt geçici kökte sabit
    _sabit_bugun_kaydi(gercek_kok.root, gun)
    p = pencere_yap()
    gunluk = gercek_kok.root / "data/chat_logs"
    gercek = sum(sum(1 for s in f.read_text(encoding="utf-8").splitlines() if s.strip())
                 for f in gunluk.glob(f"*/{gun}.jsonl"))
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

