"""Chat boşluğu kaydı (HEDEF E-e): tünel kopması / geçişi sırasında gelmeyen (kaybolmuş olabilecek) mesaj aralıkları.

Dosya: data/chat_bosluklari.jsonl (satır başına bir kayıt; ayrı yayıncı satırları):
  {"yayinci", "baslangic": epoch, "bitis": epoch, "sure_sn", "baslangic_saat": "2026-11-30T21:04:05+03:00", "neden"}
neden: tunel_kopma | tunel_gecis (proxy/sağlayıcı değişimi) | sessizlik (tünel sağlıklı ama uzun süre mesaj yok; yalnız bilgi)
Nasıl bulunur: webhook alıcısı her yayıncının son mesaj zamanını tutar; yeni mesaj geldiğinde aradaki süre eşiği aşmışsa ve
tünel tutucunun bildirdiği kopma aralıklarından biriyle kesişiyorsa kayıt yazılır. Kick'ten geçmiş chat çekilemediği için
'telafi' yoktur; boşluk arayüzde/raporda gösterilir. Gizli bilgi içermez."""
import json
import threading
import time
from datetime import datetime

from . import sistem
from .kick_api import KOK

DOSYA = KOK / "data" / "chat_bosluklari.jsonl"
_kilit = threading.Lock()


def _tr():
    from .tespit import TR
    return TR


def kaydet(yayinci, baslangic, bitis, neden):
    """Boşluğu ekler. Aynı (yayıncı, başlangıç sn) ikinci kez yazılmaz. Dönüş: yazılan kayıt ya da None."""
    kayit = {"yayinci": yayinci, "baslangic": round(float(baslangic), 1), "bitis": round(float(bitis), 1),
             "sure_sn": round(float(bitis) - float(baslangic), 1),
             "baslangic_saat": datetime.fromtimestamp(baslangic, _tr()).isoformat(timespec="seconds"), "neden": neden}
    with _kilit:
        for r in oku(None, _kilitsiz=True)[-50:]:
            if r.get("yayinci") == yayinci and int(r.get("baslangic", 0)) == int(baslangic):
                return None
        DOSYA.parent.mkdir(parents=True, exist_ok=True)
        with open(DOSYA, "a", encoding="utf-8") as f:
            sistem.dosya_kilitle(f)
            try:
                f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
            finally:
                sistem.dosya_kilidi_birak(f)
    return kayit


def oku(gun=None, _kilitsiz=False):
    """Kayıtlar (eskiden yeniye). gun 'YYYY-AA-GG' (Kick/Türkiye saati) ise yalnız o günün başlayan boşlukları."""
    try:
        satirlar = DOSYA.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for s in satirlar:
        try:
            r = json.loads(s)
        except ValueError:
            continue
        if gun and not str(r.get("baslangic_saat", "")).startswith(gun):
            continue
        out.append(r)
    return out


def kesisen_kopma(kopmalar, bas, bit):
    """kopmalar: [{"bas","bit"(None=sürüyor),"neden"}]. [bas, bit] ile kesişen ilk kopma ya da None."""
    for k in kopmalar or []:
        kb, ke = k.get("bas"), k.get("bit")
        if kb is None:
            continue
        if kb <= bit and (ke is None or ke >= bas):
            return k
    return None


class Izleyici:
    """Webhook alıcısına takılır: mesaj(slug, onceki_zaman, simdi) → gerekirse boşluk kaydı."""

    def __init__(self, esik_sn=30, kopmalar_fn=None, onbellek_sn=5.0):
        self.esik = esik_sn
        self._fn = kopmalar_fn or self._tunel_kopmalari
        self._onbellek_sn = onbellek_sn
        self._son_okuma = 0.0
        self._kopmalar = []
        self.yazilan = 0

    @staticmethod
    def _tunel_kopmalari():
        from . import tunel_servisi
        return (tunel_servisi.durum_oku() or {}).get("kopmalar") or []

    def kopmalar(self):
        if time.time() - self._son_okuma > self._onbellek_sn:
            try:
                self._kopmalar = self._fn() or []
            except Exception:      # noqa
                self._kopmalar = []
            self._son_okuma = time.time()
        return self._kopmalar

    def mesaj(self, slug, onceki, simdi=None):
        simdi = simdi or time.time()
        if not onceki or simdi - onceki < self.esik:
            return None
        k = kesisen_kopma(self.kopmalar(), onceki, simdi)
        if not k:
            return None
        r = kaydet(slug, onceki, simdi, k.get("neden") or "tunel_kopma")
        if r:
            self.yazilan += 1
        return r
