"""Kelime zamanlı doğal altyazı: faster-whisper (word_timestamps) ayrı süreçte (iş bitince bellek boşalır) -> 2-4 kelimelik
gruplar -> sade ASS (beyaz, ince kontur + gölge, animasyon/emoji yok). Model yoksa / hata -> kelime listesi boş, altyazısız devam.

Not: olayani/analiz/transkript.py'ye dokunulmaz; yalnız yukle/ses_oku/bosalt kullanılır (cozumle kelime vermediği için sarmalayıcı)."""
import json, os, subprocess, sys
from pathlib import Path

from .arac import oncelik_oneki, log, KOK, alt_surec_calistir, Iptal


def _kelimeler_calis(kesit, cikti):
    """Alt süreçte çalışır: kesit sesi -> {'kelimeler': [{b, e, k}]} JSON."""
    from olayani.analiz import transkript
    model = transkript.yukle()
    ses = transkript.ses_oku(kesit)
    seg, _ = model.transcribe(ses, language="tr", beam_size=1, vad_filter=False, condition_on_previous_text=False, word_timestamps=True)
    out = []
    for s in seg:
        if getattr(s, "no_speech_prob", 0) > 0.6 and getattr(s, "avg_logprob", 0) < -1.0:
            continue
        for w in (s.words or []):
            k = w.word.strip()
            if k and w.end > w.start:
                out.append({"b": round(float(w.start), 3), "e": round(float(w.end), 3), "k": k})
    transkript.bosalt(model)
    Path(cikti).write_text(json.dumps({"kelimeler": out}, ensure_ascii=False), encoding="utf-8")


def kelimeler_al(kesit, onbellek, zorla=False, timeout=600):
    """-> (kelimeler, not). Önbellek (oto_edit_kelimeler.json) kesitten yeniyse onu kullanır."""
    onbellek = Path(onbellek)
    try:
        if not zorla and onbellek.is_file() and onbellek.stat().st_mtime >= Path(kesit).stat().st_mtime:
            return json.loads(onbellek.read_text(encoding="utf-8"))["kelimeler"], "önbellek"
        from olayani.analiz import modeller
        if not modeller.yol("whisper"):
            return [], "whisper modeli kurulu değil; altyazısız"
        gecici = onbellek.with_suffix(".gecici")
        env = dict(os.environ, PYTHONPATH=str(KOK))
        kod, _o, hata = alt_surec_calistir(oncelik_oneki() + [sys.executable, "-m", "olayani.medya.altyazi", str(kesit), str(gecici)],
                                           timeout=timeout, env=env, cwd=str(KOK))
        if kod != 0 or not gecici.is_file():
            log("altyazı: whisper başarısız: " + (hata or "")[-300:])
            return [], "whisper çalışmadı; altyazısız"
        os.replace(gecici, onbellek)
        return json.loads(onbellek.read_text(encoding="utf-8"))["kelimeler"], "whisper"
    except Iptal:
        Path(onbellek).with_suffix(".gecici").unlink(missing_ok=True)
        raise
    except Exception as e:
        log(f"altyazı: {e}")
        return [], f"hata: {str(e)[:120]}; altyazısız"


def gruplar(kelimeler, en_az=2, en_cok=4, bosluk=0.45, maks_sn=1.8):
    """Kelimeleri 2-4'lü gruplara böler (uzun duraklama / noktalama / süre sınırında keser)."""
    out, cur = [], []
    for w in kelimeler:
        if cur and (w["b"] - cur[-1]["e"] > bosluk or len(cur) >= en_cok or w["e"] - cur[0]["b"] > maks_sn):
            out.append(cur)
            cur = []
        cur.append(w)
        if len(cur) >= en_az and cur[-1]["k"][-1:] in ".?!,":
            out.append(cur)
            cur = []
    if cur:
        if out and len(cur) == 1 and cur[0]["b"] - out[-1][-1]["e"] < bosluk and len(out[-1]) < en_cok:
            out[-1].append(cur[0])
        else:
            out.append(cur)
    res = []
    for g in out:
        res.append({"b": g[0]["b"], "e": g[-1]["e"], "metin": " ".join(w["k"] for w in g)})
    for i, g in enumerate(res):  # grup, bir sonraki başlayana kadar (en çok 0.4 sn) ekranda kalsın
        sonraki = res[i + 1]["b"] if i + 1 < len(res) else g["e"] + 0.4
        g["e"] = min(max(g["e"], g["b"] + 0.35), sonraki - 0.02, g["e"] + 0.4) if sonraki - g["e"] > 0.02 else g["e"]
    return res


def _ass_sure(t):
    t = max(0.0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def ass_yaz(hedef, parcalar, genislik=1080, yukseklik=1920, boyut=64, ust_px=1000):
    """parcalar: [{'b','e','metin'}] ÇIKTI zamanında. Üst-orta hizalı (Alignment 8), MarginV=ust_px."""
    baslik = (f"[Script Info]\nScriptType: v4.00+\nPlayResX: {genislik}\nPlayResY: {yukseklik}\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n"
              "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
              "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
              f"Style: Yazi,Noto Sans,{boyut},&H00FFFFFF,&H00FFFFFF,&H00101010,&H80000000,-1,0,0,0,100,100,0,0,1,3.2,1.5,8,90,90,{ust_px},1\n\n"
              "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    satir = [f"Dialogue: 0,{_ass_sure(p['b'])},{_ass_sure(p['e'])},Yazi,,0,0,0,,{p['metin'].replace(chr(10), ' ')}" for p in parcalar]
    Path(hedef).write_text(baslik + "\n".join(satir) + "\n", encoding="utf-8")
    return str(hedef)


if __name__ == "__main__":  # alt süreç girişi: python -m olayani.medya.altyazi <kesit> <cikti.json>
    _kelimeler_calis(sys.argv[1], sys.argv[2])
