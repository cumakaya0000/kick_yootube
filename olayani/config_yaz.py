"""config.yaml'a güvenli yazım: ruamel (yorum/sıra korunur) + süreçler arası kilit + atomik değiştirme (tmp -> os.replace).
Bölüm adı noktalı olabilir ('gecmis' ya da 'oto_edit.zoom'). Değer None -> anahtar silinir."""
import os
from pathlib import Path

from . import saglam, sistem

_TEMEL = (str, int, float, bool, type(None))


def _temiz(v, derin=0):
    if derin > 8:
        raise ValueError("çok derin")
    if isinstance(v, _TEMEL):
        return v
    if isinstance(v, (list, tuple)):
        return [_temiz(x, derin + 1) for x in v]
    if isinstance(v, dict):
        return {str(k): _temiz(x, derin + 1) for k, x in v.items()}
    raise ValueError(f"desteklenmeyen değer türü: {type(v).__name__}")


def _ruamel():
    from ruamel.yaml import YAML
    y = YAML(typ="rt")
    y.preserve_quotes = True
    y.width = 4096
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def yaz(yol, bolum, alan, izinli=None):
    """yol: config.yaml. alan: {anahtar: değer}. izinli: verilirse yalnız bu anahtarlar (kümesi/sözlüğü). -> (yazilan, silinen, atlanan) listeleri."""
    yol = Path(yol)
    parcalar = [p for p in str(bolum).split(".") if p]
    if not parcalar or not all(p.replace("_", "").isalnum() for p in parcalar):
        raise ValueError("Geçersiz bölüm adı.")
    yazilan, silinen, atlanan = [], [], []
    with open(yol.with_name(yol.name + ".kilit"), "a+") as kf:
        sistem.dosya_kilitle(kf)
        y = _ruamel()
        with open(yol, encoding="utf-8") as f:
            veri = y.load(f)
        hedef = veri
        for p in parcalar:
            if hedef.get(p) is None or not hasattr(hedef.get(p), "items"):
                hedef[p] = {}
            hedef = hedef[p]
        for k, v in alan.items():
            if (izinli is not None and k not in izinli) or not isinstance(k, str):
                atlanan.append(k)
                continue
            if v is None:
                if k in hedef:
                    del hedef[k]
                    silinen.append(k)
                continue
            try:
                hedef[k] = _temiz(v)
            except ValueError:
                atlanan.append(k)
                continue
            yazilan.append(k)
        gecici = saglam.gecici_ad(yol)
        with open(gecici, "w", encoding="utf-8") as f:
            y.dump(veri, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(gecici, yol)
    return yazilan, silinen, atlanan
