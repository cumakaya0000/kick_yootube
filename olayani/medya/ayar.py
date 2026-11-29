"""Medya ayarları: yerleşim ve kalite değerleri tek yerde (docs/tasarim.md v2 ölçü verirse burayı güncelle)."""
import copy

AYAR = {
    "tepki": {
        "sure_sn": 1.5,          # tepki.mp4 uzunluğu (1-2 sn)
        "adim_sn": 0.1,          # enerji çözünürlüğü
        "onceki_sn": 3.0,        # sıçrama için karşılaştırılan önceki süre
        "sicrama_agirlik": 0.8,  # artış (dB) puana bu katsayıyla eklenir
        "onset_pay_sn": 0.25,    # tepki, ses artışından biraz önce başlasın
        "crf": 17, "preset": "veryfast",
    },
    "ses_kurgu": {"ornekleme": 48000, "codec": "pcm_s16le"},
    "taslak": {
        "genislik": 1080, "yukseklik": 1920,
        "crf": 17, "preset": "medium", "ses_bit_hizi": "192k",
        "olay_hedef_sn": 18.0,     # ana bölüm hedef süresi (kısaysa tamamı)
        "tepki_sure_sn": 1.5,      # açılış tepkisi
        "gecis_sn": 0.15,          # bölümler arası çapraz geçiş (video+ses)
        "yorum_ilk_sn": 0.4,       # son bölümde ilk yorum gecikmesi
        "yorum_aralik_sn": 0.6,    # yorumlar arası süre
        "yorum_giris_sn": 0.25,    # kayma + solma süresi
        "yorum_kayma_px": 45,      # yukarıdan kayma mesafesi
        "son_ek_sn": 1.2,          # son yorumdan sonra kalan süre
        "yorum_en_cok": 8,
        # Yatay kaynak yerleşimi (piksel, 1080x1920 tuvalde)
        "yatay_video_ust": 230,    # ön plan videonun üst kenarı
        "yatay_yorum_ust": 900,    # yorum alanı üst
        "yatay_yorum_alt": 1650,   # yorum alanı alt (Shorts alt arayüzü için pay)
        # Dikey kaynak: yorumlar videonun üzerinde bu alana
        "dikey_yorum_ust": 980,
        "dikey_yorum_alt": 1600,
        "yorum_maks_genislik": 960,
        "yorum_aralik_px": 12,
        "arka_plan_parlaklik": -0.30,
        "arka_plan_bulaniklik": 7,
    },
    "uyum_tolerans_sn": 6.0,
}


def ayar_al(ek=None):
    a = copy.deepcopy(AYAR)
    for k, v in (ek or {}).items():
        if isinstance(v, dict) and k in a:
            a[k].update(v)
        else:
            a[k] = v
    return a
