"""Video başlığı + açıklaması: <olay>/yayin_metni.json. Kullanıcı kendisi yazar; isterse yerel yapay zekâ videoya göre yazar (ayrı istem, sıkı denetim,
kötü çıktıda yeniden dener, olmazsa şablon). Kullanıcının elle yazdığı metin sorulmadan ezilmez.
{"baslik","aciklama","tesekkur","hashtagler","etiketler","kaynak":"elle|llm|sablon|''","elle_duzenlendi":bool}
aciklama = gövde (hesap listesi ve hashtag YOK); tam metin = tam_aciklama(): gövde + uyarı cümlesi + hashtagler + (config aciklama_sonu) + teşekkür (en altta)."""
import difflib
import json
import os
import random
import re
import tempfile
import time
from pathlib import Path

from . import hesaplar, sistem
from .youtube import oneri

DOSYA = "yayin_metni.json"
KAYNAKLAR = ("elle", "llm", "sablon")
KONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
BOS_KALIP_RE = re.compile(
    r"izlemeye de[ğg]er|ka[çc][ıi]rmay[ıi]n|izlemeyi unutmay|mutlaka izle|izleyin|merak ediyorsan|bu (?:videoda|kesitte|klipte)|i[şs]te |"
    r"keyifli bir|e[ğg]lenceli bir (?:an|kesit|video)|harika bir (?:an|video)|unutulmaz|muhte[şs]em|efsane|inan[ıi]lmaz|"
    r"be[ğg]en|abone|yorum yapmay|yorumlara yaz|payla[şs]may[ıi] unutma|dakikalar|kahkaha(?:lar)? at[ıi]r|duygu dolu|dolu dolu|"
    r"keyfini [çc][ıi]kar|ilgin[çc] bir|bir (?:anda|an) geli[şs]ti|olaylar geli[şs]ti|dikkat [çc]ekici|ekran[ıi]n[ıi]za|komik anlar|hayranlar i[çc]in|yeni ba[şs]lang[ıi][çc]", re.I)
SEMA = {"type": "object", "additionalProperties": False, "required": ["baslik", "aciklama", "hashtagler"],
        "properties": {"baslik": {"type": "string"}, "aciklama": {"type": "string"},
                       "hashtagler": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 5}}}
SISTEM = (
    "Sen Türkçe YouTube Shorts başlık ve açıklaması yazan, sade konuşan bir editörsün. Kanal bir Kick yayın kesit/hayran kanalıdır. KURALLAR:\n"
    "1) YALNIZCA verilen konuşma, olay özeti, chat bilgisi ve kullanıcı notuna dayan. Orada olmayan olay, sayı, isim, alıntı, yer yazma. Emin değilsen genel ama doğru yaz. Chat tepkisini yalnızca verilen mesajlardan çıkar; destek, üzüntü, hayranların hissi gibi duyguları uydurma.\n"
    "2) baslik: 25-60 karakter, yayıncının adı bir kez geçsin, videoda NE OLDUĞUNU somut söylesin, sonucu tamamen söyleme. Soru ya da düz cümle olabilir. Büyük harfle bağırma, emoji yok, noktalı virgül yok.\n"
    "3) aciklama: en çok 2 kısa cümle (toplam 60-260 karakter). Günlük, doğal konuşma Türkçesi; kitap dili, abartı, şiirsel cümle yok. İlk cümle ne olduğunu anlatsın, ikincisi (isteğe bağlı) tek bir somut ayrıntı. Başlığı aynen tekrar etme.\n"
    "4) YASAK: 'izleyin', 'kaçırmayın', 'inanılmaz', 'muhteşem', 'efsane', 'abone ol', 'beğen', 'bu videoda', 'işte' gibi boş kalıplar; clickbait; "
    "'resmi', 'onaylı', 'iş birliği' gibi ifadeler; link, @etiket, # işareti ve emoji açıklamada olmasın.\n"
    "5) Chat'ten nick yazma; küfür, hakaret, kişisel bilgi yok; yayıncıyı küçük düşürme.\n"
    "6) hashtagler: 3-5 adet, # işaretiyle, yayıncı adı + kick + konu.\n"
    "Kullanıcının notu varsa onu öncelikle dikkate al. Konuşma dökümü hatalı olabilir; anlamsız kısımları yok say.")


# ---------------------------------------------------------------- dosya
def _yol(klasor):
    return Path(klasor) / DOSYA


def _slug(klasor):
    return oneri.olay_bilgisi(klasor)["slug"]


def _temiz(s, tek_satir=False, en_cok=5000):
    s = KONTROL_RE.sub("", str(s or "")).replace("\r\n", "\n").replace("\r", "\n").strip()
    if tek_satir:
        s = re.sub(r"\s+", " ", s)
    return s[:en_cok]


def _varsayilan(klasor):
    try:
        tes = hesaplar.tesekkur_metni(_slug(klasor))
    except (hesaplar.HesapHatasi, OSError, ValueError):
        tes = ""
    return {"baslik": "", "aciklama": "", "tesekkur": tes, "hashtagler": [], "etiketler": [], "kaynak": "", "elle_duzenlendi": False}


def oku(klasor):
    """-> {"baslik","aciklama","tesekkur","hashtagler","etiketler","kaynak","elle_duzenlendi"}; dosya yoksa boş alanlar + güncel teşekkür."""
    v = _varsayilan(klasor)
    try:
        d = json.loads(_yol(klasor).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return v
    if not isinstance(d, dict):
        return v
    for k in ("baslik", "aciklama", "tesekkur"):
        if isinstance(d.get(k), str) and (d[k] or k != "tesekkur"):
            v[k] = d[k]
    for k in ("hashtagler", "etiketler"):
        if isinstance(d.get(k), list):
            v[k] = [str(x) for x in d[k] if isinstance(x, str)]
    if d.get("kaynak") in KAYNAKLAR:
        v["kaynak"] = d["kaynak"]
    v["elle_duzenlendi"] = bool(d.get("elle_duzenlendi"))
    return v


def _yaz_ham(klasor, d):
    yol = _yol(klasor)
    fd, g = tempfile.mkstemp(dir=str(yol.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(g, yol)
    finally:
        if os.path.exists(g):
            os.unlink(g)


def yaz(klasor, **alan):
    """Verilen alanları günceller (baslik, aciklama, tesekkur, hashtagler, etiketler, kaynak). Kaynak verilmezse yazılan metin "elle" sayılır
    (elle_duzenlendi=True). -> güncel kayıt"""
    d = oku(klasor)
    metin_degisti = False
    if "baslik" in alan:
        d["baslik"], metin_degisti = _temiz(alan["baslik"], True, 100), True
    if "aciklama" in alan:
        d["aciklama"], metin_degisti = _temiz(alan["aciklama"], False, 5000), True
    if "tesekkur" in alan:
        d["tesekkur"], metin_degisti = _temiz(alan["tesekkur"], False, 1500), True
    if "hashtagler" in alan and isinstance(alan["hashtagler"], (list, tuple)):
        d["hashtagler"] = [h for h in (oneri._hashtag(_temiz(x, True, 40)) for x in alan["hashtagler"] if isinstance(x, str)) if h][:10]
        metin_degisti = True
    if "etiketler" in alan and isinstance(alan["etiketler"], (list, tuple)):
        d["etiketler"] = [_temiz(x, True, 40) for x in alan["etiketler"] if isinstance(x, str) and x.strip()][:15]
    k = alan.get("kaynak")
    if k in KAYNAKLAR:
        d["kaynak"] = k
        d["elle_duzenlendi"] = k == "elle"
    elif metin_degisti:
        d["kaynak"], d["elle_duzenlendi"] = "elle", True
    d["guncelleme"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    _yaz_ham(klasor, d)
    return {k2: v for k2, v in d.items() if k2 != "guncelleme"}


def tam_aciklama(klasor):
    """YouTube'a giden tam açıklama: gövde, uyarı cümlesi (yoksa eklenir), hashtagler, config aciklama_sonu, EN ALTTA teşekkür bölümü."""
    d = oku(klasor)
    parcalar = [d["aciklama"].strip()]
    if oneri.DISCLAIMER not in d["aciklama"]:
        parcalar.append(oneri.DISCLAIMER)
    if d["hashtagler"]:
        parcalar.append(" ".join(d["hashtagler"][:5]))
    sonu = oneri.aciklama_sonu()[0]
    if sonu:
        parcalar.append(sonu)
    if d["tesekkur"].strip():
        parcalar.append(d["tesekkur"].strip())
    return "\n\n".join(p for p in parcalar if p)


# ---------------------------------------------------------------- yapay zekâ
def _yazar_modeli():
    """data/modeller/aciklama/*.gguf varsa ilki, yoksa None (Gemma)."""
    try:
        from .analiz import modeller
        return next(iter(sorted((modeller.dizin() / "aciklama").glob("*.gguf"))), None)
    except Exception:       # noqa
        return None


def esikler():
    """(başlama_mb, durdurma_mb): ağır yapay zekâ işi boş bellek >= başlama iken açılır, < durdurma iken kapanır (config analiz.min_bos_mb / durdur_bos_mb; 4000 / 700)."""
    a = {}
    try:
        from .kick_api import ayar_oku
        a = ayar_oku().get("analiz") or {}
    except Exception:       # noqa
        pass
    def sayi(k, v):
        x = a.get(k, v)
        return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 else v
    return int(sayi("min_bos_mb", 4000)), int(sayi("durdur_bos_mb", 700))


def llm_hazir_mi():
    if os.environ.get("OLAYANI_YOUTUBE_LLM", "") == "0":
        return False
    try:
        from .analiz import modeller
        return bool(modeller.yol("llama_cpp") and (_yazar_modeli() or modeller.yol("gemma")))
    except Exception:       # noqa
        return False


def sunucu_ac():
    """Yazar için llama-server açar (yazar modeli varsa o). Çağıran durdurur."""
    from .analiz import llm
    s = llm.Sunucu(model_yolu=_yazar_modeli())
    s.baslat()
    return s


def _bilgi(klasor, not_metni):
    b = oneri.olay_bilgisi(klasor)
    k = Path(klasor)
    try:
        tr = (k / "transkript.txt").read_text(encoding="utf-8")
    except OSError:
        tr = ""
    nedn = oneri.o.json_oku(k / "neden_olay.json", {}) or {}
    b["transkript"] = tr[:1800]
    b["neden"] = str(nedn.get("gerekce") or "")[:400]
    b["not"] = _temiz(not_metni, False, 300).replace("\n", " ")
    from .uretim import grup
    b["chat"] = ", ".join(x for x in (b.get("chat") or "").split(", ") if x and not grup.hassas.kufur_mu(x))[:200]
    return b


def _istem(b, kacin):
    p = ["Yayıncı: %s" % b["ad"], "Olay özeti (otomatik analiz): %s" % (b["neden"] or "yok"),
         "Konuşma dökümü (kısaltılmış, hatalı olabilir):\n%s" % (b["transkript"] or "yok"), "Chat'te en çok yazılanlar: %s" % (b["chat"] or "yok")]
    if b["not"]:
        p.append("Kullanıcının notu (öncelikli): %s" % b["not"])
    son = [i["metin"] for i in oneri.son_metinler("baslik", 8)]
    if son:
        p.append("Son kullanılan başlıklar (benzerini yazma): " + " | ".join(son))
    if kacin:
        p.append("Önceki denemede şu sorunlar vardı, düzelt: " + "; ".join(kacin))
    return "\n\n".join(p) + "\n\nJSON ver: baslik, aciklama, hashtagler."


def _llm_cagir(sunucu, b, kacin, sicaklik):
    import requests
    govde = {"messages": [{"role": "system", "content": SISTEM}, {"role": "user", "content": _istem(b, kacin)}], "temperature": sicaklik,
             "max_tokens": 400, "stream": False, "seed": random.randrange(1 << 30),
             "response_format": {"type": "json_schema", "json_schema": {"name": "yayin_metni", "strict": True, "schema": SEMA}}}
    r = requests.post("http://127.0.0.1:%d/v1/chat/completions" % sunucu.port, json=govde, timeout=300, proxies={"http": None, "https": None})
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])


def _cumleler(m):
    return [c.strip() for c in re.split(r"(?<=[.!?…])\s+", m.strip()) if c.strip()]


def kontrol(baslik, aciklama, kaynak_metin, ad=""):
    """Üretilen metin için sorun listesi (boş = kabul). Boş kalıp, tekrar, yasak ifade, uydurma sayı/alıntı, biçim."""
    s = []
    baslik, aciklama = (baslik or "").strip(), (aciklama or "").strip()
    s += ["başlık: " + x for x in oneri.denetle("baslik", baslik)]
    if len(baslik) < 15:
        s.append("başlık çok kısa")
    if "#" in baslik or re.search(r"https?:|@\w", baslik):
        s.append("başlıkta #/link/@")
    if ad and baslik.lower().count(ad.lower()) > 1:
        s.append("yayıncı adı başlıkta iki kez")
    if oneri.tekrar_mi("baslik", baslik):
        s.append("başlık yakın zamanda kullanılmış")
    if not 60 <= len(aciklama) <= 360:
        s.append("açıklama 60-360 karakter olmalı")
    s += ["açıklama: " + x for x in oneri.denetle("ovgu", aciklama)]
    cs = _cumleler(aciklama)
    if len(cs) > 3:
        s.append("açıklama en çok 2-3 cümle")
    if re.search(r"https?:|www\.|@\w|#\w|\n\n", aciklama) or oneri._EMOJI.search(aciklama):
        s.append("açıklamada link/@/#/emoji/paragraf var")
    if BOS_KALIP_RE.search(aciklama) or BOS_KALIP_RE.search(baslik):
        s.append("boş kalıp ifade")
    norm = [re.sub(r"\W+", " ", c.lower()).strip() for c in cs]
    if len(set(norm)) < len(norm) or any(difflib.SequenceMatcher(None, a, b).ratio() > 0.75 for i, a in enumerate(norm) for b in norm[i + 1:]):
        s.append("cümleler birbirini tekrar ediyor")
    kel = [w for w in re.findall(r"\w+", aciklama.lower()) if len(w) > 3]
    if kel and len(set(kel)) / len(kel) < 0.65:
        s.append("aynı kelimeler çok tekrar ediyor")
    if difflib.SequenceMatcher(None, re.sub(r"\W+", " ", baslik.lower()), norm[0] if norm else "").ratio() > 0.8:
        s.append("açıklama başlığı tekrar ediyor")
    kaynak = (kaynak_metin or "").lower()
    for n in re.findall(r"\d+", baslik + " " + aciklama):
        if n not in kaynak:
            s.append("kaynakta olmayan sayı: " + n)
    for a in re.findall(r"[\"“«]([^\"”»]{3,80})[\"”»]", baslik + " " + aciklama):
        if a.lower() not in kaynak:
            s.append("kaynakta olmayan alıntı")
    return s


def _sablon(klasor, b, sorunlar):
    t = oneri.taslak_uret(olay_klasoru=klasor, llm=False)
    govde = "\n\n".join(x for x in (t["giris"], t["yorum_sorusu"]) if x)
    return {"baslik": t["baslik"], "aciklama": govde, "hashtagler": t["hashtagler"], "etiketler": t["etiketler"], "kaynak": "sablon"}


def uret(klasor, not_metni="", sunucu=None, uzerine_yaz=False, llm=None):
    """Videoya göre başlık + açıklama yazar ve kaydeder. Elle yazılmış metin varsa ve uzerine_yaz=False ise dokunmaz.
    sunucu: çalışan analiz.llm.Sunucu (yoksa kısa süreli açılır; model yoksa/bellek azsa şablon). llm=False yalnız şablon.
    -> yayin_metni kaydı + {"durum": "yazildi|atlandi", "sorunlar": [str], "deneme": int}"""
    klasor = Path(klasor)
    mevcut = oku(klasor)
    if mevcut["elle_duzenlendi"] and not uzerine_yaz:
        return dict(mevcut, durum="atlandi", sorunlar=["Elle yazılmış metin var; üzerine yazılmadı."], deneme=0)
    b = _bilgi(klasor, not_metni)
    kaynak_metin = " ".join([b["transkript"], b["neden"], b["chat"], b["not"], b["ad"], b["kanca"] or ""])
    sorunlar, sonuc, deneme = [], None, 0
    kullan = llm_hazir_mi() if llm is None else bool(llm)
    if kullan and sunucu is None:
        bos = sistem.bos_bellek_mb()
        if bos is not None and bos < esikler()[0]:
            sorunlar.append("Boş bellek az (%d MB); şablon kullanıldı, sonra tekrar denenebilir." % bos)
            kullan = False
    if kullan:
        acik = sunucu
        try:
            if acik is None:
                acik = sunucu_ac()
            kacin = []
            for deneme in range(1, 4):
                bos = sistem.bos_bellek_mb()
                if bos is not None and bos < esikler()[1]:
                    sorunlar.append("Boş bellek çok azaldı (%d MB); yapay zekâ bırakıldı." % bos)
                    break
                try:
                    L = _llm_cagir(acik, b, kacin, 0.5 + 0.2 * (deneme - 1))
                except Exception as e:      # noqa
                    sorunlar.append("LLM hatası: %s" % type(e).__name__)
                    break
                bas, ack = _temiz(L.get("baslik"), True, 120), _temiz(L.get("aciklama"), False, 600)
                kacin = kontrol(bas, ack, kaynak_metin, b["ad"])
                if not kacin:
                    ht = [h for h in (oneri._hashtag(x) for x in L.get("hashtagler") or [] if isinstance(x, str)) if h and not oneri.denetle("ovgu", h)][:5]
                    if len(ht) < 3:
                        ht = [x for x in (oneri._hashtag(b["ad"]), "#kick", "#yayınkesiti", "#shorts") if x]
                    sonuc = {"baslik": bas, "aciklama": ack, "hashtagler": ht, "etiketler": oneri._etiketler(b), "kaynak": "llm"}
                    break
                sorunlar.append("deneme %d reddedildi: %s" % (deneme, "; ".join(kacin[:3])))
        except (FileNotFoundError, RuntimeError, TimeoutError) as e:
            sorunlar.append("LLM açılamadı (%s); şablon kullanıldı." % type(e).__name__)
        finally:
            if acik is not None and sunucu is None:
                acik.durdur()
    if sonuc is None:
        sonuc = _sablon(klasor, b, sorunlar)
    kayit = yaz(klasor, baslik=sonuc["baslik"], aciklama=sonuc["aciklama"], hashtagler=sonuc["hashtagler"], etiketler=sonuc["etiketler"],
                tesekkur=hesaplar.tesekkur_metni(b["slug"]), kaynak=sonuc["kaynak"])
    return dict(kayit, durum="yazildi", sorunlar=sorunlar, deneme=deneme)
