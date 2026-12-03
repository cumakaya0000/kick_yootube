# Mantık cumakaya0000/kick (Apache-2.0) YouTube servislerinden uyarlanmıştır; kod yeniden yazılmıştır.
"""Kod düzeyinde güvence kontrolleri (testler ve 'Hakkında' için): bu pakette YouTube'dan bir şey SİLEN çağrı ve
otomatik 'public'/publishAt atayan kod yoktur. Kaynak taranır; desenler parçalı yazıldığından bu dosya kendini yakalamaz."""
import re
from pathlib import Path

_D = "del" + "ete"
SILME_DESENLERI = [r"\.\s*%s\s*\(" % _D, r"%s\w*\s*\(\s*(id|videoId|playlistId)" % _D, r"videos\(\)\s*\.\s*%s" % _D,
                   r"\.\s*trash\s*\(", r"\.\s*remove\s*\(\s*(id|video)"]
OTOMATIK_DESENLERI = [r"publish" + r"At", r"[\"']privacyStatus[\"']\s*:\s*[\"']public[\"']", r"[\"']privacyStatus[\"']\s*:\s*[\"']unlisted[\"']"]
KENDI = {"guvenlik.py"}


def _kaynaklar():
    for p in sorted(Path(__file__).parent.glob("*.py")):
        if p.name not in KENDI:
            yield p.name, p.read_text(encoding="utf-8").splitlines()


def _tara(desenler):
    bulunan = []
    for ad, satirlar in _kaynaklar():
        for n, s in enumerate(satirlar, 1):
            kod = s.split("#")[0]
            if any(re.search(d, kod) for d in desenler):
                bulunan.append("%s:%d" % (ad, n))
    return bulunan


def silme_cagrisi_yok_mu():
    """True = pakette silme API çağrısı yok. Kanıt için bulunanlar: silme_cagrilari()"""
    return not _tara(SILME_DESENLERI)


def silme_cagrilari():
    return _tara(SILME_DESENLERI)


def otomatik_acik_yayin_yok_mu():
    """True = kodda sabit 'public'/'unlisted' atama ve publishAt yok (gizlilik yalnız kullanıcı onayıyla kuyruk.gizlilik_normalle'den geçer)."""
    return not _tara(OTOMATIK_DESENLERI)


def kontrol():
    return {"silme_yok": silme_cagrisi_yok_mu(), "otomatik_acik_yayin_yok": otomatik_acik_yayin_yok_mu(),
            "silme_bulunan": silme_cagrilari()}
