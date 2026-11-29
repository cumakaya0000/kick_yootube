"""Yerel LLM: Gemma 3 4B instruct Q4_K_M, llama.cpp (llama-server, yalnız 127.0.0.1). baslat -> degerlendir -> durdur.
Çıktı json_schema ile kısıtlı: {ilginc 0-100, neden, tam_saniye (VOD başından sn), kanca}."""
import json
import os
import signal
import socket
import subprocess
import time

import requests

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
    a = {"ctx": 4096, "gpu_katman": 99, "sicaklik": 0.2}
    try:
        a.update((ayar_oku().get("analiz") or {}).get("llm") or {})
    except Exception:
        pass
    return a


class Sunucu:
    """llama-server alt süreci (nice 19 + ionice idle). with ya da baslat()/durdur()."""

    def __init__(self):
        self.proc, self.port = None, 0

    def baslat(self, bekle_sn=180):
        bin_dizin, gguf = modeller.yol("llama_cpp"), modeller.yol("gemma")
        if not (bin_dizin and gguf):
            raise FileNotFoundError("llama.cpp ya da Gemma modeli kurulu değil (python modelleri_kur.py).")
        a = _ayar()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        env = dict(os.environ, LD_LIBRARY_PATH=f"{bin_dizin}:{os.environ.get('LD_LIBRARY_PATH', '')}")
        komut = ["ionice", "-c3", "nice", "-n19", str(bin_dizin / "llama-server"), "-m", str(gguf), "--host", "127.0.0.1",
                 "--port", str(self.port), "-c", str(a["ctx"]), "-ngl", str(a["gpu_katman"]), "--no-webui", "--parallel", "1"]
        if a.get("cihaz"):
            komut += ["--device", str(a["cihaz"])]
        self.proc = subprocess.Popen(komut, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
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
                if os.name == "nt":
                    self.proc.terminate()
                else:
                    os.killpg(self.proc.pid, signal.SIGTERM)
                self.proc.wait(15)
            except Exception:
                if os.name == "nt":
                    self.proc.kill()
                else:
                    os.killpg(self.proc.pid, signal.SIGKILL)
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
