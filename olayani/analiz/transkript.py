"""Yerel konuşma tanıma: faster-whisper large-v3-turbo (CTranslate2, GPU, int8_float16). yukle -> cozumle -> bosalt.
Model iş bitince bellekten çıkar (bosalt). Düşük öncelik için çağıran süreç modeller.dusuk_oncelik() kullanır."""
import ctypes
import gc
import glob
import os
import site
from pathlib import Path

from . import modeller


def _ayar():
    from ..kick_api import ayar_oku
    a = {"hesap": "int8_float16", "dil": "tr", "beam": 1}
    try:
        a.update((ayar_oku().get("analiz") or {}).get("whisper") or {})
    except Exception:
        pass
    return a


def cuda_hazirla():
    """pip nvidia-cublas-cu12 / nvidia-cudnn-cu12 kitaplıklarını yükler (LD_LIBRARY_PATH çalışma anında etkisiz olduğundan
    ctypes ile RTLD_GLOBAL önyükleme; ayrıca alt süreçler için LD_LIBRARY_PATH'e de eklenir). -> bulunan dizinler."""
    dizinler = []
    for sp in site.getsitepackages():
        for alt in ("cublas", "cudnn", "cuda_nvrtc"):
            d = Path(sp) / "nvidia" / alt / "lib"
            if d.is_dir():
                dizinler.append(str(d))
    if dizinler:
        mevcut = os.environ.get("LD_LIBRARY_PATH", "")
        os.environ["LD_LIBRARY_PATH"] = ":".join(dizinler + ([mevcut] if mevcut else []))
    for desen in ("libcublasLt.so.12", "libcublas.so.12", "libcudnn.so.9"):
        for d in dizinler:
            for f in glob.glob(os.path.join(d, desen)):
                try:
                    ctypes.CDLL(f, mode=ctypes.RTLD_GLOBAL)
                except OSError:
                    pass
    return dizinler


def yukle(hesap=None, cihaz="cuda"):
    """-> WhisperModel. Model dosyaları yoksa FileNotFoundError (modelleri_kur.py)."""
    yol = modeller.yol("whisper")
    if not yol:
        raise FileNotFoundError("Whisper modeli kurulu değil (python modelleri_kur.py).")
    cuda_hazirla()
    from faster_whisper import WhisperModel
    a = _ayar()
    return WhisperModel(str(yol), device=cihaz, compute_type=hesap or (a["hesap"] if cihaz == "cuda" else "int8"))


def ses_oku(yol):
    """ffmpeg ile 16 kHz mono float32 dizi (PyAV 19 faster-whisper 1.2.1 ile uyumsuz; ffmpeg zaten projede kullanılıyor)."""
    import subprocess
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-i", str(yol), "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                       capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype=np.float32)


def cozumle(model, ses_yolu, baslangic_sn=0.0, dil=None, beam=None, kelimeler=None):
    """-> [{'bas': VOD sn, 'bit': VOD sn, 'metin': str}] (baslangic_sn = ses dosyasının VOD'daki başlangıcı).
    kelimeler: liste verilirse kelime zamanları {b, e, k} da eklenir (dosya başına göre; oto edit altyazısı)."""
    a = _ayar()
    ek = {} if kelimeler is None else {"word_timestamps": True}
    seg, _bilgi = model.transcribe(ses_oku(ses_yolu), language=dil or a["dil"], beam_size=beam or a["beam"], vad_filter=False,
                                   condition_on_previous_text=False, **ek)
    out = []
    for s in seg:
        if s.text.strip():
            out.append({"bas": baslangic_sn + s.start, "bit": baslangic_sn + s.end, "metin": s.text.strip()})
        if kelimeler is None or (getattr(s, "no_speech_prob", 0) > 0.6 and getattr(s, "avg_logprob", 0) < -1.0):
            continue
        for w in s.words or []:
            k = w.word.strip()
            if k and w.end > w.start:
                kelimeler.append({"b": round(float(w.start), 3), "e": round(float(w.end), 3), "k": k})
    return out


def saat(sn):
    sn = int(sn)
    return f"{sn // 3600}:{sn % 3600 // 60:02d}:{sn % 60:02d}"


def metne_cevir(segmentler):
    return "\n".join(f"[{saat(s['bas'])}] {s['metin']}" for s in segmentler)


def yaz(segmentler, hedef):
    Path(hedef).write_text(metne_cevir(segmentler) + "\n", encoding="utf-8")


def bosalt(model=None):
    """Modeli bellekten çıkarır (çağıran kendi referansını da silmeli: model = None)."""
    del model
    gc.collect()
