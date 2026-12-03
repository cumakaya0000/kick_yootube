"""İlk kurulum sihirbazı: otomatik kurulum, sabit adres, Kick dersi, son deneme. Servis/indirme tamamen sahte."""
import pytest
from PySide6.QtWidgets import QApplication, QLabel

from test_kick_baglanti_ui import ks  # noqa: F401  (sahte Kick servisi)


def _yazi(w):
    return " | ".join(l.text() for l in w.findChildren(QLabel) if l.isVisibleTo(w) and l.text())


@pytest.fixture
def sih(ks, monkeypatch):  # noqa: F811
    from olayani import kurulum_oto as K
    ks.parca = [{"kod": "ffmpeg", "ad": "ffmpeg", "aciklama": "a", "tamam": False, "tur": "arac"}, {"kod": "tailscale", "ad": "Tailscale", "aciklama": "b", "tamam": True, "tur": "arac"},
                {"kod": "sistem", "ad": "Kütüphane", "aciklama": "c", "tamam": False, "tur": "sistem"}, {"kod": "whisper", "ad": "Model", "aciklama": "~1 GB", "tamam": False, "tur": "model"}]
    ks.kurulan, ks.kur_sonuc = [], {"ok": True, "neden": ""}
    monkeypatch.setattr(K, "durum", lambda: [dict(x) for x in ks.parca])
    monkeypatch.setattr(K, "kur", lambda kod, ilerleme=None, oturum=None: (ilerleme(50, "yarı"), ks.kurulan.append(kod), dict(ks.kur_sonuc))[-1])
    from arayuz import sihirbaz as S
    monkeypatch.setattr(S, "tarayici_ac", lambda u: ks.acilan.append(u))
    monkeypatch.setattr(S, "_bayrak_yaz", lambda *a: None); monkeypatch.setattr(S, "_adim_yaz", lambda *a: None)
    ks.baslatildi = []
    monkeypatch.setattr(ks.p, "dinleme_degistir", lambda *a: ks.baslatildi.append(1))
    d = S.SihirbazDiyalogu(ks.p, 0, taklit=False); d.show()
    yield d
    d.close()


def test_eksikler_kendiliginden_kurulur_sistem_paketi_kendiliginden_kurulmaz(ks, sih):  # noqa: F811
    sih.git(1); s = sih.sayfalar[1]
    ks.q.waitUntil(lambda: ks.kurulan == ["ffmpeg", "whisper"], timeout=5000)      # parola isteyen 'sistem' yalnız düğmeyle
    ks.q.waitUntil(lambda: s.calisan is None and "kurulu ✓" in s.durum_et.text().lower(), timeout=5000)
    s.satir["sistem"].eylem(0).click(); ks.q.waitUntil(lambda: ks.kurulan[-1] == "sistem", timeout=5000)


def test_kurulum_hatasinda_tekrar_dene(ks, sih):  # noqa: F811
    ks.kur_sonuc = {"ok": False, "neden": "İnternet yok"}
    sih.git(1); s = sih.sayfalar[1]
    ks.q.waitUntil(lambda: s.calisan is None and "İnternet yok" in _yazi(s), timeout=5000)
    ks.kur_sonuc = {"ok": True, "neden": ""}
    s.satir["ffmpeg"].eylem(0).click(); ks.q.waitUntil(lambda: s._bul("ffmpeg")["tamam"], timeout=5000)


def test_adres_dersteki_kutuya_gecer(ks, sih):  # noqa: F811
    from arayuz.ortak.kick_dersi import DERS, REDIRECT
    ks.ts.update(kurulu=True, calisiyor=True, giris="tamam", arka_uc="Running", adres="https://m.ts.net", webhook_url="https://m.ts.net/kick/webhook")
    sih.git(2); ks.q.wait(400); assert not sih.ileri.isEnabled()                     # funnel açılmadan ilerlenmez (atlanabilir)
    ks.ts.update(funnel_acik=True)
    ks.q.waitUntil(lambda: sih.ileri.isEnabled(), timeout=9000)
    sih.git(3); d = sih.sayfalar[3].ders
    assert d.alanlar["webhook"].metin() == "https://m.ts.net/kick/webhook" and len(DERS) >= 10
    t = _yazi(d)
    for m in ("Create new", "Redirect URL", "Enable Webhooks", "Webhook URL", "Client ID", "Client Secret", "events:subscribe", "2FA"): assert m in t, m
    d.alanlar["webhook"].dugme.click(); assert QApplication.clipboard().text() == "https://m.ts.net/kick/webhook"
    d.alanlar[DERS[4][0]].dugme.click(); assert QApplication.clipboard().text() == REDIRECT
    d.b_panel.click(); assert ks.acilan[-1] == "https://kick.com/settings/developer"


def test_ders_adres_yokken_bos_kopyalamaz(ks, sih):  # noqa: F811
    from arayuz.ortak.kick_dersi import KickDersi
    k = KickDersi(lambda u: None); assert not k.alanlar["webhook"].dugme.isEnabled()


def test_son_deneme_adresi_secer_ve_dinleyiciyi_baslatir(ks, sih, monkeypatch):  # noqa: F811
    import dataclasses as dc
    ks.ts.update(kurulu=True, giris="tamam", funnel_acik=True, adres="https://m.ts.net", webhook_url="https://m.ts.net/kick/webhook")
    sih.durum["kick"] = True
    ks.p.depo.durum = dc.replace(ks.p.depo.durum, calisiyor=False, durum="kapali")
    sih.git(5); s = sih.sayfalar[5]; assert ks.baslatildi == [1]
    ks.p.depo.durum = dc.replace(ks.p.depo.durum, calisiyor=True, durum="calisiyor")
    ks.adimlar.append({"ad": "Son webhook", "durum": "tamam"})
    monkeypatch.setattr(ks.p.depo, "_durum_geldi", lambda *a: None)
    def bak():
        ks.p.depo.durum = dc.replace(ks.p.depo.durum, calisiyor=True, durum="calisiyor")
        return s.b1.text().startswith("Her şey hazır")
    ks.q.waitUntil(bak, timeout=15000)
    assert [c for c in ks.c if c[0] == "tailscale_sec"] and s._secildi


def test_anahtarsiz_son_adim_dinleyici_baslatmaz(ks, sih):  # noqa: F811
    sih.durum["kick"] = False; sih.git(5); ks.q.wait(200); assert ks.baslatildi == []


@pytest.mark.parametrize("i", range(6))
def test_sayfalar_yatay_tasmaz(ks, sih, i):  # noqa: F811
    from PySide6.QtWidgets import QScrollArea
    sih.git(i); ks.q.wait(300)
    assert sih.width() <= 880
    for k in sih.sayfalar[i].findChildren(QScrollArea): assert k.widget().minimumSizeHint().width() <= k.viewport().width() + 1, (i, k.widget().minimumSizeHint().width(), k.viewport().width())
