"""Tek anahtar: config.yaml `sinirlar.acik` (varsayılan KAPALI). Kapalıyken saatlik/günlük indirme, tarama ve önizleme veri
sınırları uygulanmaz (sayaçlar sürer). 403/429 beklemesi, tek indirme, 3 engelde durma, disk <2 GB ve artan bekleme HER ZAMAN sürer.
Her çağrıda dosya değişim zamanına bakar (ucuz); süreçler yeniden başlamadan yeni değeri görür."""
import yaml

from . import kick_api

_onbellek = {"anahtar": None, "deger": False}


def acik() -> bool:
    yol = kick_api.KOK / "config.yaml"
    try:
        st = yol.stat()
        anahtar = (str(yol), st.st_mtime_ns, st.st_size)
        if _onbellek["anahtar"] != anahtar:
            with open(yol, encoding="utf-8") as f:
                _onbellek.update(anahtar=anahtar, deger=bool(((yaml.safe_load(f) or {}).get("sinirlar") or {}).get("acik", False)))
        return _onbellek["deger"]
    except (OSError, yaml.YAMLError):
        return False


def ayarla(acik_mi: bool) -> bool:
    from . import config_yaz
    config_yaz.yaz(kick_api.KOK / "config.yaml", "sinirlar", {"acik": bool(acik_mi)}, {"acik"})
    return acik()
