"""baslat/durdur/surec_bul. Gerçek dinleyiciye dokunulmaz: Popen/os.kill/zaman sahte; surec_bul için
kendi ürettiğimiz zararsız 'dinle.py' uyku betiği kullanılır."""
import json
import os
import signal
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest


@pytest.fixture
def sahte_betik(tmp_path):
    d = tmp_path / "sahte"
    d.mkdir()
    (d / "dinle.py").write_text("import time\ntime.sleep(60)\n")
    return d / "dinle.py"


@pytest.fixture
def surecler():
    acik = []
    yield acik
    for p in acik:
        p.kill()
        p.wait()


def baslat_sahte(betik, surecler, kok_env):
    env = {k: v for k, v in os.environ.items() if k != "OLAYANI_KOK"}
    if kok_env:
        env["OLAYANI_KOK"] = str(kok_env)
    p = subprocess.Popen([sys.executable, str(betik)], env=env, stdout=subprocess.DEVNULL)
    surecler.append(p)
    time.sleep(0.3)
    return p


def test_surec_bul_baska_koke_ait_dinleyiciyi_bulmaz(kok, sahte_betik, surecler, tmp_path):
    baska = tmp_path / "baska_kok"
    baska.mkdir()
    p = baslat_sahte(sahte_betik, surecler, baska)
    assert kok.sv._bizim_dinleyici_mi(p.pid) is False
    # pid dosyası yanlışlıkla bu pid'i gösterse bile reddedilir
    kok.dr.atomik_yaz(kok.dr.PID_DOSYASI, {"pid": p.pid, "baslangic": 1.0})
    s = kok.sv.surec_bul()
    assert s is None or s.pid != p.pid


def test_surec_bul_gercek_projenin_dinleyicisini_bulmaz(kok, sahte_betik, surecler):
    # OLAYANI_KOK'suz süreç = gerçek proje kökü (KOD) dinleyicisi sayılır; geçici kökteki servis bunu GÖRMEMELİ
    p = baslat_sahte(sahte_betik, surecler, None)
    assert kok.sv._bizim_dinleyici_mi(p.pid) is False
    s = kok.sv.surec_bul()
    assert s is None or s.pid != p.pid


@pytest.mark.skipif(os.name == "nt", reason="Windows venv başlatıcısı: Popen.pid asıl Python'un pid'i değil (kurulu exe'de başlatıcı yok)")
def test_surec_bul_kendi_koku_bulunur(kok, sahte_betik, surecler):
    p = baslat_sahte(sahte_betik, surecler, kok.root)
    assert kok.sv._bizim_dinleyici_mi(p.pid) is True
    s = kok.sv.surec_bul()
    assert s and s.pid == p.pid and s.kaynak == "tarama"
    kok.dr.atomik_yaz(kok.dr.PID_DOSYASI, {"pid": p.pid, "baslangic": 5.0})
    s = kok.sv.surec_bul()
    assert s.pid == p.pid and s.kaynak == "pid_dosyasi" and s.baslangic == 5.0


def test_surec_bul_dinle_py_olmayan_surec(kok, surecler, tmp_path):
    d = tmp_path / "x"
    d.mkdir()
    (d / "baska.py").write_text("import time\ntime.sleep(60)\n")
    p = baslat_sahte(d / "baska.py", surecler, kok.root)
    assert kok.sv._bizim_dinleyici_mi(p.pid) is False


def test_surec_bul_olu_pid_dosyasi(kok):
    kok.dr.atomik_yaz(kok.dr.PID_DOSYASI, {"pid": 2 ** 22 + 77, "baslangic": 1})
    s = kok.sv.surec_bul()
    assert s is None or s.pid != 2 ** 22 + 77


class SahteZaman:
    """Gerçek beklemeden ilerleyen saat."""
    def __init__(self):
        self.t = 1000.0

    def time(self):
        self.t += 0.5
        return self.t

    def sleep(self, n):
        self.t += n


def sahte_popen(monkeypatch, K, bitis=None):
    cagrilar = []

    class P:
        pid = 4242

        def __init__(self, komut, **kw):
            cagrilar.append((komut, kw))

        def poll(self):
            return bitis
    monkeypatch.setattr(K.sv.subprocess, "Popen", P)
    monkeypatch.setattr(K.sv, "time", SahteZaman())
    return cagrilar


def test_baslat(kok, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: None)
    cagrilar = sahte_popen(monkeypatch, kok)
    assert kok.sv.baslat(["ElRaenn", "RRaenee"], sure=90, abonelik_birak=True) == 4242
    komut, kw = cagrilar[0]
    assert komut[1].endswith("dinle.py") and komut[2:4] == ["elraenn", "rraenee"]
    assert komut[4:] == ["--sure", "90", "--abonelik-birak"]
    assert (os.name == "nt" or kw["start_new_session"] is True) and kw["env"]["OLAYANI_KOK"] == str(kok.root)
    assert (kok.root / "logs" / "dinle_cikti.log").exists()


def test_baslat_zaten_calisiyor(kok, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: kok.sv.DinleyiciSurec(77, 0, "tarama"))
    cagrilar = sahte_popen(monkeypatch, kok)
    with pytest.raises(kok.sv.DinleyiciHatasi):
        kok.sv.baslat()
    assert cagrilar == []


def test_baslat_hemen_kapanirsa(kok, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: None)
    (kok.root / "logs").mkdir()
    (kok.root / "logs" / "dinle_cikti.log").write_text("eski\nSon satır: .env boş\n")
    sahte_popen(monkeypatch, kok, bitis=1)
    with pytest.raises(kok.sv.DinleyiciHatasi) as e:
        kok.sv.baslat()
    assert "Son satır" in e.value.ayrinti


def test_baslat_popen_oserror(kok, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: None)

    def hata(*a, **k):
        raise OSError("yok")
    monkeypatch.setattr(kok.sv.subprocess, "Popen", hata)
    with pytest.raises(kok.sv.DinleyiciHatasi):
        kok.sv.baslat()


@pytest.fixture
def kill(monkeypatch, kok):
    """os.kill'i SAHTE ile değiştirir: hiçbir sinyal gerçekten gitmez."""
    if os.name == "nt":
        pytest.skip("POSIX sinyali; Windows'ta taskkill kullanılır")
    kayit = []

    def sahte(pid, sig):
        kayit.append((pid, sig))
    monkeypatch.setattr(kok.sv.os, "kill", sahte)
    return kayit


def test_durdur_surec_yoksa(kok, kill, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: None)
    r = kok.sv.durdur()
    assert r.durdu and r.pid is None and kill == []


def test_durdur_basarili(kok, kill, monkeypatch):
    kayit = iter([kok.sv.DinleyiciSurec(2 ** 22 + 5, 0, "tarama"), None, None])   # olmayan pid: /proc yok
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: next(kayit))
    monkeypatch.setattr(kok.sv, "time", SahteZaman())
    r = kok.sv.durdur()
    assert r.durdu and kill == [(2 ** 22 + 5, signal.SIGTERM)]


def test_durdur_zaman_asimi_oldurmez(kok, kill, monkeypatch):
    s = kok.sv.DinleyiciSurec(os.getpid(), 0, "tarama")       # yaşayan pid (test süreci), kill sahte
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: s)
    monkeypatch.setattr(kok.sv, "time", SahteZaman())
    r = kok.sv.durdur(zaman_asimi=5)
    assert r.durdu is False and kill == [(os.getpid(), signal.SIGTERM)] and "zorla" in r.mesaj


def test_durdur_surec_aradan_cikmis(kok, kill, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: kok.sv.DinleyiciSurec(5, 0, "tarama"))

    def yok(p, s):
        raise ProcessLookupError
    monkeypatch.setattr(kok.sv.os, "kill", yok)
    assert kok.sv.durdur().durdu is True


def test_durdur_izin_yok(kok, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: kok.sv.DinleyiciSurec(5, 0, "tarama"))

    def izin(p, s):
        raise PermissionError
    monkeypatch.setattr(kok.sv.os, "kill", izin)
    with pytest.raises(kok.sv.DinleyiciHatasi):
        kok.sv.durdur()


def test_zorla_durdur(kok, kill, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: kok.sv.DinleyiciSurec(os.getpid(), 0, "tarama"))
    monkeypatch.setattr(kok.sv, "time", SahteZaman())
    assert kok.sv.zorla_durdur() is False                       # sahte kill ölmeyi sağlamaz
    assert kill == [(os.getpid(), signal.SIGTERM), (os.getpid(), signal.SIGKILL)]


def test_zorla_durdur_yoksa(kok, kill, monkeypatch):
    monkeypatch.setattr(kok.sv, "surec_bul", lambda: None)
    assert kok.sv.zorla_durdur() is True and kill == []


def test_webhook_yeniden_ac(kok, kill, monkeypatch):
    sv = kok.sv
    monkeypatch.setattr(sv, "surec_bul", lambda: None)
    with pytest.raises(sv.DinleyiciHatasi):
        sv.webhook_yeniden_ac()
    monkeypatch.setattr(sv, "surec_bul", lambda: sv.DinleyiciSurec(31337, 0, "tarama"))
    with pytest.raises(sv.DinleyiciHatasi):                     # durum dosyası yok = eski sürüm
        sv.webhook_yeniden_ac()
    assert kill == []
    kok.dr.atomik_yaz(kok.dr.DURUM_DOSYASI, {"pid": 31337})
    sv.webhook_yeniden_ac()
    assert kill == [(31337, signal.SIGUSR1)]


def test_yeniden_dene(kok, monkeypatch):
    sv = kok.sv
    monkeypatch.setattr(sv, "durdur", lambda: sv.DurdurSonucu(False, 1, 60, "kapanmadı"))
    with pytest.raises(sv.DinleyiciHatasi):
        sv.yeniden_dene()
    monkeypatch.setattr(sv, "durdur", lambda: sv.DurdurSonucu(True, 1, 1, "ok"))
    monkeypatch.setattr(sv, "baslat", lambda y=None: 555)
    assert sv.yeniden_dene() == 555


def test_klasoru_ac_sinirli(kok, monkeypatch):
    sv = kok.sv
    acilan = []
    monkeypatch.setattr(sv.subprocess, "Popen", lambda k, **kw: acilan.append(k))
    monkeypatch.setattr(os, "startfile", lambda y: acilan.append(["xdg-open", y]), raising=False)
    with pytest.raises(sv.ServisHatasi):
        sv.klasoru_ac("/etc")
    (kok.root / "output" / "g").mkdir(parents=True)
    with pytest.raises(sv.ServisHatasi):
        sv.klasoru_ac(str(kok.root / "output" / "yok"))
    with pytest.raises(sv.ServisHatasi):
        sv.klasoru_ac(str(kok.root / "output" / ".." / ".."))
    sv.klasoru_ac(str(kok.root / "output" / "g"))
    assert acilan == [["xdg-open", str(kok.root / "output" / "g")]]
