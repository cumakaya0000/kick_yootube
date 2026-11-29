"""Diskteki chat kayıtlarından istatistik (dinleyici kapalıyken de çalışır). Artımlı + önbellekli.

Önbellek: data/onbellek/istatistik.json  (dosya başına okunan bayt konumu + yayıncı başına dakikalık mesaj sayıları).
Her çağrıda sadece dosyaların YENİ baytları taranır (regex, JSON ayrıştırma yok). İlk hesap bütün dosyayı bir kez tarar.
Saat dilimi: Kick/TR (bugün = TR gününün başından beri).
"""
import json
import os
import re
import threading
import time
from calendar import timegm
from datetime import datetime, timedelta
from pathlib import Path

from .kick_api import KOK
from .tespit import TR

CHAT = KOK / "data" / "chat_logs"
ONBELLEK = KOK / "data" / "onbellek" / "istatistik.json"
KOVA = 30                      # önbellek çözünürlüğü (sn)
SAKLAMA_SN = 72 * 3600          # dakikalık sayaçlar bu kadar geriye tutulur
DOSYA_YASI_SN = 72 * 3600       # bundan eski değişmiş dosyalar taranmaz
_RE = re.compile(rb'"created_at": "(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)')
_kilit = threading.Lock()
_bellek = None
_son_yazma = 0


def _bos():
    return {"surum": 2, "dosyalar": {}, "yayincilar": {}}


def _yukle():
    global _bellek
    if _bellek is None:
        try:
            _bellek = json.loads(ONBELLEK.read_text(encoding="utf-8"))
            if _bellek.get("surum") != 2:
                _bellek = _bos()
        except (OSError, ValueError, AttributeError):
            _bellek = _bos()
    return _bellek


def sifirla():
    """Bellek önbelleğini bırak (testler / elle yenileme)."""
    global _bellek, _son_yazma
    _bellek, _son_yazma = None, 0


def _kaydet(zorla=False):
    global _son_yazma
    if not zorla and time.time() - _son_yazma < 15:
        return
    _son_yazma = time.time()
    try:
        ONBELLEK.parent.mkdir(parents=True, exist_ok=True)
        gecici = ONBELLEK.with_name(f"istatistik.json.{os.getpid()}.tmp")
        gecici.write_text(json.dumps(_bellek), encoding="utf-8")
        os.replace(gecici, ONBELLEK)
    except OSError:
        pass


def _tara_dosya(yol, kayit, yb):
    """Dosyanın yeni baytlarını tarar, yayıncı sözlüğüne (yb) dakikalık sayıları ekler."""
    try:
        boyut = yol.stat().st_size
    except OSError:
        return
    ofs = kayit.get("ofs", 0)
    if boyut < ofs:           # dosya küçülmüş/yeniden yazılmış: baştan (eski sayımlar çiftlenmesin diye bu dosyanın payı silinemez → nadir, kabul)
        ofs = 0
    dk = yb.setdefault("dk", {})
    son = yb.get("son", 0)
    with open(yol, "rb") as f:
        f.seek(ofs)
        tampon = b""
        while True:
            parca = f.read(8_000_000)
            if not parca:
                break
            tampon += parca
            tam = tampon.rfind(b"\n") + 1
            if tam == 0:
                continue
            for m in _RE.finditer(tampon[:tam]):
                y, mo, d, h, mi, s = map(int, m.groups())
                t = timegm((y, mo, d, h, mi, s))
                k = str(t // KOVA)
                dk[k] = dk.get(k, 0) + 1
                if t > son:
                    son = t
            ofs += tam
            tampon = tampon[tam:]
    kayit["ofs"] = ofs
    yb["son"] = son


def guncelle():
    """Bütün yayıncı dosyalarındaki yeni baytları tara. Dönüş: bool (değişiklik oldu mu)."""
    with _kilit:
        b = _yukle()
        degisti = False
        simdi = time.time()
        if CHAT.exists():
            for kl in CHAT.iterdir():
                if not kl.is_dir():
                    continue
                for dosya in sorted(kl.glob("*.jsonl")):
                    try:
                        st = dosya.stat()
                    except OSError:
                        continue
                    anahtar = f"{kl.name}/{dosya.name}"
                    kayit = b["dosyalar"].get(anahtar)
                    if kayit is None:
                        if simdi - st.st_mtime > DOSYA_YASI_SN:
                            continue
                        kayit = b["dosyalar"][anahtar] = {"ofs": 0}
                    if st.st_size == kayit["ofs"]:
                        continue
                    _tara_dosya(dosya, kayit, b["yayincilar"].setdefault(kl.name, {"dk": {}, "son": 0}))
                    degisti = True
        if degisti:
            sinir = int((simdi - SAKLAMA_SN) // KOVA)
            for yb in b["yayincilar"].values():
                eski = [k for k in yb["dk"] if int(k) < sinir]
                for k in eski:
                    del yb["dk"][k]
            _kaydet()
        return degisti


def tr_gun_basi(simdi=None, gun_once=0):
    n = datetime.fromtimestamp(simdi or time.time(), TR)
    g = n.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=gun_once)
    return g.timestamp()


def _toplam(dk, bas, bit):
    """[bas, bit) saniye aralığındaki mesaj sayısı."""
    return sum(n for k, n in dk.items() if bas <= int(k) * KOVA < bit)


def _kovala(dk, bas, kova_sn, adet):
    """bas'tan başlayan `adet` kova (kova_sn sn) → sayı listesi. Tek geçiş."""
    out = [0] * adet
    for k, n in dk.items():
        i = int((int(k) * KOVA - bas) // kova_sn)
        if 0 <= i < adet:
            out[i] += n
    return out


def aralik_bul(dk, bosluk_sn=900):
    """Chat etkinliği aralıkları [[bas, bit], ...] (arada bosluk_sn'den uzun sessizlik = ayrı aralık)."""
    zamanlar = sorted(int(k) * KOVA for k in dk)
    out = []
    for t in zamanlar:
        if out and t - out[-1][1] <= bosluk_sn:
            out[-1][1] = t + KOVA
        else:
            out.append([t, t + KOVA])
    return out


def yayinci_istatistigi(slug, simdi=None):
    """Sözlük (hepsi diskten/önbellekten; guncelle() çağrılmış olmalı):
    bugun_mesaj, dun_mesaj, hiz_30dk[60] (30 sn kova), hiz_2sa[60] (2 dk kova), hiz_bugun[] (10 dk kova, gün başından
    şimdiye), hiz_bugun_baslangic, hiz_bugun_saatlik[24] (TR günü saatleri), son30dk[30]/son2sa[120] (dakikalık),
    yayin_araliklari [[bas,bit]] (son 48 sa), son_mesaj_zamani."""
    simdi = simdi or time.time()
    with _kilit:
        yb = _yukle()["yayincilar"].get(slug) or {"dk": {}, "son": 0}
        dk = dict(yb["dk"])
        son = yb.get("son") or None
    gb, dun = tr_gun_basi(simdi), tr_gun_basi(simdi, 1)
    s30 = int(simdi // KOVA * KOVA)
    hiz30 = _kovala(dk, s30 - 59 * 30, 30, 60)
    h2 = int(simdi // 120 * 120)
    hiz2 = _kovala(dk, h2 - 59 * 120, 120, 60)
    dakika = int(simdi // 60 * 60)
    dak = _kovala(dk, dakika - 119 * 60, 60, 120)
    n10 = int((simdi - gb) // 600) + 1
    bugun_seri = _kovala(dk, gb, 600, n10)
    saatlik = _kovala(dk, gb, 3600, 24)
    return {"bugun_mesaj": _toplam(dk, gb, simdi + 60), "dun_mesaj": _toplam(dk, dun, gb),
            "dun_ayni_saate": _toplam(dk, dun, dun + (simdi - gb)),
            "hiz_30dk": hiz30, "hiz_2sa": hiz2, "hiz_bugun": bugun_seri, "hiz_bugun_baslangic": gb,
            "hiz_bugun_saatlik": saatlik, "son30dk": dak[-30:], "son2sa": dak,
            "yayin_araliklari": [a for a in aralik_bul(dk) if a[1] > simdi - 48 * 3600],
            "son_mesaj_zamani": son}


def tum_yayincilar():
    """Disk/önbellekte kaydı olan yayıncılar."""
    with _kilit:
        return sorted(_yukle()["yayincilar"])
