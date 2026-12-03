"""Yerel LLM: Gemma 3 4B instruct Q4_K_M, llama.cpp (llama-server, yalnız 127.0.0.1). baslat -> degerlendir -> durdur.
Çıktı json_schema ile kısıtlı: {ilginc 0-100, neden, tam_saniye (VOD başından sn), kanca}."""
import json
import os
import re
import signal
import socket
import subprocess
import time
from pathlib import Path

import requests

from .. import sistem
from . import modeller

SEMA = {"type": "object", "additionalProperties": False, "required": ["ilginc", "neden", "tam_saniye", "kanca"],
        "properties": {"ilginc": {"type": "integer", "minimum": 0, "maximum": 100},
                       "neden": {"type": "string"}, "tam_saniye": {"type": "integer", "minimum": 0},
                       "kanca": {"type": "string"}}}

SISTEM = ("Sen bir YouTube Shorts editörüsün. Kick yayınından alınan Türkçe konuşma dökümünü okuyup bu anın kısa videoya "
          "uygun, izleyiciyi güldüren/şaşırtan/heyecanlandıran bir olay olup olmadığını değerlendirirsin. "
          "Yalnızca verilen metne dayan, uydurma. Rutin sohbet, selamlaşma, bağış/abone teşekkürü düşük puan alır.")


def _ayar():
    from ..kick_api import ayar_oku
    a = {"ctx": 4096, "gpu_katman": 99, "sicaklik": 0.2, "gorsel_ctx": 8192, "gorsel_ubatch": 2048}
    try:
        a.update((ayar_oku().get("analiz") or {}).get("llm") or {})
    except Exception:
        pass
    return a


class Sunucu:
    """llama-server alt süreci (düşük öncelik). with ya da baslat()/durdur()."""

    def __init__(self, gorsel=False, model_yolu=None):
        """model_yolu: isteğe bağlı başka .gguf (ör. data/modeller/aciklama/*.gguf); verilmezse Gemma."""
        self.proc, self.port, self.gorsel, self.model_yolu = None, 0, gorsel, model_yolu

    def baslat(self, bekle_sn=240):
        bin_dizin = modeller.yol("llama_cpp")
        gguf = Path(self.model_yolu) if self.model_yolu else modeller.yol("gemma")
        if self.model_yolu and not gguf.is_file():
            raise FileNotFoundError("Model dosyası yok: %s" % gguf.name)
        mmproj = modeller.yol("gemma_gorsel") if self.gorsel else None
        if self.gorsel and not mmproj:
            raise FileNotFoundError("Görsel model (mmproj) kurulu değil (python modelleri_kur.py).")
        if not (bin_dizin and gguf):
            raise FileNotFoundError("llama.cpp ya da Gemma modeli kurulu değil (python modelleri_kur.py).")
        a = _ayar()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        env = dict(os.environ, LD_LIBRARY_PATH=f"{bin_dizin}:{os.environ.get('LD_LIBRARY_PATH', '')}")
        komut = sistem.agir_is_oneki(19) + [str(bin_dizin / "llama-server"), "-m", str(gguf), "--host", "127.0.0.1",
                 "--port", str(self.port), "-c", str(a["gorsel_ctx"] if mmproj else a["ctx"]), "-ngl", str(a["gpu_katman"]), "--no-webui", "--parallel", "1", "--cache-ram", "0"]
        if mmproj:      # görsel: kare başına ~256 token; -ub tüm karelerin toplamından büyük olsun
            komut += ["--mmproj", str(mmproj), "-ub", str(a["gorsel_ubatch"]), "-b", str(a["gorsel_ubatch"]), "--no-mmproj-offload"] if a.get("mmproj_cpu") else \
                     ["--mmproj", str(mmproj), "-ub", str(a["gorsel_ubatch"]), "-b", str(a["gorsel_ubatch"])]
        if a.get("cihaz"):
            komut += ["--device", str(a["cihaz"])]
        self.proc = subprocess.Popen(komut, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **sistem.yeni_oturum_ayari(dusuk=True))
        t0 = time.time()
        while time.time() - t0 < bekle_sn:
            if self.proc.poll() is not None:
                raise RuntimeError("llama-server başlamadı (çıkış %s)." % self.proc.returncode)
            try:
                if requests.get(f"http://127.0.0.1:{self.port}/health", timeout=2, proxies={"http": None, "https": None}).status_code == 200:
                    return time.time() - t0
            except requests.RequestException:
                pass
            time.sleep(0.5)
        self.durdur()
        raise TimeoutError("llama-server zamanında hazır olmadı.")

    def durdur(self):
        if self.proc and self.proc.poll() is None:
            try:
                sistem.surec_grubunu_sonlandir(self.proc)
                self.proc.wait(15)
            except Exception:
                sistem.surec_grubunu_sonlandir(self.proc, zorla=True)
                self.proc.wait(5)
        self.proc = None

    def __enter__(self):
        self.baslat()
        return self

    def __exit__(self, *a):
        self.durdur()

    def pid(self):
        return self.proc.pid if self.proc else 0


def istem(transkript, vod_bas_sn=0, chat_ozeti=None):
    chat = chat_ozeti or "Chat kaydı yok."
    return (f"Aşağıda yayından bir kesitin konuşma dökümü var. Satır başındaki [S:DD:ss] VOD (yayın kaydı) saatidir.\n\n"
            f"{transkript}\n\nChat bilgisi: {chat}\n\n"
            "Şunu JSON olarak ver: ilginc (0-100, videoya uygunluk), neden (tek cümle Türkçe), tam_saniye (en ilginç anın VOD başından "
            "itibaren SANİYE cinsinden değeri; örn. 2:49:15 = 10155), kanca (Shorts başına yazılacak kısa, merak uyandıran Türkçe cümle).")


def degerlendir(sunucu, transkript, chat_ozeti=None, max_token=300):
    """-> (sonuc dict, {'sure_sn','girdi_token','cikti_token','token_sn'})."""
    govde = {"messages": [{"role": "system", "content": SISTEM}, {"role": "user", "content": istem(transkript, 0, chat_ozeti)}],
             "temperature": _ayar()["sicaklik"], "max_tokens": max_token, "stream": False,
             "response_format": {"type": "json_schema", "json_schema": {"name": "analiz", "strict": True, "schema": SEMA}}}
    t0 = time.time()
    r = requests.post(f"http://127.0.0.1:{sunucu.port}/v1/chat/completions", json=govde, timeout=300, proxies={"http": None, "https": None})
    r.raise_for_status()
    d = r.json()
    sure = time.time() - t0
    tm = d.get("timings") or {}
    sonuc = json.loads(d["choices"][0]["message"]["content"])
    u = d.get("usage") or {}
    return sonuc, {"sure_sn": round(sure, 2), "girdi_token": u.get("prompt_tokens"), "cikti_token": u.get("completion_tokens"),
                   "token_sn": round(tm.get("predicted_per_second") or ((u.get("completion_tokens") or 0) / sure), 1),
                   "girdi_token_sn": round(tm.get("prompt_per_second") or 0, 1)}


# ---------------------------------------------------------------- birleşik değerlendirme (kareler + transkript + chat + ses)
ALT_PUANLAR = ("komiklik", "saskinlik", "tepki", "paylasim")
ALT_AGIRLIK = {"komiklik": 0.4, "saskinlik": 0.2, "tepki": 0.25, "paylasim": 0.15}
SEMA_BIRLESIK = {"type": "object", "additionalProperties": False, "required": [*ALT_PUANLAR, "neden", "saniye", "kanca"],
                 "properties": {**{k: {"type": "integer", "minimum": 0, "maximum": 10} for k in ALT_PUANLAR},
                                "neden": {"type": "string"}, "saniye": {"type": "number", "minimum": 0}, "kanca": {"type": "string"}}}

# 4B model 0-100 istenince hemen her şeye 85 veriyor (denendi: 13 adayda ayrım yok); 0-10 alt puanlar + seçici çerçeve ayrım sağlıyor.
SISTEM_BIRLESIK = ("Sen çok seçici bir YouTube Shorts editörüsün. Kick yayınından kısa kesitleri; kareler, konuşma dökümü, chat tepkisi ve ses "
                   "bilgisiyle puanlarsın. Kesitlerin çoğu (yaklaşık %80'i) sıradan oyun anlatımı, sohbet ya da rutin tepkidir ve DÜŞÜK puan alır. "
                   "Yüksek puan nadirdir.\nPuanlar 0-10 tam sayı:\n"
                   "- komiklik: net bir espri, absürt/beklenmedik komik an var mı? Sıradan konuşma = 0-2, net komik an = 6-8, kahkaha attıran efsane an = 9-10. Yayıncının beklenmedik, ayıp ya da tabu bir şey söyleyip ardından kendi kendine kahkaha atması (ahahah) ya da ağzından kaçırdığı utanç verici bir söz YÜKSEK komikliktir (7-9).\n"
                   "- saskinlik: beklenmedik olay, şok, sürpriz? Yoksa 0-2.\n"
                   "- tepki: yayıncının/chat'in tepkisi gerçekten güçlü mü (bağırma, kahkaha, şaşkınlık)? Normal ses = 0-2.\n"
                   "- paylasim: bağlam bilmeden de anlaşılır, tek başına izlenip paylaşılır mı? Bağlam gerekiyorsa düşük.\n"
                   "Yalnızca verilen görüntü/metne dayan; net bir komik şey yoksa uydurma, düşük ver. Rutin sohbet, selam, bağış/abone teşekkürü, "
                   "oyun mekaniği anlatımı 0-2. Cevabı Türkçe ver.")


def istem_birlesik(kare_zamanlari, transkript, chat_ozeti, ses_ozeti, sure):
    kareler = ", ".join(f"Kare {i + 1}: {t:.0f}. sn" for i, t in enumerate(kare_zamanlari)) if kare_zamanlari else "kare yok"
    return (f"Kesit süresi {sure:.0f} sn. Görseller sırayla: {kareler}.\n\n"
            f"Konuşma dökümü (kesit başından saniye):\n{transkript or '(konuşma yok ya da çözülemedi)'}\n\n"
            f"Chat: {chat_ozeti or 'chat kaydı yok (bu eksik puanı düşürmez; ses, görüntü ve konuşmaya göre değerlendir)'}\nSes: {ses_ozeti or 'ses bilgisi yok'}\n\n"
            "JSON ver: komiklik, saskinlik, tepki, paylasim (0-10 tam sayı), neden (1-2 cümle Türkçe, ne olduğunu söyle), "
            f"saniye (en önemli/komik anın kesit içindeki saniyesi, 0-{sure:.0f} arası), kanca (Shorts başına yazılacak kısa, merak "
            "uyandıran Türkçe cümle; kesitte geçmeyen şeyi uydurma).")


# Boş merak kalıpları: hiçbir şey söylemeyen, her kesite uyan kancalar (YouTube şablon riski + "yapay zekâ kokusu")
BOS_KANCA = re.compile(r"s[ıi]rr|gizem|neydi|neler var|ne oluyor|neler oluyor|ne buldu|şok (?:oldu|etti|edici)|şoktayd|inanamayacak|beklenmedik|şaşırt[ıi]|şaşk[ıi]nl[ıi]k|akıl almaz|"
                       r"bu neyin nesi|neden bu kadar|anlatıyor|çözülüyor|başlıyor!|felaket mi|izleyin|kaçırma", re.I)
SEMA_KANCA = {"type": "object", "additionalProperties": False, "required": ["kancalar"],
              "properties": {"kancalar": {"type": "array", "minItems": 4, "maxItems": 4, "items": {"type": "string"}}}}
SISTEM_KANCA = ("Türkçe Shorts videolarının başına yazılan kısa ekran yazısını yazarsın. Arkadaşına anlatır gibi, günlük Türkçe; 3-8 kelime; "
                "kesitte gerçekten olan ya da söylenen SOMUT şeyi söyler (kim, ne yaptı, ne dedi). Soru kalıbı, 'sır', 'gizem', 'şok', 'beklenmedik', "
                "'inanamayacaksınız' gibi boş merak sözleri, emoji ve ünlem yığını YOK. Kesitte geçmeyen şeyi uydurma.")


def kanca_iyi_mi(k):
    k = (k or "").strip()
    return bool(k) and not BOS_KANCA.search(k) and 2 <= len(k.split()) <= 10 and len(k) <= 70


def kanca_duzelt(sunucu, yayinci, transkript, neden):
    """Kanca boş kalıpsa somut 4 öneri ister, kurala uyan ilkini döner; hiçbiri uymazsa None."""
    g = (f"Yayıncı: {yayinci or 'yayıncı'}\nNe oldu: {neden}\nKonuşma:\n{transkript or '(konuşma yok)'}\n\n"
         "Birbirinden farklı 4 kanca yaz (JSON: kancalar).")
    for sic in (0.6, 0.9):
        r = requests.post(f"http://127.0.0.1:{sunucu.port}/v1/chat/completions", timeout=120, proxies={"http": None, "https": None}, json={
            "messages": [{"role": "system", "content": SISTEM_KANCA}, {"role": "user", "content": g}], "temperature": sic, "max_tokens": 200,
            "stream": False, "response_format": {"type": "json_schema", "json_schema": {"name": "kanca", "strict": True, "schema": SEMA_KANCA}}})
        r.raise_for_status()
        for k in json.loads(r.json()["choices"][0]["message"]["content"])["kancalar"]:
            if kanca_iyi_mi(k):
                return k.strip().strip('"')
    return None


def _jpeg_url(yol):
    import base64
    return "data:image/jpeg;base64," + base64.b64encode(open(yol, "rb").read()).decode()


def degerlendir_birlesik(sunucu, kareler, kare_zamanlari, transkript, chat_ozeti, ses_ozeti, sure, max_token=300, ornekler=""):
    """kareler: jpeg yolları (0-6, sunucu gorsel=True olmalı). -> (sonuc {puan, neden, saniye, kanca}, olcum)."""
    icerik = [{"type": "image_url", "image_url": {"url": _jpeg_url(k)}} for k in kareler]
    icerik.append({"type": "text", "text": ornekler + istem_birlesik(kare_zamanlari if kareler else [], transkript, chat_ozeti, ses_ozeti, sure)})
    govde = {"messages": [{"role": "system", "content": SISTEM_BIRLESIK}, {"role": "user", "content": icerik}],
             "temperature": _ayar()["sicaklik"], "max_tokens": max_token, "stream": False,
             "response_format": {"type": "json_schema", "json_schema": {"name": "birlesik", "strict": True, "schema": SEMA_BIRLESIK}}}
    t0 = time.time()
    r = requests.post(f"http://127.0.0.1:{sunucu.port}/v1/chat/completions", json=govde, timeout=600, proxies={"http": None, "https": None})
    r.raise_for_status()
    d = r.json()
    sonuc = json.loads(d["choices"][0]["message"]["content"])
    sonuc["saniye"] = max(0.0, min(float(sure), float(sonuc["saniye"])))
    sonuc["alt"] = {k: sonuc.pop(k) for k in ALT_PUANLAR}
    sonuc["puan"] = int(round(10 * sum(ALT_AGIRLIK[k] * sonuc["alt"][k] for k in ALT_PUANLAR)))
    u = d.get("usage") or {}
    return sonuc, {"sure_sn": round(time.time() - t0, 2), "girdi_token": u.get("prompt_tokens"), "cikti_token": u.get("completion_tokens")}
