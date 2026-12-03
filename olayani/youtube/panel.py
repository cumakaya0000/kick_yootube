# Mantık cumakaya0000/kick (Apache-2.0) YouTube servislerinden uyarlanmıştır; kod yeniden yazılmıştır.
"""Kanal paneli: özet, son videolar, 48 saat performansı (kendi saatlik anlık görüntülerimiz + Analytics olduğu kadar), kota."""
from datetime import timedelta

from . import _ortak as o
from . import istemci as ist
from . import kimlik, kota, sinirlar

ANLIK = lambda: o.klasor() / "anlik.jsonl"      # noqa: E731


def _istemci():
    return ist.istemci_al()


def kanal_ozeti():
    """-> {kanal_id, kanal_adi, abone, izlenme, video_sayisi, abone_gizli, taklit, zaman}; hata: {'hata': metin}"""
    try:
        c = _istemci()
        d = c.kanal()
        d.pop("yukleme_listesi", None)
        d.update(taklit=c.taklit, zaman=o.simdi().isoformat(timespec="seconds"))
        return d
    except Exception as e:      # noqa
        return {"hata": "%s" % type(e).__name__, "taklit": False}


def son_videolar(n=10):
    """-> [{id, baslik, tarih, gizlilik, izlenme, begeni, yorum, url}] yeniden eskiye (hata: [])."""
    try:
        return _istemci().videolar(n)
    except Exception as e:      # noqa
        o.log.warning("son_videolar: %s", type(e).__name__)
        return []


def anlik_goruntu_al(n=15, simdi=None):
    """Son n videonun izlenme/beğeni sayısını anlik.jsonl'e ekler (1-2 birim). -> alınan kayıt sayısı"""
    c = _istemci()
    t = (simdi or o.simdi()).isoformat(timespec="seconds")
    n_ = 0
    for v in c.videolar(n):
        o.jsonl_ekle(ANLIK(), {"t": t, "id": v["id"], "izlenme": v["izlenme"], "begeni": v["begeni"], "yorum": v.get("yorum", 0), "baslik": v["baslik"]})
        n_ += 1
    return n_


def anlik_tik(simdi=None, aralik_dk=60):
    """Saatlik anlık görüntü: son görüntüden aralik_dk geçtiyse alır (arayüz/servis düzenli çağırır). -> alındı mı"""
    simdi = simdi or o.simdi()
    son = o.jsonl_oku(ANLIK(), son=1)
    if son:
        try:
            from datetime import datetime
            if simdi - datetime.fromisoformat(son[0]["t"]) < timedelta(minutes=aralik_dk):
                return False
        except ValueError:
            pass
    try:
        return anlik_goruntu_al(simdi=simdi) > 0
    except Exception as e:      # noqa
        o.log.warning("anlık görüntü: %s", type(e).__name__)
        return False


def performans_48s(simdi=None):
    """Son 48 saat. -> {'videolar': [{id, baslik, seri: [{t, izlenme}], artis_48s, saatlik: [{t, artis}]}], 'analytics': [...]|None,
    'analytics_not': str, 'kayit_sayisi'}. Anlık görüntü yoksa 'videolar' boştur (arayüz 'ilk görüntü bekleniyor' desin)."""
    from datetime import datetime
    simdi = simdi or o.simdi()
    esik = simdi - timedelta(hours=48)
    gruplar = {}
    kayitlar = 0
    for k in o.jsonl_oku(ANLIK()):
        try:
            if datetime.fromisoformat(k["t"]) < esik:
                continue
        except ValueError:
            continue
        gruplar.setdefault(k["id"], {"baslik": k.get("baslik"), "seri": []})["seri"].append({"t": k["t"], "izlenme": k["izlenme"]})
        kayitlar += 1
    out = []
    for vid, g in gruplar.items():
        s = sorted(g["seri"], key=lambda x: x["t"])
        saatlik = [{"t": b["t"], "artis": b["izlenme"] - a["izlenme"]} for a, b in zip(s, s[1:])]
        out.append({"id": vid, "baslik": g["baslik"], "seri": s, "artis_48s": s[-1]["izlenme"] - s[0]["izlenme"], "saatlik": saatlik})
    out.sort(key=lambda x: -x["artis_48s"])
    an = None
    try:
        an = _istemci().analytics((simdi - timedelta(days=3)).strftime("%Y-%m-%d"), simdi.strftime("%Y-%m-%d"))
    except Exception:       # noqa
        an = None
    return {"videolar": out, "analytics": an, "analytics_not": sinirlar.ANALYTICS_GECIKME, "kayit_sayisi": kayitlar}


def kota_durumu():
    return kota.durum()


def ozet():
    """Arayüz için tek çağrı: {hesap, kanal, videolar, kota, sinirlar}"""
    return {"hesap": kimlik.durum(), "kanal": kanal_ozeti(), "videolar": son_videolar(10), "kota": kota.durum(), "sinirlar": sinirlar.metinler()}
