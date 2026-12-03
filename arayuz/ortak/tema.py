"""Tasarım tokenları (tek kaynak) ve QSS üretici. docs/tasarim.md §1.
Ekran kodunda ham hex yazılmaz; her renk/ölçü buradan gelir."""
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication

# ---- yüzeyler
ZEMIN = "#0B0E11"; YAN = "#10151A"; KART = "#161C22"; YUKSELTILMIS = "#1B232B"; HOVER = "#212A33"
SECILI = "#E8264F1F"          # QSS/QColor için #AARRGGBB değil: kullanırken renk_a() kullan
CIZGI = "#2A343E"; CIZGI_GUCLU = "#3A4652"; PERDE = "#000000A0"
# ---- yazı
YAZI = "#F2F5F7"; YAZI2 = "#9AA7B2"; YAZI3 = "#667380"; YAZI_TERS = "#0B0E11"
# ---- marka
MARKA = "#E8264F"; MARKA_DUGME = "#D92048"; MARKA_HOVER = "#EF3F65"; MARKA_BASILI = "#B91A3C"
MARKA_YAZI = "#FF6B8A"; SARI = "#FFD166"
# ---- durum
CANLI = "#53FC18"; KAPALI = "#667380"; BILGI = "#4DA3FF"; UYARI = "#FF9F43"
HATA_ZEMIN = "#3A0F1C"; HATA_CERCEVE = "#FF7A90"; HATA_YAZI = "#FFB3C0"; HATA_BANT = "#47101F"
NICKRENK_VARSAYILAN = "#9AA7B2"

def renk_a(hex6, alfa):
    """'#RRGGBB' + 0..1 alfa -> QColor."""
    c = QColor(hex6); c.setAlphaF(alfa); return c

def rgba(hex6, alfa):
    """QSS için 'rgba(r,g,b,a)' metni."""
    c = QColor(hex6); return f"rgba({c.red()},{c.green()},{c.blue()},{int(alfa*255)})"

SECILI_RGBA = rgba(MARKA, .12); MARKA_SOLUK = rgba(MARKA, .13); SARI_SOLUK = rgba(SARI, .13)
CANLI_SOLUK = rgba(CANLI, .09); BILGI_SOLUK = rgba(BILGI, .09); UYARI_SOLUK = rgba(UYARI, .09)
UYARI_CERCEVE = rgba(UYARI, .4); PERDE_RGBA = "rgba(0,0,0,160)"

# ---- ızgara
S1, S2, S3, S4, S5, S6, S7 = 4, 8, 12, 16, 24, 32, 48
R_GIRIS, R_DUGME, R_KART, R_DIYALOG, R_ROZET, R_KUCUK = 8, 10, 12, 16, 999, 6
MENU_GENISLIK = 232; UST_YUKSEKLIK = 56; ICERIK_EN_COK = 1800
# ---- hareket (ms)
HAREKET_HIZLI, HAREKET_NORMAL, HAREKET_YAVAS = 120, 180, 280

# ---- yazı tipleri
SANS = "Inter"; MONO = "JetBrains Mono"; EMOJI = "Noto Color Emoji"
_sans_gercek = "Noto Sans"; _mono_gercek = "Noto Sans Mono"

def font_kur(app=None):
    """Aile adlarını sistemden çözer (Inter -> Noto Sans, JetBrains Mono -> Noto Sans Mono)."""
    global SANS, MONO
    aileler = set(QFontDatabase.families())
    if not {"Inter", "Noto Sans"} & aileler:          # Windows / Noto'suz Linux: programla gelen yazı tipi (her bilgisayarda aynı görünüm)
        from pathlib import Path
        for y in sorted((Path(__file__).resolve().parents[2] / "olayani" / "uretim" / "fontlar").glob("*.ttf")):
            QFontDatabase.addApplicationFont(str(y))
        aileler = set(QFontDatabase.families())
    SANS = next((a for a in ("Inter", "Noto Sans", "DejaVu Sans") if a in aileler), QFont().family())
    MONO = next((a for a in ("JetBrains Mono", "Noto Sans Mono", "DejaVu Sans Mono") if a in aileler), "monospace")
    if app is not None:
        f = QFont(SANS); f.setPixelSize(14); app.setFont(f)

def font(boyut=14, agirlik=400, mono=False, tnum=True):
    f = QFont(MONO if mono else SANS); f.setPixelSize(boyut); f.setWeight(QFont.Weight(agirlik))
    if tnum and not mono: f.setFeature(QFont.Tag("tnum"), 1)
    return f

# tipografi ölçeği: ad -> (px, ağırlık, mono, harf aralığı)
TIP = {"sayi_xl": (32, 700, False), "sayi_l": (24, 700, False), "baslik1": (22, 700, False), "baslik2": (16, 600, False),
       "govde": (14, 400, False), "govde_k": (14, 600, False), "kucuk": (12, 400, False), "mikro": (11, 600, False),
       "mono": (13, 400, True), "chat": (14, 400, False)}

def tip(ad):
    px, w, mono = TIP[ad]; f = font(px, w, mono)
    if ad == "mikro": f.setLetterSpacing(QFont.PercentageSpacing, 108)
    return f

def tip_qss(ad):
    px, w, mono = TIP[ad]
    return f"font-family:'{MONO if mono else SANS}'; font-size:{px}px; font-weight:{w};"

# ---- nick rengi (>=4,5:1)
def nick_rengi(hex_):
    c = QColor(hex_) if hex_ and QColor(hex_).isValid() else QColor(NICKRENK_VARSAYILAN)
    h, s, l, _ = c.getHslF()
    if l < 0.62: c.setHslF(max(h, 0), s, 0.62)
    return c

# ---- ölçek (Ctrl +/-)
_olcek = 1.0
def olcek(): return _olcek
def olcek_ata(x): 
    global _olcek; _olcek = max(0.9, min(1.3, x))

def _spin_oklari():
    """SpinBox okları için küçük PNG'ler (önbellek klasörüne); alınamazsa boş → Qt varsayılanı."""
    try:
        import os, tempfile
        from arayuz.ortak.ikon import piksel
        kok = os.path.join(tempfile.gettempdir(), f"olayani_spin_{os.getuid() if hasattr(os, 'getuid') else 0}")
        os.makedirs(kok, exist_ok=True)
        yollar = []
        for ad in ("chevron-up", "chevron-down"):
            y = os.path.join(kok, f"{ad}_{YAZI2.lstrip('#')}.png")
            if not os.path.isfile(y):
                piksel(ad, 12, YAZI2).save(y, "PNG")
            yollar.append(y.replace("\\", "/"))
        return (f"QSpinBox::up-button, QSpinBox::down-button {{ subcontrol-origin:border; width:22px; border:none; background:transparent; }}\n"
                f"QSpinBox::up-button {{ subcontrol-position:top right; border-left:1px solid {CIZGI_GUCLU}; border-top-right-radius:{R_GIRIS}px; }}\n"
                f"QSpinBox::down-button {{ subcontrol-position:bottom right; border-left:1px solid {CIZGI_GUCLU}; border-bottom-right-radius:{R_GIRIS}px; }}\n"
                f"QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background:{HOVER}; }}\n"
                f"QSpinBox::up-arrow {{ image:url({yollar[0]}); width:12px; height:12px; }}\n"
                f"QSpinBox::down-arrow {{ image:url({yollar[1]}); width:12px; height:12px; }}\n"
                f"QSpinBox {{ padding:0 26px 0 10px; }}\nQSpinBox:focus {{ padding:0 25px 0 9px; }}\n")
    except Exception:
        return ""


def qss():
    return _qss_govde() + _spin_oklari()


def _qss_govde():
    sans = SANS
    return f"""
* {{ outline: none; }}
QWidget {{ color:{YAZI}; font-family:'{sans}'; font-size:14px; }}
QMainWindow, QWidget#Zemin {{ background:{ZEMIN}; }}
QWidget#Yan {{ background:{YAN}; }}
QLabel {{ background:transparent; }}
QToolTip {{ background:{YUKSELTILMIS}; color:{YAZI}; border:1px solid {CIZGI_GUCLU}; padding:6px 8px; font-size:12px; }}

QScrollArea, QAbstractScrollArea {{ background:transparent; border:none; }}
QScrollArea > QWidget > QWidget {{ background:transparent; }}
QScrollBar:vertical {{ background:transparent; width:10px; margin:2px 2px 2px 2px; }}
QScrollBar::handle:vertical {{ background:{CIZGI}; border-radius:3px; min-height:32px; }}
QScrollBar::handle:vertical:hover {{ background:{CIZGI_GUCLU}; }}
QScrollBar::handle:vertical:pressed {{ background:{YAZI3}; }}
QScrollBar:horizontal {{ background:transparent; height:10px; margin:2px; }}
QScrollBar::handle:horizontal {{ background:{CIZGI}; border-radius:3px; min-width:32px; }}
QScrollBar::handle:horizontal:hover {{ background:{CIZGI_GUCLU}; }}
QScrollBar::handle:horizontal:pressed {{ background:{YAZI3}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; background:none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background:none; }}

QFrame#Kart {{ background:{KART}; border:1px solid {CIZGI}; border-radius:{R_KART}px; }}
QFrame#Kart[tiklanabilir="true"]:hover {{ background:{HOVER}; }}
QFrame#Kart[canli="true"] {{ border:1px solid {rgba(CANLI,.6)}; }}
QFrame#Kutu {{ background:{YUKSELTILMIS}; border:none; border-radius:{R_GIRIS}px; }}
QFrame#Ayirac {{ background:{CIZGI}; border:none; }}

QPushButton {{ border-radius:{R_DUGME}px; padding:0 16px; font-weight:600; background:transparent;
   border:1px solid {CIZGI_GUCLU}; color:{YAZI}; min-height:36px; }}
QPushButton:hover {{ background:{HOVER}; border-color:{YAZI3}; }}
QPushButton:pressed {{ background:{KART}; }}
QPushButton:disabled {{ color:{YAZI3}; border-color:{CIZGI}; }}
QPushButton[tur="birincil"] {{ background:{MARKA_DUGME}; border:1px solid {MARKA_DUGME}; color:#fff; }}
QPushButton[tur="birincil"]:hover {{ background:{MARKA_HOVER}; border-color:{MARKA_HOVER}; }}
QPushButton[tur="birincil"]:pressed {{ background:{MARKA_BASILI}; border-color:{MARKA_BASILI}; }}
QPushButton[tur="birincil"]:disabled {{ background:{YUKSELTILMIS}; border:1px solid {CIZGI}; color:{YAZI3}; }}
QPushButton[tur="ikincil"]:hover {{ border-color:{MARKA}; background:transparent; }}
QPushButton[tur="hayalet"] {{ border:1px solid transparent; }}
QPushButton[tur="hayalet"]:hover {{ background:{HOVER}; border-color:transparent; }}
QPushButton[tur="tehlike"] {{ border:1px solid {HATA_CERCEVE}; color:{HATA_CERCEVE}; }}
QPushButton[tur="tehlike"]:hover {{ background:{HATA_ZEMIN}; border-color:{HATA_CERCEVE}; }}
QPushButton[boyut="40"] {{ min-height:38px; }}
QPushButton[boyut="48"] {{ min-height:46px; font-size:15px; }}
QPushButton[boyut="36"] {{ min-height:34px; }}   /* kenarlık 2 px: toplam = setFixedHeight; yoksa alt kenar kesilir */
QPushButton[ikonlu="true"] {{ padding:0; min-width:36px; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{ background:{YUKSELTILMIS}; border:1px solid {CIZGI_GUCLU};
   border-radius:{R_GIRIS}px; padding:0 12px; min-height:38px; selection-background-color:{MARKA_DUGME}; }}
QLineEdit:hover, QSpinBox:hover, QComboBox:hover {{ border-color:{YAZI3}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border:2px solid {SARI}; padding:0 11px; }}
QComboBox::drop-down {{ border:none; width:28px; }}
QComboBox QAbstractItemView {{ background:{YUKSELTILMIS}; border:1px solid {CIZGI_GUCLU}; selection-background-color:{HOVER}; outline:none; padding:4px; }}
QMenu {{ background:{YUKSELTILMIS}; border:1px solid {CIZGI_GUCLU}; border-radius:{R_GIRIS}px; padding:6px; }}
QMenu::item {{ padding:8px 16px; border-radius:6px; }}
QMenu::item:selected {{ background:{HOVER}; }}
QMenu::separator {{ height:1px; background:{CIZGI}; margin:6px 4px; }}
QListView {{ background:transparent; border:none; outline:none; }}
QToolTip {{ border-radius:6px; }}
"""
