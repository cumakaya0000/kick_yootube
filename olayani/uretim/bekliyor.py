"""kesit_bekliyor.txt: kullanıcının Kick'te klip alması için yönerge."""
from datetime import datetime

from ..tespit import kick_saati, sure_yaz


def _vod(sn):
    return sure_yaz(max(0, sn)) if sn is not None else "bilinmiyor"


def yaz(klasor, meta, once, sonra):
    slug = meta["yayinci"]
    an = datetime.fromisoformat(meta["kick_saati"])
    vod = meta.get("vod_sn")
    kisa = f"{_vod(vod - once if vod is not None else None)} → {_vod(vod + sonra if vod is not None else None)}"
    genis = f"{_vod(vod - 60 if vod is not None else None)} → {_vod(vod + 30 if vod is not None else None)}"
    s = [
        f"KESİT BEKLİYOR — olay #{meta.get('sira_no', 0):03d}",
        "",
        f"Yayıncı        : {slug}",
        f"Olay saati     : {an.strftime('%Y-%m-%d %H:%M:%S')} (Kick saati, Türkiye)",
        f"Güç puanı      : {meta.get('guc_puani')}x (chat hızı normalin bu kadar katına çıktı)",
        f"Yayın başlangıcı: {meta.get('yayin_baslangic') or 'bilinmiyor'}",
        f"VOD'daki zaman : {_vod(vod)} (yayın başlangıcına göre; olay anı)"
        + ("" if vod is not None else " — yayın bilgisi kaydedilmemiş, Kick'te saate göre bul"),
        "",
        "ÖNERİLEN KESİT ARALIĞI",
        f"  Önerilen (olay -{once} sn → +{sonra} sn) : {kisa}",
        f"  Daha geniş öneri (-60 sn → +30 sn)       : {genis}",
        f"Önerilen kesit başlangıç: {kick_saati(an.timestamp() - once).strftime('%H:%M:%S')} (VOD {_vod(vod - once if vod is not None else None)})",
        f"Önerilen kesit bitiş: {kick_saati(an.timestamp() + sonra).strftime('%H:%M:%S')} (VOD {_vod(vod + sonra if vod is not None else None)})",
        "",
        "KICK LİNKLERİ",
        f"  Yayın canlıysa : https://kick.com/{slug}   (klip al: sağ alttaki makas simgesi)",
        f"  Yayın bittiyse : https://kick.com/{slug}/videos   (kayıtta yukarıdaki VOD zamanına git)",
        "",
        "NE YAPACAKSIN",
        "  1. Kick'te yukarıdaki aralığı klip olarak al (klip süresi en fazla 60 sn; geniş aralık gerekirse iki klip).",
        "  2. Klibi indir ve bu klasöre 'kesit.mp4' adıyla koy — ya da uygulamadaki 'Kesit ekle' düğmesini kullan.",
        "  3. kesit.mp4 gelince tepki.mp4, ses dosyaları ve taslak otomatik hazırlanır.",
        "",
        "Chat raporu hazır: chat_tam.pdf, en_cok_yazilanlar.pdf, yorumlar/*.png",
    ]
    (klasor / "kesit_bekliyor.txt").write_text("\n".join(s) + "\n", encoding="utf-8")
