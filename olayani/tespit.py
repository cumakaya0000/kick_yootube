"""Sıçrama tespiti (Faz 2): kayıtlı chat üzerinde, içerik filtresi olmadan.

Sinyal 1 — chat hızı: her saniye için son `pencere_sn` saniyedeki mesaj/sn, aynı yayıncının "normal"ine
  (kayıtlı son `taban_dk` dakikanın ortalaması) bölünür. `esik_kat` katını geçen anlar sıçramadır.
  Güç puanı = sıçrama boyunca ulaşılan en yüksek kat.
Sinyal 2 — klip linki: `klip_pencere_sn` içinde `klip_esik` kadar klip linki paylaşılırsa, hız sıçraması
  olmasa da aday olarak listelenir. Her adayda olay sonrası paylaşılan klip linki sayısı gösterilir.
Dinleyicinin kapalı olduğu aralıklar (`bosluk_sn` boyunca hiç mesaj yok) normal hıza katılmaz.
"""
import json
import math
import time
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from datetime import timezone, timedelta

from .kick_api import KOK, ayar_oku
from . import yayin

try:
    TR = ZoneInfo("Europe/Istanbul")
except Exception:  # Windows Python kurulumlarında IANA tzdata paketi olmayabilir.
    TR = timezone(timedelta(hours=3), "TRT")
VARSAYILAN = {"pencere_sn": 10, "taban_dk": 10, "taban_min_dk": 3, "taban_max_geri_dk": 60,
              "taban_alt_sinir": 0.2, "esik_kat": 3.0, "min_mesaj": 20, "sogume_sn": 60,
              "bosluk_sn": 60, "once_sn": 25, "sonra_sn": 10, "klip_sonra_sn": 180,
              "klip_pencere_sn": 120, "klip_esik": 2}

# Kısa ve güçlü chat tepkileri ("oha", kahkaha, büyük harf, klavye ezmesi) olay
# anını seçerken yardımcı sinyaldir. Tek başına olay üretmez; rutin mesajları da
# bu puana dahil etmeyiz.
_TEPKI_RE = re.compile(r"(?:\bo+h+a+\b|\bwtf\b|\bwth\b|\byok art[ıi]k\b|\bbu ne\b|\bhadi ya\b|"
                      r"\bya+r+a+b+i+\b|\bvay+\b|😂|🤣|😱|😮|😳|💀|💥|😆|😁|😡|🤯|[!?]{2,})", re.I)
_RUTIN_RE = re.compile(r"(?:^!\S+|hoş\s*geldi|hosgeldi|^selam|^merhaba|^mrb|^sa$|^as$|günaydın|"
                       r"iyi akşamlar|abone\s*ol|teşekkür|tesekkur|gifted|subscribed|bağış|bagis|takip\s*et)", re.I)


def _olay_penceresi(msj, bas, son, taban_hiz):
    """Bir olası 10 sn'lik pencerenin etkileşim puanı ve katılımcı sayısı."""
    secilen = [m for m in msj if bas <= m[0] <= son]
    if not secilen:
        return 0.0, 0, 0.0
    icerikler = [m[2].strip() for m in secilen if m[2].strip() and not _RUTIN_RE.search(m[2].strip())]
    yazar = {m[1].casefold() for m in secilen if m[1]}
    tepki = sum(bool(_TEPKI_RE.search(x)) for x in icerikler)
    buyuk = sum(sum(c.isupper() for c in x if c.isalpha()) / max(1, sum(c.isalpha() for c in x)) >= .7
                and sum(c.isalpha() for c in x) >= 5 for x in icerikler)
    hiz = len(secilen) / max(1, son - bas + 1)
    # Hız tek başına puanın çoğunu belirlemesin: katılımcı çeşitliliği ve gerçek
    # tepki içeriği aynı yoğunluktaki kopya/spam pencerelerinden ayrıştırsın.
    puan = min(1.0, hiz / max(taban_hiz * 4, 1.0)) * .45
    puan += min(1.0, len(yazar) / 12) * .25
    puan += min(1.0, tepki / max(2, len(secilen) * .2)) * .20
    puan += min(1.0, buyuk / max(2, len(secilen) * .2)) * .10
    return puan, len(yazar), tepki / max(1, len(secilen))


def ayarlar():
    return {**VARSAYILAN, **(ayar_oku().get("tespit") or {})}


def _zaman(iso):
    # Kick created_at: nanosaniyeli, Z ile biter
    return datetime.fromisoformat(iso[:26].rstrip("Z") + "+00:00").timestamp()


def _dosyalar(klasor, son_sn):
    """Klasördeki .jsonl dosyaları; son_sn verilmişse yalnız son son_sn saniyede değişmiş olanlar."""
    dosyalar = sorted(klasor.glob("*.jsonl"))
    if son_sn:
        sinir = time.time() - son_sn - 3600
        dosyalar = [d for d in dosyalar if d.stat().st_mtime >= sinir]
    return dosyalar


def _satirlar(dosya, kesim, zaman_al):
    """Dosyanın satırları; kesim (unix) verilmişse sadece ondan yeni kısmı okur (dosyanın sonundan geriye bakarak)."""
    with open(dosya, "rb") as f:
        baslangic = 0
        if kesim:
            boyut, adim, konum = f.seek(0, 2), 4_000_000, f.tell()
            while konum > 0:
                konum = max(0, konum - adim)
                f.seek(konum)
                if konum:
                    f.readline()  # yarım satırı atla
                satir = f.readline()
                try:
                    if satir and zaman_al(json.loads(satir)) < kesim:
                        baslangic = f.tell() - len(satir)
                        break
                except (ValueError, KeyError, TypeError):
                    pass
        f.seek(baslangic)
        for satir in f:
            if satir.strip():
                # Kayıt sırasında süreç kapanırsa son satır yarım kalabilir; bozuk UTF-8 de
                # yalnız o kaydı atlatmalı, canlı tespit iş parçacığını düşürmemeli.
                yield satir.decode("utf-8", errors="replace")


def mesajlari_oku(yayinci, son_sn=None):
    """[(unix_zaman, nick, içerik), ...] zamana göre sıralı. son_sn verilirse sadece o kadar eski veri (canlı tespit için hızlı)."""
    msj = []
    kesim = time.time() - son_sn if son_sn else 0
    from .izin import guvenli_slug
    yayinci = guvenli_slug(yayinci)
    for dosya in _dosyalar(KOK / "data" / "chat_logs" / yayinci, son_sn):
        for satir in _satirlar(dosya, kesim, lambda k: _zaman(k["veri"]["created_at"])):
            try:
                k = json.loads(satir)
                v = k["veri"]
                t = _zaman(v["created_at"])
            except (json.JSONDecodeError, KeyError, TypeError, ValueError, AttributeError):
                continue  # tamamlanmamış/bozuk JSONL kaydı
            if k.get("olay") != "chat.message.sent":
                continue
            if t >= kesim:
                msj.append((t, (v.get("sender") or {}).get("username", ""), v.get("content") or ""))
    msj.sort()
    return msj


def klipleri_oku(yayinci, son_sn=None):
    out = []
    kesim = time.time() - son_sn if son_sn else 0
    for dosya in _dosyalar(KOK / "data" / "klip_linkleri" / yayinci, son_sn):
        for satir in open(dosya, encoding="utf-8"):
            try:
                k = json.loads(satir)
                zaman = k.get("zaman")
                link = k.get("link")
            except (json.JSONDecodeError, AttributeError):
                continue
            if zaman and link:
                try:
                    t = _zaman(zaman)
                except (TypeError, ValueError):
                    continue
                if t >= kesim:
                    out.append((t, link))
    out.sort()
    return out


def kick_saati(t):
    return datetime.fromtimestamp(t, TR)


def sure_yaz(sn):
    sn = int(sn)
    return f"{sn // 3600}:{sn % 3600 // 60:02d}:{sn % 60:02d}"


def tespit_et(yayinci, a=None, son_sn=None):
    """son_sn: sadece son bu kadar saniyelik veriyle çalış (canlı tespit); None = bütün kayıtlar."""
    a = a or ayarlar()
    msj = mesajlari_oku(yayinci, son_sn)
    if not msj:
        return []
    W = int(a["pencere_sn"])
    t0 = int(msj[0][0])
    n = int(msj[-1][0]) - t0 + 1
    sayi = [0] * n
    for t, _, _ in msj:
        sayi[int(t) - t0] += 1
    # Kayıtlı (dinleyici açık) saniyeler: iki mesaj arası >= bosluk_sn ise aradaki saniyeler kayıt dışı
    kayitli = [True] * n
    for (ta, _, _), (tb, _, _) in zip(msj, msj[1:]):
        if tb - ta >= a["bosluk_sn"]:
            for s in range(int(ta) - t0 + 1, int(tb) - t0):
                kayitli[s] = False
    on = [0]
    for c in sayi:
        on.append(on[-1] + c)
    hiz = [(on[s + 1] - on[max(0, s - W + 1)]) / W for s in range(n)]  # son W sn'nin msj/sn'si
    kayit_idx = [s for s in range(n) if kayitli[s]]
    sira = {s: i for i, s in enumerate(kayit_idx)}
    kon = [0]  # kayıtlı saniyelerin sayı önek toplamı
    for s in kayit_idx:
        kon.append(kon[-1] + sayi[s])
    N, Nmin = int(a["taban_dk"] * 60), int(a["taban_min_dk"] * 60)
    max_geri = a["taban_max_geri_dk"] * 60

    def taban(s):
        """s anından önceki (son W sn hariç) kayıtlı N saniyenin ortalama msj/sn'si ve sapması."""
        i = sira[s] - W
        if i <= 0:
            return None
        j = max(0, i - N)
        while j < i and kayit_idx[j] < s - max_geri:
            j += 1
        if i - j < Nmin:
            return None
        ort = (kon[i] - kon[j]) / (i - j)
        orn = [hiz[kayit_idx[k]] for k in range(j, i, max(1, (i - j) // 120))]
        sapma = math.sqrt(sum((x - ort) ** 2 for x in orn) / len(orn))
        return ort, sapma

    # 1) Hız sıçramaları
    gruplar = []
    for s in kayit_idx:
        if hiz[s] * W < a["min_mesaj"]:
            continue
        tb = taban(s)
        if not tb or hiz[s] < a["esik_kat"] * max(tb[0], a["taban_alt_sinir"]):
            continue
        if gruplar and s - gruplar[-1][-1] <= a["sogume_sn"]:
            gruplar[-1].append(s)
        else:
            gruplar.append([s])
    adaylar = []
    mesaj_zamanlari = [m[0] for m in msj]
    for g in gruplar:
        ort, sapma = taban(g[0])
        normal = max(ort, a["taban_alt_sinir"])
        esik_hiz = a["esik_kat"] * normal
        # Olay anı: eşiği ilk aşan pencerenin içinde, saniyelik hızın eşiği ilk aştığı saniye
        an = g[0]
        for s in range(max(0, g[0] - W + 1), g[0] + 1):
            if sayi[s] >= esik_hiz:
                an = s
                break
        # En canlı pencerenin merkezi ayrı tutulur. Olay zamanı eşik aşımını
        # göstermeye devam etsin; kurulum/indirme başlangıcı geriye kaymasın.
        lo = bisect_left(mesaj_zamanlari, t0 + g[0] - W + 1)
        hi = bisect_right(mesaj_zamanlari, t0 + g[-1])
        aday_mesaj = msj[lo:hi]
        en_iyi = None
        for bitis_s in range(g[0], g[-1] + 1):
            puan, katilimci, tepki_orani = _olay_penceresi(
                aday_mesaj, t0 + bitis_s - W + 1, t0 + bitis_s, normal)
            s = max(g[0], bitis_s - W // 2)
            secim = (puan, hiz[bitis_s], -abs(s - an), s, katilimci, tepki_orani)
            if en_iyi is None or secim[:3] > en_iyi[:3]:
                en_iyi = secim
        if en_iyi and en_iyi[0] > 0:
            _, _, _, merkez_s, katilimci, tepki_orani = en_iyi
        else:
            merkez_s = an
            katilimci, tepki_orani = 0, 0.0
        tepe = max(range(g[0], g[-1] + 1), key=lambda s: hiz[s])
        adaylar.append({"tur": "hiz", "an": t0 + an, "tepki_merkez": t0 + merkez_s,
                        "bitis": t0 + g[-1], "tepe_an": t0 + tepe,
                        "normal": normal, "sapma": sapma, "tepe_hiz": hiz[tepe],
                        "guc": hiz[tepe] / normal, "z": (hiz[tepe] - ort) / sapma if sapma else None,
                        "etkilesim_puani": round(en_iyi[0], 3) if en_iyi else 0.0,
                        "katilimci_sayisi": katilimci, "tepki_orani": round(tepki_orani, 3)})

    # 2) Sadece klip linkiyle sıçrama (hız sıçramasına denk gelmeyenler)
    klipler = klipleri_oku(yayinci, son_sn)
    i = 0
    for j, (tj, _) in enumerate(klipler):
        while klipler[i][0] < tj - a["klip_pencere_sn"]:
            i += 1
        if j - i + 1 < a["klip_esik"]:
            continue
        ilk = klipler[i][0]
        if any(c["an"] - a["once_sn"] <= ilk <= c["an"] + a["klip_sonra_sn"] for c in adaylar):
            continue
        s = int(ilk) - t0
        tb = taban(s) if 0 <= s < n and kayitli[s] else None
        normal = max(tb[0], a["taban_alt_sinir"]) if tb else None
        h = hiz[s] if 0 <= s < n else 0
        adaylar.append({"tur": "klip", "an": ilk, "tepki_merkez": ilk, "bitis": tj, "tepe_an": ilk, "normal": normal,
                        "sapma": tb[1] if tb else None, "tepe_hiz": h, "etkilesim_puani": 0.0,
                        "katilimci_sayisi": 0, "tepki_orani": 0.0,
                        "guc": h / normal if normal else 0.0, "z": None})

    # Ayrıntılar: pencere mesajları, en çok yazılanlar, klip sayısı, VOD zamanı
    for c in adaylar:
        c["yayinci"] = yayinci
        odak = c.get("tepki_merkez", c["an"])
        bas, son = odak - a["once_sn"], odak + a["sonra_sn"]
        pencere = [m for m in msj if bas <= m[0] <= son]
        c["pencere_mesaj"] = len(pencere)
        c["katilimci_sayisi"] = len({m[1].casefold() for m in pencere if m[1]})
        c["en_cok"] = Counter(m[2] for m in pencere).most_common(5)
        kl = [k for k in klipler if bas <= k[0] <= c["an"] + a["klip_sonra_sn"]]
        c["klip_sayisi"] = len(kl)
        c["klip_linkleri"] = sorted({k[1] for k in kl})
        b = yayin.baslangic_bul(yayinci, datetime.fromtimestamp(c["an"], timezone.utc))
        c["yayin_baslangic"] = b.isoformat() if b else None
        c["vod_sn"] = c["an"] - b.timestamp() if b else None
    adaylar.sort(key=lambda c: c["an"])
    return adaylar


def hiz_normale_donus(msj, an, a=None, ara_sn=60, kal_sn=5):
    """Sıçramadan sonra chat hızının normale döndüğü ilk an (kesit bitişi için).

    `msj` = mesajlari_oku() çıktısı ([(unix, nick, içerik)]), `an` = sıçrama anı. Tespitle AYNI yumuşatma ve taban:
    hız = son `pencere_sn` sn'nin mesaj/sn'si; taban = `an`dan (pencere_sn önce) geriye `taban_dk` dakikanın ortalaması
    (en az `taban_alt_sinir`), sapma = o aralıktaki yumuşatılmış hızın standart sapması.
    Normal eşiği = taban + max(sapma, 0.25 * taban). Tepe (an..an+ara_sn arası en yüksek hız) sonrası, hızın
    eşiğin altına inip `kal_sn` sn boyunca orada kaldığı ilk saniye döner (yumuşatma gecikmesi için pencerenin yarısı
    kadar geri çekilmiş).
    → {"an": unix | None, "tepe_an", "taban", "sapma", "esik", "neden": "" | "veri_yok" | "donmedi"}"""
    a = a or ayarlar()
    W, N = int(a["pencere_sn"]), int(a["taban_dk"] * 60)
    s0 = int(an)
    bas = s0 - N - W
    n = N + W + int(ara_sn) + int(kal_sn) + 1
    sayi = [0] * n
    for t, _, _ in msj:
        i = int(t) - bas
        if 0 <= i < n:
            sayi[i] += 1
    on = [0]
    for c in sayi:
        on.append(on[-1] + c)
    hiz = [(on[i + 1] - on[max(0, i - W + 1)]) / W for i in range(n)]
    i0 = s0 - bas                                   # sıçrama saniyesinin indeksi (= N + W)
    ort = (on[i0 - W] - on[max(0, i0 - W - N)]) / max(1, min(N, i0 - W))
    ort = max(ort, a["taban_alt_sinir"])
    orn = [hiz[k] for k in range(max(0, i0 - W - N), i0 - W, 5)] or [ort]
    m_o = sum(orn) / len(orn)
    sapma = math.sqrt(sum((x - m_o) ** 2 for x in orn) / len(orn))
    esik = ort + max(sapma, 0.25 * ort)
    son_msj = int(max((t for t, _, _ in msj), default=0)) - bas      # bundan sonrası kayıtta YOK (bilinmiyor), "0 mesaj" değil
    son = min(i0 + int(ara_sn), son_msj)
    sonuc = {"an": None, "tepe_an": None, "taban": round(ort, 3), "sapma": round(sapma, 3), "esik": round(esik, 3), "neden": ""}
    if sum(sayi[i0:son + 1]) == 0:
        sonuc["neden"] = "veri_yok"                 # dinleyici kapalıydı / chat tamamen sessiz
        return sonuc
    if son < i0:
        sonuc["neden"] = "veri_yok"
        return sonuc
    tepe = max(range(i0, son + 1), key=lambda i: hiz[i])
    sonuc["tepe_an"] = bas + tepe
    for i in range(tepe, son - kal_sn + 2):                       # 5 sn'lik sakin pencerenin tamamı kayıtlı bölgede olmalı
        if all(hiz[k] <= esik for k in range(i, min(n, i + kal_sn))):
            sonuc["an"] = bas + max(tepe, i - W // 2)     # yumuşatma penceresi W sn geriden gelir: ortasına göre düzelt
            return sonuc
    sonuc["neden"] = "donmedi"
    return sonuc


def normale_donus(yayinci, an, a=None, ara_sn=60):
    """Diskteki chat kaydından hiz_normale_donus (yalnız `an` çevresindeki veriyi okur)."""
    a = a or ayarlar()
    gerek = time.time() - an + a["taban_dk"] * 60 + a["pencere_sn"] + 120
    return hiz_normale_donus(mesajlari_oku(yayinci, gerek), an, a, ara_sn)
