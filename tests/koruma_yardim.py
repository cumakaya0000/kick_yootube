"""Gerçek proje köküne (data/, output/) önizleme testlerinin yazmadığını denetleyen özet yardımcıları."""
import os
from pathlib import Path

# Kesin korunan yollar: bunlarda HİÇBİR değişiklik olmamalı (liste + mtime + boyut).
KESIN = ("data/onbellek", "data/onizleme_kullanim.json", "data/an_isaretleri.jsonl")
# Dinleyici/arayüz canlı çalışırken bu klasörler meşru olarak değişebilir; testten sızıntı = test adı (tst*) taşıyan dosyalar.
IZLENEN = ("data/chat_logs", "data/klip_linkleri", "output")


def _durum(p):
    try:
        st = os.stat(p)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _agac(yol):
    yol = Path(yol)
    if not yol.exists():
        return {}
    if yol.is_file():
        return {str(yol): _durum(yol)}
    return {str(p): _durum(p) for p in sorted(yol.rglob("*"))}


def onizleme_ozeti(kok):
    kok = Path(kok)
    kesin = {a: _agac(kok / a) for a in KESIN}
    tst = {}
    for a in IZLENEN:
        tst[a] = sorted(str(p) for p in _agac(kok / a) if "tst" in Path(p).name.lower() or "tstyay" in Path(p).parent.name)
    return {"kesin": kesin, "tst": tst}


def log_sayilari(kok):
    """Gerçek log dosyalarında test sızıntısı işaretleri: (kesit.log 'kesit motoru başladı', onizleme.log 'sahte=False')."""
    def say(ad, metin):
        try:
            return sum(metin in s for s in (Path(kok) / "logs" / ad).read_text(encoding="utf-8", errors="ignore").splitlines())
        except OSError:
            return 0
    return {"kesit": say("kesit.log", "kesit motoru başladı"), "onizleme": say("onizleme.log", "sahte=False")}
