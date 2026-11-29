"""Faz 2: kayıtlı chat'te sıçramaları bul, listele, olay klasörlerini oluştur.

Kullanım:
  .venv/bin/python tespit.py                 # bütün yayıncılar, bütün kayıtlar
  .venv/bin/python tespit.py rraenee         # tek yayıncı
  .venv/bin/python tespit.py --klasor-yok    # sadece listele, klasör/meta.json yazma
Eşikler: config.yaml → tespit. Liste ayrıca output/<tarih>/liste.txt'ye yazılır.
"""
import argparse
from collections import defaultdict

from olayani.kick_api import KOK, ayar_oku
from olayani.olaylar import CIKTI, etiket_bul, etiketleri_oku, meta_yaz, numara_ver, silindi_mi
from olayani.tespit import ayarlar, kick_saati, sure_yaz, tespit_et


def satirlar(no, c, etiket):
    vod = sure_yaz(c["vod_sn"]) if c["vod_sn"] is not None else "bilinmiyor (yayın başlangıcı kayıtlı değil)"
    tur = "" if c["tur"] == "hiz" else "  [SADECE KLİP LİNKİ SİNYALİ]"
    normal = f"{c['normal']:.2f}" if c.get("normal") else "?"
    y = [f"#{f'{no:03d}' if no else '---'}  {c['yayinci']}  {kick_saati(c['an']).strftime('%Y-%m-%d %H:%M:%S')}  "
         f"güç {c['guc']:.1f}x  (normal {normal} msj/sn → tepe {c['tepe_hiz']:.1f} msj/sn){tur}",
         f"      VOD: {vod}   klip linki: {c['klip_sayisi']}   pencere mesajı: {c['pencere_mesaj']}",
         "      en çok yazılanlar:"]
    for m, n in c["en_cok"]:
        y.append(f"        {n:>4}×  {m}")
    y.append(f"      etiket: {etiket['etiket'].upper() + (' — ' + etiket['sebep'] if etiket['sebep'] else '') if etiket else '— (yok)'}")
    return y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("yayincilar", nargs="*")
    ap.add_argument("--klasor-yok", action="store_true")
    a = ap.parse_args()
    ayar = ayarlar()
    sluglar = a.yayincilar or sorted({*ayar_oku()["yayincilar"],
                                      *(p.name for p in (KOK / "data" / "chat_logs").glob("*") if p.is_dir())})
    adaylar = [c for s in sluglar for c in tespit_et(s.lower(), ayar)]
    adaylar.sort(key=lambda c: c["an"])
    etiketler = etiketleri_oku()
    gunluk = defaultdict(list)
    for c in adaylar:
        if silindi_mi(c, ayar["sogume_sn"]):
            continue
        et = etiket_bul(c, ayar["sogume_sn"], etiketler)
        if a.klasor_yok:
            gun, no = kick_saati(c["an"]).strftime("%Y-%m-%d"), 0
        else:
            gun, no, klasor = numara_ver(c, ayar["sogume_sn"])
            meta_yaz(klasor, gun, no, c, et)
        gunluk[gun].append((no, c, et))
    if not adaylar:
        print("Sıçrama bulunamadı.")
    for gun, liste in gunluk.items():
        metin = [f"=== {gun} — {len(liste)} sıçrama (eşik: normalin {ayar['esik_kat']}x'i, "
                 f"en az {ayar['min_mesaj']} mesaj/{ayar['pencere_sn']} sn) ==="]
        for no, c, et in sorted(liste, key=lambda x: x[0]):
            metin += satirlar(no, c, et) + [""]
        print("\n".join(metin))
        if not a.klasor_yok:
            (CIKTI / gun / "liste.txt").write_text("\n".join(metin) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
