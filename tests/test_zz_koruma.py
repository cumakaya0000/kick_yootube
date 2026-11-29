"""Koruma: testler gerçek proje köküne yazmamış olmalı. Dinleyici çalışırken data/ ve output/ zaten değişir, bu yüzden
mtime/hash yerine (1) config.yaml özeti, (2) test adlarını (tst*) taşıyan dosya/dizin ve etiket kaydı olmaması denetlenir."""
import hashlib
from pathlib import Path

GERCEK = Path(__file__).resolve().parent.parent


def test_gercek_proje_degismedi(gercek_baslangic):
    cfg = GERCEK / "config.yaml"
    assert hashlib.sha256(cfg.read_bytes()).hexdigest() == gercek_baslangic["config"], "config.yaml değişmiş!"
    for kok in (GERCEK / "data", GERCEK / "output", GERCEK / "logs"):
        if kok.exists():
            kirli = [p for p in kok.rglob("*") if p.name.lower().startswith("tst") or "_tstyay_" in p.name or "tstyay" in p.parent.name]
            assert kirli == [], f"testten kalan dosya: {kirli[:3]}"
    et = GERCEK / "data" / "etiketler.jsonl"
    if et.exists():
        assert "tstyay" not in et.read_text(encoding="utf-8")
    durum = GERCEK / "data" / "durum"
    for ad in ("olay_akisi.jsonl", "yayinlar.jsonl"):
        if (durum / ad).exists():
            assert "tstyay" not in (durum / ad).read_text(encoding="utf-8")
    assert not list(GERCEK.glob("config.yaml.tmp"))


def test_onizleme_gercek_data_ve_output_degismedi(gercek_baslangic):
    """Önizleme testleri (sahte mod dahil) gerçek data/ ve output/ altında dosya oluşturmadı/değiştirmedi:
    onbellek, onizleme_kullanim.json, an_isaretleri.jsonl tam (liste+mtime+boyut); chat_logs, klip_linkleri, output'ta test adlı dosya yok."""
    import koruma_yardim
    simdi = koruma_yardim.onizleme_ozeti(GERCEK)
    once = gercek_baslangic["onizleme"]
    assert simdi["kesin"] == once["kesin"], "gerçek data/ altında önizleme dosyası değişmiş!"
    assert simdi["tst"] == once["tst"] == {a: [] for a in koruma_yardim.IZLENEN}, "testten kalan dosya var"


def test_sahte_mod_gercek_koke_yazmaz(kok):
    """Sahte modu çalıştır: önce/sonra gerçek proje özeti aynı kalmalı (yazılanlar yalnız geçici kökte)."""
    import importlib
    import time
    import koruma_yardim
    once = koruma_yardim.onizleme_ozeti(GERCEK)
    sv = kok.sv
    oz = importlib.import_module("olayani.onizleme")
    try:
        sv.onizleme_baslat(sahte=True)
        sv.onizleme_detay_acik("tstyay")
        t = time.time()
        while time.time() - t < 3 and not sv.kart_kare("tstyay")["yol"]:
            time.sleep(0.1)
        sv.onizleme_chat_al("tstyay")
        sv.onizleme_adresi("tstyay")
        sv.onizleme_ayar_kaydet(kart_sikligi_sn=10)
        oz._y.sayac.ekle("kart", 1000)
        oz._y.sayac.bitir()
        gercek_kare = sv.kart_kare("tstyay")["yol"]
        assert gercek_kare.startswith(str(kok.root)) and str(oz.KULLANIM_DOSYASI).startswith(str(kok.root))
        assert oz.KULLANIM_DOSYASI.exists()
    finally:
        sv.onizleme_durdur()
    assert not (GERCEK / "config.yaml.tmp").exists()
    sonra = koruma_yardim.onizleme_ozeti(GERCEK)
    assert sonra["kesin"] == once["kesin"] and sonra["tst"] == once["tst"]
    assert hashlib.sha256((GERCEK / "config.yaml").read_bytes()).hexdigest() != ""


def test_servis_testleri_gercek_loglara_satir_eklemedi(gercek_baslangic):
    """logs/kesit.log'a 'kesit motoru başladı', logs/onizleme.log'a 'sahte=False' satırı eklenmedi (önce/sonra sayı)."""
    import koruma_yardim
    assert koruma_yardim.log_sayilari(GERCEK) == gercek_baslangic["loglar"]
