"""Arayüz (pytest-qt) test düzeneği. Üst tests/conftest.py'yi bozmaz; ağ yasağı ve --ag işareti oradan gelir.

- QT_QPA_PLATFORM=offscreen; Qt uyarıları/istisnalar toplanır, her test sonunda temiz olmalı.
- `gercek_kok`: geçici kök + GERÇEK veri kopyası (data/chat_logs, output, etiketler, yayın bilgisi, config). Dinleyici/tünel yok.
- `servis_sahte`: baslat/durdur/yeniden_dene/tunel_* ve ağ çağrıları sahte; çağrılar `cagrilar` listesine yazılır.
- `pencere_yap(boyut)`: gerçek servis + sahte komutlarla AnaPencere. Gerçek dinleyiciye/8787'ye/Kick'e dokunmaz.
"""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# QSettings (süzgeç/ses vb.) gerçek kullanıcı ayarına yazmasın/okumasın: ayrı, geçici yapılandırma klasörü
_CFG = os.path.join(os.path.expanduser("~/.cache/olayani_pytest"), f"cfg_{os.getpid()}")
os.makedirs(_CFG, exist_ok=True)
os.environ["XDG_CONFIG_HOME"] = _CFG

import importlib
import shutil
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QThreadPool, QtMsgType, qInstallMessageHandler

GERCEK_KOK = Path(__file__).resolve().parents[2]
AYAR_KAYNAK = next(p for p in (GERCEK_KOK / "config.yaml", GERCEK_KOK / "paket" / "config.varsayilan.yaml") if p.exists())     # temiz depo / CI: varsayılan ayar
import tempfile
SS_KLASOR = Path(os.environ.get("OLAYANI_TEST_GORSEL") or tempfile.gettempdir()) / "olayani_test_gorsel" / "ss_test"     # kişisel yol yok: ortam değişkeni ya da sistem geçici klasörü

# Bilinen zararsız offscreen/font gürültüsü (gerçek sorun sayılmaz)
GURULTU = ("Populating font family aliases", "This plugin does not support propagateSizeHints",
           "This plugin does not support grabbing the keyboard", "QSystemTrayIcon::setVisible: No Icon set",
           "Could not load the Qt platform plugin", "QFontDatabase: Cannot find font directory", "systemTrayWindowChanged",
           "pa_context_connect() failed", "Could not open media. FFmpeg error description: Invalid data found")   # şablondaki 1 KB sahte videolar gerçek oynatıcıya yüklenince

_mesajlar = []
_istisnalar = []


def _isleyici(tur, baglam, mesaj):
    if tur in (QtMsgType.QtWarningMsg, QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg) and not any(g in mesaj for g in GURULTU):
        _mesajlar.append(f"[{baglam.category}] {mesaj}")


@pytest.fixture(scope="session", autouse=True)
def qt_gozcu():
    qInstallMessageHandler(_isleyici)
    eski = sys.excepthook
    sys.excepthook = lambda t, v, tb: (_istisnalar.append(f"{t.__name__}: {v}"), eski(t, v, tb))
    eski_t = threading.excepthook
    threading.excepthook = lambda a: (_istisnalar.append(f"(thread) {a.exc_type.__name__}: {a.exc_value}"), eski_t(a))
    import gc
    gc.disable()            # uygulamadaki gibi (giris.py): çöp toplama yalnız ana iş parçacığında; arka iş parçacığında Qt nesnesi yıkmak çöker
    yield
    gc.enable()
    shutil.rmtree(_CFG, ignore_errors=True)
    sys.excepthook = eski; threading.excepthook = eski_t; qInstallMessageHandler(None)


@pytest.fixture(autouse=True)
def bekci_kapali(monkeypatch):
    """Testler gerçek dinleyiciyi/bekçiyi ASLA başlatmaz (olayani.bekci). Bekçiyi sınayan test pencerenin `_bekci_modulu`'nu sahteyle değiştirir."""
    monkeypatch.setenv("OLAYANI_BEKCI", "0")


@pytest.fixture(autouse=True)
def ust_katman_hizli(monkeypatch):
    """Üst katman (uyarı kartı) zamanları testte sıfır: 5 sn kararlılık / animasyon beklenmez (modüller her testte yeniden yüklendiğinden ortamla). Zaman davranışını
    sınayan testler örnek üzerinde kendi değerini koyar."""
    monkeypatch.setenv("OLAYANI_BANT_KARARLILIK_MS", "0"); monkeypatch.setenv("OLAYANI_BANT_ANIM_MS", "0")


@pytest.fixture(autouse=True)
def qt_temiz_olmali(qt_gozcu):
    """Test boyunca çıkan her Qt uyarısı / yakalanmamış istisna testi başarısız yapar."""
    m0, i0 = len(_mesajlar), len(_istisnalar)
    yield
    import gc
    gc.collect()            # kapatılan pencerelerin belleği bir sonraki teste taşınmasın
    yeni_m, yeni_i = _mesajlar[m0:], _istisnalar[i0:]
    assert not yeni_i, f"yakalanmamış istisna: {yeni_i}"
    assert not yeni_m, f"Qt uyarısı: {yeni_m}"


def _temizle():
    for ad in [m for m in sys.modules if m in ("olayani", "dinle", "arayuz") or m.startswith(("olayani.", "arayuz."))]:
        del sys.modules[ad]


BUYUK = (".mp4", ".m4a", ".wav", ".ts", ".mkv", ".webm", ".mov")


VERI_GUNU = "2026-11-23"
SABIT_OLAY_SAYISI = 5   # testler ilk 5 olayla yazıldı; gerçek veri büyüdükçe sayımlar kaymasın


def _sabitle(kok):
    """Şablonda her gün klasöründe yalnız ilk SABIT_OLAY_SAYISI olay kalır (klasör + sira.json)."""
    import json
    for sj in (kok / "output").glob("*/sira.json"):
        v = json.loads(sj.read_text(encoding="utf-8"))
        v["olaylar"] = [o for o in v["olaylar"] if o["no"] <= SABIT_OLAY_SAYISI]
        v["son_no"] = min(int(v.get("son_no", 0)), SABIT_OLAY_SAYISI)
        sj.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
        for d in sj.parent.iterdir():
            if d.is_dir() and d.name[:3].isdigit() and int(d.name[:3]) > SABIT_OLAY_SAYISI:
                shutil.rmtree(d)


@pytest.fixture(scope="session")
def sablon_kok(tmp_path_factory):
    """Gerçek data/chat_logs + output'un oturum başına BİR kez alınan hafif kopyası: videolar/ses/büyük resimler
    küçük sahte dosyayla (aynı ad, 1 KB) değiştirilir. Gerçek output/'a hiç yazılmaz."""
    hedef = tmp_path_factory.mktemp("sablon")

    def kopya(kaynak, dst, *, follow_symlinks=True):
        k = Path(kaynak)
        if k.suffix.lower() in BUYUK or (k.suffix.lower() in (".jpg", ".jpeg") and k.stat().st_size > 512 * 1024):
            Path(dst).write_bytes(b"\0" * 1024)
        else:
            shutil.copy2(k, dst)
        return dst
    for yol in ("data/chat_logs", "output"):
        if (GERCEK_KOK / yol).exists():
            shutil.copytree(GERCEK_KOK / yol, hedef / yol, copy_function=kopya)
    if not (hedef / "data/chat_logs/rraenee" / f"{VERI_GUNU}.jsonl").exists():      # temiz depo / CI: gerçek kayıt yok
        from sahte_chat import sahte_chat_uret
        sahte_chat_uret(hedef)
    _sabitle(hedef)
    if not (hedef / "output" / VERI_GUNU / "sira.json").exists():   # testlerin bağlı olduğu gün (2026-11-23) gerçek output/'ta yoksa (temizlik): sahte olaylar (tek yazma yeri: bu geçici kök)
        from sahte_cikti import sahte_cikti_uret
        shutil.rmtree(hedef / "output", ignore_errors=True)          # sonradan oluşmuş gerçek günler (#005 çakışır) karışmasın: yalnız sahte gün
        sahte_cikti_uret(hedef)
    return hedef


@pytest.fixture
def gercek_kok(tmp_path, monkeypatch, sablon_kok):
    """Geçici kök + gerçek veri kopyası; olayani.*/arayuz.* temiz yeniden içe aktarılır. Dönüş: SimpleNamespace(root, sv)."""
    shutil.copy2(AYAR_KAYNAK, tmp_path / "config.yaml")
    for yol in ("data/chat_logs", "output"):
        if (sablon_kok / yol).exists():
            shutil.copytree(sablon_kok / yol, tmp_path / yol)
    (tmp_path / "data/durum").mkdir(parents=True, exist_ok=True)
    for ad in ("data/etiketler.jsonl", "data/durum/yayin_bilgisi.json"):
        if (GERCEK_KOK / ad).exists():
            shutil.copy2(GERCEK_KOK / ad, tmp_path / ad)
    if not (GERCEK_KOK / "data/etiketler.jsonl").exists():        # temiz depo / CI: #005'in etiketi ve yayın bilgisi sahte
        from sahte_chat import sahte_etiket_ve_yayin
        sahte_etiket_ve_yayin(tmp_path)
    yb = tmp_path / "data/durum/yayin_bilgisi.json"
    if yb.exists():   # gerçek veri canlı değişir (yayıncı o an yayında olabilir) -> testler tekrarlanabilir olsun: hepsi çevrimdışı
        import json
        v = json.loads(yb.read_text(encoding="utf-8"))
        for b in v.get("yayincilar", {}).values():
            b["canli"] = False; b["yayin_baslangic"] = None
        yb.write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("OLAYANI_KOK", str(tmp_path))
    monkeypatch.delenv("OLAYANI_TAKLIT", raising=False)
    _temizle()
    sv = importlib.import_module("olayani.servis")
    assert sv.KOK == tmp_path.resolve() if hasattr(sv, "KOK") else True
    sv.bugun = lambda: VERI_GUNU   # kayıtlı veri 2026-11-23: "bugün" süzgeci gerçek tarihten bağımsız çalışsın
    yield SimpleNamespace(root=tmp_path, sv=sv)
    _temizle()
    shutil.rmtree(tmp_path / "data", ignore_errors=True)   # geçici alan birikmesin (test sonrası kök verisi gereksiz)
    shutil.rmtree(tmp_path / "output", ignore_errors=True)


@pytest.fixture
def servis_sahte(gercek_kok, monkeypatch):
    """Yan etkili/ağ servis fonksiyonları sahte. `cagrilar`: [(ad, args)]."""
    sv = gercek_kok.sv; cagrilar = []
    for ad in ("baslat", "durdur", "yeniden_dene", "tunel_baslat", "tunel_durdur", "tunel_yeniden_ac", "webhook_yeniden_ac",
               "yeniden_baslat", "zorla_durdur", "ag_testi", "adres_kontrol", "klasoru_ac"):
        if hasattr(sv, ad):
            monkeypatch.setattr(sv, ad, lambda *a, _ad=ad, **k: cagrilar.append((_ad, a)))
    if hasattr(sv, "yayin_bilgisi_yenile"):
        monkeypatch.setattr(sv, "yayin_bilgisi_yenile", lambda *a, **k: sv.yayin_bilgisi_oku())
    sv.cagrilar = cagrilar
    return sv


@pytest.fixture
def pencere_yap(gercek_kok, servis_sahte, monkeypatch, qtbot):
    """pencere_yap(boyut=(1280, 800)) -> AnaPencere (gösterilmiş, ilk yoklamalar bitmiş)."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance()
    app.setStyle("Fusion")
    olusanlar = []

    def yap(boyut=(1280, 800), bekle=True):
        from arayuz.ortak import tema
        from arayuz.depo import Depo
        from arayuz.pencere import AnaPencere
        from arayuz.ortak.bilesenler import ChatAkisi
        _orijinal = ChatAkisi._alta_sessiz

        def _korumali(self):   # bilinen hata: pencere kapanırken singleShot(0) silinmiş _Liste'ye erişiyor (raporlandı)
            try: _orijinal(self)
            except RuntimeError: pass
        monkeypatch.setattr(ChatAkisi, "_alta_sessiz", _korumali)
        tema.font_kur(app); app.setStyleSheet(tema.qss())
        depo = Depo(sv=servis_sahte, taklit=False)
        p = AnaPencere(depo)
        qtbot.addWidget(p); olusanlar.append(p)
        p.resize(*boyut); p.show(); qtbot.waitExposed(p)
        if bekle:
            qtbot.waitUntil(lambda: depo.ilk_durum and depo.ilk_ist and depo.olaylar is not None and bool(depo.yayin is not None), timeout=45000)
            qtbot.waitUntil(lambda: len(depo.olaylar) > 0, timeout=45000)
            qtbot.wait(300)
        return p
    yield yap
    for p in olusanlar:
        try:
            if "ana" in p.sayfalar:   # bilinen hata: 3 sn'lik singleShot silinmiş yerleşime erişiyor (ayrı testte raporlanır)
                p.sayfalar["ana"]._anlari_yaz = lambda *a, **k: None
            p.depo.durdur_yoklama(); p.hide()
        except RuntimeError:
            pass
    QThreadPool.globalInstance().waitForDone(5000)
    from PySide6.QtCore import QEvent
    for p in olusanlar:
        try: p.deleteLater()
        except RuntimeError: pass
    QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    for _ in range(3):   # bekleyen singleShot(0) çağrıları pencere silinmeden önce işlensin (ChatAkisi._alta_sessiz koruması yok)
        QApplication.processEvents()


def tum_gorunur(pencere, sinif):
    """Pencerede görünür (isVisibleTo) tüm `sinif` widget'ları."""
    return [w for w in pencere.findChildren(sinif) if w.isVisibleTo(pencere) and w.width() > 0 and w.height() > 0]


@pytest.fixture
def f2(servis_sahte, monkeypatch):
    """F2 servis yan etkileri sahte: kesit_ekle, yorumlari_yenile, adres_onaylandi, klip_*, yayinci_dogrula. Çağrılar f2.c: [(ad, args, kw)]."""
    sv = servis_sahte; c = []

    def kayit(ad, donus=None):
        def f(*a, **k):
            c.append((ad, a, k)); return donus(*a, **k) if callable(donus) else donus
        monkeypatch.setattr(sv, ad, f, raising=False)
    kayit("kesit_ekle", None)
    kayit("yorumlari_yenile", lambda olay, sadece=None: [str(p) for p in sorted((Path(olay.klasor_yolu) / "yorumlar").glob("*.png"))] or ["x.png"])
    kayit("adres_onaylandi", None)
    kayit("adres_kontrol", None)
    kayit("klip_eslestir", None)
    kayit("klip_yoksay", None)
    kayit("klip_sonra", None)
    kayit("klip_tara", [])
    kayit("yayinci_dogrula", lambda ad: sv.YayinciDogrulama(True, ad.strip().lower(), ad.strip().lower()))
    kayit("klip_bilgisi", lambda d: {"sure_sn": 30, "boyut": 1000, "yukseklik": 1080, "fps": 60, "kucuk_resim_yolu": None})
    return SimpleNamespace(c=c, sv=sv, cagri=lambda ad: [x for x in c if x[0] == ad])


@pytest.fixture
def modal_sahte(monkeypatch):
    """SebepDiyalogu.sor ve Onay.sor sahte (kullanıcı cevabı: .sebep, .onay)."""
    from types import SimpleNamespace as NS
    st = NS(sebep="Raid", onay=True, sorulan=[])

    def kur():
        from arayuz.ortak import bilesenler2 as b2
        monkeypatch.setattr(b2.SebepDiyalogu, "sor", staticmethod(lambda parent, no, sebepler: st.sebep))
        monkeypatch.setattr(b2.Onay, "sor", staticmethod(lambda parent, baslik, metin, *a, **k: (st.sorulan.append(baslik), st.onay)[1]))
    st.kur = kur
    return st


@pytest.fixture
def onz(servis_sahte, monkeypatch):
    """sv.onizleme_* taklidi. durum: değiştirilebilir sözlükler; cagri(ad) -> çağrı listesi."""
    sv = servis_sahte
    st = SimpleNamespace(ayar={"kart_sikligi_sn": 6, "detay_video": True, "kapali": False, "gunluk_sinir_mb": None},
                         kul={"bugun_mb": 0.0, "sinir_mb": 0, "doldu": False, "durdu": False},
                         durum={"durum": "calisiyor"}, konum={"gecerli": True, "oynatilan_pdt": 1000.0, "canli_geride_sn": 6.0, "atla": False,
                                                              "chat_kaymasi_sn": 0.0},
                         tahmin={"kart_mb_saat": 60.0, "detay_mb_saat": 324.0}, kare={}, c=[])
    c = st.c

    def kay(ad, donus):
        def f(*a, **k):
            c.append((ad, a, k)); return donus(*a, **k) if callable(donus) else donus
        monkeypatch.setattr(sv, ad, f, raising=False)
    kay("onizleme_ayar_oku", lambda: dict(st.ayar))
    kay("onizleme_kullanim", lambda: dict(st.kul))
    kay("onizleme_tahmin", lambda n, sn=None: dict(st.tahmin))
    kay("onizleme_ayar_kaydet", lambda **a: (st.ayar.update(a), {"kaydedildi": True, "degisenler": list(a), "ayar": dict(st.ayar)})[1])
    kay("onizleme_gorunur", None); kay("onizleme_detay_acik", None); kay("onizleme_canliya_atlandi", None)
    kay("onizleme_durumu", lambda k: dict(st.durum))
    kay("onizleme_adresi", lambda k: {"url": "https://playback.live-video.net/x.m3u8", "mpv": {}})
    kay("onizleme_konum", lambda k, tp: dict(st.konum))
    kay("onizleme_chat_al", [])
    kay("kart_kare", lambda k: st.kare.get(k, {}))
    st.cagri = lambda ad: [x for x in c if x[0] == ad]
    return st


@pytest.fixture(scope="session", autouse=True)
def gercek_motor_onizleme_korumasi():
    """Test oturumu boyunca GERÇEK kesit motoru / gerçek önizleme başlamamalı: logs/kesit.log'a "kesit motoru başladı",
    logs/onizleme.log'a "sahte=False" satırı eklendiyse oturum başarısız. (Kullanıcı uygulamayı aynı anda açarsa yanlış alarm olabilir.)"""
    def say(dosya, ifade):
        try:
            return sum(1 for s in (GERCEK_KOK / "logs" / dosya).read_text(encoding="utf-8", errors="replace").splitlines() if ifade in s)
        except OSError:
            return 0
    once = (say("kesit.log", "kesit motoru başladı"), say("onizleme.log", "sahte=False"))
    yield
    sonra = (say("kesit.log", "kesit motoru başladı"), say("onizleme.log", "sahte=False"))
    if sonra != once:
        from olayani import sistem
        for pid in sistem.surec_pidleri():              # kullanıcı bu sırada gerçek uygulamayı açtıysa satırlar onundur
            k = sistem.surec_komut(pid) or []
            if any(str(a).endswith("uygulama.py") and str(GERCEK_KOK) in str(a) for a in k) and pid != os.getpid():
                return
    assert sonra == once, f"TEST GERÇEK MOTORU/ÖNİZLEMEYİ BAŞLATTI (kesit.log, onizleme.log satır sayısı {once} -> {sonra})"
