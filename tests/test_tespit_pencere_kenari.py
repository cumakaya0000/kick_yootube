"""Canlı tespit penceresi kaydıkça, pencerenin başındaki sıradan anlar yeni olay sanılmasın (2 Aralık 2026: ~40 hayalet olay)."""
from olayani import tespit

AYAR = dict(pencere_sn=10, taban_dk=10, taban_min_dk=3, taban_max_geri_dk=60, taban_alt_sinir=0.2, esik_kat=3.0, min_mesaj=20,
            sogume_sn=60, bosluk_sn=60, once_sn=25, sonra_sn=10, klip_sonra_sn=180, klip_pencere_sn=120, klip_esik=2)


def test_pencere_kaydikca_aday_kumesi_degismez(monkeypatch):
    t0 = 1_800_000_000
    msj = []
    for s in range(4 * 3600):                       # 12 dk yoğun (2 msj/sn), 4 dk sakin (0,5 msj/sn) → kısa tabanda hayalet üretir
        n = 2 if (s % 960) < 720 else (s % 2 == 0)
        msj += [(t0 + s, "a", "x")] * int(n)
    msj += [(t0 + 9000, "b", "oha")] * 200            # gerçek sıçrama
    msj.sort()
    simdi = [t0]

    def oku(y, son_sn=None):
        return [m for m in msj if m[0] <= simdi[0] and (son_sn is None or m[0] >= simdi[0] - son_sn)]
    monkeypatch.setattr(tespit, "mesajlari_oku", oku)
    monkeypatch.setattr(tespit, "klipleri_oku", lambda y, son_sn=None: [])
    monkeypatch.setattr(tespit.yayin, "baslangic_bul", lambda *a: None)
    monkeypatch.setattr(tespit.time, "time", lambda: simdi[0])
    simdi[0] = t0 + 4 * 3600
    tam = {c["an"] for c in tespit.tespit_et("a", AYAR)}
    assert t0 + 9000 in tam
    for dk in range(0, 100, 2):
        simdi[0] = t0 + 2 * 3600 + 1900 + dk * 60
        for c in tespit.tespit_et("a", AYAR, 2 * 3600):
            assert c["an"] in tam, f"hayalet olay: {c['an'] - t0}. sn"
            assert c["an"] >= simdi[0] - 2 * 3600
