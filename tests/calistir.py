"""Bütün testleri dosya dosya, ayrı süreçte çalıştırır (yerel ve GitHub aynı): python tests/calistir.py [servis|arayuz|hepsi] [ad parçası ...]"""
import os
import subprocess
import sys
import time
from pathlib import Path

TESTLER = Path(__file__).resolve().parent


def main(a):
    tur = a[0] if a and a[0] in ("servis", "arayuz", "hepsi") else "hepsi"
    parca = [x for x in a if x not in ("servis", "arayuz", "hepsi")]
    isler = []
    if tur in ("servis", "hepsi"): isler += [(p, TESTLER.parent) for p in sorted(TESTLER.glob("test_*.py"))]
    if tur in ("arayuz", "hepsi"): isler += [(p, TESTLER) for p in sorted((TESTLER / "arayuz").glob("test_*.py"))]
    env = {**os.environ, "PYTHONUTF8": "1"}
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    kaldi = []
    for p, cwd in isler:
        if parca and not any(x in p.name for x in parca): continue
        t = time.time()
        try:
            r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-m", "not ag", "-p", "no:cacheprovider", "--tb=short", str(p.relative_to(cwd))], cwd=cwd, env=env,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1200)
            kod, cikti = r.returncode, r.stdout + r.stderr
        except subprocess.TimeoutExpired as e:
            kod, cikti = 124, str(e.stdout or "")[-4000:] + "\nZAMAN AŞIMI"
        iyi = kod in (0, 5)
        print(f"{'tamam' if iyi else 'KALDI'} ({kod}) {p.name} {time.time() - t:.0f} sn", flush=True)
        if not iyi:
            kaldi.append(p.name)
            print(cikti[-9000:], flush=True)
    print(("KALAN: " + ", ".join(kaldi)) if kaldi else "HEPSİ GEÇTİ")
    return 1 if kaldi else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
