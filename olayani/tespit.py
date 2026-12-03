"""Sıçrama tespiti (Faz 2): kayıtlı chat üzerinde, içerik filtresi olmadan.

Sinyal 1 — chat hızı: her saniye için son `pencere_sn` saniyedeki mesaj/sn, aynı yayıncının "normal"ine
  (kayıtlı son `taban_dk` dakikanın ortalaması) bölünür. `esik_kat` katını geçen anlar sıçramadır.
  Güç puanı = sıçrama boyunca ulaşılan en yüksek kat.
Sinyal 2 — klip linki: `klip_pencere_sn` içinde `klip_esik` kadar klip linki paylaşılırsa, hız sıçraması
  olmasa da aday olarak listelenir. Her adayda olay sonrası paylaşılan klip linki sayısı gösterilir.
Dinleyicinin kapalı olduğu aralıklar (`bosluk_sn` boyunca hiç mesaj yok) normal hıza katılmaz.
"""
import bisect
import json
import math
import time
from array import array
from collections import Counter
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import saglam
from .kick_api import KOK, ayar_oku
from . import yayin

TR = ZoneInfo("Europe/Istanbul")
VARSAYILAN = {"pencere_sn": 10, "taban_dk": 10, "taban_min_dk": 3, "taban_max_geri_dk": 60,
              "taban_alt_sinir": 0.2, "esik_kat": 3.0, "min_mesaj": 20, "sogume_sn": 60,
              "bosluk_sn": 60, "once_sn": 25, "sonra_sn": 10, "klip_sonra_sn": 180,
              "klip_pencere_sn": 120, "klip_esik": 2}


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
                yield satir.decode("utf-8", "replace")


class MesajDizisi:
    """Zamana göre sıralı [(unix, nick, içerik)] — bellekte sıkıştırılmış (zaman array('d'), metinler tek bayt bloğunda).
    Liste gibi davranır: len, m[i] -> (t, nick, içerik), for t, nick, icerik in m. `.t` = zaman dizisi (hızlı hesap için)."""
    __slots__ = ("t", "_u", "_b")

    def __init__(self, zamanlar, uclar, blok):
        self.t, self._u, self._b = zamanlar, uclar, blok

    def __len__(self):
        return len(self.t)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[k] for k in range(*i.indices(len(self.t)))]
        if i < 0:
            i += len(self.t)
        if not 0 <= i < len(self.t):
            raise IndexError(i)
        a = self._u[2 * i - 1] if i else 0
        b, c = self._u[2 * i], self._u[2 * i + 1]
        return (self.t[i], self._b[a:b].decode("utf-8", "surrogatepass"), self._b[b:c].decode("utf-8", "surrogatepass"))

    def __iter__(self):
        for i in range(len(self.t)):
            yield self[i]


def _mesaj_dizisi(kayitlar):
    """kayitlar: (t, nick, içerik) üreteci. Eski `sorted(list)` ile AYNI sıra: önce zaman, eşit zamanda (nick, içerik)."""
    t, u, blok = array("d"), array("I"), bytearray()
    for z, nick, icerik in kayitlar:
        t.append(z)
        blok += nick.encode("utf-8", "surrogatepass")
        u.append(len(blok))
        blok += icerik.encode("utf-8", "surrogatepass")
        u.append(len(blok))
    sirali = all(t[i] < t[i + 1] for i in range(len(t) - 1))
    if sirali:
        return MesajDizisi(t, u, blok)
    ham = MesajDizisi(t, u, blok)
    sira = sorted(range(len(t)), key=t.__getitem__)
    i = 0
    while i < len(sira):                      # eşit zamanlı seri: (nick, içerik) sırası
        j = i + 1
        while j < len(sira) and t[sira[j]] == t[sira[i]]:
            j += 1
        if j - i > 1:
            sira[i:j] = sorted(sira[i:j], key=lambda k: ham[k][1:])
        i = j
    t2, u2, blok2 = array("d"), array("I"), bytearray()
    for k in sira:
        z, nick, icerik = ham[k]
        t2.append(z)
        blok2 += nick.encode("utf-8", "surrogatepass")
        u2.append(len(blok2))
        blok2 += icerik.encode("utf-8", "surrogatepass")
        u2.append(len(blok2))
    return MesajDizisi(t2, u2, blok2)


def _zamanlar(msj):
    t = getattr(msj, "t", None)
    return t if t is not None else [m[0] for m in msj]


def mesajlari_oku(yayinci, son_sn=None):
    """Zamana göre sıralı [(unix_zaman, nick, içerik), ...] (MesajDizisi: liste gibi, ama bellekte ~6 kat küçük).
    son_sn verilirse sadece o kadar eski veri (canlı tespit için hızlı)."""
    kesim = time.time() - son_sn if son_sn else 0
    from .izin import guvenli_slug
    yayinci = guvenli_slug(yayinci)

    def uret():
        for dosya in _dosyalar(KOK / "data" / "chat_logs" / yayinci, son_sn):
            for satir in _satirlar(dosya, kesim, lambda k: _zaman(k["veri"]["created_at"])):
                k = saglam.json_satir(satir, dosya)
                if not isinstance(k, dict) or k.get("olay") != "chat.message.sent":
                    continue
                try:
                    v = k["veri"]
                    t = _zaman(v["created_at"])
                except (KeyError, TypeError, ValueError):
                    continue
                if t >= kesim:
                    nick = (v.get("sender") or {}).get("username", "")
                    yield (t, nick if isinstance(nick, str) else str(nick),
                           v.get("content") if isinstance(v.get("content"), str) else str(v.get("content") or ""))
    return _mesaj_dizisi(uret())


def klipleri_oku(yayinci, son_sn=None):
    out = []
    kesim = time.time() - son_sn if son_sn else 0
    for dosya in _dosyalar(KOK / "data" / "klip_linkleri" / yayinci, son_sn):
        for satir in open(dosya, encoding="utf-8", errors="replace"):
            k = saglam.json_satir(satir, dosya)
            try:
                if isinstance(k, dict) and k.get("zaman") and _zaman(k["zaman"]) >= kesim:
                    out.append((_zaman(k["zaman"]), k["link"]))
            except (KeyError, TypeError, ValueError):
                continue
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
    # Pencerenin başındaki saniyelerin "normal hızı" da tam veriyle hesaplansın: taban için fazladan geçmiş okunur, adaylar sonra
    # pencereye göre süzülür (yoksa pencere kaydıkça tam son_sn önceki sıradan anlar kısa taban yüzünden yeni olay sanılıyordu).
    sinir = time.time() - son_sn if son_sn else None
    if son_sn:
        son_sn = son_sn + max(a["taban_max_geri_dk"], a["taban_dk"]) * 60 + a["bosluk_sn"]
    msj = mesajlari_oku(yayinci, son_sn)
    if not msj:
        return []
    W = int(a["pencere_sn"])
    zam = _zamanlar(msj)
    t0 = int(zam[0])
    n = int(zam[-1]) - t0 + 1
    sayi = [0] * n
    for t in zam:
        sayi[int(t) - t0] += 1
    # Kayıtlı (dinleyici açık) saniyeler: iki mesaj arası >= bosluk_sn ise aradaki saniyeler kayıt dışı
    kayitli = [True] * n
    for ta, tb in zip(zam, zam[1:]):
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
        tepe = max(range(g[0], g[-1] + 1), key=lambda s: hiz[s])
        adaylar.append({"tur": "hiz", "an": t0 + an, "bitis": t0 + g[-1], "tepe_an": t0 + tepe,
                        "normal": normal, "sapma": sapma, "tepe_hiz": hiz[tepe],
                        "guc": hiz[tepe] / normal, "z": (hiz[tepe] - ort) / sapma if sapma else None})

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
        adaylar.append({"tur": "klip", "an": ilk, "bitis": tj, "tepe_an": ilk, "normal": normal,
                        "sapma": tb[1] if tb else None, "tepe_hiz": h,
                        "guc": h / normal if normal else 0.0, "z": None})

    if sinir:
        adaylar = [c for c in adaylar if c["an"] >= sinir]

    # Ayrıntılar: pencere mesajları, en çok yazılanlar, klip sayısı, VOD zamanı
    for c in adaylar:
        c["yayinci"] = yayinci
        bas, son = c["an"] - a["once_sn"], c["an"] + a["sonra_sn"]
        pencere = [msj[k] for k in range(bisect.bisect_left(zam, bas), bisect.bisect_right(zam, son))]
        c["pencere_mesaj"] = len(pencere)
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
    for t in _zamanlar(msj):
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
    son_msj = int(max(_zamanlar(msj), default=0)) - bas      # bundan sonrası kayıtta YOK (bilinmiyor), "0 mesaj" değil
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
