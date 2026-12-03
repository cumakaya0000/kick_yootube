# Mantık cumakaya0000/kick (Apache-2.0) YouTube servislerinden uyarlanmıştır; kod yeniden yazılmıştır.
"""LLM (yerel Gemma, llama-server) ile başlık / kanca / açıklama / etiket önerisi + kural denetimi + tekrar engeli.
Hepsi DÜZENLENEBİLİR TASLAKTIR; yüklemeden önce kullanıcı değiştirir. LLM yoksa sade şablonlar (tekrar etmeyen seçim).
Kurallar: docs/youtube_kurallari.md bölüm 8."""
import difflib
import json
import random
import re
import time
from pathlib import Path

from . import _ortak as o

SON = lambda: o.klasor() / "son_metinler.jsonl"      # noqa: E731
SON_SAYI = 50
DISCLAIMER = "Bu kanal bir kesit/hayran kanalıdır, yayıncıyla resmi bağlantısı yoktur."
GORUNEN_AD = {"elraenn": "Elraenn", "rraenee": "RRaenee", "pintipanda": "PintiPanda", "burakoyunda": "Burak Oyunda"}

# 'onaylı / resmi kanal / iş birliği / sponsorlu / official / partner' izlenimi veren ifadeler (üretilen metinlerde YASAK)
YASAK_IFADELER = [r"onayl[ıi]", r"resmi", r"resm[îi]", r"official", r"i[sş]\s*birli[ğg]i", r"\bpartner", r"sponsor", r"do[ğg]rulanm[ıi][sş]",
                  r"verified", r"yay[ıi]nc[ıi]n[ıi]n\s+kanal", r"yay[ıi]nc[ıi]\s+kanal[ıi]", r"kanal[ıi]ma", r"abone\s+olun", r"\bortak(l[ıi][ğg][ıi])?\b",
                  r"reklam", r"\bresm\b"]
CLICKBAIT = [r"sonu\s+[sş]ok", r"kimse\s+beklemiyordu", r"inanamayacaks[ıi]n[ıi]z", r"inanamayacaks[ıi]n", r"[sş]ok\s+son"]
_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿\U0001F000-\U0001F2FF]")


def _kucuk(s):
    return s.replace("İ", "i").replace("I", "ı").lower()


# ---------------------------------------------------------------- denetim
def denetle(tur, metin):
    """tur: baslik|kanca|ovgu|giris|soru. -> sorun listesi (boş = temiz)."""
    s, k = [], _kucuk(metin or "")
    if not (metin or "").strip():
        return ["boş"]
    for p in YASAK_IFADELER:
        if re.search(p, k):
            s.append("yasak ifade: " + p)
    for p in CLICKBAIT:
        if re.search(p, k):
            s.append("clickbait: " + p)
    if ";" in metin:
        s.append("noktalı virgül")
    if tur == "baslik":
        if len(metin) > 60:
            s.append("60 karakterden uzun")
        harfler = [c for c in metin if c.isalpha()]
        if harfler and sum(c.isupper() for c in harfler) / len(harfler) > 0.6:
            s.append("çok büyük harf")
        if sum(1 for w in re.findall(r"\w+", metin) if len(w) > 2 and w.isupper()) > 1:
            s.append("birden fazla BÜYÜK kelime")
        if len(_EMOJI.findall(metin)) > 1:
            s.append("birden fazla emoji")
    if tur == "kanca":
        n = len(metin.split())
        if not 2 <= n <= 6:
            s.append("kanca 2-6 kelime olmalı")
    if tur == "giris" and len(metin) > 240:
        s.append("giriş çok uzun")
    return s


def aciklama_denetle(aciklama):
    """Kullanıcının düzenlediği TAM açıklama için: sabit uyarı cümlesi ve link satırları denetim dışı, kalan metin yasak ifadelere bakılır."""
    govde = [ln for ln in (aciklama or "").splitlines() if "http" not in ln and "kick.com" not in _kucuk(ln) and DISCLAIMER not in ln]
    return denetle("ovgu", "\n".join(govde)) if any(g.strip() for g in govde) else []


def _norm(s):
    return re.sub(r"[^\w\s]", " ", _kucuk(s)).split()


def benzer_mi(a, b, esik=0.62):
    """Kalıp benzerliği: kelime kümesi Jaccard, karakter oranı, ya da aynı ilk iki kelime."""
    x, y = _norm(a), _norm(b)
    if not x or not y:
        return False
    j = len(set(x) & set(y)) / len(set(x) | set(y))
    r = difflib.SequenceMatcher(None, " ".join(x), " ".join(y)).ratio()
    return j >= esik or r >= 0.78 or (len(x) > 2 and len(y) > 2 and x[:2] == y[:2])


def son_metinler(tur=None, n=SON_SAYI):
    k = o.jsonl_oku(SON())
    if tur:
        k = [i for i in k if i.get("tur") == tur]
    return k[-n:]


def tekrar_mi(tur, metin, kalip=None):
    for i in son_metinler(tur):
        if benzer_mi(metin, i.get("metin", "")):
            return True
    if kalip:       # aynı kalıp son 10 kullanımda geçtiyse de tekrar say (şablon çeşitliliği)
        if any(i.get("kalip") == kalip for i in son_metinler(tur, 10)):
            return True
    if tur == "kanca":      # aynı açılış kelimesi son 10 kancada
        ac = (_norm(metin) or [""])[0]
        if any((_norm(i.get("metin", "")) or [None])[0] == ac for i in son_metinler("kanca", 10)):
            return True
    return False


def kullanildi_kaydet(meta, baslik=None):
    """Kuyruğa eklenen (kullanıcının onayladığı) metinleri geçmişe yazar; son SON_SAYI kalır. meta = taslak['kalip']."""
    with o.KIL:
        kayit = o.jsonl_oku(SON())
        t = o.simdi().isoformat(timespec="seconds")
        for tur, v in (meta or {}).items():
            metin = baslik if (tur == "baslik" and baslik) else v.get("metin")
            if metin:
                kayit.append({"t": t, "tur": tur, "metin": metin, "kalip": v.get("kalip")})
        sayac, son = {}, []
        for i in reversed(kayit):
            sayac[i["tur"]] = sayac.get(i["tur"], 0) + 1
            if sayac[i["tur"]] <= SON_SAYI:
                son.append(i)
        son.reverse()
        p = SON()
        p.write_text("".join(json.dumps(i, ensure_ascii=False) + "\n" for i in son), encoding="utf-8")


# ---------------------------------------------------------------- şablonlar (yedek)
BASLIK_KALIPLARI = [
    "{ad} yayınında chat bir anda hızlandı", "{ad} bunu yapınca chat ne dedi?", "{ad} yayınında beklenmedik bir an",
    "Chat'in {ad} yayınına tepkisi", "{ad} yayınında herkesin konuştuğu an", "{ad}: o anda neler oldu?",
    "{ad} yayınından kısa bir kesit", "{ad} yayınında chat durmadı", "Bu anda {ad} ne yaptı?", "{ad} yayınında chat şaşırdı"]
BASLIK_IPUCLU = ["{ad}: {ipucu}", "{ipucu} ({ad})", "{ad} yayınında {ipucu}"]
KANCA_KALIPLARI = [("soru", "Bu da ne şimdi?"), ("soru", "Sence ne oldu?"), ("soru", "Chat ne dedi?"), ("durum", "Tam o anda"),
                   ("durum", "Bir anda her şey değişti"), ("durum", "Sessizlik bozuldu"), ("tepki", "Yok artık, gerçekten mi?"),
                   ("tepki", "Ne yapıyorsun sen?"), ("tepki", "Hop, ne oldu?"), ("durum", "Chat durmadı")]
OVGU_KALIPLARI = ["{ad} yayınlarını izlemek her zaman keyifli.", "Yayınıyla güldüren {ad} için teşekkürler.", "Kick'te {ad} yayınları hep ilgiyle izleniyor.",
                  "{ad} yayınlarındaki enerji bu kesiti de güzel yapmış.", "Chat ile iyi anlaşan {ad} yine eğlendirdi.",
                  "{ad} her yayında farklı bir an çıkarıyor.", "Bu anı yaşatan {ad} yayınına teşekkürler.", "{ad} yayınlarında sıkılmak zor.",
                  "{ad} sayesinde güzel bir an çıktı ortaya.", "İzleyiciyle {ad} arasındaki uyum bu kesitte de belli."]
GIRIS_KALIPLARI = ["{ad} yayınında chat'in en hızlı yazdığı anlardan biri, öncesi ve sonrasıyla.", "{ad} yayınından, chat tepkisiyle birlikte kısa bir kesit.",
                   "{ad} yayınında chat bir anda hareketlendi; o anın kesiti.", "Kick'te {ad} yayınından bir an ve chat'in tepkisi.",
                   "{ad} yayınındaki bu anın öncesi, sonrası ve chat'in tepkisi.", "{ad} yayınında olan biteni chat'le birlikte izle.",
                   "{ad} yayınından kısa kesit: olay ve tepkiler.", "Chat'in hızlandığı {ad} yayınından bir an."]
SORU_KALIPLARI = ["Sence bu tepki yerinde miydi?", "Sen olsan ne yapardın?", "Chat'in tepkisine katılıyor musun?", "Sence burada ne oldu?",
                  "Bu anı daha önce izlemiş miydin?", "Sence en komik kısım neresiydi?", "Sence bunu kim bekliyordu?", "Sana göre en iyi tepki hangisi?"]


def ovgu_sablonlari():
    """Övgü yedek şablonları: config youtube.ovgu_sablonlari (liste; {ad} yer tutucu) — yasak ifade denetiminden geçenler; yoksa/boşsa varsayılanlar."""
    try:
        ham = o.ayar().get("ovgu_sablonlari")
    except Exception:       # noqa
        ham = None
    ok = []
    for m in (ham if isinstance(ham, list) else []):
        if not isinstance(m, str) or not m.strip():
            continue
        try:
            m.format(ad="Ad", ipucu="")
        except (KeyError, IndexError, ValueError):
            continue
        if not denetle("ovgu", m.replace("{ad}", "Ad")):
            ok.append(m.strip())
    return ok or list(OVGU_KALIPLARI)


def aciklama_sonu():
    """config youtube.aciklama_sonu -> (metin, sorunlar). Yasak ifade içeriyorsa metin '' döner (sorunlar dolu); link satırları denetim dışı."""
    try:
        m = o.ayar().get("aciklama_sonu")
    except Exception:       # noqa
        m = None
    m = m.strip() if isinstance(m, str) else ""
    if not m:
        return "", []
    sorun = aciklama_denetle(m)
    return ("", ["aciklama_sonu atlandı: " + "; ".join(sorun)]) if sorun else (m, [])


def _sec(tur, kaliplar, ad, ipucu=None, rng=None):
    """Tekrar etmeyen şablon seçer. kaliplar: [str] ya da [(kalip_ad, str)]. -> (metin, kalip_kimligi)"""
    rng = rng or random
    adaylar = [(str(i), k) if isinstance(k, str) else (k[0] + str(i), k[1]) for i, k in enumerate(kaliplar)]
    rng.shuffle(adaylar)
    for kimlik, sablon in adaylar:
        m = sablon.format(ad=ad, ipucu=ipucu or "")
        if not denetle(_tur_denetim(tur), m) and not tekrar_mi(tur, m, kimlik):
            return m, kimlik
    # hepsi tekrar: en eski kullanılan kalıp
    kullanim = {i.get("kalip"): n for n, i in enumerate(son_metinler(tur))}
    kimlik, sablon = min(adaylar, key=lambda a: kullanim.get(a[0], -1))
    return sablon.format(ad=ad, ipucu=ipucu or ""), kimlik


def _tur_denetim(tur):
    return {"baslik": "baslik", "kanca": "kanca", "giris": "giris"}.get(tur, "ovgu")


# ---------------------------------------------------------------- bilgi toplama
def gorunen_ad(slug):
    return (o.ayar().get("gorunen_adlar") or {}).get(slug) or GORUNEN_AD.get(slug) or (slug or "Yayıncı").capitalize()


def kanal_linkleri(slug):
    """Yayıncının herkese açık hesapları (olayani.hesaplar: elle/Kick sayfası/başlangıç; yalnız AÇIK olanlar) + config youtube.linkler[slug] ekleri."""
    l = []
    try:
        from .. import hesaplar
        l = [{"ad": e["ad"], "url": e["url"]} for e in hesaplar.al(slug) if e["acik"]]
    except Exception:       # noqa
        l = [{"ad": "Kick", "url": "https://kick.com/%s" % slug}] if slug else []
    for e in (o.ayar().get("linkler") or {}).get(slug, []) or []:
        ad, url = (e.get("ad"), e.get("url")) if isinstance(e, dict) else (None, str(e))
        url = (url or "").strip()
        if re.fullmatch(r"(https?://)?[\w.-]+\.[a-z]{2,}(/[^\s]*)?", url, re.I):
            if not url.startswith("http"):
                url = "https://" + url
            if url not in [x["url"] for x in l]:
                l.append({"ad": ad or re.sub(r"^https?://(www\.)?", "", url).split("/")[0].split(".")[0].capitalize(), "url": url})
    return l


def olay_bilgisi(klasor):
    """Olay klasöründen öneri girdisi: {slug, ad, ipucu, kanca, neden, transkript, chat}"""
    k = Path(klasor)
    meta = o.json_oku(k / "meta.json", {}) or {}
    nedn = o.json_oku(k / "neden_olay.json", {}) or {}
    ad_parcalari = k.name.split("_")
    slug = str(meta.get("yayinci") or (ad_parcalari[1] if len(ad_parcalari) > 1 else "")).lower()
    tr = ""
    try:
        tr = (k / "transkript.txt").read_text(encoding="utf-8")[:1500]
    except OSError:
        pass
    hook = ""
    try:
        hook = (k / "hook.txt").read_text(encoding="utf-8").strip().splitlines()[0]
    except (OSError, IndexError):
        pass
    en = [str(g.get("metin") or g.get("grup") or g) for g in (meta.get("en_cok_yazilanlar") or [])[:5] if isinstance(g, dict)]
    return {"slug": slug, "ad": gorunen_ad(slug), "kanca": nedn.get("kanca") or hook, "neden": nedn.get("gerekce") or "",
            "transkript": tr, "chat": ", ".join(en)}


# ---------------------------------------------------------------- LLM
LLM_KURALLARI = (
    "Sen Türkçe YouTube Shorts metin yazarısın. Kanal bir Kick yayın KESİT/HAYRAN kanalıdır. KURALLAR: "
    "1) 3 farklı başlık, 3 farklı kanca, 2 farklı övgü cümlesi üret; hepsi farklı kalıpta. "
    "2) Başlık en fazla 60 karakter, yayıncı adı bir kez geçsin, tamamı büyük harf değil, en fazla 1 emoji. Videoda olanı anlat ama sonucu tamamen söyleme. "
    "3) Uydurma yok: transkriptte/chat'te olmayan olay, sayı, isim, alıntı yazma; emin değilsen genel yaz. "
    "4) YASAK kelimeler: resmi, onaylı, official, iş birliği, partner, sponsorlu, yayıncının kanalı, 'kanalıma abone olun' gibi birinci tekil şahıs. "
    "5) YASAK clickbait: SONU ŞOK, KİMSE BEKLEMİYORDU, İNANAMAYACAKSINIZ. "
    "6) Doğal konuşma dili; kitap dili, şiirsel cümle, noktalı virgül yok; izleyicinin dili (oha, chat çıldırdı gibi) serbest. "
    "7) Kanca 2-6 kelime, başlığı tekrar etmez. 8) giris: ne oldu + yayıncı adı + aranacak kelimeler, tek akış, en fazla 200 karakter. "
    "9) yorum_sorusu: videoya dair dürüst bir fikir sorusu; kışkırtma yok. 10) hashtagler 3-5 (# ile, yayıncı adı + kick + konu). "
    "11) etiketler 8-12: yayıncı adı yazım varyasyonları, kick, yayın kesiti, olaya özel uzun ifadeler. "
    "12) Chat'ten nick yazma; küfür, hakaret, kişisel bilgi yok; yayıncıyı küçük düşürme. 13) Türkçe karakterleri doğru yaz. "
    "14) Övgü abartısız, kısa, yayıncıyı öven ve her seferinde farklı olsun.")
SEMA = {"type": "object", "additionalProperties": False,
        "required": ["basliklar", "kancalar", "giris", "ovgular", "yorum_sorusu", "etiketler", "hashtagler"],
        "properties": {"basliklar": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 3},
                       "kancalar": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 3},
                       "giris": {"type": "string"}, "ovgular": {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 2},
                       "yorum_sorusu": {"type": "string"}, "etiketler": {"type": "array", "items": {"type": "string"}, "minItems": 8, "maxItems": 12},
                       "hashtagler": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 5}}}


def llm_var_mi():
    import os
    if os.environ.get("OLAYANI_YOUTUBE_LLM", "") == "0":
        return False
    try:
        from ..analiz import modeller
        return bool(modeller.yol("llama_cpp") and modeller.yol("gemma"))
    except Exception:       # noqa
        return False


def _istem(b, kacin):
    yasak = []
    for tur, ad in (("baslik", "Son başlıklar"), ("kanca", "Son kancalar"), ("ovgu", "Son övgü cümleleri")):
        m = [i["metin"] for i in son_metinler(tur, 10)]
        if m:
            yasak.append(ad + " (benzerini yazma): " + " | ".join(m))
    ornek = ""
    try:
        ham = o.ayar().get("ovgu_sablonlari")
        om = [x.replace("{ad}", b["ad"]) for x in (ham if isinstance(ham, list) else []) if isinstance(x, str) and x.strip()][:5]
        om = [x for x in om if not denetle("ovgu", x)]
        if om:
            ornek = "Övgü cümleleri için üslup örnekleri (aynı tonda ama farklı yaz, kopyalama): " + " | ".join(om)
    except Exception:       # noqa
        pass
    return ("Yayıncı: %s\nOlay: %s\nÖnerilen kanca fikri: %s\nKonuşma dökümü (kısaltılmış): %s\nChat'te en çok yazılanlar: %s\n%s\n%s\n%s"
            % (b["ad"], b.get("neden") or "bilinmiyor", b.get("kanca") or "yok", (b.get("transkript") or "yok")[:1200], b.get("chat") or "yok",
               "\n".join(yasak), ornek, ("Önceki denemede şu kurallar çiğnendi, düzelt: " + "; ".join(kacin)) if kacin else ""))


def llm_uret(b, sunucu, kacin=None, sicaklik=0.9):
    """Tek LLM çağrısı (json_schema kısıtlı). -> dict. Hata: istisna."""
    import requests
    govde = {"messages": [{"role": "system", "content": LLM_KURALLARI}, {"role": "user", "content": _istem(b, kacin)}],
             "temperature": sicaklik, "max_tokens": 900, "stream": False, "seed": random.randrange(1 << 30),
             "response_format": {"type": "json_schema", "json_schema": {"name": "oneri", "strict": True, "schema": SEMA}}}
    r = requests.post("http://127.0.0.1:%d/v1/chat/completions" % sunucu.port, json=govde, timeout=300, proxies={"http": None, "https": None})
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])


def _gecerli(tur, adaylar, kalip="llm"):
    ok, kac = [], []
    for m in adaylar or []:
        m = (m or "").strip()
        s = denetle(tur, m)
        if s:
            kac += s
        elif tekrar_mi(tur, m) or any(benzer_mi(m, x) for x in ok):
            kac.append(tur + " tekrar/benzer")
        else:
            ok.append(m)
    return ok, kac


# ---------------------------------------------------------------- ana giriş
def _hashtag(s):
    t = re.sub(r"[^\w]", "", s.lstrip("#"))
    return "#" + t if t else ""


def _etiketler(b, ekstra=()):
    ad, slug = b["ad"], b.get("slug") or ""
    t = [ad, slug, ad + " kick", ad + " kesit", ad + " yayın", ad + " chat", "kick", "kick türkiye", "yayın kesiti", "chat tepkisi"] + list(ekstra)
    out, toplam = [], 0
    for x in t:
        x = (x or "").strip()
        if x and _kucuk(x) not in [_kucuk(y) for y in out] and not denetle("ovgu", x) and toplam + len(x) + 1 <= 450:
            out.append(x)
            toplam += len(x) + 1
    return out[:12]


def aciklama_olustur(giris, ovgu, slug, soru, hashtagler, sonu=None):
    """Sıra: giriş → övgü → uyarı → yorum sorusu → hashtagler → (config youtube.aciklama_sonu) → EN ALTTA "Teşekkürler" + yayıncının açık hesapları."""
    if sonu is None:
        sonu = aciklama_sonu()[0]
    try:
        from .. import hesaplar
        tes = hesaplar.tesekkur_metni(slug)
    except Exception:       # noqa
        tes = "\n".join(["Teşekkürler %s!" % gorunen_ad(slug)] + ["%s: %s" % (x["ad"], x["url"]) for x in kanal_linkleri(slug)])
    ek = [x for x in kanal_linkleri(slug) if x["url"] not in tes]
    if ek:
        tes += "\n" + "\n".join("%s: %s" % (x["ad"], x["url"]) for x in ek)
    p = [giris.strip(), ovgu.strip(), DISCLAIMER, soru.strip(), " ".join(hashtagler[:5]), (sonu or "").strip(), tes]
    return "\n\n".join(x for x in p if x)


def taslak_uret(olay_klasoru=None, bilgi=None, llm=None, sunucu=None, tohum=None, deneme=3):
    """Düzenlenebilir taslak. llm: None=otomatik (model kuruluysa), True/False. sunucu: çalışan analiz.llm.Sunucu (yoksa kısa süreli açılır).
    -> {baslik, basliklar[], kanca, kancalar[], ovgu, giris, yorum_sorusu, aciklama, etiketler[], hashtagler[], linkler[], kapak_yazisi,
        kaynak: 'llm'|'sablon'|'karma', sorunlar[], kalip{baslik,kanca,ovgu,giris}, yayinci, slug, duzenlenebilir: True}"""
    rng = random.Random(tohum) if tohum is not None else random.Random()
    b = dict(olay_bilgisi(olay_klasoru)) if olay_klasoru else {}
    b.update(bilgi or {})
    b.setdefault("slug", "")
    b.setdefault("ad", gorunen_ad(b["slug"]))
    ad = b["ad"]
    kullan = llm_var_mi() if llm is None else llm
    L, kaynak, sorunlar = {}, "sablon", []
    if kullan:
        acik = None
        try:
            from ..analiz import llm as llm_modul
            acik = sunucu or llm_modul.Sunucu()
            if sunucu is None:
                acik.baslat()
            kac = []
            for _ in range(deneme):
                try:
                    L = llm_uret(b, acik, kac)
                except Exception as e:      # noqa
                    sorunlar.append("LLM hatası: %s" % type(e).__name__)
                    break
                kac = []
                for tur, anah in (("baslik", "basliklar"), ("kanca", "kancalar"), ("ovgu", "ovgular")):
                    ok, k = _gecerli(tur, L.get(anah))
                    L[anah] = ok
                    kac += k
                ok, k = _gecerli("giris", [L.get("giris")])
                L["giris"], kac = (ok[0] if ok else ""), kac + k
                if L["basliklar"] and L["kancalar"] and L["ovgular"] and L["giris"]:
                    kaynak = "llm"
                    break
        except (FileNotFoundError, RuntimeError, TimeoutError) as e:
            sorunlar.append("LLM açılamadı (%s); sade şablon kullanıldı." % type(e).__name__)
        finally:
            if acik is not None and sunucu is None:
                acik.durdur()
    ipucu = (b.get("kanca") or "").strip()
    ipucu = ipucu if 3 <= len(ipucu) <= 36 and not denetle("kanca", ipucu if len(ipucu.split()) <= 6 else "a b") else ""
    karma = False

    def al(tur, anahtar, kaliplar, **kw):
        nonlocal karma
        if L.get(anahtar):
            return L[anahtar][0] if isinstance(L[anahtar], list) else L[anahtar], "llm"
        karma = karma or kaynak == "llm"
        return _sec(tur, kaliplar, ad, ipucu=kw.get("ipucu"), rng=rng)

    kal = list(BASLIK_KALIPLARI) + ([k for k in BASLIK_IPUCLU] if ipucu else [])
    basliklar = list(L.get("basliklar") or [])
    if not basliklar:
        for _ in range(3):
            m, kid = _sec("baslik", kal, ad, ipucu=ipucu, rng=rng)
            if m not in basliklar and len(m) <= 60:
                basliklar.append(m)
                kb = kid
    baslik = basliklar[0]
    kancalar = list(L.get("kancalar") or [])
    if not kancalar:
        for _ in range(3):
            m, kk = _sec("kanca", KANCA_KALIPLARI, ad, rng=rng)
            if m not in kancalar:
                kancalar.append(m)
    kanca = kancalar[0]
    ovgu, ko = al("ovgu", "ovgular", ovgu_sablonlari())
    giris, kg = al("giris", "giris", GIRIS_KALIPLARI)
    soru = (L.get("yorum_sorusu") or "").strip()
    if not soru or denetle("ovgu", soru):
        soru, _ = _sec("soru", SORU_KALIPLARI, ad, rng=rng)
    ht = [h for h in (_hashtag(x) for x in (L.get("hashtagler") or [])) if h and not denetle("ovgu", h)][:5]
    if len(ht) < 3:
        ht = [x for x in (_hashtag(ad), "#kick", "#yayınkesiti", "#shorts") if x][:5]
    et = []
    for x in (L.get("etiketler") or []):
        if not denetle("ovgu", x) and len(x) <= 40:
            et.append(x)
    et = _etiketler(b, et)
    sonu, sonu_sorun = aciklama_sonu()
    sorunlar += sonu_sorun
    return {"baslik": baslik, "basliklar": basliklar, "kanca": kanca, "kancalar": kancalar, "ovgu": ovgu, "giris": giris, "yorum_sorusu": soru,
            "aciklama": aciklama_olustur(giris, ovgu, b["slug"], soru, ht, sonu), "etiketler": et, "hashtagler": ht, "linkler": kanal_linkleri(b["slug"]),
            "kapak_yazisi": " ".join(kanca.split()[:3]), "kaynak": "karma" if karma else kaynak, "sorunlar": sorunlar,
            "kalip": {"baslik": {"metin": baslik, "kalip": "llm" if L.get("basliklar") else kb if basliklar else None},
                      "kanca": {"metin": kanca, "kalip": "llm" if L.get("kancalar") else None}, "ovgu": {"metin": ovgu, "kalip": ko},
                      "giris": {"metin": giris, "kalip": kg}},
            "yayinci": ad, "slug": b["slug"], "duzenlenebilir": True, "uretim": time.strftime("%Y-%m-%dT%H:%M:%S")}


def denetle_taslak(baslik, aciklama, etiketler=None):
    """Kullanıcı düzenledikten sonra: -> sorun listesi (arayüz uyarı olarak gösterir; engellemez)."""
    s = ["Başlık: " + x for x in denetle("baslik", baslik)]
    s += ["Açıklama: " + x for x in aciklama_denetle(aciklama)]
    if len(aciklama or "") > 5000:
        s.append("Açıklama 5000 karakterden uzun")
    for t in etiketler or []:
        s += ["Etiket '%s': %s" % (t, x) for x in denetle("ovgu", t)]
    return s
