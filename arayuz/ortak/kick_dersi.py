"""Kick dersi: Kick'te uygulama açma ve webhook adresini kaydetme, düğme düğme. Sihirbaz ve Ayarlar → Kick aynı bileşeni kullanır.
Her adım: numara + ne yapılacağı + Kick'te görünen yazı (çip) + gerekiyorsa kopyalanacak değer. Gizli değer içermez."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from . import tema as T
from .bilesenler import Dugme
from .bilesenler2 import KopyalaAlani, dugme_kilitle, etiket

KICK_PANEL = "https://kick.com/settings/developer"
REDIRECT = "http://localhost:8765/kick/geri"
ADRES_YOK = "Adres henüz hazır değil: önce 'Sabit adres' adımını bitir."

# (başlık, anlatım, [Kick'te göreceğin yazılar], kopyalanacak değer | None | 'webhook')
DERS = [
    ("Kick'e gir ve iki adımlı doğrulamayı aç", "Kick hesabına tarayıcıdan gir. Kick, geliştirici bölümünü yalnız iki adımlı doğrulaması (2FA) açık hesaplara gösterir. Kapalıysa hesap ayarlarındaki "
     "güvenlik bölümünden bir kez aç; telefonundaki doğrulama uygulamasıyla onaylarsın.", ["Settings", "Two-Factor Authentication (2FA)"], None),
    ("Geliştirici sayfasını aç", "Aşağıdaki düğme doğru sayfayı açar. Kendin gitmek istersen: sağ üstte profil resmin → Settings → Developer.", ["Settings", "Developer"], "panel"),
    ("Yeni uygulama oluştur", "Sayfadaki 'Create new' düğmesine bas. Daha önce uygulama açtıysan yenisini açma: onun yanındaki 'Edit' düğmesine bas.", ["Create new", "ya da", "Edit"], None),
    ("Ad ve açıklama yaz", "Ad alanına istediğin bir ad yaz (aşağıdakini kopyalayabilirsin). Açıklama alanı varsa aynısını yaz.", ["App name", "Description"], "Olay Ani Kesit"),
    ("Redirect URL alanına bunu yapıştır", "Alanın adı 'Redirect URL'. Kopyala'ya bas, Kick'teki kutuya tıkla, Ctrl+V yap. Bir harfi bile değişmemeli.", ["Redirect URL"], REDIRECT),
    ("İzinleri işaretle", "İzin listesi (scopes) görürsen şu üçünü işaretle, başka bir şeye dokunma.", ["user:read", "channel:read", "events:subscribe"], None),
    ("Webhook düğmesini aç", "'Enable Webhooks' yazan bölümdeki düğmeyi aç (On). Açınca altında bir adres kutusu çıkar.", ["Enable Webhooks", "On"], None),
    ("Webhook URL alanına bunu yapıştır", "Bu, chat mesajlarının sana geleceği sabit adres. Bir kez kaydedilir, bir daha değişmez. Kopyala, Kick'teki kutuya Ctrl+V yap.", ["Webhook URL"], "webhook"),
    ("Kaydet", "Sayfanın altındaki kaydetme düğmesine bas. Hata yazarsa kırmızı alanı düzeltip tekrar kaydet.", ["Save", "ya da", "Create"], None),
    ("Client ID ve Client Secret'ı buraya getir", "Kaydedince Kick sana 'Client ID' ve 'Client Secret' gösterir. İkisini sırayla kopyalayıp aşağıdaki kutulara yapıştır, 'Kaydet ve doğrula'ya bas. "
     "Client Secret bir şifredir: kimseye gönderme.", ["Client ID", "Client Secret"], None),
]


def _cip(m):
    if m == "ya da":
        return etiket(m, "kucuk", T.YAZI3)
    l = QLabel(m)
    l.setTextInteractionFlags(Qt.TextSelectableByMouse)
    l.setStyleSheet(f"{T.tip_qss('kucuk')} color:{T.YAZI}; background:{T.YUKSELTILMIS}; border:1px solid {T.CIZGI_GUCLU}; border-radius:6px; padding:2px 8px;")
    return l


class KickDersi(QFrame):
    def __init__(self, ac, webhook="", parent=None):
        """ac(url): tarayıcıda açar."""
        super().__init__(parent)
        self.setObjectName("KickDersi")
        self.setStyleSheet("QFrame#KickDersi { background:transparent; border:none; }")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 8, 0)
        v.setSpacing(0)
        v.addWidget(etiket("Kick'in sayfası İngilizcedir; göreceğin yazılar kutu içinde. Kick düğme adlarını bazen değiştirir, en yakın adı seç.", "kucuk", T.YAZI3, kelime=True))
        self.alanlar = {}
        for i, (baslik, anlat, cipler, deger) in enumerate(DERS, 1):
            s = QFrame()
            s.setObjectName("DersAdim")
            s.setStyleSheet(f"QFrame#DersAdim {{ border:none; border-bottom:1px solid {T.CIZGI}; background:transparent; }}")
            h = QHBoxLayout(s)
            h.setContentsMargins(0, 10, 0, 10)
            h.setSpacing(12)
            n = QLabel(str(i))
            n.setFixedSize(28, 28)
            n.setAlignment(Qt.AlignCenter)
            n.setStyleSheet(f"{T.tip_qss('govde_k')} color:{T.YAZI}; background:{T.SECILI_RGBA}; border:1px solid {T.MARKA}; border-radius:14px;")
            h.addWidget(n, 0, Qt.AlignTop)
            k = QVBoxLayout()
            k.setSpacing(6)
            k.addWidget(etiket(baslik, "govde_k", T.YAZI, kelime=True))
            k.addWidget(etiket(anlat, "govde", T.YAZI2, kelime=True))
            c = QHBoxLayout()
            c.setSpacing(6)
            c.addWidget(etiket("Kick'te:", "kucuk", T.YAZI3))
            for m in cipler:
                c.addWidget(_cip(m))
            c.addStretch(1)
            cw = QWidget()
            cw.setLayout(c)
            c.setContentsMargins(0, 0, 0, 0)
            k.addWidget(cw)
            if deger == "panel":
                b = dugme_kilitle(Dugme("Kick geliştirici sayfasını aç", "birincil", "external-link", 36))
                b.clicked.connect(lambda: ac(KICK_PANEL))
                self.b_panel = b
                k.addWidget(b, 0, Qt.AlignLeft)
            elif deger:
                a = KopyalaAlani("" if deger == "webhook" else deger)
                self.alanlar[deger if deger == "webhook" else baslik] = a
                k.addWidget(a)
            h.addLayout(k, 1)
            v.addWidget(s)
        self.webhook_ata(webhook)

    def webhook_ata(self, url):
        a = self.alanlar["webhook"]
        a.setMetin(url or ADRES_YOK, url or "")
        a.dugme.setEnabled(bool(url))
