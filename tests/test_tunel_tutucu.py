"""olayani.tunel_servisi (tünel tutucu) sahte sağlayıcıyla + olayani.kilit. Gerçek cloudflared/ağ/süreç YOK."""
import importlib
import json
import os
import subprocess
import sys
import time

PROJE = __import__('pathlib').Path(__file__).resolve().parents[1]

import pytest

BASE = "https://sahte-adres-1.example"


@pytest.fixture
def tt(kok, monkeypatch):
    from types import SimpleNamespace
    ts = importlib.import_module("olayani.tunel_servisi")
    cfg = kok.root / "config.yaml"
    cfg.write_text(cfg.read_text(encoding="utf-8") + "\ntunel:\n  saglayici: sahte\n  saglik_sn: 0\n  hata_esigi: 2\n", encoding="utf-8")

    class Sahte(ts.Saglayici):
        ad = "sahte"
        ornek = None

        def __init__(self, port=None):
            Sahte.ornek = self
            self.adresler = [(BASE, False)]
            self.ac_sayisi = self.kapat_sayisi = 0
            self.canli = False
            self.saglik_sirasi = []
            self.ac_hatasi = None
            self.kesilen = 0
            self.proxy_ok = True
            self.t = None

        def ac(self):
            self.ac_sayisi += 1
            if self.ac_hatasi:
                raise RuntimeError(self.ac_hatasi)
            self.canli = True
            return self.adresler[min(self.ac_sayisi, len(self.adresler)) - 1]

        def kapat(self):
            self.kapat_sayisi += 1
            self.canli = False

        def calisiyor_mu(self):
            return self.canli

        def saglik(self):
            s = self.saglik_sirasi.pop(0) if self.saglik_sirasi else "alici_var"
            if not self.saglik_sirasi and self.t:
                self.t.dur = True
            return s

        def kesilen_istekler(self):
            k, self.kesilen = self.kesilen, 0
            return k

        def proxy_calisiyor_mu(self):
            return self.proxy_ok

    monkeypatch.setitem(ts.SAGLAYICILAR, "sahte", Sahte)

    def yeni():
        t = ts.Tutucu()
        t.uyku = lambda sn: None
        t.saglayici.t = t
        return t
    return SimpleNamespace(ts=ts, yeni=yeni, Sahte=Sahte, root=kok.root, dr=kok.dr)


def _durum(tt):
    return json.loads(tt.ts.DURUM_DOSYASI.read_text(encoding="utf-8"))


def test_ac_durum_dosyasi_semasi(tt):
    t = tt.yeni()
    assert t.saglayici.ad == "sahte"                        # config'ten seçildi
    assert t.ac() is True
    d = _durum(tt)
    assert d["sema"] == 1 and d["durum"] == "calisiyor" and d["acik"] is True
    assert d["webhook_url"] == BASE + "/kick/webhook" and d["adres"] == BASE
    assert d["saglayici"] == "sahte" and d["pid"] == os.getpid() and d["yeniden_acma_sayisi"] == 0
    assert d["eski_adres"] is None and d["adres_degisti_zamani"] is None and d["acilis_zamani"]
    assert (tt.root / "logs" / "webhook_adresi.txt").read_text().strip() == BASE + "/kick/webhook"
    assert not list(tt.ts.DURUM_DOSYASI.parent.glob("*.tmp"))   # atomik: geçici dosya kalmaz


def test_adres_degisince_eski_adres_ve_zaman(tt):
    t = tt.yeni()
    t.ac()
    t.saglayici.adresler = [(BASE, False), ("https://yeni-adres.example", True)]
    t.ac(yeniden=True)
    d = _durum(tt)
    assert d["eski_adres"] == BASE + "/kick/webhook" and d["adres_degisti_zamani"]
    assert d["webhook_url"] == "https://yeni-adres.example/kick/webhook" and d["yeniden_acma_sayisi"] == 1


def test_ayni_adres_degisti_sayilmaz_ve_yeniden_baslatmada_korunur(tt):
    t = tt.yeni()
    t.ac()
    t.d["adres_degisti_zamani"], t.d["eski_adres"] = 123.0, "https://x/kick/webhook"
    t.yaz()
    t2 = tt.yeni()                                           # yeni tutucu süreci: önceki durumu devralır
    t2.saglayici.adresler = [(BASE, False)]
    t2.ac()
    d = _durum(tt)
    assert d["adres_degisti_zamani"] == 123.0 and d["eski_adres"] == "https://x/kick/webhook"


def test_ac_hatasi_durumu_hata_yapar(tt):
    t = tt.yeni()
    t.saglayici.ac_hatasi = "cloudflared yok"
    assert t.ac() is False
    d = _durum(tt)
    assert d["durum"] == "hata" and "cloudflared yok" in d["hata_mesaji"] and d["acik"] is False


def test_saglik_basarisiz_iki_kez_yeniden_acar(tt):
    t = tt.yeni()
    t.ac()
    t.saglayici.saglik_sirasi = ["bozuk", "bozuk", "alici_var"]
    t.dongu()
    assert t.saglayici.ac_sayisi == 2 and t.d["yeniden_acma_sayisi"] == 1


def test_tek_basarisiz_saglik_yeniden_acmaz(tt):
    t = tt.yeni()
    t.ac()
    t.saglayici.saglik_sirasi = ["bozuk", "alici_var", "bozuk", "alici_var"]   # hata sayacı sağlıklıda sıfırlanır
    t.dongu()
    assert t.saglayici.ac_sayisi == 1 and t.d["yeniden_acma_sayisi"] == 0


def test_502_tunel_var_saglikli_sayilir(tt):
    t = tt.yeni()
    t.ac()
    t.saglayici.saglik_sirasi = ["tunel_var"] * 4
    t.dongu()
    assert t.saglayici.ac_sayisi == 1
    assert t.d["son_saglik"]["basarili"] is True and t.d["alici_hazir"] is False


def test_alici_var_alici_hazir(tt):
    t = tt.yeni()
    t.ac()
    t.saglayici.saglik_sirasi = ["alici_var"]
    t.dongu()
    assert t.d["alici_hazir"] is True and t.d["son_saglik"]["basarili"] is True


def test_bozuk_saglik_kaydedilir(tt):
    t = tt.yeni()
    t.ac()
    t.saglayici.saglik_sirasi = ["bozuk"]
    t.dongu()
    assert t.d["son_saglik"]["basarili"] is False


def test_surec_olmus_yeniden_acilir(tt):
    t = tt.yeni()
    t.ac()
    t.saglayici.canli = False                                # cloudflared öldü
    t.saglayici.saglik_sirasi = ["alici_var"]
    t.dongu()
    assert t.saglayici.ac_sayisi == 2


def test_proxy_yoksa_yeniden_acilmaz_ama_mesaj_var(tt):
    t = tt.yeni()
    t.ac()
    t.saglayici.proxy_ok = False
    t.saglayici.saglik_sirasi = ["bozuk", "bozuk", "alici_var"]
    t.dongu()
    assert t.saglayici.ac_sayisi == 1 and "proxy" in (t.d["hata_mesaji"] or "").lower()


def test_sigusr1_istegi_yeniden_acar(tt):
    t = tt.yeni()
    t.ac()
    t.yenile = True                                          # SIGUSR1 işleyicisinin yaptığı
    t.saglayici.saglik_sirasi = ["alici_var"]
    t.dongu()
    assert t.saglayici.ac_sayisi == 2 and t.yenile is False


def test_kayip_sayaci_gunluk_ve_toplam(tt):
    t = tt.yeni()
    t.saglayici.kesilen = 3
    t.kayip_say()
    assert t.d["kayip_toplam"] == 3 and sum(t.d["kayip_gunluk"].values()) == 3
    t.d["kayip_gunluk"].update({"2025-01-01": 1, "2025-01-02": 1, "2025-01-03": 1, "2025-01-04": 1})
    t.saglayici.kesilen = 1
    t.kayip_say()
    assert len(t.d["kayip_gunluk"]) <= 3 and t.d["kayip_toplam"] == 4


def test_kapat_saglayiciyi_kapatir_ve_durum_kapali(tt):
    t = tt.yeni()
    t.ac()
    t.kapat()
    assert t.saglayici.kapat_sayisi == 1 and t.saglayici.calisiyor_mu() is False
    d = _durum(tt)
    assert d["durum"] == "kapali" and d["acik"] is False


def test_calis_dur_denince_cikar(tt):
    t = tt.yeni()
    t.saglayici.saglik_sirasi = ["alici_var"]               # sonra dur=True olur
    t.calis()
    assert t.saglayici.ac_sayisi == 1


def test_yazma_hatasi_istisna_firlatmaz(tt, monkeypatch):
    t = tt.yeni()
    monkeypatch.setattr(tt.ts.dr, "atomik_yaz", lambda *a, **k: (_ for _ in ()).throw(OSError("disk dolu")))
    t.yaz()


def test_bilinmeyen_saglayici_varsayilana_duser(tt):
    assert tt.ts.SAGLAYICILAR["trycloudflare"] is tt.ts.CloudflareGecici


def test_ikinci_tutucu_reddedilir(tt, monkeypatch):
    k = tt.ts.Kilit(tt.ts.KILIT_DOSYASI)
    assert k.al()
    olustu = []
    monkeypatch.setattr(tt.ts, "Tutucu", lambda: olustu.append(1))
    with pytest.raises(SystemExit) as e:
        tt.ts.main()
    assert e.value.code == 0 and olustu == []                 # tutucu hiç oluşmadı
    assert tt.ts.tutuluyor(tt.ts.KILIT_DOSYASI)
    k.birak()
    assert not tt.ts.tutuluyor(tt.ts.KILIT_DOSYASI)


def test_dis_yonetim_tutucu_yokken(tt):
    assert tt.ts.tutucu_pid() is None
    assert tt.ts.durum_oku() is None
    assert tt.ts.tutucu_durdur(1) is True
    assert tt.ts.tutucu_yeniden_ac() is False
    assert tt.ts.hazir_bekle(0) is None


def test_durum_oku_bozuk_dosya(tt):
    tt.ts.DURUM_DOSYASI.parent.mkdir(parents=True, exist_ok=True)
    tt.ts.DURUM_DOSYASI.write_text("[1]")
    assert tt.ts.durum_oku() is None
    tt.ts.DURUM_DOSYASI.write_text("{bozuk")
    assert tt.ts.durum_oku() is None


def test_kilit_tutuluyor_ama_tunel_servisi_degilse_pid_none(tt):
    k = tt.ts.Kilit(tt.ts.KILIT_DOSYASI)
    assert k.al() and tt.ts.tutucu_pid() is None             # bu süreç tunel_servisi değil → doğrulama reddeder
    k.birak()


def test_cloudflare_tunel_kapat_alt_surecleri_oldurur(kok):
    """Tunel.kapat: kendi başlattığı bütün alt süreçler ölür (gerçek cloudflared yerine 'sleep')."""
    t = importlib.import_module("olayani.tunel").Tunel(8787)
    ps = [subprocess.Popen(["sleep", "300"]) for _ in range(2)]
    t.surecler = list(ps)
    assert t.calisiyor_mu()
    t.kapat()
    assert all(p.poll() is not None for p in ps) and t.surecler == [] and not t.calisiyor_mu()


# ---------------------------------------------------------------- kilit.py
def test_kilit_ikinci_alamaz_birakinca_alir(kok, tmp_path):
    kl = importlib.import_module("olayani.kilit")
    yol = tmp_path / "x" / "a.kilit"
    a, b = kl.Kilit(yol), kl.Kilit(yol)
    assert a.al() and not b.al()
    assert kl.tutuluyor(yol) and kl.tutan_pid(yol) == os.getpid()
    a.birak()
    assert not kl.tutuluyor(yol) and b.al()
    b.birak()


def test_kilit_olu_pid_dosyasi_temizlenir(kok, tmp_path):
    kl = importlib.import_module("olayani.kilit")
    yol = tmp_path / "olu.kilit"
    yol.write_text("999999")                                   # ölü süreçten kalan dosya: flock tutulmuyor
    assert not kl.tutuluyor(yol)
    k = kl.Kilit(yol)
    assert k.al() and kl.tutan_pid(yol) == os.getpid()
    k.birak()


def test_kilit_baska_surec_tutarken_reddeder_oluince_alir(kok, tmp_path):
    kl = importlib.import_module("olayani.kilit")
    yol = tmp_path / "s.kilit"
    kod = (f"import sys;sys.path.insert(0,{str(PROJE)!r})\nimport time\nfrom olayani import sistem\nf=open(sys.argv[1],'a+');sistem.dosya_kilitle(f);print('hazir',flush=True);time.sleep(60)")
    p = subprocess.Popen([sys.executable, "-I", "-c", kod, str(yol)], stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "hazir"
        assert kl.tutuluyor(yol) and not kl.Kilit(yol).al()
    finally:
        p.kill()
        p.wait()
    assert not kl.tutuluyor(yol)                               # süreç ölünce işletim sistemi bıraktı
    k = kl.Kilit(yol)
    assert k.al()
    k.birak()


def test_kilit_tutuluyor_dosya_yok_ve_tutan_pid_bozuk(kok, tmp_path):
    kl = importlib.import_module("olayani.kilit")
    assert kl.tutuluyor(tmp_path / "yok") is False and kl.tutan_pid(tmp_path / "yok") is None
    (tmp_path / "b").write_text("abc")
    assert kl.tutan_pid(tmp_path / "b") is None


def test_kilit_baska_kokun_kilidi_karismaz(tmp_path, monkeypatch):
    """İki ayrı kök = iki ayrı kilit dosyası: birinin tutulması diğerini engellemez."""
    import conftest
    conftest._temizle()
    monkeypatch.setenv("OLAYANI_KOK", str(tmp_path / "k1"))
    ts1 = importlib.import_module("olayani.tunel_servisi")
    y1 = ts1.KILIT_DOSYASI
    kl = importlib.import_module("olayani.kilit")
    a = kl.Kilit(y1)
    assert a.al()
    conftest._temizle()
    monkeypatch.setenv("OLAYANI_KOK", str(tmp_path / "k2"))
    ts2 = importlib.import_module("olayani.tunel_servisi")
    kl2 = importlib.import_module("olayani.kilit")
    assert ts2.KILIT_DOSYASI != y1 and kl2.Kilit(ts2.KILIT_DOSYASI).al()
    a.birak()
    conftest._temizle()


def _kilitli_surec(yol, *argumanlar):
    """Kilidi tutan ve komut satırında verilen argümanları taşıyan sahte süreç (gerçek tutucu/cloudflared değil)."""
    kod = (f"import sys;sys.path.insert(0,{str(PROJE)!r})\nimport os,time\nfrom olayani import sistem\nf=open(sys.argv[1],'a+');sistem.dosya_kilitle(f);f.seek(0);f.truncate();"
           "f.write(str(os.getpid()));f.flush();print('hazir',flush=True);time.sleep(60)")
    p = subprocess.Popen([sys.executable, "-I", "-c", kod, str(yol), *argumanlar], stdout=subprocess.PIPE, text=True)
    assert p.stdout.readline().strip() == "hazir"
    return p


@pytest.mark.skipif(os.name == "nt", reason="Windows venv başlatıcısı: Popen.pid asıl Python'un pid'i değil (kurulu exe'de başlatıcı yok)")
def test_tutucu_pid_bitisik_m_modul_arar(tt):
    yol = tt.ts.KILIT_DOSYASI
    yol.parent.mkdir(parents=True, exist_ok=True)
    p = _kilitli_surec(yol, "-m", "olayani.tunel_servisi")                  # python ... -m olayani.tunel_servisi
    try:
        assert tt.ts.tutucu_pid() == p.pid
    finally:
        p.kill()
        p.wait()
    assert tt.ts.tutucu_pid() is None                                       # süreç öldü, kilit düştü


@pytest.mark.parametrize("args", [("tunel_servisi",), ("olayani.tunel_servisi",), ("-m", "baska", "olayani.tunel_servisi"),
                                  ("olayani.tunel_servisi", "-m"), ("-m", "olayani.tunel_servisi_x"), ("/x/tunel_servisi.py",)])
def test_tutucu_pid_bitisik_olmayan_komut_reddedilir(tt, args):
    yol = tt.ts.KILIT_DOSYASI
    yol.parent.mkdir(parents=True, exist_ok=True)
    p = _kilitli_surec(yol, *args)
    try:
        assert tt.ts.tutuluyor(yol) and tt.ts.tutucu_pid() is None
    finally:
        p.kill()
        p.wait()
