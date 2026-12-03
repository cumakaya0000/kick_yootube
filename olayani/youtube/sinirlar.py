# Mantık cumakaya0000/kick (Apache-2.0) YouTube servislerinden uyarlanmıştır; kod yeniden yazılmıştır.
"""Arayüzde gösterilecek sınır/uyarı metinleri (Türkçe, sade)."""
from .kota import GUNLUK_SINIR, GUNLUK_YUKLEME_KABA, THUMBNAIL_GUNLUK

GIZLI_KILIT = ("Google, doğrulanmamış (onaylanmamış) API projelerinden yüklenen videoları GİZLİ (private) olmaya kilitleyebilir. "
               "Yükleme başarılı olsa da video gizli kalabilir; bu durumda videoyu YouTube Studio'dan sen açarsın. "
               "Program hiçbir videoyu kendiliğinden herkese açık yapmaz.")
KOTA = (f"Günlük kota {GUNLUK_SINIR:,} birimdir (Pasifik saatiyle gece yarısı sıfırlanır; Türkiye'de ~10:00-11:00). "
        f"Bir yükleme ~100 birim, kapak (thumbnails.set) 50 birim; günde yaklaşık {GUNLUK_YUKLEME_KABA} yükleme ve "
        f"{THUMBNAIL_GUNLUK} kapak ayarı güvenli sınırdır. Panel okumaları 1 birimdir.").replace(",", ".")
TOKEN_7_GUN = ("Google projesi 'Test' modundaysa bağlantı 7 günde düşer; 'Yeniden bağlan' demen gerekir. "
               "Bağlantı düşünce yüklemeler bekler, hiçbir şey kaybolmaz.")
ANALYTICS_GECIKME = ("YouTube Analytics verisi 1-2 gün gecikmeli gelir. Bu yüzden 48 saatlik performans için saatte bir "
                     "kendi izlenme anlık görüntülerimiz alınır; Analytics varsa onunla birlikte gösterilir.")
OTOMATIK_YOK = ("Hiçbir video kendiliğinden yüklenmez: yalnız sen 'Yükle' dersen ya da kendin bir saat verirsen yüklenir. "
                "Saat YouTube'a gönderilmez, bu bilgisayarda bekler; bilgisayar o saatte kapalıysa yükleme açılışta senin onayınla başlar. "
                "Program YouTube'dan hiçbir şey silmez.")
GIZLILIK_UYARI = "Varsayılan GİZLİ'dir. 'Liste dışı' ya da 'Herkese açık'ı yalnız sen seçersen kullanılır."


def metinler():
    return {"gizli_kilit": GIZLI_KILIT, "kota": KOTA, "token_7_gun": TOKEN_7_GUN, "analytics_gecikme": ANALYTICS_GECIKME,
            "otomatik_yok": OTOMATIK_YOK, "gizlilik_uyari": GIZLILIK_UYARI}
