"""7: tek örnek (arayuz/giris.py main). Gerçek süreç yerine alt süreç + QLocalServer sahtesi; gerçek soket adı geçici köke göre türetilir."""
import hashlib
import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtNetwork import QLocalServer

KOK = Path(__file__).resolve().parents[2]


def _ad(kok):
    return "olay-ani-" + hashlib.md5(str(kok).encode()).hexdigest()[:10]


def _calistir(kok, kod):
    env = dict(os.environ, OLAYANI_KOK=str(kok), QT_QPA_PLATFORM="offscreen", OLAYANI_TAKLIT="1", PYTHONPATH=str(KOK))
    return subprocess.Popen([sys.executable, "-I", "-X", "utf8", "-c", kod], cwd=str(kok), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")


KOD = ("import sys; sys.path.insert(0, %r); from arayuz import giris; r = giris.main(['x'], test=True); "
       "print('SONUC', 'cikti' if r == 0 else 'acildi')" % str(KOK))


def _sahte_sunucu(ad, yanit):
    QLocalServer.removeServer(ad); s = QLocalServer(); assert s.listen(ad)
    alinan = []

    def bagli():
        c = s.nextPendingConnection(); alinan.append(c)
        def oku():
            alinan.append(bytes(c.readAll()))
            if yanit: c.write(yanit); c.flush()
        c.readyRead.connect(oku)
    s.newConnection.connect(bagli); s._alinan = alinan
    return s


def test_ikinci_ornek_tamam_alinca_cikar(qtbot, tmp_path):
    ad = _ad(tmp_path.resolve()); s = _sahte_sunucu(ad, b"tamam")
    pr = _calistir(tmp_path, KOD)
    qtbot.waitUntil(lambda: pr.poll() is not None, timeout=30000)
    out, err = pr.communicate()
    assert pr.returncode == 0, err[-500:]
    assert "zaten açık" in out and "SONUC cikti" in out, (out, err[-300:])
    assert any(isinstance(x, bytes) and x.startswith(b"ac|") for x in s._alinan), s._alinan
    s.close()


def test_bayat_soket_temizlenir_ve_acilir(qtbot, tmp_path):
    ad = _ad(tmp_path.resolve()); s = _sahte_sunucu(ad, None)         # bağlanır ama hiç yanıt vermez
    pr = _calistir(tmp_path, KOD)
    qtbot.waitUntil(lambda: pr.poll() is not None, timeout=40000)
    out, err = pr.communicate()
    assert pr.returncode == 0, err[-500:]
    assert "temizleniyor" in out and "SONUC acildi" in out, (out, err[-300:])
    s.close()


def test_soket_yoksa_dogrudan_acilir(qtbot, tmp_path):
    pr = _calistir(tmp_path, KOD)
    qtbot.waitUntil(lambda: pr.poll() is not None, timeout=40000)
    out, err = pr.communicate()
    assert "SONUC acildi" in out and "zaten" not in out, (out, err[-300:])
