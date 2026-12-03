"""Ölü/sessiz an kesme planı: ses enerjisi düşük VE (varsa) transkriptte konuşma yok, >= min_sn süren boşluklar kesilir.
Olay/tepki çevresi korunur; toplam süre alt sınırın altına inmez. Saf hesap (ağsız, dosyasız) -> kolay test."""


def sessiz_araliklar(db, adim, kelimeler, esik_db=None, min_sn=0.8, konusma_pay=0.25):
    """-> [(bas, bit)] sessiz aralıklar (sn). esik_db yoksa: medyan - 16 dB, en çok -38 dBFS."""
    if not db:
        return []
    if esik_db is None:
        s = sorted(db)
        esik_db = min(-38.0, s[len(s) // 2] - 16.0)
    konus = [(w["b"] - konusma_pay, w["e"] + konusma_pay) for w in (kelimeler or [])]
    sessiz = []
    for i, d in enumerate(db):
        t = i * adim
        sessiz.append(d < esik_db and not any(a <= t <= b for a, b in konus))
    out, bas = [], None
    for i, s in enumerate(sessiz + [False]):
        if s and bas is None:
            bas = i
        elif not s and bas is not None:
            if (i - bas) * adim >= min_sn:
                out.append((round(bas * adim, 3), round(i * adim, 3)))
            bas = None
    return out


def _kes_cikar(parca, kes):
    """parca=(a,b) içinden kes=(c,d) aralığını çıkarır -> kalan parçalar."""
    a, b = parca
    c, d = kes
    if d <= a or c >= b:
        return [parca]
    r = []
    if c > a:
        r.append((a, c))
    if d < b:
        r.append((d, b))
    return r


def kesim_plani(pencere, sessiz, koru, pay=0.12, en_az_kesim=0.5, min_kalan=None, kare=None):
    """pencere=(bas,bit) ana akış; sessiz ve koru aralık listeleri -> tutulacak parçalar [(a,b)] (kaynak sn).
    Her sessiz aralıktan her iki uçtan `pay` kadar bırakılır; koru aralıklarına girenler çıkarılmaz; kesim en_az_kesim'den kısaysa
    atlanır. min_kalan: ana akış toplam süre alt sınırı (en uzun boşluklar önce kesilir). kare: kare süresi, sınırlar ona yuvarlanır."""
    kesimler = []
    for a, b in sessiz:
        a, b = a + pay, b - pay
        a, b = max(a, pencere[0]), min(b, pencere[1])
        parcalar = [(a, b)]
        for ka, kb in koru:
            yeni = []
            for p in parcalar:
                yeni += _kes_cikar(p, (ka, kb))
            parcalar = yeni
        kesimler += [p for p in parcalar if p[1] - p[0] >= en_az_kesim]
    kesimler.sort(key=lambda p: p[0] - p[1])  # en uzun önce
    toplam = pencere[1] - pencere[0]
    secilen = []
    for p in kesimler:
        if min_kalan is not None and toplam - (p[1] - p[0]) < min_kalan:
            continue
        secilen.append(p)
        toplam -= p[1] - p[0]
    secilen.sort()
    tut, imle = [], pencere[0]
    for a, b in secilen:
        if kare:
            a, b = round(a / kare) * kare, round(b / kare) * kare
        if a > imle:
            tut.append((imle, a))
        imle = max(imle, b)
    if pencere[1] > imle:
        tut.append((imle, pencere[1]))
    return [(round(a, 3), round(b, 3)) for a, b in tut if b - a > 0.05]


def kaynaktan_cikti(parcalar, t):
    """Kaynak sn -> ana akış çıktı sn (kesilmiş aralığa düşerse None)."""
    o = 0.0
    for a, b in parcalar:
        if a - 1e-6 <= t <= b + 1e-6:
            return o + (t - a)
        o += b - a
    return None
