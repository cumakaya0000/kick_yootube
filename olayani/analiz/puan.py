"""Birleşik video değeri puanı (0-100) — TASLAK. Bileşenler + kısa Türkçe gerekçe. Filtre yok, yalnız puan/sıra.
Girdi bileşenleri 0-1; transkript/LLM alanları hazır (yoksa yok sayılır, ağırlık yeniden dağıtılır)."""
from ..kick_api import ayar_oku

VARSAYILAN = {"chat_hiz": 20, "chat_tepki": 20, "chat_rutin": -5, "ses_yukselme": 15, "ses_bagirma": 10,
              "ses_onset": 10, "chat_klip": 15, "transkript": 0, "llm": 0}
ADLAR = {"chat_hiz": "chat hızı", "chat_tepki": "chat tepkisi", "ses_yukselme": "ses yükselmesi", "ses_bagirma": "bağırma",
         "ses_onset": "ani ses patlaması", "chat_klip": "izleyici klipleri", "transkript": "konuşma içeriği", "llm": "yorum analizi"}


def agirliklar():
    a = dict(VARSAYILAN)
    try:
        a.update({k: float(v) for k, v in ((ayar_oku().get("analiz") or {}).get("agirlik") or {}).items() if k in a})
    except Exception:
        pass
    return a


def _sinir(x):
    return max(0.0, min(1.0, float(x)))


def bilesenler(chat=None, ses=None, transkript=None, llm=None):
    """chat: chat_sinyal.puanla()['bilesen'] | None; ses: {'yukselme','bagirma','aki'} z-puanları (ses_sinyal.adaylar bilesen) | None.
    -> {ad: 0-1 ya da None (yok)}"""
    b = {k: None for k in VARSAYILAN}
    if chat:
        b["chat_hiz"] = chat.get("hiz", 0)
        tepkiler = sorted((chat.get(k, 0) for k in ("gulme", "sok", "klavye", "buyuk", "emote", "klip")), reverse=True)
        b["chat_tepki"] = _sinir(0.5 * tepkiler[0] + 0.2 * tepkiler[1] + 0.3 * chat.get("ortak_tepki", 0))
        b["chat_rutin"] = chat.get("rutin", 0)
        # Eski/dış çağrılar klip alanı vermiyorsa bu bileşen ağırlık paydasına
        # girmesin; chat_sinyal.puanla ise alanı her zaman üretir.
        b["chat_klip"] = _sinir(chat["klip"]) if "klip" in chat else None
    if ses:       # z-puanı 0 → 0, 6 ve üstü → 1
        b["ses_yukselme"] = _sinir(ses.get("yukselme", 0) / 6.0)
        b["ses_bagirma"] = _sinir(ses.get("bagirma", 0) / 6.0)
        b["ses_onset"] = _sinir(ses.get("aki", 0) / 6.0)
    if transkript is not None:
        b["transkript"] = _sinir(transkript)
    if llm is not None:
        b["llm"] = _sinir(llm)
    return b


def puan(chat=None, ses=None, transkript=None, llm=None, agirlik=None):
    """-> {'puan': 0-100, 'bilesen': {...}, 'gerekce': 'kısa metin'}. Hiç bileşen yoksa puan 0."""
    w = agirlik or agirliklar()
    b = bilesenler(chat, ses, transkript, llm)
    pozitif = {k: w[k] for k in b if b[k] is not None and w[k] > 0}
    toplam = sum(pozitif.values())
    if toplam <= 0:
        return {"puan": 0.0, "bilesen": b, "gerekce": "Henüz ölçülebilir sinyal yok."}
    katki = {k: b[k] * w[k] / toplam for k in pozitif}
    p = sum(katki.values())
    if b["chat_rutin"] is not None and w["chat_rutin"] < 0:
        p += w["chat_rutin"] / toplam * b["chat_rutin"]      # rutin oranı hafif düşürür
    p = max(0.0, min(1.0, p)) * 100
    en = sorted(katki, key=lambda k: -katki[k])[:3]
    parca = [f"{ADLAR[k]} ({b[k] * 100:.0f}/100)" for k in en if b[k] >= 0.15]
    g = ("Öne çıkan: " + ", ".join(parca) + ".") if parca else "Belirgin bir sinyal yok."
    if b["chat_rutin"] is not None and b["chat_rutin"] >= 0.4:
        g += " Chat'in çoğu rutin mesaj (selam/teşekkür/komut)."
    eksik = [ADLAR[k] for k in ("transkript", "llm") if b[k] is None and w[k] > 0]
    if eksik:
        g += " Henüz yok: " + ", ".join(eksik) + "."
    return {"puan": round(p, 1), "bilesen": {k: (None if v is None else round(v, 3)) for k, v in b.items()}, "gerekce": g}
