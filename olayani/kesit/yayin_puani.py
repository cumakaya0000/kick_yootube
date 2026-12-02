"""Deterministik kesit puanı; heuristik sıralama içindir, izlenme garantisi değildir."""

VARSAYILAN_AGIRLIKLAR = {
    "chat_tepki": 18, "katilimci": 8, "ortak_tepki": 8, "ses_tepki": 16,
    "kanca": 10, "butunluk": 12, "konusma": 8, "hareket": 3,
    "rutin_cezasi": 9, "spam_cezasi": 8, "sessizlik_cezasi": 8,
    "muzik_cezasi": 10, "tekrar_cezasi": 6,
    "hassas_cezasi": 15, "kirpma_cezasi": 8,
}


def _oran(v):
    try:
        return max(0.0, min(1.0, float(v)))
    except (TypeError, ValueError):
        return 0.0


def degerlendir(ozellik, agirlik=None, esik_a=75, esik_b=52):
    """Özellikleri 0–100 puana ve A/B/C sınıfına çevirir; alan yoksa güvenli sıfır kullanır."""
    w = dict(VARSAYILAN_AGIRLIKLAR)
    if isinstance(agirlik, dict):
        for k in w:
            try:
                if float(agirlik[k]) >= 0:
                    w[k] = float(agirlik[k])
            except (KeyError, TypeError, ValueError):
                pass
    pozitif = ("chat_tepki", "katilimci", "ortak_tepki", "ses_tepki", "kanca", "butunluk", "konusma", "hareket")
    payda = sum(w[k] for k in pozitif) or 1
    puan = sum(_oran(ozellik.get(k)) * w[k] for k in pozitif) / payda * 100
    cezalar = ("rutin_cezasi", "spam_cezasi", "sessizlik_cezasi", "muzik_cezasi", "tekrar_cezasi", "hassas_cezasi", "kirpma_cezasi")
    puan -= sum(_oran(ozellik.get(k)) * w[k] for k in cezalar)
    puan = round(max(0.0, min(100.0, puan)), 1)
    try:
        esik_a = max(0.0, min(100.0, float(esik_a)))
        esik_b = max(0.0, min(esik_a, float(esik_b)))
    except (TypeError, ValueError):
        esik_a, esik_b = 75.0, 52.0
    sinif = "A" if puan >= esik_a else "B" if puan >= esik_b else "C"
    aciklama = []
    for ad, alan in (("chat tepkisi", "chat_tepki"), ("ses tepkisi", "ses_tepki"), ("kanca", "kanca"),
                     ("anlatı bütünlüğü", "butunluk"), ("müzik şüphesi", "muzik_cezasi"),
                     ("rutin sohbet", "rutin_cezasi"), ("sessizlik", "sessizlik_cezasi")):
        v = _oran(ozellik.get(alan))
        if v >= .55:
            aciklama.append(f"{ad} {'yüksek' if alan not in cezalar else 'cezası var'}")
    return {"yayin_puani": puan, "yayin_sinif": sinif,
            "gerekce": "; ".join(aciklama[:4]) or "Belirgin izlenme sinyali az; taslak olarak değerlendir.",
            "ozellik": {k: round(_oran(ozellik.get(k)), 3) for k in (*pozitif, *cezalar)},
            "yayina_hazir": sinif == "A"}
