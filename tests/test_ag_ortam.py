"""Ortamdaki proxy değişkenleri (kapanmış olabilir) uygulamanın ağ seçimini bozmaz."""
import os
import subprocess
import sys
from pathlib import Path


def test_ortam_proxy_kaldirilir():
    env = {**os.environ, "HTTPS_PROXY": "http://127.0.0.1:9", "http_proxy": "http://127.0.0.1:9"}
    r = subprocess.run([sys.executable, "-c", "from olayani import ag; import os; print([k for k in os.environ if k.lower().endswith('_proxy') and k.lower() != 'no_proxy'])"],
                       cwd=Path(__file__).parent.parent, env=env, capture_output=True, text=True, timeout=60)
    assert r.stdout.strip() == "[]", r.stderr
