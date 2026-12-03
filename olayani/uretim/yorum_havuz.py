"""Yorum yağmuru için yorum havuzu: penceredeki uygun chat mesajları (küfür/kişisel bilgi/@etiket elenir), öneri puanı, seçim ve PNG üretimi.
LLM gerekmez. Seçim <olay>/yorum_secimi.json; görseller <olay>/yorumlar/yagmur/NN_<id>.png (yalnız son seçim kalır)."""
import hashlib
import json
import math
import os
import random
import re
import tempfile
from datetime import datetime
from pathlib import Path

from ..kick_api import KOK
from . import grup, hassas, veri

ONERILEN_EN_COK, ONERILEN_EN_AZ, HEPSI_EN_COK = 40, 24, 500
PENCERE_VARSAYILAN = (25, 75)      # sıçramadan önce / sonra (sn): chat geç tepki verir; yalnız yağmur havuzu için (config oto_edit.yorum.pencere_sn)
MODLAR = ("yagmur", "elle", "sirali", "yok")
ID_RE = re.compile(r"^[0-9a-f]{10}$")
SOK_RE = re.compile(r"\b(oha+|o+h+a+|ne+ ?ya|wtf|aga+|ağa+|yok ya|inanamıyorum|hayır|dead|ölüyorum|vay)\b", re.I)
_ONBELLEK = {}
BUYUK_RE = re.compile(r"[A-ZÇĞİÖŞÜ]")


def _atomik(yol, veri_):
    yol = Path(yol)
    yol.parent.mkdir(parents=True, exist_ok=True)
    fd, g = tempfile.mkstemp(dir=str(yol.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(veri_, f, ensure_ascii=False, indent=1)
        os.replace(g, yol)
    finally:
        if os.path.exists(g):
            os.unlink(g)


def pencere_sn():
    """(önce_sn, sonra_sn) — config oto_edit.yorum.pencere_sn: [25, 75]; geçersizse varsayılan."""
    try:
        from ..kick_api import ayar_oku
        v = ((ayar_oku().get("oto_edit") or {}).get("yorum") or {}).get("pencere_sn")
        o, so = float(v[0]), float(v[1])
        if 0 <= o <= 300 and 0 <= so <= 600:
            return o, so
    except Exception:       # noqa
        pass
    return PENCERE_VARSAYILAN


def _an(meta):
    """Olay anı (unix) ya da None."""
    try:
        return datetime.fromisoformat(meta["kick_saati"]).timestamp()
    except (KeyError, TypeError, ValueError):
        return None


def _mesajlar(klasor):
    """Pencere mesajları (hassas işaretli): sıçramadan `once` sn önce -> `sonra` sn sonra. Zaman çözülemezse []. Testlerde bu işlev değiştirilir."""
    meta = veri.meta_oku(klasor)
    an = _an(meta)
    if an is None or not meta.get("yayinci"):
        return []
    once, sonra = pencere_sn()
    m = veri.pencere_mesajlari(meta["yayinci"], an - once, an + sonra)
    for x in m:
        ham = " ".join(p for k, p in veri.parcala(x["icerik"]) if k == "m")
        x["isaret"] = hassas.isaretler(ham) if ham.strip() else []
    return m


def _bos_nedeni(klasor):
    """Havuz boşsa kullanıcıya gösterilecek kısa neden."""
    try:
        meta = veri.meta_oku(klasor)
    except (OSError, ValueError):
        return "Olay bilgisi (meta.json) okunamadı; yorum havuzu boş."
    if _an(meta) is None or not meta.get("yayinci"):
        return "Olayın zamanı bilinmiyor; yorum havuzu boş."
    kl = KOK / "data" / "chat_logs" / str(meta["yayinci"])
    gun = veri.kick_saati(_an(meta)).date().isoformat()
    if not (kl / (gun + ".jsonl")).exists():
        return "Bu olay için chat kaydı yok (geçmiş yayın taramasından geldi); yorum havuzu boş."
    return "Bu anda chat kaydı yok (dinleyici kapalıydı ya da chat çok sessizdi); yorum havuzu boş."


def _metin_oku(klasor, ad):
    try:
        return (Path(klasor) / ad).read_text(encoding="utf-8")[:6000].lower()
    except OSError:
        return ""


def _buyuk_harf(m):
    """Mesaj (emote hariç) en az 5 harf ve çoğu büyük harf mi (BAĞIRMA)."""
    ham = "".join(p for k, p in veri.parcala(m) if k == "m")
    harf = [c for c in ham if c.isalpha()]
    return len(harf) >= 5 and len(BUYUK_RE.findall(ham)) / len(harf) >= 0.7


def _ozgun_cumle(m, tur):
    """Kısa özgün cümle: düz metin (emote/gülme/klavye değil), 2-8 kelime, 8-70 karakter."""
    if tur != "normal":
        return False
    ham = "".join(p for k, p in veri.parcala(m) if k == "m").strip()
    return 8 <= len(ham) <= 70 and 2 <= len(ham.split()) <= 8 and all(k == "m" for k, _ in veri.parcala(m))


def _komik(g, bag):
    """0..1: gülme/şok yoğunluğu, kısa-özgün oluş, olaya özel (transkript/neden ile ortak kelime). Dönüş (puan, neden)."""
    puan, nedenler = 0.0, []
    m = g["mesajlar"][0]["icerik"]
    kisa = len(m.strip()) <= 24
    if g["tur"] == "gulme":
        puan += 0.45
        nedenler.append("gülme")
    if g["tur"] == "emote":
        puan += 0.2
    if SOK_RE.search(m):
        puan += 0.35
        nedenler.append("şok")
    if g["tur"] == "klavye":
        puan += 0.25
        nedenler.append("klavye çarpması")
    if _buyuk_harf(m):
        puan += 0.25
        nedenler.append("büyük harf")
    if kisa:
        puan += 0.1
    kel = {k for k in re.findall(r"[a-zçğıöşü]{4,}", grup.tr_kucuk(m))}
    if kel & bag:
        puan += 0.2
        nedenler.append("olaya özel")
    if g["adet"] >= 3:
        puan += min(0.3, 0.1 * math.log2(g["adet"]))
    return min(1.0, puan), nedenler


def _kur(klasor):
    klasor = Path(klasor)
    anahtar = (str(klasor), (klasor / "meta.json").stat().st_mtime if (klasor / "meta.json").exists() else 0)
    if anahtar in _ONBELLEK:
        return _ONBELLEK[anahtar]
    try:
        r = _kur_ic(klasor)
    except Exception as e:      # noqa  (havuz asla istisna fırlatmaz)
        r = ({"onerilen": [], "hepsi": [], "not": "Yorum havuzu kurulamadı: %s" % type(e).__name__}, {})
    _ONBELLEK.clear()
    _ONBELLEK[anahtar] = r
    return r


def _giris(g, m, ek, maske, bag):
    """Bir grup (ya da genişletilmiş tek mesaj) için havuz satırı + asıl mesaj."""
    yid = hashlib.sha1((g["anahtar"] + ek).encode("utf-8")).hexdigest()[:10]
    komik, ned = _komik(g, bag)
    nedenler = (["%d kişi yazdı" % g["adet"]] if g["adet"] > 1 else []) + ned
    return {"id": yid, "nick": grup.nick_maskele(m["nick"]) if maske else m["nick"], "renk": m.get("renk") or "",
            "metin": grup.mesaj_maskele(m["icerik"].strip(), maske), "saat": m["saat"], "sayi": g["adet"],
            "komik": round(komik, 3), "neden": ", ".join(nedenler) or "tek mesaj", "tur": g["tur"]}, m


def _kur_ic(klasor):
    maske = bool(veri.ayar("gorsel", "nick_maske", True))
    mesajlar = [m for m in _mesajlar(klasor) if grup.uygun_mu(m)]
    if not mesajlar:
        return {"onerilen": [], "hepsi": [], "not": _bos_nedeni(klasor)}, {}
    gruplar = grup.gruplari_kur(mesajlar)
    bag = set(re.findall(r"[a-zçğıöşü]{4,}", _metin_oku(klasor, "neden_olay.txt") + " " + _metin_oku(klasor, "transkript.txt")))
    liste, dahili, emote_kume = [], {}, {}
    for g in gruplar:
        ms = g["mesajlar"]
        if g["tur"] in ("gulme", "klavye"):
            # tek grup yerine farklı mesajlar ayrı satır (fldfodskfksf, SFİGNSF, ahahah...): en fazla 8 farklı örnek
            gor = set()
            for m in ms:
                k = m["icerik"].strip()
                if k in gor or len(gor) >= 8:
                    continue
                gor.add(k)
                y, mm = _giris({**g, "mesajlar": [m], "adet": sum(1 for x in ms if x["icerik"].strip() == k)}, m, "|" + k, maske, bag)
                liste.append(y)
                dahili[y["id"]] = mm
            continue
        say = {}
        for m in ms:
            say[m["icerik"].strip()] = say.get(m["icerik"].strip(), 0) + 1
        en = max(say, key=say.get)
        m = next(x for x in ms if x["icerik"].strip() == en)
        if g["tur"] == "emote":      # aynı emote(ler) farklı sıralı/tekrarlı yazıldıysa tek satır
            kume = frozenset(e for k, e in veri.parcala(m["icerik"]) if k == "e")
            if kume in emote_kume:
                emote_kume[kume]["sayi"] += g["adet"]
                continue
            y, mm = _giris(g, m, "", maske, bag)
            emote_kume[kume] = y
        else:
            y, mm = _giris(g, m, "", maske, bag)
        liste.append(y)
        dahili[y["id"]] = mm
    hepsi = sorted(liste, key=lambda y: (-y["sayi"], -y["komik"], y["saat"]))[:HEPSI_EN_COK]

    def skor(y):
        return y["komik"] + 0.1 * math.log2(1 + y["sayi"])
    ust, orta, emote = [], [], []     # ust: gülme/şok/klavye/büyük harf/özgün cümle; orta: diğer metin; emote: yalnız emote
    for y in hepsi:
        m = dahili[y["id"]]
        if y["tur"] == "emote":
            emote.append(y)
        elif y["tur"] in ("gulme", "klavye") or "şok" in y["neden"] or "büyük harf" in y["neden"] or _ozgun_cumle(m["icerik"], y["tur"]):
            ust.append(y)
        else:
            orta.append(y)
    for l in (ust, orta, emote):
        l.sort(key=lambda y: (-skor(y), y["saat"]))
    n = min(ONERILEN_EN_COK, len(hepsi))
    emote_en_cok = n // 3
    onerilen = (ust + orta)[:max(0, n - min(len(emote), emote_en_cok))]
    onerilen += emote[:max(0, min(emote_en_cok, n - len(onerilen)))]
    hedef_en_az = min(ONERILEN_EN_AZ, len(hepsi))
    if len(onerilen) < hedef_en_az:       # metin az: asgari sayıya emote ile tamamla (1/3 sınırı ancak veri yetmezse aşılır)
        gor = {y["id"] for y in onerilen}
        for y in emote:
            if y["id"] not in gor and len(onerilen) < hedef_en_az:
                gor.add(y["id"])
                onerilen.append(y)
    onerilen.sort(key=lambda y: (y["tur"] == "emote", -skor(y), y["saat"]))     # emote satırları sona
    for y in hepsi:
        y.pop("tur", None)          # dışarıya açık Y şeması değişmesin (tur yalnız seçim için)
    return {"onerilen": onerilen, "hepsi": hepsi, "not": ""}, dahili


def havuz(klasor):
    """-> {"onerilen": [Y], "hepsi": [Y], "not": str}; Y = {"id","nick","renk","metin","saat","sayi","komik","neden"} (nick ayardaki gibi maskeli).
    Pencere: sıçramadan 25 sn önce -> 75 sn sonra (config oto_edit.yorum.pencere_sn). onerilen en az min(24, hepsi) satır; gülme/şok/klavye/büyük harf/
    özgün cümle üstte, yalnız-emote satırları en çok 1/3 (veri yetmezse asgariye tamamlanır) ve sonda. Havuz boşsa "not" nedeni söyler; istisna fırlatmaz."""
    return _kur(klasor)[0]


def otomatik_sec(klasor, adet=16, tohum=None):
    """Önerilenlerden ağırlıklı rastgele (tohum verilirse tekrarlanabilir). -> [id]"""
    h = havuz(klasor)
    rng = random.Random(tohum)
    adet = max(0, min(int(adet), HEPSI_EN_COK))
    adaylar = list(h["onerilen"]) + [y for y in h["hepsi"] if y["id"] not in {x["id"] for x in h["onerilen"]}]
    secilen = []
    while adaylar and len(secilen) < adet:
        w = [1.0 + y["komik"] * 3 + math.log2(1 + y["sayi"]) for y in adaylar]
        secilen.append(adaylar.pop(rng.choices(range(len(adaylar)), weights=w)[0])["id"])
    return secilen


def gorseller(klasor, idler):
    """Seçilen yorumları <olay>/yorumlar/yagmur/NN_<id>.png olarak üretir; eski görseller silinir. -> [Path] (bilinmeyen id atlanır)."""
    from . import gorsel
    klasor = Path(klasor)
    _, dahili = _kur(klasor)
    maske = bool(veri.ayar("gorsel", "nick_maske", True))
    hedef = klasor / "yorumlar" / "yagmur"
    hedef.mkdir(parents=True, exist_ok=True)
    for eski in hedef.glob("*.png"):
        eski.unlink()
    yollar, gor = [], set()
    for yid in idler or []:
        if not isinstance(yid, str) or not ID_RE.match(yid) or yid in gor or yid not in dahili:
            continue
        gor.add(yid)
        m = dahili[yid]
        im = gorsel.render(dict(m, icerik=grup.mesaj_maskele(m["icerik"], maske)), grup.nick_maskele(m["nick"]) if maske else m["nick"])
        yol = hedef / ("%02d_%s.png" % (len(yollar) + 1, yid))
        im.save(yol)
        yollar.append(yol)
    return yollar


def secim_oku(klasor):
    """-> {"mod","idler","tohum"} (dosya yoksa {"mod": "yagmur", "idler": [], "tohum": None})."""
    s = {"mod": "yagmur", "idler": [], "tohum": None}
    try:
        d = json.loads((Path(klasor) / "yorum_secimi.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return s
    if isinstance(d, dict):
        if d.get("mod") in MODLAR:
            s["mod"] = d["mod"]
        if isinstance(d.get("idler"), list):
            s["idler"] = [i for i in d["idler"] if isinstance(i, str) and ID_RE.match(i)]
        if isinstance(d.get("tohum"), int) and not isinstance(d["tohum"], bool):
            s["tohum"] = d["tohum"]
    return s


def secim_yaz(klasor, **alan):
    """mod / idler / tohum alanlarını günceller (geçersiz değerler yok sayılır). -> yazılan sözlük"""
    s = secim_oku(klasor)
    if alan.get("mod") in MODLAR:
        s["mod"] = alan["mod"]
    if isinstance(alan.get("idler"), (list, tuple)):
        s["idler"] = [i for i in alan["idler"] if isinstance(i, str) and ID_RE.match(i)]
    if "tohum" in alan and (alan["tohum"] is None or (isinstance(alan["tohum"], int) and not isinstance(alan["tohum"], bool))):
        s["tohum"] = alan["tohum"]
    _atomik(Path(klasor) / "yorum_secimi.json", s)
    return s
