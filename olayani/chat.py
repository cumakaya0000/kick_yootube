"""Chat mesajlarını arayüz için okur: canlı akış (kuyruk + artımlı), olay çevresi chat ve hız serisi. Ağ yok.

İmleç = "<dosya adı>:<bayt konumu>" metni; arayüz sadece sakla ve chat_yeni()'ye geri ver.
Emote: içerikteki "[emote:ID:ad]" parçaları {tur:"emote", emote_id, ad} olur (resim URL'si resmi belgede yok → verilmez).
"""
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .kick_api import KOK
from .tespit import TR

CHAT = KOK / "data" / "chat_logs"
_EMOTE = re.compile(r"\[emote:(\d+):([^\]]+)\]")


@dataclass
class Rozet:
    tip: str                     # subscriber | moderator | vip | og | founder | sub_gifter | verified | broadcaster ...
    metin: str
    adet: int | None = None      # abone ayı / hediye sayısı (varsa)


@dataclass
class Parca:
    tur: str                     # "metin" | "emote"
    metin: str = ""              # tur=metin ise düz yazı; emote ise ad
    emote_id: str | None = None
    ad: str | None = None


@dataclass
class Yanit:
    mesaj_id: str | None
    nick: str
    icerik: str


@dataclass
class ChatMesaj:
    zaman: float                 # unix (Kick created_at)
    saat: str                    # HH:MM:SS Kick/TR saati
    mesaj_id: str
    nick: str
    renk: str | None             # "#RRGGBB" ya da None
    rozetler: list = field(default_factory=list)   # list[Rozet]
    icerik: str = ""             # ham içerik ("[emote:..]" dahil)
    parcalar: list = field(default_factory=list)   # list[Parca]
    yanit: Yanit | None = None
    isaret: dict = field(default_factory=lambda: {"kufur": False, "kisisel": False})   # olayani.uretim.hassas varsa dolar


@dataclass
class ChatSayfa:
    mesajlar: list               # list[ChatMesaj] eskiden yeniye
    imlec: str                   # sonraki chat_yeni() çağrısına ver
    kesildi: bool = False        # sınır yüzünden bazı mesajlar atlandıysa True


@dataclass
class HizSerisi:
    baslangic: float             # ilk kovanın unix zamanı
    kova_sn: int
    sayilar: list                # kova başına mesaj sayısı
    olay_kova: int | None = None  # olay anının kova indeksi


@dataclass
class OlayChat:
    mesajlar: list
    hiz: HizSerisi
    olay_an: float
    bas: float
    son: float
    kesildi: bool = False


def _zaman(iso):
    if not iso:
        return 0.0
    s = str(iso).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    if "." in s:
        p = s.split(".", 1)
        sub = p[1]
        tz = ""
        if "+" in sub:
            sub, tz = sub.split("+", 1)
            tz = "+" + tz
        elif "-" in sub:
            sub, tz = sub.split("-", 1)
            tz = "-" + tz
        sub = sub[:6].ljust(6, "0")
        s = p[0] + "." + sub + (tz if tz else "+00:00")
    elif "+" not in s and "-" not in s[10:]:
        s = s + "+00:00"
    try:
        return datetime.fromisoformat(s).timestamp()
    except (ValueError, TypeError):
        try:
            return float(iso)
        except (ValueError, TypeError):
            return 0.0


def parcala(icerik):
    out, i = [], 0
    for m in _EMOTE.finditer(icerik or ""):
        if m.start() > i:
            out.append(Parca("metin", icerik[i:m.start()]))
        out.append(Parca("emote", m.group(2), m.group(1), m.group(2)))
        i = m.end()
    if i < len(icerik or ""):
        out.append(Parca("metin", icerik[i:]))
    return out


def _isaret(icerik):
    try:
        from .uretim import hassas
        ham = _EMOTE.sub(" ", icerik or "")
        return hassas.hassas_mi(ham) if ham.strip() else {"kufur": False, "kisisel": False}
    except Exception:   # modül yok / hata: alan boş kalır
        return {"kufur": False, "kisisel": False}


def mesaj_cevir(kayit):
    """JSONL kaydı → ChatMesaj (chat olayı değilse/bozuksa None)."""
    try:
        if kayit.get("olay") not in (None, "chat.message.sent"):
            return None
        v = kayit["veri"]
        t = _zaman(v["created_at"])
        gonderen = v.get("sender") or {}
        kimlik = gonderen.get("identity") or {}
        y = v.get("replies_to")
        icerik = v.get("content") or ""
        return ChatMesaj(
            zaman=t, saat=datetime.fromtimestamp(t, TR).strftime("%H:%M:%S"),
            mesaj_id=v.get("message_id") or kayit.get("mesaj_id", ""), nick=gonderen.get("username", ""),
            renk=kimlik.get("username_color"),
            rozetler=[Rozet(b.get("type", ""), b.get("text", ""), b.get("count")) for b in (kimlik.get("badges") or [])],
            icerik=icerik, parcalar=parcala(icerik),
            yanit=Yanit(y.get("message_id"), (y.get("sender") or {}).get("username", ""), y.get("content") or "")
            if isinstance(y, dict) else None, isaret=_isaret(icerik))
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


def _dosyalar(yayinci):
    from .izin import guvenli_slug
    yayinci = guvenli_slug(yayinci)
    return sorted((CHAT / yayinci).glob("*.jsonl"))


def _satirlari_cevir(veri, sinir=None):
    out = []
    for s in veri.splitlines():
        if not s.strip():
            continue
        try:
            m = mesaj_cevir(json.loads(s))
        except ValueError:
            continue
        if m:
            out.append(m)
    return out


def chat_akisi(yayinci, son=300):
    """Yayıncının son `son` mesajı (eskiden yeniye) + imleç. Dosyanın sonundan geriye doğru okur (hızlı)."""
    yayinci = yayinci.lower()
    dosyalar = _dosyalar(yayinci)
    mesajlar, imlec = [], ""
    for dosya in reversed(dosyalar):
        with open(dosya, "rb") as f:
            boyut = f.seek(0, 2)
            if not imlec:
                tam_boyut = f.tell()
                f.seek(0)
                imlec = f"{dosya.name}:{_son_satir_sonu(f, boyut)}"
            konum, tampon = boyut, b""
            while konum > 0 and tampon.count(b"\n") <= son:
                adim = min(262144, konum)
                konum -= adim
                f.seek(konum)
                tampon = f.read(adim) + tampon
            if konum > 0:
                tampon = tampon.split(b"\n", 1)[1]    # yarım ilk satır
            tampon = tampon[:tampon.rfind(b"\n") + 1]
        mesajlar = _satirlari_cevir(tampon)[-son:] + mesajlar
        if len(mesajlar) >= son:
            break
    mesajlar = sorted(mesajlar, key=lambda m: m.zaman)[-son:]
    return ChatSayfa(mesajlar, imlec or ":0")


def _son_satir_sonu(f, boyut):
    """Dosyadaki son TAM satırın bittiği bayt konumu."""
    konum = boyut
    adim = 65536
    while konum > 0:
        a = min(adim, konum)
        f.seek(konum - a)
        blok = f.read(a)
        i = blok.rfind(b"\n")
        if i >= 0:
            return konum - a + i + 1
        konum -= a
    return 0


def chat_yeni(yayinci, imlec, en_fazla=2000):
    """İmleçten sonraki yeni mesajlar. Gün değişince sonraki dosyaya geçer. Dönüş: ChatSayfa (yeni imleç dahil)."""
    yayinci = yayinci.lower()
    dosyalar = _dosyalar(yayinci)     # slug doğrulaması _dosyalar içinde (ValueError)
    if not dosyalar:
        return ChatSayfa([], imlec or ":0")
    ad, _, ofs = (imlec or ":0").rpartition(":")
    try:
        ofs = int(ofs)
    except ValueError:
        ofs = 0
    adlar = [d.name for d in dosyalar]
    if ad not in adlar:
        ad, ofs = adlar[-1], 0 if not ad else 0
    mesajlar, kesildi = [], False
    while True:
        if "/" in ad or ".." in ad:
            ad, ofs = adlar[-1], 0
        yol = CHAT / yayinci / ad
        with open(yol, "rb") as f:
            boyut = f.seek(0, 2)
            if ofs > boyut:
                ofs = 0
            f.seek(ofs)
            veri = f.read(min(boyut - ofs, 16_000_000))
        tam = veri.rfind(b"\n") + 1
        yeni = _satirlari_cevir(veri[:tam])
        ofs += tam
        mesajlar += yeni
        i = adlar.index(ad)
        if ofs >= boyut and i + 1 < len(adlar):     # bu dosya bitti, sonraki gün dosyası var
            ad, ofs = adlar[i + 1], 0
            continue
        break
    if len(mesajlar) > en_fazla:
        mesajlar, kesildi = mesajlar[-en_fazla:], True
    return ChatSayfa(mesajlar, f"{ad}:{ofs}", kesildi)


def _satir_zamani(f, konum, boyut):
    """konum'dan sonraki ilk TAM satırın (zaman, satır_başı_ofseti); yoksa None."""
    f.seek(konum)
    if konum:
        f.readline()
    bas = f.tell()
    s = f.readline()
    if not s:
        return None
    m = re.search(rb'"created_at": "([^"]+)"', s)
    try:
        return _zaman(m.group(1).decode()), bas
    except (AttributeError, ValueError):
        return None


def _ofset_bul(f, boyut, hedef):
    """Zamanı >= hedef olan ilk satırın yaklaşık ofseti (ikili arama; dosya zamana göre kabaca sıralı)."""
    alt, ust = 0, boyut
    while ust - alt > 65536:
        orta = (alt + ust) // 2
        r = _satir_zamani(f, orta, boyut)
        if r is None or r[0] >= hedef:
            ust = orta
        else:
            alt = orta
    return max(0, alt - 65536 if alt else 0)


def aralik_mesajlari(yayinci, bas, son, en_fazla=6000):
    """[bas, son] (unix) aralığındaki mesajlar, eskiden yeniye. Dönüş: (list[ChatMesaj], kesildi)."""
    yayinci = yayinci.lower()
    out = []
    for dosya in _dosyalar(yayinci):
        with open(dosya, "rb") as f:
            boyut = f.seek(0, 2)
            f.seek(_ofset_bul(f, boyut, bas - 30))
            f.readline() if f.tell() else None
            for s in f:
                m = re.search(rb'"created_at": "([^"]+)"', s)
                if not m:
                    continue
                try:
                    t = _zaman(m.group(1).decode())
                except ValueError:
                    continue
                if t > son + 30:
                    break
                if bas <= t <= son:
                    c = mesaj_cevir(json.loads(s))
                    if c:
                        out.append(c)
    out.sort(key=lambda m: m.zaman)
    kesildi = len(out) > en_fazla
    return (out[:en_fazla] if kesildi else out), kesildi


def hiz_serisi(mesajlar, bas, son, kova_sn=5, olay_an=None):
    n = max(1, int((son - bas) // kova_sn) + 1)
    sayilar = [0] * n
    for m in mesajlar:
        i = int((m.zaman - bas) // kova_sn)
        if 0 <= i < n:
            sayilar[i] += 1
    return HizSerisi(bas, kova_sn, sayilar, int((olay_an - bas) // kova_sn) if olay_an and bas <= olay_an <= son else None)
