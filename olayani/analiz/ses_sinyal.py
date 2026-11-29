"""Ses sinyalleri (ucuz, CPU, akış halinde): saniyelik RMS/loudness, spektral akı (onset), ani yükselme, bağırma göstergesi.
ffmpeg sesi 16 kHz mono s16 olarak boruya verir; 1 sn'lik parçalar işlenir (RAM sabit, ~birkaç MB; 4 sa = 14400 satır)."""
import subprocess
from collections import deque

import numpy as np

SR = 16000
FRAME, HOP = 1024, 512
_PENCERE = np.hanning(FRAME).astype(np.float32)
_FREKANS = np.fft.rfftfreq(FRAME, 1 / SR)
_HF = _FREKANS >= 2000          # "yüksek frekans" payı: >= 2 kHz


def _saniye_ozellik(x, onceki_mag):
    """x: 1 sn'lik float32 örnek. -> (rms_db, akı, hf_pay, son_mag)."""
    rms = float(np.sqrt(np.mean(x * x)) + 1e-9)
    db = 20 * np.log10(rms)
    n = (len(x) - FRAME) // HOP + 1
    if n < 1:
        return db, 0.0, 0.0, onceki_mag
    idx = np.arange(FRAME)[None, :] + HOP * np.arange(n)[:, None]
    mag = np.abs(np.fft.rfft(x[idx] * _PENCERE, axis=1))
    lm = np.log1p(mag * 30)
    onc = lm[0] if onceki_mag is None else onceki_mag
    ks = np.vstack([onc[None], lm[:-1]])
    aki = float(np.maximum(lm - ks, 0).sum(axis=1).max())     # saniyedeki en güçlü onset
    en = (mag ** 2).sum(axis=0)
    hf = float(en[_HF].sum() / (en.sum() + 1e-9))
    return db, aki, hf, lm[-1]


def _komut(yol, bas, sure):
    from ..oncelik import onek
    k = onek() + ["ffmpeg", "-nostdin", "-v", "error"]
    if bas:
        k += ["-ss", str(bas)]
    if sure:
        k += ["-t", str(sure)]
    return k + ["-i", str(yol), "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "pipe:1"]


def saniyelik(yol, bas_sn=0.0, sure_sn=None, taban_sn=120):
    """Dosyayı akış halinde işler. -> dict(saniye=[...], rms_db, aki, hf, yukselme, bagirma) numpy dizileri (bas_sn'den itibaren,
    indeks i = bas_sn+i. saniye). yukselme = son 3 sn ort. dB - önceki taban_sn'nin medyanı (dB);
    bagirma = (yukselme dB / 10) * (hf payı / taban hf) sınırlanmış 0-3."""
    p = subprocess.Popen(_komut(yol, bas_sn, sure_sn), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    db, aki, hf = [], [], []
    onceki = None
    try:
        while True:
            b = p.stdout.read(SR * 2)
            if len(b) < SR * 2 // 2:
                break
            x = np.frombuffer(b[:len(b) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
            d, a, h, onceki = _saniye_ozellik(x, onceki)
            db.append(d); aki.append(a); hf.append(h)
    finally:
        p.stdout.close()
        p.kill()
        p.wait()
    db, aki, hf = np.array(db), np.array(aki), np.array(hf)
    yuk = np.zeros(len(db)); bag = np.zeros(len(db))
    gec_db, gec_hf = deque(maxlen=taban_sn), deque(maxlen=taban_sn)
    for i in range(len(db)):
        if len(gec_db) >= 10:
            tb = float(np.median(gec_db))
            kisa = float(db[max(0, i - 2):i + 1].mean())
            yuk[i] = kisa - tb
            hb = float(np.median(gec_hf)) + 1e-3
            bag[i] = min(3.0, max(0.0, yuk[i] / 10.0) * (hf[i] / hb) ** 0.5)
        gec_db.append(db[i]); gec_hf.append(hf[i])
    return {"saniye": bas_sn + np.arange(len(db)), "rms_db": db, "aki": aki, "hf": hf, "yukselme": yuk, "bagirma": bag}


def _rz(x, taban=1.0):
    """Sağlam z-puanı (medyan/MAD); ölçek `taban`ın altına inmez (sessiz/kısa kayıtta patlamasın)."""
    m = np.median(x)
    s = max(np.median(np.abs(x - m)) * 1.4826, taban)
    return (x - m) / s


def adaylar(oz, n=10, soguma_sn=30, pencere=(-5, 3)):
    """En yüksek n an. -> [{saniye, puan, bilesen:{...}, bas, bit}] puana göre azalan; adaylar arası >= soguma_sn."""
    if len(oz["saniye"]) == 0:
        return []
    z = {"yukselme": _rz(oz["yukselme"], 2.0), "aki": _rz(oz["aki"], max(5.0, 0.1 * float(np.median(oz["aki"])))),
         "bagirma": _rz(oz["bagirma"], 0.2), "rms": _rz(oz["rms_db"], 2.0)}
    skor = 0.35 * z["yukselme"] + 0.25 * z["bagirma"] + 0.2 * z["aki"] + 0.2 * z["rms"]
    sira = np.argsort(-skor)
    out = []
    for i in sira:
        t = float(oz["saniye"][i])
        if any(abs(t - o["saniye"]) < soguma_sn for o in out):
            continue
        out.append({"saniye": t, "puan": float(skor[i]),
                    "bilesen": {k: float(v[i]) for k, v in z.items()},
                    "bas": t + pencere[0], "bit": t + pencere[1]})
        if len(out) >= n:
            break
    return out


def ozet(yol, bas_sn=0.0, sure_sn=None, n=10):
    oz = saniyelik(yol, bas_sn, sure_sn)
    return {"saniyelik": oz, "adaylar": adaylar(oz, n)}
