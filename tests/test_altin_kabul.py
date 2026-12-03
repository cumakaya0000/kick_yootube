"""Altın örnek kabul ölçümü (ağsız, GPU'suz): önbellekteki sinyal+LLM çıktılarıyla yeniden puanlanır; altın ilk 3'te olmalı.
Gerçek data/ DEĞİŞTİRİLMEZ: önbellek, config ve etiketler geçici köke KOPYALANIR, chat_logs salt-okunur bağlanır."""
import os
import re
import shutil
import subprocess
import sys

import pytest

from conftest import GERCEK_KOK

HAVUZ_SONU = "2026-11-30"     # ölçütün onaylandığı sabit aday havuzu; önbellek her yayında büyür (3 Aralık: tüm havuzda 10/126, bkz. --kabul)
ONBELLEK = GERCEK_KOK / "data" / "analiz" / "aday_onbellek.json"


@pytest.mark.skipif(not ONBELLEK.is_file(), reason="data/analiz/aday_onbellek.json yok (önce altın ölçüm çalıştırılmalı; önbellek makineye özgü)")
def test_altin_ilk_uc(tmp_path):
    (tmp_path / "data" / "analiz").mkdir(parents=True)
    shutil.copy(ONBELLEK, tmp_path / "data" / "analiz" / "aday_onbellek.json")
    if (GERCEK_KOK / "config.yaml").is_file():
        shutil.copy(GERCEK_KOK / "config.yaml", tmp_path / "config.yaml")
    if (GERCEK_KOK / "data" / "etiketler.jsonl").is_file():
        shutil.copy(GERCEK_KOK / "data" / "etiketler.jsonl", tmp_path / "data" / "etiketler.jsonl")
    if (GERCEK_KOK / "data" / "chat_logs").is_dir():
        os.symlink(GERCEK_KOK / "data" / "chat_logs", tmp_path / "data" / "chat_logs")     # yalnız okunur
    env = dict(os.environ, OLAYANI_KOK=str(tmp_path), PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, "-m", "olayani.analiz.altin_olcum", "--kabul", "--havuz-sonu", HAVUZ_SONU], cwd=GERCEK_KOK, env=env,
                       capture_output=True, text=True, timeout=120)
    m = re.search(r"ALTIN SIRA: (\d+)/(\d+)", r.stdout)
    assert m, f"çıktı beklenen biçimde değil: {r.stdout[-300:]} {r.stderr[-300:]}"
    assert int(m.group(2)) >= 15, "sabit havuz boşalmış: ölçüm anlamsız"
    assert int(m.group(1)) <= 3 and r.returncode == 0, r.stdout[-500:]
