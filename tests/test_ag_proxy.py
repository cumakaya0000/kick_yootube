"""olayani.ag: varsayılan ağ geçidinden proxy adresi (sahte /proc/net/route ile)."""
import socket

import pytest

from olayani import ag

BASLIK = "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"


def rota(tmp_path, *satirlar):
    d = tmp_path / "route"
    d.write_text(BASLIK + "".join(satirlar))
    return str(d)


@pytest.fixture(autouse=True)
def temiz():
    ag.tazele()
    yield
    ag.tazele()


def test_gecit_okunur(tmp_path):
    y = rota(tmp_path, "wlo1\t00000000\tF0FF1D0A\t0003\t0\t0\t20600\t00000000\t0\t0\t0\n",
             "wlo1\t00FF1D0A\t00000000\t0001\t0\t0\t600\t00FFFFFF\t0\t0\t0\n")
    assert ag.gecit_oku(y) == "10.29.255.240"


def test_en_dusuk_metrik(tmp_path):
    y = rota(tmp_path, "a\t00000000\t0100000A\t0003\t0\t0\t900\t00000000\t0\t0\t0\n",
             "b\t00000000\t0200000A\t0003\t0\t0\t100\t00000000\t0\t0\t0\n")
    assert ag.gecit_oku(y) == "10.0.0.2"


def test_gecit_yok(tmp_path):
    assert ag.gecit_oku(rota(tmp_path)) is None
    assert ag.gecit_oku(str(tmp_path / "yok")) is None


def test_proxy_otomatik_ve_yedek(monkeypatch):
    monkeypatch.setattr(ag, "gecit_oku", lambda yol=None: "10.1.2.3")
    a = {"ag": {"proxy_kullan": True, "proxy_otomatik": True, "proxy_port": 3128, "proxy": "http://9.9.9.9:1080"}}
    assert ag.proxy_cozumle(a) == ("http://10.1.2.3:3128", "otomatik", "10.1.2.3")
    a["ag"]["proxy_otomatik"] = False
    assert ag.proxy_adresi(a) == "http://9.9.9.9:1080"
    assert ag.proxy_cozumle(a)[1] == "elle"
    a["ag"]["proxy_kullan"] = False
    assert ag.proxy_adresi(a) is None


def test_gecit_yoksa_elle_yedek(monkeypatch):
    monkeypatch.setattr(ag, "gecit_oku", lambda yol=None: None)
    a = {"ag": {"proxy_kullan": True, "proxy": "http://9.9.9.9:1080"}}
    assert ag.proxy_adresi(a) == "http://9.9.9.9:1080"


def test_onbellek_ve_tazele(monkeypatch):
    degerler = iter(["10.0.0.1", "10.0.0.2"])
    monkeypatch.setattr(ag, "gecit_oku", lambda yol=None: next(degerler))
    a = {"ag": {"proxy_kullan": True}}
    assert ag.proxy_adresi(a) == "http://10.0.0.1:1080"
    assert ag.proxy_adresi(a) == "http://10.0.0.1:1080"   # önbellekten
    ag.tazele()
    assert ag.proxy_adresi(a) == "http://10.0.0.2:1080"


def test_port_yoklama(monkeypatch):
    cagrilar = []

    class Sahte:
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def baglan(adres, timeout=None):
        cagrilar.append((adres, timeout))
        if adres[1] == 1080:
            return Sahte()
        raise OSError("kapalı")

    monkeypatch.setattr(ag.socket, "create_connection", baglan)
    assert ag.port_acik("http://10.0.0.1:1080")
    assert cagrilar[0] == (("10.0.0.1", 1080), 1.5)
    assert not ag.port_acik("http://10.0.0.1:9")
    assert not ag.port_acik(None)


def test_oturum_her_istekte_adresi_tazeler(monkeypatch):
    adresler = iter(["http://10.0.0.1:1080", "http://10.0.0.2:1080"])
    monkeypatch.setattr(ag, "proxy_adresi", lambda ayar=None: next(adresler))
    o = ag.ProxyOturum()
    o._guncelle()
    assert o.proxies["https"] == "http://10.0.0.1:1080"
    o._guncelle()
    assert o.proxies["https"] == "http://10.0.0.2:1080"


def test_tunel_komutlari_hep_str(monkeypatch, tmp_path):
    """Regresyon: host_port port'u int döndürüyordu, Popen argümanına int girince tünel açılmıyordu."""
    from olayani import tunel as t
    monkeypatch.setattr(ag, "proxy_adresi", lambda ayar=None: "http://10.29.255.240:1080")
    monkeypatch.setattr(t, "DURUM", tmp_path)
    monkeypatch.setattr(t, "PID_DOSYASI", tmp_path / "pid.json")
    monkeypatch.setattr(t.time, "sleep", lambda *_: None)
    cagrilar = []

    class SahteSurec:
        pid = 1

    monkeypatch.setattr(t.subprocess, "Popen", lambda komut, **k: cagrilar.append(komut) or SahteSurec())
    tn = t.Tunel(8787)
    tn.log_dosyasi = tmp_path / "cf.log"
    tn.log_dosyasi.write_text("")
    tn._aktarici_log = None
    try:
        tn._calistir({"account_tag": "a", "secret": "s", "id": "i"}, 0)
    except Exception:
        pass
    assert len(cagrilar) == 2
    for komut in cagrilar:
        assert all(isinstance(x, str) for x in komut), komut
