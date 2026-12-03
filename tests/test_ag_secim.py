"""olayani.ag: aday sırası, doğrudan başarılıysa proxy yok, hata sonrası yeniden seçim, eski config anahtarı. Ağ yok (dene taklit)."""
import pytest

from olayani import ag


@pytest.fixture(autouse=True)
def temiz(monkeypatch):
    ag._sec.update(url=None, ad=None, zaman=0.0, imza=None, zorla=False, var=False)
    monkeypatch.setattr(ag, "gecit", lambda taze=False: "10.1.2.3")
    monkeypatch.setattr(ag, "_imza", lambda: ("wlan0", "10.1.2.3"))
    yield


def _cfg(**k):
    return {"ag": k}


def test_aday_sirasi_ve_tekrarsiz():
    ad = ag.adaylar(_cfg(mod="otomatik", proxy="10.0.0.1:1080", ek_adresler=["192.168.1.5:3128", "http://127.0.0.1:7897"]))
    assert [a for a, _ in ad] == ["dogrudan", "clash", "telefon", "eski_telefon", "ek"]
    assert [u for _, u in ad][2] == "http://10.1.2.3:1080"
    assert ad[-1][1] == "http://192.168.1.5:3128"          # yinelenen Clash adresi atıldı


def test_dogrudan_basariliysa_proxy_yok(monkeypatch):
    denenen = []
    monkeypatch.setattr(ag, "dene", lambda u, sure=4.0: denenen.append(u) or True)
    assert ag.proxy_adresi(_cfg(mod="otomatik")) is None
    assert denenen == [None]                                # ilk aday yetti
    assert ag.durum(_cfg(mod="otomatik"))["etiket"] == "Ağ: doğrudan"


def test_ilk_calisan_secilir_ve_onbellek(monkeypatch):
    calisan = {"http://10.1.2.3:1080"}
    cagri = []
    monkeypatch.setattr(ag, "dene", lambda u, sure=4.0: cagri.append(u) or (u in calisan))
    c = _cfg(mod="otomatik")
    assert ag.proxy_adresi(c) == "http://10.1.2.3:1080"
    n = len(cagri)
    assert ag.proxy_adresi(c) == "http://10.1.2.3:1080" and len(cagri) == n     # önbellekten
    assert ag.durum(c)["etiket"] == "Ağ: telefon"


def test_hata_sonrasi_yeniden_secim_30sn(monkeypatch):
    durum = {"calisan": "http://127.0.0.1:7897"}
    monkeypatch.setattr(ag, "dene", lambda u, sure=4.0: u == durum["calisan"])
    c = _cfg(mod="otomatik", proxy="http://10.0.0.1:1080")
    assert ag.proxy_adresi(c) == "http://127.0.0.1:7897"
    durum["calisan"] = "hicbiri"                                # her şey kapandı ama 30 sn dolmadı
    ag.tazele()
    assert ag.proxy_adresi(c) == "http://127.0.0.1:7897"    # hız sınırı: henüz yeniden seçilmez
    ag._sec["zaman"] -= 31
    assert ag.proxy_adresi(c) is None and ag.durum(c)["secili"] == "yok"
    durum["calisan"] = "http://10.0.0.1:1080"
    ag.tazele()
    ag._sec["zaman"] -= 31
    assert ag.proxy_adresi(c) == "http://10.0.0.1:1080"


def test_arayuz_degisince_yeniden_secim(monkeypatch):
    monkeypatch.setattr(ag, "dene", lambda u, sure=4.0: u is None)
    c = _cfg(mod="otomatik")
    assert ag.proxy_adresi(c) is None
    monkeypatch.setattr(ag, "_imza", lambda: ("tun0", "10.9.9.9"))
    monkeypatch.setattr(ag, "dene", lambda u, sure=4.0: u == "http://127.0.0.1:7897")
    assert ag.proxy_adresi(c) is None                        # 30 sn dolmadı
    ag._sec["zaman"] -= 31
    assert ag.proxy_adresi(c) == "http://127.0.0.1:7897"


def test_modlar_ve_eski_anahtar(monkeypatch):
    monkeypatch.setattr(ag, "dene", lambda *a, **k: pytest.fail("denememeliydi"))
    assert ag.proxy_adresi(_cfg(mod="dogrudan")) is None
    assert ag.proxy_adresi(_cfg(mod="proxy:1.2.3.4:8080")) == "http://1.2.3.4:8080"
    assert ag.mod(_cfg(proxy_kullan=False)) == ("dogrudan", None)
    assert ag.mod(_cfg(proxy_kullan=True, proxy_otomatik=False, proxy="http://9.9.9.9:1080")) == ("proxy", "http://9.9.9.9:1080")
    assert ag.mod(_cfg(proxy_kullan=True)) == ("otomatik", None)


def test_oturum_baglanti_hatasinda_yeniden_secer(monkeypatch):
    import requests
    adresler = iter(["http://a:1", "http://b:2"])
    monkeypatch.setattr(ag, "proxy_adresi", lambda ayar=None: next(adresler))
    gelen = []

    def istek(self, *a, **k):
        gelen.append(self.proxies.get("https"))
        if len(gelen) == 1:
            raise requests.exceptions.ProxyError("kapalı")
        return "tamam"

    monkeypatch.setattr(requests.Session, "request", istek)
    assert ag.ProxyOturum().request("GET", "https://x") == "tamam"
    assert gelen == ["http://a:1", "http://b:2"]
