"""Ses durakları ve isteğe bağlı Whisper segmentleriyle doğal kesit sınırları."""
import math

import numpy as np


def duraklari_bul(db, adim=0.1, en_az_sn=0.5):
    """dB serisinden belirgin durakları [(baş, bit), ...] bulur.

    Eşik klibin düşük enerji tabanı ile aktif ses seviyesi arasından seçilir.
    Düz/sessiz bir klipte sahte durak üretmemek için en az 8 dB dinamik aralık ister.
    """
    x = np.asarray(db, dtype=float)
    x = x[np.isfinite(x)]
    if not len(x) or adim <= 0:
        return []
    taban, aktif = np.percentile(x, [8, 75])
    fark = float(aktif - taban)
    if fark < 8:
        return []
    esik = taban + min(16.0, max(6.0, fark * 0.32))
    sessiz = x <= esik
    en_az = max(1, math.ceil(en_az_sn / adim))
    out, bas = [], None
    for i, quiet in enumerate(sessiz):
        if quiet and bas is None:
            bas = i
        elif not quiet and bas is not None:
            if i - bas >= en_az:
                out.append((bas * adim, i * adim))
            bas = None
    if bas is not None and len(sessiz) - bas >= en_az:
        out.append((bas * adim, len(sessiz) * adim))
    return out


def _segment_bas(segmentler, an, alt, ust):
    """Aralıkta en erken Whisper segment başlangıcı; yerel saniye döndürür."""
    if not segmentler:
        return None
    aday = [float(s["bas"]) for s in segmentler if alt <= float(s.get("bas", -1)) <= ust
            and float(s.get("bit", 0)) <= an + 0.25]
    return min(aday) if aday else None


def _segment_bit(segmentler, hedef, alt, ust):
    if not segmentler:
        return None
    aday = [float(s["bit"]) for s in segmentler if alt <= float(s.get("bit", -1)) <= ust]
    return min(aday, key=lambda x: abs(x - hedef)) if aday else None


def sinirlari_sec(db, olay_sn, bitis_sn, on_pay_sn, tepki_sn=None, *, adim=0.1,
                  segmentler=None, min_kurulum_sn=3.0, min_durak_sn=0.5):
    """Yerel geniş dosyaya göre kesim sınırları ve nedenleri döndürür.

    `olay_sn`, `bitis_sn` ve `tepki_sn` geniş dosyanın başlangıcından itibaren saniyedir.
    Bulgu yetersizse eski sabit pencere kullanılır.
    """
    olay_sn, bitis_sn = float(olay_sn), float(bitis_sn)
    alt = max(0.0, olay_sn - float(on_pay_sn))
    ust = max(alt, olay_sn - min_kurulum_sn)
    bas, bas_nedeni = alt, "yedek"
    bit, bit_nedeni = olay_sn + bitis_sn, "yedek"
    duraklar = duraklari_bul(db, adim, min_durak_sn)

    onceki = [(b, e) for b, e in duraklar if alt <= e <= ust]
    if onceki:
        _, durak_biti = max(onceki, key=lambda p: p[1])
        bas = durak_biti
        bas_nedeni = "duraktan_baslangic"
        wbas = _segment_bas(segmentler, olay_sn, max(alt, bas - 0.5), min(ust, bas + 0.5))
        if wbas is not None:
            bas, bas_nedeni = wbas, "cumle_baslangici"
    else:
        wbas = _segment_bas(segmentler, olay_sn, alt, ust)
        if wbas is not None:
            bas, bas_nedeni = wbas, "cumle_baslangici"

    tepki = float(tepki_sn) if tepki_sn is not None else olay_sn
    sonraki = [(b, e) for b, e in duraklar if b >= tepki and b < bit]
    if sonraki:
        durak_bas, _ = min(sonraki, key=lambda p: p[0])
        aday_bit = min(bit, durak_bas + 0.3)
        wbit = _segment_bit(segmentler, durak_bas, max(tepki, durak_bas - 1.2), durak_bas + 0.5)
        if wbit is not None:
            bit = min(bit, wbit)
            bit_nedeni = "cumle_sonu"
        else:
            bit, bit_nedeni = aday_bit, "duraklama_sonu"
    elif segmentler:
        wbit = _segment_bit(segmentler, bit, tepki, bit)
        if wbit is not None:
            bit, bit_nedeni = wbit, "cumle_sonu"

    # İlk yarım saniyeden uzun sessiz girişi kırp; doğal başlangıcın 0.5 sn öncesini koru.
    for durak_bas, durak_bit in duraklar:
        if durak_bas <= bas + 0.05 and durak_bit > bas + 0.5:
            bas = min(durak_bit, bas + 0.5)
            if bas_nedeni == "yedek":
                bas_nedeni = "sessiz_giris_kirpildi"
            break
    bit = max(bas + 0.1, bit)
    return {"bas_sn": round(bas, 2), "bit_sn": round(bit, 2),
            "baslangic_nedeni": bas_nedeni, "bitis_nedeni": bit_nedeni,
            "duraklar": duraklar, "durak_orani": round(sum(e - b for b, e in duraklar) / max(len(db) * adim, 0.1), 3)}
