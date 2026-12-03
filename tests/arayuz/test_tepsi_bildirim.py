"""Tepsi (hafif süreç, Tamamen kapat, X -> tepsiye geç) ve uygulama içi bildirimler (üst katman: içeriği itmez, tekrarlamaz, sabit adreste adres bandı yok).
Gerçek servis çağrılmaz: tumunu_kapat sahte `olayani` paketiyle, ana pencere/tepsi komutları monkeypatch ile sınanır."""
import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from tests.arayuz.test_durum_degisimi import _durum, _gecici_adres, durumlu  # noqa: F401  (durumlu: fixture)

KOK = Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------------------------------- hafif tepsi süreci
def test_hafif_tepsi_agir_modul_yuklemez_ve_kucuk(tmp_path):
    """Ayrı süreçte: hafif tepsi QML/multimedya/mpv/ekranlar/servis YÜKLEMEZ; PSS hedefi < 60 MB. Geçici kök + geçici soket (gerçek uygulamaya dokunmaz)."""
    betik = textwrap.dedent("""
        import json, os, sys
        sys.path.insert(0, os.environ["KOK_DEPO"])
        from arayuz import tepsi_hafif
        app = tepsi_hafif.main(["x", "--tepside"], test=True)
        app.processEvents()
        pss = 0
        for s in (open("/proc/self/smaps_rollup") if os.path.exists("/proc/self/smaps_rollup") else ()):      # Windows/macOS: bellek ölçümü yok
            if s.startswith("Pss:"): pss = int(s.split()[1]) / 1024
        yasak = ("PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtMultimedia", "PySide6.QtWebEngine", "PySide6.QtSvg", "mpv", "olayani", "requests", "yaml",
                 "arayuz.pencere", "arayuz.depo", "arayuz.ekranlar", "arayuz.ortak")
        bulunan = sorted(m for m in sys.modules if m == "olayani" or m.startswith(yasak))
        app.sunucu.close()
        print("SONUC" + json.dumps({"yuklenen": bulunan, "pss_mb": round(pss, 1)}))
    """)
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "KOK_DEPO": str(KOK), "OLAYANI_KOK": str(tmp_path), "OLAYANI_DURUM_KLASORU": str(tmp_path / "durum"),
           "XDG_CONFIG_HOME": str(tmp_path / "cfg"), "OLAYANI_GERCEK_ACILIS": "0"}
    r = subprocess.run([sys.executable, "-I", "-c", betik], env=env, capture_output=True, text=True, timeout=90, cwd=str(tmp_path))
    satir = [s for s in r.stdout.splitlines() if s.startswith("SONUC")]
    assert satir, (r.stdout[-400:], r.stderr[-600:])
    d = json.loads(satir[0][5:])
    assert d["yuklenen"] == [], f"hafif tepsi ağır modül yükledi: {d['yuklenen']}"
    assert d["pss_mb"] < 60, f"hafif tepsi PSS {d['pss_mb']} MB (hedef < 60)"
    print("HAFIF_TEPSI_PSS_MB", d["pss_mb"])


def test_hafif_tepsi_durum_metinleri(tmp_path, monkeypatch):
    """Durum dosyalarından ipucu: kapalı / dinliyor · N canlı / hata metni / yanıt vermiyor (servis içe aktarılmadan)."""
    import time
    from arayuz import tepsi_hafif as th
    monkeypatch.setenv("OLAYANI_DURUM_KLASORU", str(tmp_path))
    assert th.durum_oku() == ("kapali", "dinleyici kapalı")
    (tmp_path / "yayin_bilgisi.json").write_text(json.dumps({"yayincilar": {"a": {"canli": True}, "b": {"canli": True}, "c": {"canli": True}, "d": {"canli": False}}}))
    yaz = lambda **kw: (tmp_path / "dinleyici_durum.json").write_text(json.dumps({"pid": os.getpid(), "yazildi": time.time(), **kw}))
    yaz(durum="calisiyor"); assert th.durum_oku() == ("calisiyor", "dinliyor · 3 canlı")
    yaz(durum="hata", hata_mesaji="Kick yetkisi reddedildi"); assert th.durum_oku() == ("hata", "Kick yetkisi reddedildi")
    yaz(durum="calisiyor", yazildi=time.time() - 600); assert th.durum_oku()[0] == "yanit_vermiyor"
    (tmp_path / "dinleyici_durum.json").write_text(json.dumps({"pid": 2 ** 22 + 7, "yazildi": time.time(), "durum": "calisiyor"}))
    assert th.durum_oku() == ("kapali", "dinleyici kapalı")


def test_tamamen_kapat_servis_tumunu_kapat_cagirir(tmp_path, monkeypatch, qtbot):
    """Hafif tepsi "Tamamen kapat": ayrı süreçte servis.tumunu_kapat(ilerleme) çalışır (sahte olayani paketi), ipucu "Kapatılıyor…" olur, bitince uygulama çıkar."""
    from arayuz import tepsi_hafif as th
    sahte = tmp_path / "kok"; (sahte / "olayani").mkdir(parents=True)
    (sahte / "olayani" / "__init__.py").write_text("")
    isaret = tmp_path / "cagrildi.txt"
    (sahte / "olayani" / "servis.py").write_text(f"def tumunu_kapat(ilerleme=None):\n    ilerleme('Dinleyici kapatılıyor…')\n    open({str(isaret)!r}, 'w').write('tamam')\n    return {{}}\n")
    monkeypatch.setattr(th, "KOK", sahte)
    app = QApplication.instance(); cikis = []
    monkeypatch.setattr(app, "quit", lambda: cikis.append(1))
    t = th.Tepsi(app, None)
    t.tamamen_kapat()
    assert "Kapatılıyor" in t.t.toolTip() and not t.a_kapat.isEnabled() and not t.a_dinle.isEnabled()
    qtbot.waitUntil(lambda: bool(cikis), timeout=20000)
    assert isaret.read_text() == "tamam", "servis.tumunu_kapat çağrılmadı"
    t.t.hide(); t.zaman.stop()


def test_kapat_komutu_gercek_servisi_cagirir_ama_calistirilmaz():
    """Komut metni gerçek `servis.tumunu_kapat`'ı çağırır (gerçekten ÇALIŞTIRILMAZ)."""
    from arayuz import tepsi_hafif as th
    assert "servis.tumunu_kapat(" in th.KAPAT_KODU and "from olayani import servis" in th.KAPAT_KODU
    compile(th.KAPAT_KODU, "k", "exec")


def test_ana_pencere_tamamen_kapat(pencere_yap, monkeypatch, qtbot):
    p = pencere_yap(); cagri = []; cikis = []
    import arayuz.tepsi_hafif as th
    monkeypatch.setattr(th, "kapat_islemi", lambda eb=None, ilerleme=None, bitti=None: (cagri.append(1), bitti(0))[0])
    monkeypatch.setattr(QApplication, "quit", staticmethod(lambda: cikis.append(1)))
    p.tamamen_kapat()
    assert cagri == [1] and cikis == [1] and not p.isVisible()


def test_x_ile_kapatinca_hafif_tepsiye_gecer_ve_pencere_cikar(pencere_yap, monkeypatch, qtbot):
    """X: arayüz kapanır (QApplication.quit), yerine hafif tepsi başlatılır; ilk sefer balon istenir. Oturum kapanışında tepsiye geçilmez."""
    import arayuz.pencere as pw
    p = pencere_yap(); hafif = []; cikis = []
    from PySide6.QtWidgets import QSystemTrayIcon
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", staticmethod(lambda: True))
    p._tepsi_kur(); assert p.tepsi is not None; monkeypatch.setattr(p, "_arka_planda_mi", lambda: True)
    monkeypatch.setattr(pw, "_hafif_baslat", lambda balon=False: hafif.append(balon))
    monkeypatch.setattr(QApplication, "quit", staticmethod(lambda: cikis.append(1)))
    p.show(); p.close(); qtbot.wait(50)
    assert hafif == [True] and cikis and not p.isVisible()
    hafif.clear(); cikis.clear()
    p2 = pencere_yap(); p2._tepsi_kur(); monkeypatch.setattr(p2, "_arka_planda_mi", lambda: True)
    monkeypatch.setattr(pw.QGuiApplication, "isSavingSession", lambda self: True)
    p2.close(); qtbot.wait(50)
    assert hafif == [] and cikis, "oturum kapanışında hafif tepsi başlatılmamalı"


# ------------------------------------------------------------------------------------------- üst katman bildirimleri
def _sayfa_geometri(p):
    s = p.sayfalar[p.mevcut]
    return (p.yigin.geometry(), s.geometry(), p.menu.geometry())


def test_bant_icerik_geometrisini_degistirmez(durumlu, monkeypatch):
    """Uyarı bandı gelip giderken sayfa ve menü geometrisi (içerik yerleşimi) ASLA değişmez; kart sağ üstte yüzer."""
    p, ayarla, qtbot = durumlu; p.show(); qtbot.wait(300)
    onceki = _sayfa_geometri(p)
    ayarla(durum="calisiyor", adres_degisti=True)
    qtbot.waitUntil(lambda: p.bant.isVisible(), timeout=4000); qtbot.wait(100)
    assert _sayfa_geometri(p) == onceki, "bant içeriği itti"
    k = p.ust_katman
    assert k.geometry().right() <= p.width() and k.geometry().top() >= p.cipler["dinleyici"].mapTo(p, p.cipler["dinleyici"].rect().bottomLeft()).y()
    k.git("cip"); qtbot.wait(50)
    assert _sayfa_geometri(p) == onceki and k.cip.isVisible() and not k.kart.isVisible()
    k.cip.click(); qtbot.wait(50)
    assert k.kart.isVisible() and _sayfa_geometri(p) == onceki
    ayarla(durum="calisiyor", adres_degisti=False)
    qtbot.waitUntil(lambda: not k.isVisible(), timeout=4000)
    assert _sayfa_geometri(p) == onceki


def test_ana_ekran_durum_satiri_sabit_yukseklik(durumlu):
    """Açılıyor/hata/kapalı/çalışıyor arasında Ana Ekran içeriği dikey zıplamaz (alt durum satırı sabit yükseklik)."""
    p, ayarla, qtbot = durumlu; ana = p.sayfa("ana"); p.show(); qtbot.wait(300)
    ys = []
    for d, kw in (("kapali", {}), ("aciliyor", {"adim": "tunel"}), ("aciliyor", {"adim": "dinleme"}), ("hata", {"hata": "Kick aboneliği kurulamadı"}), ("calisiyor", {})):
        ayarla(durum=d, **kw); qtbot.waitUntil(lambda d=d: p.depo.durum.durum == d, timeout=4000); qtbot.wait(150)
        ys.append((ana.serit.geometry().bottom(), ana.alt_kutu.height(), ana.kok.contentsRect().height()))
    assert len({y[0] for y in ys}) == 1 and len({y[1] for y in ys}) == 1, ys


def test_ayni_mesaj_tekrar_animasyonla_gelmez_ve_titremez(durumlu):
    """5 sn kararlılık: kısa süreli (flicker) durum gösterilmez; aynı uyarı 10 dk içinde tekrar gelirse kart değil çip olarak gelir."""
    p, ayarla, qtbot = durumlu; k = p.ust_katman; k.KARARLILIK_MS = 700
    ayarla(durum="calisiyor", adres_degisti=True); qtbot.wait(250)
    ayarla(durum="calisiyor", adres_degisti=False); qtbot.wait(1200)
    assert k._durum == "gizli" and not k.isVisible(), "kısa süreli durum gösterilmemeli"
    ayarla(durum="calisiyor", adres_degisti=True)
    qtbot.waitUntil(lambda: k._durum == "kart", timeout=4000)                    # 700 ms kesintisiz sürünce kart gelir
    ayarla(durum="calisiyor", adres_degisti=False)
    qtbot.waitUntil(lambda: k._durum == "gizli", timeout=4000)
    ayarla(durum="calisiyor", adres_degisti=True)
    qtbot.waitUntil(lambda: k._durum != "gizli", timeout=4000)
    assert k._durum == "cip", "aynı uyarı 10 dk içinde yine tam kart olarak çıktı"
    assert k.cip.isVisible() and not k.kart.isVisible()


def test_gecici_bilgi_6sn_sonra_kendiliginden_gider(durumlu):
    p, ayarla, qtbot = durumlu; k = p.ust_katman; k.GECICI_MS = 300
    p.bant._yesil_metin, p.bant._yesil_bitis = "Adres doğrulandı, mesajlar geliyor ✓", __import__("time").time() + 30
    p.bant._imza = None; p.bant.guncelle(p.depo.durum or _durum(p.depo.sv, "calisiyor"))
    qtbot.waitUntil(lambda: k._durum == "kart", timeout=3000)
    qtbot.waitUntil(lambda: k._durum == "gizli", timeout=3000)


def test_sabit_adreste_adres_degisti_bandi_cikmaz(pencere_yap, gercek_kok, qtbot, monkeypatch):
    """tunel saglayicisi "posta" (sabit adres): adres değişti bandı, çip uyarısı ve tepsi rengi HİÇ çıkmaz."""
    sv = gercek_kok.sv; _gecici_adres(sv, monkeypatch, "posta")
    monkeypatch.setattr(sv, "durum_oku", lambda *a, **k: _durum(sv, "calisiyor", adres_degisti=True))
    p = pencere_yap(); p.depo.t_durum.timeout.emit(); qtbot.wait(1500)
    assert p.depo.durum.adres.degisti
    assert not p.bant.isVisible() and p.ust_katman._durum == "gizli" and p.bant.satir_sayisi() == 0
    assert p.cipler["tunel"]._ton != "uyari" and "adres değişti" not in p.cipler["tunel"]._m
    assert getattr(p, "_tepsi_renk", None) != __import__("arayuz.ortak.tema", fromlist=["x"]).UYARI
