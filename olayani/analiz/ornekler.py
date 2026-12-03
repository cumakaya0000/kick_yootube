"""Kanalın zevkini LLM'e öğreten kısa örnekler + önbellekler (transkript, aday sonuçları).
Örnekler: kullanıcının 'gerçek' etiketlediği olaylar (transkript özeti) + altın örnek; 'sahte' etiketlerden 1-2 olumsuz örnek (sebep metni).
LEAVE-ONE-OUT: puanlanan adayın kendisi (ve aynı olay) örneklerde asla yer almaz.
Önbellek: data/analiz/aday_onbellek.json  {kararli_anahtar: {segmentler, tepe, sure, sinyal:{chat,ses,transkript,chat_var}, llm, sinyal_puani}}"""
import json
import os
import re

from ..kick_api import KOK
from .etiket_agirlik import teknik_mi

ONBELLEK = KOK / "data" / "analiz" / "aday_onbellek.json"
ETIKETLER = KOK / "data" / "etiketler.jsonl"
ALTIN_ANAHTAR = "ALTIN"
ALTIN_NEDEN = ("Yayın sonunda yayıncı beklenmedik, ayıp bir kulüp şakası yapıp kahkahaya boğuldu ve 'yayından sonra gideyim' dedi; "
               "kısa, bağlam gerektirmeyen, paylaşılacak bir an.")
_KIMLIK = re.compile(r"^(\d{4}-\d{2}-\d{2})/\d+_([^_]+)_(\d{2}-\d{2}-\d{2})_puan")


def anahtar(kimlik):
    """'2026-11-27/001_burakoyunda_00-00-49_puan6' -> '2026-11-27|burakoyunda|00-00-49' (puan değişse de sabit); ALTIN... -> 'ALTIN'."""
    if str(kimlik).startswith(ALTIN_ANAHTAR):
        return ALTIN_ANAHTAR
    m = _KIMLIK.match(str(kimlik))
    return "|".join(m.groups()) if m else str(kimlik)


def oku():
    try:
        return json.loads(ONBELLEK.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def yaz(veri):
    ONBELLEK.parent.mkdir(parents=True, exist_ok=True)
    g = ONBELLEK.with_name(f"aday_onbellek.json.{os.getpid()}.tmp")
    g.write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
    os.replace(g, ONBELLEK)


def kaydet(kimlik, **alan):
    v = oku()
    v.setdefault(anahtar(kimlik), {}).update(alan)
    yaz(v)


def _etiketler():
    son = {}
    try:
        for s in ETIKETLER.read_text(encoding="utf-8").splitlines():
            if s.strip():
                try:
                    e = json.loads(s)
                    son[e["olay_id"]] = e
                except (ValueError, KeyError, TypeError):
                    continue
    except OSError:
        pass
    return list(son.values())


def _anahtar_olay_id(olay_id):
    """'burakoyunda_2026-11-27_00-00-49' -> '2026-11-27|burakoyunda|00-00-49'."""
    m = re.match(r"^(.+)_(\d{4}-\d{2}-\d{2})_(\d{2}-\d{2}-\d{2})$", olay_id or "")
    return f"{m.group(2)}|{m.group(1)}|{m.group(3)}" if m else None


def _parca(c, kac=5):
    segs = c.get("segmentler") or []
    tepe = c.get("tepe")
    if tepe is not None:
        segs = [s for s in segs if tepe - 9 <= s["bas"] <= tepe + 5] or segs
    return " / ".join(s["metin"][:80] for s in segs[:kac])


def ornek_metni(haric_kimlik, en_cok_gercek=3, en_cok_sahte=2):
    """İstem için örnek bloğu ('' = örnek yok). haric_kimlik: puanlanan aday (örneklerden çıkarılır)."""
    haric = anahtar(haric_kimlik)
    onb = oku()
    iyi, kotu = [], []
    if haric != ALTIN_ANAHTAR and onb.get(ALTIN_ANAHTAR, {}).get("segmentler"):
        iyi.append(f'- Konuşma: "{_parca(onb[ALTIN_ANAHTAR])}" -> İYİ ÖRNEK: {ALTIN_NEDEN}')
    for e in sorted(_etiketler(), key=lambda e: e.get("etiket_zamani", ""), reverse=True):
        k = _anahtar_olay_id(e.get("olay_id"))
        if not k or k == haric:
            continue
        if e.get("etiket") == "gercek" and len(iyi) < en_cok_gercek + (1 if haric != ALTIN_ANAHTAR else 0):
            c = onb.get(k)
            if c and c.get("segmentler"):
                iyi.append(f'- Konuşma: "{_parca(c)}" -> İYİ ÖRNEK: kanal sahibi bu anı gerçek olay olarak işaretledi.')
        elif e.get("etiket") == "sahte" and e.get("sebep") and not teknik_mi(e["sebep"]) and len(kotu) < en_cok_sahte:
            c = onb.get(k) or {}
            konusma = f'Konuşma: "{_parca(c, 3)}" -> ' if c.get("segmentler") else ""
            kotu.append(f"- {konusma}KÖTÜ ÖRNEK: kanal sahibi bunu elemiş, sebep: {e['sebep']}.")
    if not iyi and not kotu:
        return ""
    return "Kanalın zevki için örnekler (bunlar başka kesitler; bu kesitle karıştırma):\n" + "\n".join(iyi + kotu) + "\n\n"
