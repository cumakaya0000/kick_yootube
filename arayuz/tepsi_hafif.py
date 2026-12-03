"""Hafif tepsi süreci: pencere kapalıyken (ya da girişte `--tepside` ile) KDE "Durumlar ve Bildirimler"de duran küçük süreç.

Amaç: ağır arayüz (QML/multimedya/mpv/ekranlar/servis) bellekten ÇIKAR; dinleme zaten ayrı süreçlerde (dinle.py, kesit, tünel) sürer.
Bu modül yalnız QtCore/QtGui/QtWidgets/QtNetwork içe aktarır; servisi İÇE AKTARMAZ — durumu data/durum/*.json'dan okur,
başlat/durdur/tamamen kapat işleri ayrı alt süreçte (`python -c "from olayani import servis; ..."`) yapılır.
Tek örnek: ana uygulamayla AYNI yerel soketi dinler; ana uygulama açılırken "ac" isteğine "tepsi" yanıtı verip çıkar,
ana uygulama soketi devralır. Tepsiden "Olay Anı'nı aç" önce soketi bırakır, sonra tam uygulamayı başlatıp çıkar.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QSettings, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

KOK = Path(os.environ.get("OLAYANI_KOK") or Path(__file__).resolve().parent.parent)
AD = "Olay Anı"
RENK = {"calisiyor": "#53FC18", "aciliyor": "#4DA3FF", "hata": "#E8264F", "yanit_vermiyor": "#FF9F43", "kapali": "#667380"}
BAYAT_SN = 90          # dinleyici durum dosyası bu kadar süredir yazılmıyorsa "yanıt vermiyor"

KAPAT_KODU = "import sys\nfrom olayani import servis\nservis.tumunu_kapat(lambda m: print(m, flush=True))"
BASLAT_KODU = "from olayani import servis\nservis.baslat()"
DURDUR_KODU = "from olayani import servis\nservis.durdur(30)"
MOTOR_KODU = ("from olayani import servis\nf = getattr(servis, 'kesit_motoru_baslat', None) or getattr(servis, 'motor_baslat', None)\n"
              "f and f()")


def durum_klasoru() -> Path:
    return Path(os.environ.get("OLAYANI_DURUM_KLASORU") or (KOK / "data" / "durum"))


def _json(yol: Path) -> dict:
    try:
        d = json.loads(yol.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _pid_canli(pid) -> bool:
    try:
        pid = int(pid)
        if pid <= 0: return False
        if os.name == "nt":                     # Windows'ta os.kill(pid, 0) süreci yoklamaz, Ctrl+C yollar: yalnız durum sorulur
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not h: return False
            try:
                k = ctypes.c_ulong()
                return bool(ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(k))) and k.value == 259
            finally:
                ctypes.windll.kernel32.CloseHandle(h)
        os.kill(pid, 0)
        return True
    except PermissionError:
        return True
    except Exception:
        return False


def durum_oku() -> tuple[str, str]:
    """(kod, ipucu metni). kod: calisiyor | aciliyor | hata | yanit_vermiyor | kapali. Yalnız küçük JSON dosyaları okunur."""
    k = durum_klasoru()
    d = _json(k / "dinleyici_durum.json")
    pid = d.get("pid") or _json(k / "dinleyici_pid.json").get("pid")
    if not d or not _pid_canli(pid):
        return "kapali", "dinleyici kapalı"
    dur = d.get("durum")
    if dur == "hata":
        m = str(d.get("hata_mesaji") or "Dinleyicide hata var").strip().replace("\n", " ")
        return "hata", (m[:90] + "…") if len(m) > 90 else m
    if dur == "aciliyor":
        return "aciliyor", "açılıyor…"
    if dur == "calisiyor":
        if time.time() - float(d.get("yazildi") or 0) > BAYAT_SN:
            return "yanit_vermiyor", "dinleyici yanıt vermiyor"
        canli = sum(1 for v in (_json(k / "yayin_bilgisi.json").get("yayincilar") or {}).values() if isinstance(v, dict) and v.get("canli"))
        return "calisiyor", f"dinliyor · {canli} canlı"
    return "kapali", "dinleyici kapalı"


def simge(renk: str) -> QIcon:
    """Uygulama simgesi + sağ altta durum noktası (yalnız QtGui)."""
    taban = QPixmap()
    for ad in ("olay-ani-64.png", "olay-ani-128.png", "olay-ani-256.png"):
        if taban.load(str(KOK / "paket" / "simge" / ad)): break
    if taban.isNull():
        ic = QIcon.fromTheme("olay-ani")
        taban = ic.pixmap(64, 64) if not ic.isNull() else QPixmap(64, 64)
        if ic.isNull(): taban.fill(QColor("#E8264F"))
    taban = taban.scaled(64, 64)
    p = QPainter(taban); p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(renk)); p.setPen(QPen(QColor("#FFFFFF"), 3)); p.drawEllipse(40, 40, 22, 22); p.end()
    return QIcon(taban)


def python_komut(kod: str) -> tuple[str, list[str]]:
    return sys.executable, ["-c", kod]


def kapat_islemi(ebeveyn=None, ilerleme=None, bitti=None) -> QProcess:
    """`servis.tumunu_kapat(ilerleme)`'yi AYRI alt süreçte çalıştırır (arayüzü bloklamaz). ilerleme(metin), bitti(çıkış_kodu)."""
    pr = QProcess(ebeveyn); pr.setWorkingDirectory(str(KOK)); pr.setProcessChannelMode(QProcess.MergedChannels)
    env = QProcessEnvironment.systemEnvironment(); env.insert("PYTHONPATH", str(KOK) + os.pathsep + env.value("PYTHONPATH", "")); env.insert("PYTHONUTF8", "1"); pr.setProcessEnvironment(env)

    def oku():
        for s in bytes(pr.readAll()).decode(errors="ignore").splitlines():
            if s.strip() and ilerleme: ilerleme(s.strip())
    pr.readyRead.connect(oku)
    if bitti: pr.finished.connect(lambda kod, *_: bitti(kod))
    prog, arg = python_komut(KAPAT_KODU)
    pr.start(prog, arg)
    return pr


def uygulamayi_baslat(arg: list[str] | None = None):
    """Tam uygulamayı bağımsız süreç olarak başlatır (tepsi çıkınca ölmesin)."""
    import subprocess
    kw = {"start_new_session": True} if os.name != "nt" else {}
    return subprocess.Popen([sys.executable, str(KOK / "uygulama.py"), *(arg or [])], cwd=str(KOK), stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **kw)


def soket_adi() -> str:
    from .giris import _soket_adi
    return _soket_adi()


class Tepsi(QObject):
    def __init__(self, app: QApplication, sunucu: QLocalServer | None = None, balon: bool = False):
        super().__init__(app)
        self.app = app; self.sunucu = sunucu; self._kapaniyor = False; self._kod = None; self._islem = None
        self.t = QSystemTrayIcon(simge(RENK["kapali"]), self); self.t.setToolTip(f"{AD}\ndinleyici kapalı")
        m = QMenu()
        self.a_ac = m.addAction("Olay Anı'nı aç", self.ac)
        self.a_dinle = m.addAction("Dinlemeyi başlat", self.dinleme_degistir)
        m.addSeparator()
        self.a_kapat = m.addAction("Tamamen kapat", self.tamamen_kapat)
        self.menu = m; self.t.setContextMenu(m)
        self.t.activated.connect(lambda r: self.ac() if r in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        if sunucu is not None: sunucu.newConnection.connect(self._baglandi)
        self.t.show()
        self.zaman = QTimer(self); self.zaman.setInterval(3000); self.zaman.timeout.connect(self.yaz); self.zaman.start(); self.yaz()
        if balon: QTimer.singleShot(800, self._balon)
        self._bekci_t = QTimer(self); self._bekci_t.setInterval(30000); self._bekci_t.timeout.connect(self.bekci_tik)

    # ------------------------------------------------------------ durum
    def yaz(self):
        if self._kapaniyor: return
        kod, metin = durum_oku()
        if kod != self._kod:
            self._kod = kod; self.t.setIcon(simge(RENK.get(kod, RENK["kapali"])))
        self.a_dinle.setText("Dinlemeyi durdur" if kod in ("calisiyor", "aciliyor", "hata", "yanit_vermiyor") else "Dinlemeyi başlat")
        ipucu = f"{AD}\n{metin}"
        if self.t.toolTip() != ipucu: self.t.setToolTip(ipucu)

    def _balon(self):
        a = QSettings("OlayAni", "arayuz")
        if a.value("tepsi/balon_gosterildi", False, type=bool): return
        a.setValue("tepsi/balon_gosterildi", True)
        self.t.showMessage(AD, "Arka planda çalışıyor. Simgeye tıklayarak açabilirsin.", QSystemTrayIcon.Information, 4000)

    # ------------------------------------------------------------ eylemler
    def _soketi_birak(self):
        if self.sunucu is not None:
            try: self.sunucu.close(); QLocalServer.removeServer(soket_adi())
            except Exception: pass
            self.sunucu = None

    def ac(self):
        """Tam pencere: önce soket bırakılır (tek örnek kilidi), sonra tam uygulama başlar, bu süreç çıkar (simge çifte olmaz)."""
        if self._kapaniyor: return
        self._soketi_birak(); self.t.hide(); uygulamayi_baslat(); QTimer.singleShot(0, self.app.quit)

    def _baglandi(self):
        """Başka bir başlatma ("ac|…"): 'tepsi' yanıtı verilir, soket bırakılıp çıkılır; başlatan tam uygulamayı kendisi açar."""
        acilis = False
        while self.sunucu is not None and self.sunucu.hasPendingConnections():
            c = self.sunucu.nextPendingConnection(); c.waitForReadyRead(200); veri = bytes(c.readAll()); c.write(b"tepsi"); c.flush(); c.waitForBytesWritten(200)
            acilis = acilis or not veri.startswith(b"var")       # "var|" yalnız yoklama: çıkma
        if not acilis: return
        self._soketi_birak(); self.t.hide(); QTimer.singleShot(0, self.app.quit)

    def dinleme_degistir(self):
        if self._kapaniyor: return
        kod = self._kod or durum_oku()[0]
        self._alt(DURDUR_KODU if kod in ("calisiyor", "aciliyor", "hata", "yanit_vermiyor") else BASLAT_KODU)

    def _alt(self, kod: str):
        pr = QProcess(self); pr.setWorkingDirectory(str(KOK))
        env = QProcessEnvironment.systemEnvironment(); env.insert("PYTHONPATH", str(KOK) + os.pathsep + env.value("PYTHONPATH", "")); pr.setProcessEnvironment(env)
        pr.finished.connect(lambda *_: (self.yaz(), pr.deleteLater()))
        self.t.setToolTip(f"{AD}\nişleniyor…"); prog, arg = python_komut(kod); pr.start(prog, arg)

    # ------------------------------------------------------------ bekçi (ağır import yok: alt süreç)
    def bekci_baslat(self):
        """Açılışta bir kez `acilis`, sonra 30 sn'de bir `tik`. Testte/OLAYANI_BEKCI=0'da hiçbir şey başlatılmaz."""
        if os.environ.get("OLAYANI_BEKCI") == "0": return
        self._bekci_isle("acilis"); self._bekci_t.start()

    def bekci_tik(self):
        if self._kapaniyor or self._bekci_pr is not None: return
        if durum_oku()[0] != "kapali": return              # hafif bakış: süreç canlıysa alt süreç hiç başlamaz
        self._bekci_isle("tik")

    _bekci_pr = None

    def _bekci_isle(self, ne):
        if self._bekci_pr is not None: return
        pr = QProcess(self); self._bekci_pr = pr; pr.setWorkingDirectory(str(KOK))
        env = QProcessEnvironment.systemEnvironment(); env.insert("PYTHONPATH", str(KOK) + os.pathsep + env.value("PYTHONPATH", "")); pr.setProcessEnvironment(env)
        def bitti(*_):
            ham = bytes(pr.readAllStandardOutput()).decode("utf-8", "replace"); self._bekci_pr = None; pr.deleteLater()
            if ne == "tik" and '"baslatildi"' in ham:
                self.t.showMessage(AD, "Dinleyici kendiliğinden yeniden başlatıldı", QSystemTrayIcon.Information, 6000)
            self.yaz()
        pr.finished.connect(bitti); pr.start(sys.executable, ["-m", "olayani.bekci", ne])

    def motor_baslat(self):
        self._alt(MOTOR_KODU)

    def tamamen_kapat(self):
        if self._kapaniyor: return
        self._kapaniyor = True; self.zaman.stop()
        for a in (self.a_ac, self.a_dinle, self.a_kapat): a.setEnabled(False)
        self.t.setToolTip(f"{AD}\nKapatılıyor…")
        self._soketi_birak()
        self._islem = kapat_islemi(self, ilerleme=lambda s: self.t.setToolTip(f"{AD}\nKapatılıyor… {s}"), bitti=self._kapandi)

    def _kapandi(self, kod):
        self.t.hide(); QTimer.singleShot(0, self.app.quit)


def _mevcut_ornek(bekle_sn: float = 0.0) -> str:
    """'' = başka örnek yok | 'tamam' = tam uygulama açık | 'tepsi' = başka hafif tepsi var."""
    ad = soket_adi(); bitis = time.time() + bekle_sn
    while True:
        s = QLocalSocket(); s.connectToServer(ad)
        if s.waitForConnected(300):
            s.write(b"var|"); s.flush(); s.waitForBytesWritten(300)
            yanit = bytes(s.readAll()) if s.waitForReadyRead(1500) else b""
            s.abort()
            if yanit.startswith(b"tepsi"): return "tepsi"
            if yanit.startswith(b"tamam") and time.time() >= bitis: return "tamam"
        else:
            s.abort(); return ""
        if time.time() >= bitis: return ""
        time.sleep(0.2)


def main(argv=None, test=False):
    argv = list(argv if argv is not None else sys.argv)
    balon = "--balon" in argv; argv = [a for a in argv if a not in ("--tepside", "--balon", "--taklit")]
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(AD); app.setApplicationDisplayName(AD); app.setDesktopFileName("olay-ani"); app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(simge(RENK["kapali"]))
    # tam uygulama kapanırken soketi bırakana kadar kısa süre beklenir; hâlâ yanıt veriyorsa o zaten tepsisiyle açıktır
    if _mevcut_ornek(4.0 if balon else 0.0) in ("tamam", "tepsi"):
        print("Olay Anı zaten açık."); return 0
    ad = soket_adi(); QLocalServer.removeServer(ad); sunucu = QLocalServer(); sunucu.listen(ad)
    # girişte (KDE paneli geç gelebilir) tepsi hazır olana dek bekle; hiç gelmezse tam pencereyi aç (kullanıcı uygulamayı yine bulur)
    for _ in range(40):
        if QSystemTrayIcon.isSystemTrayAvailable() or test: break
        time.sleep(0.5)
    if not QSystemTrayIcon.isSystemTrayAvailable() and not test:
        sunucu.close(); QLocalServer.removeServer(ad); uygulamayi_baslat(); return 0
    t = Tepsi(app, sunucu, balon=balon); app.tepsi = t; app.sunucu = sunucu
    if os.environ.get("OLAYANI_GERCEK_ACILIS") == "1" and not test: QTimer.singleShot(1500, t.motor_baslat)
    if not test: QTimer.singleShot(2500, t.bekci_baslat)
    if test: return app
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
