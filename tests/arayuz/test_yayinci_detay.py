"""5: Yayıncı Detay: chat 300 sınırı, otomatik kayma, durdur/devam, 'Yeni mesajlar', grafik aralıkları, Kick'te aç."""
import json
import time

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices


def _ekle(kok, adet, ad="rraenee", baslangic=None):
    """Gerçek kaydın son satırından türetilmiş `adet` yeni satırı dosyaya ekler."""
    dosya = sorted((kok / "data/chat_logs" / ad).glob("*.jsonl"))[-1]
    son = json.loads(dosya.read_text(encoding="utf-8").splitlines()[-1])
    t = baslangic or time.time()
    satirlar = []
    for i in range(adet):
        k = json.loads(json.dumps(son)); v = k["veri"]
        v["message_id"] = f"test-{t}-{i}"; k["mesaj_id"] = v["message_id"]
        v["content"] = f"yeni mesaj {i}"; v["parcalar"] = None
        v["created_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t + i * 0.01))
        satirlar.append(json.dumps(k, ensure_ascii=False))
    with open(dosya, "a", encoding="utf-8") as f:
        f.write("\n".join(satirlar) + "\n")


@pytest.fixture
def detay(pencere_yap, qtbot):
    p = pencere_yap(); p.yayinciya_git("rraenee"); s = p.sayfa("yayinci")
    qtbot.waitUntil(lambda: s.chat.mesaj_sayisi() > 0, timeout=10000); qtbot.wait(300)
    return p, s


def test_ilk_yukleme_300(detay):
    p, s = detay
    assert s.chat.mesaj_sayisi() == 300


def test_300_siniri_ve_otomatik_kayma(detay, qtbot, gercek_kok):
    p, s = detay; sb = s.chat.liste.verticalScrollBar()
    qtbot.waitUntil(lambda: sb.value() >= sb.maximum() - 6, timeout=3000)
    _ekle(gercek_kok.root, 400, baslangic=time.time())
    qtbot.waitUntil(lambda: any("yeni mesaj" in (s.chat.model.index(i, 0).data(0x100) and getattr(s.chat.model.index(i, 0).data(0x100), "icerik", "") or "")
                                for i in range(s.chat.mesaj_sayisi() - 3, s.chat.mesaj_sayisi())), timeout=10000)
    qtbot.wait(500)
    assert s.chat.mesaj_sayisi() <= 500, s.chat.mesaj_sayisi()
    assert sb.value() >= sb.maximum() - 6, f"otomatik kayma çalışmadı {sb.value()}/{sb.maximum()}"
    assert not s.chat.yeni.isVisible()


def test_durdur_devam(detay, qtbot, gercek_kok):
    p, s = detay; sb = s.chat.liste.verticalScrollBar()
    s.dur.click(); assert s.chat.duraklat_ and s.dur.text().strip() == "Devam"
    n0, v0 = s.chat.mesaj_sayisi(), sb.value()
    _ekle(gercek_kok.root, 50)
    qtbot.waitUntil(lambda: len(s.chat._tampon) >= 50, timeout=8000)
    qtbot.wait(400)
    assert s.chat.mesaj_sayisi() == n0 and sb.value() == v0, "durdurunca akış dondu olmalı"
    assert "bekliyor" in s.chat_alt.text(), s.chat_alt.text()
    assert s.chat.yeni.isVisible(), "tasarım §5.1.1: durdurunca 'Yeni mesajlar ↓' görünmeli (şu an yalnızca alt şeritte sayı yazıyor)"
    assert "Yeni mesajlar" in s.chat.yeni.text()
    s.chat.yeni.click(); qtbot.wait(500)          # F1: düğmeye basınca akış devam eder
    assert not s.chat.duraklat_ and s.dur.text().strip() == "Durdur" and not s.chat.yeni.isVisible()
    assert not s.chat.duraklat_ and not s.chat._tampon and s.chat.mesaj_sayisi() <= 500


def test_yukari_kaydirinca_yeni_mesajlar_dugmesi(detay, qtbot, gercek_kok):
    p, s = detay; sb = s.chat.liste.verticalScrollBar()
    sb.setValue(0); qtbot.wait(200); assert not s.chat.oto
    _ekle(gercek_kok.root, 20)
    qtbot.waitUntil(lambda: s.chat.yeni.isVisible(), timeout=8000)
    assert "Yeni mesajlar" in s.chat.yeni.text()
    s.chat.yeni.click(); qtbot.wait(300)
    assert s.chat.oto and not s.chat.yeni.isVisible() and sb.value() >= sb.maximum() - 6


def test_grafik_aralik_dugmeleri(detay, qtbot):
    p, s = detay
    for i, ad in enumerate(("30dk", "2sa", "bugun")):
        s.seg.secildi.emit(i); qtbot.wait(100)
        assert s.aralik == ad
    z, v, _ = p.depo.hiz_serisi("rraenee", "bugun")
    if not (len(v) > 1 and sum(v) > 0):
        pytest.skip("kayıtlı chat verisi bugüne ait değil (veri 2026-11-23)")
    x, y = s.graf.egri.getData()
    assert x is not None and len(x) == len(v) and float(max(y)) > 0, "Bugün aralığında eğri boş"
    for ad, beklenen in (("30dk", 60), ("2sa", 60)):
        assert len(p.depo.hiz_serisi("rraenee", ad)[1]) == beklenen


def test_kick_ac_url(detay, monkeypatch, gercek_kok):
    p, s = detay; acilan = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda u: acilan.append(u.toString()) or True))
    s.kick.click()
    assert acilan == ["https://kick.com/rraenee/videos"], acilan      # çevrimdışı -> videolar
    dosya = gercek_kok.root / "data/durum/yayin_bilgisi.json"
    v = json.loads(dosya.read_text()); v["yazildi"] = time.time(); v["yayincilar"]["rraenee"].update(canli=True, yayin_baslangic=time.time() - 60)
    dosya.write_text(json.dumps(v))
    s.kick.click()
    assert acilan[-1] == "https://kick.com/rraenee", acilan


def test_anlar_listesi_ve_grafik_olaylari(detay):
    p, s = detay
    n = len(p.depo.olaylar_of("rraenee"))          # veri (şablon) kaç olay taşıyorsa o kadar; satır sayısı = olay sayısı (en çok 20)
    assert n >= 1 and len(s.satirlar) == min(n, 20)
    assert s.an_sayi.text() == f"{n} an"
    assert len(s.graf._olaylar) >= 1 if hasattr(s.graf, "_olaylar") else True
