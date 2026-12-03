"""Cloudflare günlük sınırı (HTTP 429): fark edilir, kullanıcıya söylenir, sürekli yeniden denenmez (2 Aralık 2026 00:30)."""
import time
from types import SimpleNamespace as N

from websockets.exceptions import InvalidStatus

from olayani import tunel_servisi as ts
from olayani.posta import istemci, saglayici


def _429(*a, **k):
    raise InvalidStatus(N(status_code=429))


def test_sifirlanma_0000_utc():
    assert istemci.kota_sifirlanma(1796250064) % 86400 == 0
    assert 0 < istemci.kota_sifirlanma(1796250064) - 1796250064 <= 86400


def test_429_kota_sayilir_ve_seyrek_denenir(monkeypatch):
    monkeypatch.setattr(istemci, "connect", _429)
    i = istemci.Istemci("https://x.workers.dev", "g", proxy_fn=lambda: None)
    bekle = []
    monkeypatch.setattr(i, "dur", N(is_set=lambda: bool(bekle), wait=bekle.append))
    i._dongu()
    assert i.kota and 5 <= bekle[0] <= i.KOTA_BEKLE_SN
    p = saglayici.PostaKutusu()
    p.ist = N(bagli=False, kota=True, calisiyor_mu=lambda: True)
    p._kopuk_bas = time.time() - 9999
    assert p.saglik() == "kota"            # "bozuk" değil → boşuna yeniden açılmaz
    p.ist.kota = False
    assert p.saglik() == "bozuk"


def test_tutucu_bir_kez_bildirir_ve_geri_doner():
    b = []
    t = ts.Tutucu.__new__(ts.Tutucu)
    t.d = {"durum": "calisiyor", "hata_mesaji": None, "kopmalar": []}
    t.saglayici, t.acik_kopma, t.kota_dolu, t.son_iyi = N(ad="posta"), None, False, 100.0
    t.yaz = lambda: None
    t._bildir = lambda *a, **k: b.append(a)
    t.kota_doldu(); t.kota_doldu()
    assert t.d["durum"] == "hata" and "günlük" in t.d["hata_mesaji"] and len(b) == 1
    assert t.d["kopmalar"] == [{"bas": 100.0, "bit": None, "neden": "gunluk_sinir"}]
    t.kota_bitti(); t.kopma_bitir()
    assert t.d["durum"] == "calisiyor" and t.d["hata_mesaji"] is None and t.d["kopmalar"][0]["bit"]
