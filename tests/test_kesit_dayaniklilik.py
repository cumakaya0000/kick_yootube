"""Kesit motoru / JSONL / uyku engeli dayanıklılık testleri. Ağsız; ffmpeg yalnız küçük sentetik dosyalarda (yavas işaretli)."""
import json
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

from test_kesit_motoru import ks, mt, m3u8   # noqa: F401  (fixture'lar)


def _gecmis(adet, bayt, tur="kesit", ok=True, olay="x"):
    return [{"zaman": time.time() - 10 - i, "tur": tur, "ok": ok, "bayt": bayt, "olay": olay} for i in range(adet)]


# ---- 1) saatlik sınır
def test_sifir_baytlik_denemeler_kesit_hakkini_tuketmez(mt):
    mo = mt.Motor()
    mo.ekle(mt.olay())
    mo.gecmis = _gecmis(25, 0, ok=False)
    assert mo.saat_kullanim() == 0 and mo.sec() is not None


def test_veri_inen_isler_sinira_dahil_ve_tavan(mt):
    mo = mt.Motor()
    mo.ekle(mt.olay())
    mo.gecmis = _gecmis(20, 1000)
    assert mo.saat_kullanim() == 20 and mo.sec() is None
    mo.gecmis = _gecmis(59, 0, ok=False)
    assert mo.sec() is not None
    mo.gecmis = _gecmis(60, 0, ok=False)           # sonsuz istek döngüsüne karşı toplam deneme tavanı (3x)
    assert mo.sec() is None


def test_toplam_sinir_klip_yarisi_ve_klip_is_kaydi_cift_sayilmaz(mt):
    mo = mt.Motor()
    k, kl = mt.olay(), mt.olay()
    mo.ekle(k)
    mo.ekle(kl, tur="klip")
    mo.gecmis = _gecmis(10, 5000, tur="klip", olay="g/1/izleyici_01.mp4") + [{"zaman": time.time(), "tur": "klip", "ok": True, "bayt": 50000, "olay": "g/1"}]
    assert mo.saat_kullanim() == 10 and mo.saat_klip_kullanim() == 10          # klip iş kaydı sayılmadı
    assert mo.sec()["tur"] == "kesit"                                           # klip yarısı (10) doldu: yalnız kesit seçilir
    mo.gecmis += _gecmis(10, 5000)                                              # toplam 20 = sınır
    assert mo.saat_kullanim() == 20 and mo.sec() is None                        # toplam TOPLAM sınırı aşamaz
    mo.gecmis = _gecmis(100, 0, tur="klip", ok=False, olay="g/1")
    assert mo.sec() is None                                                     # 3x deneme tavanı kliplere de uygulanır
    mo.gecmis = [{"zaman": time.time(), "tur": "kesit", "ok": None, "bayt": 0}] + _gecmis(19, 10)
    assert mo.saat_kullanim() == 20


# ---- 5) kalite kademesi ve VOD bekleme
def _sahte(mt, monkeypatch, hata):
    cagri = []

    def kaynaktan_al(self, j, kay, ay, kademe, *a):
        cagri.append(kademe)
        raise hata
    monkeypatch.setattr(mt.Motor, "kaynaktan_al", kaynaktan_al)
    return cagri


def test_kalite_yalniz_dosya_bozuksa_duser(mt, monkeypatch):
    kn = mt.ks.kaynak
    cagri = _sahte(mt, monkeypatch, kn.Gecici("ag koptu", "ag"))
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    for _ in range(4):
        j["sonraki"] = 0
        mo.calistir(j)
    assert cagri == [0, 0, 0, 0]
    cagri2 = _sahte(mt, monkeypatch, kn.Gecici("bozuk", "dosya_bozuk"))
    mo2 = mt.Motor()
    j2 = mo2.ekle(mt.olay())
    for _ in range(3):
        j2["sonraki"] = 0
        mo2.calistir(j2)
    assert cagri2 == [0, 0, 1]


def test_vod_yok_canlida_hak_yakmaz_ve_1_saatte_biter(mt, monkeypatch):
    kn = mt.ks.kaynak
    monkeypatch.setattr(mt.m.o, "yayin_canli", lambda y: True)
    _sahte(mt, monkeypatch, kn.VodYok("yok"))
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    for _ in range(8):
        j["sonraki"] = 0
        mo.calistir(j)
    assert j["deneme"] == 0 and 200 < j["sonraki"] - time.time() <= 245     # 4 dk'da bir
    j["vod_bekle_basi"] = time.time() - 3700            # 1 saatten sonra vazgeçilmez, aralık 10 dk olur
    j["sonraki"] = 0
    mo.calistir(j)
    assert j in mo.isler and 550 < j["sonraki"] - time.time() <= 605
    j["vod_bekle_basi"] = time.time() - 86500          # genel 24 saat sınırı
    j["sonraki"] = 0
    mo.calistir(j)
    assert j not in mo.isler


def test_olay_oncesi_tek_denemede_vazgecer(mt, monkeypatch):
    kn = mt.ks.kaynak
    n = []
    monkeypatch.setattr(mt.Motor, "kaynaktan_al", lambda self, *a: (n.append(1), (_ for _ in ()).throw(kn.OlayOncesi("Olay yayın başlamadan önce olmuş; video yok.")))[1])
    mo = mt.Motor()
    j = mo.ekle(mt.olay())
    mo.calistir(j)
    assert len(n) == 1 and j not in mo.isler


# ---- 2/3/4) yt-dlp yedek yolu: mp4 -> TS + zaman ekseni; geç başlayan VOD
def _hls_uret(klasor):
    """60 sn, 160x120@10, anahtar kare 2 sn'de bir, 10 sn'lik TS dilimleri; t=16 sn'de siyah->beyaz."""
    klasor.mkdir(parents=True, exist_ok=True)
    g = ("color=c=black:s=160x120:r=10:d=16[a];color=c=white:s=160x120:r=10:d=44[b];[a][b]concat=n=2:v=1:a=0[v]")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-filter_complex", g, "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=22050",
                        "-map", "[v]", "-map", "0:a", "-t", "60", "-c:v", "libx264", "-g", "20", "-keyint_min", "20", "-sc_threshold", "0",
                        "-preset", "ultrafast", "-c:a", "aac", "-b:a", "32k", "-f", "hls", "-hls_time", "10", "-hls_list_size", "0",
                        str(klasor / "p.m3u8")], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return klasor / "p.m3u8"


def _ilk_beyaz_sn(yol):
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(yol), "-vf", "fps=10,scale=2:2,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True, timeout=60)
    kare = 4
    for i in range(0, len(r.stdout), kare):
        if r.stdout[i] > 128:
            return i // kare / 10
    return None


@pytest.mark.yavas
def test_ytdlp_mp4_ts_ve_zaman_ekseni(mt, monkeypatch, tmp_path):
    kn, mm = mt.ks.kaynak, mt.m
    pl = _hls_uret(tmp_path / "hls")
    pdt0 = 1_000_000.0
    segs = [kn.Seg(i, f"{i}.ts", 10.0, pdt0 + 10 * i, pdt0 + 10 * i + 10) for i in range(6)]
    an = pdt0 + 45          # siyah->beyaz geçişi t=16 (mutlak pdt0+16)

    def bolum(vod_url, fid, bas_ofs, bit_ofs, hedef):
        hedef.mkdir(parents=True, exist_ok=True)       # yt-dlp'nin yaptığı: -ss <int> -t <süre> -i hls -c copy
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(int(bas_ofs)), "-t", str(int(bit_ofs) + 1 - int(bas_ofs)), "-i", str(pl),
                        "-c", "copy", str(hedef / "bolum.mp4")], check=True, timeout=60)
        return hedef / "bolum.mp4"
    monkeypatch.setattr(kn, "oturum", lambda: None)
    monkeypatch.setattr(kn, "vod_bul", lambda s, a: {"url": "https://kick.com/x/videos/1"})
    monkeypatch.setattr(kn, "formatlar", lambda u, k: [(720, 60, "720p60", "https://stream.kick.com/p.m3u8")])
    monkeypatch.setattr(kn, "playlist_oku", lambda *a, **k: (segs, True))
    monkeypatch.setattr(kn, "ytdlp_bolum", bolum)
    mo = mt.Motor()
    monkeypatch.setattr(mo, "durum_yaz", lambda *a, **k: None)
    j = {"an": an, "yayinci": "tstyay", "tur": "kesit"}
    p = {"on_pay_sn": 25, "genis_on_sn": 31, "genis_son_sn": 15, "min_sure_sn": 20, "max_sure_sn": 45, "son_pay_sn": 5}
    gecici = tmp_path / "g"
    gecici.mkdir()
    ts, ilk_pdt, etiket, kismi = mo.kaynaktan_al(j, "ytdlp", {"kalite": "en_yuksek"}, 0, an - 31, an + 15, p, gecici, {"bayt": 0})
    # istenen başlangıç int(14)=14 sn; kopya kesim anahtar kareye (çift sn) geri gider → ilk paket 14 ya da biraz önce
    assert ts[0].suffix == ".ts" and 0 <= (pdt0 + 14) - ilk_pdt <= 2.1 and kismi is False
    # kanıt: bu ilk_pdt ile mutlak [pdt0+14.0, pdt0+24] kesilince beyaz kare (mutlak pdt0+16) kesitin 2. saniyesinde başlar
    from olayani.medya import kesim
    hedef = tmp_path / "kes.mp4"
    r = kesim.segmentlerden_kes(ts, ilk_pdt, [(hedef, pdt0 + 14, pdt0 + 24)], hassas=False)[0]
    assert not r.get("hata"), r
    assert abs(_ilk_beyaz_sn(hedef) - 2.0) <= 0.25
    # tek tek: -ss tam sayı ve anahtar kare arası pay (13 -> kare 12): onrulo=1 hesaba katılır
    pl_ss = tmp_path / "b13.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "13", "-t", "20", "-i", str(pl), "-c", "copy", str(pl_ss)], check=True, timeout=60)
    ts2, onrulo = kn.ytdlp_ts(pl_ss, tmp_path / "b13.ts")
    assert abs(onrulo - 1.0) < 0.05
    r2 = kesim.segmentlerden_kes([ts2], pdt0 + 13 - onrulo, [(tmp_path / "k2.mp4", pdt0 + 14, pdt0 + 24)], hassas=False)[0]
    assert not r2.get("hata") and abs(_ilk_beyaz_sn(tmp_path / "k2.mp4") - 2.0) <= 0.25
    # kaynak olaydan önceyi kapsamıyorsa kismi
    segs2 = [kn.Seg(i, f"{i}.ts", 10.0, an - 10 + 10 * i, an + 10 * i) for i in range(6)]
    monkeypatch.setattr(kn, "playlist_oku", lambda *a, **k: (segs2, True))
    _, ilk2, _, kismi2 = mo.kaynaktan_al(j, "ytdlp", {"kalite": "en_yuksek"}, 0, an - 31, an + 15, p, gecici, {"bayt": 0})
    assert kismi2 is True and ilk2 >= an - 10


VOD_TS = [0.0]


def test_vod_olaydan_sonra_baslarsa(mt, monkeypatch, tmp_path):
    kn = mt.ks.kaynak
    an = 1_000_000.0
    VOD_TS[0] = an + 60                 # yayının kendisi de olaydan sonra başlamış
    monkeypatch.setattr(kn, "oturum", lambda: None)
    monkeypatch.setattr(kn, "vod_bul", lambda s, a: {"url": "https://kick.com/x/videos/1", "timestamp": VOD_TS[0]})
    monkeypatch.setattr(kn, "formatlar", lambda u, k: [(720, 60, "720p60", "https://stream.kick.com/p.m3u8")])
    mo = mt.Motor()
    monkeypatch.setattr(mo, "durum_yaz", lambda *a, **k: None)
    monkeypatch.setattr(kn, "ytdlp_bolum", lambda *a: (_ for _ in ()).throw(kn.Gecici("durdu", "ag")))
    j = {"an": an, "yayinci": "tstyay", "tur": "kesit"}
    p = {"on_pay_sn": 25, "genis_on_sn": 60, "genis_son_sn": 30, "min_sure_sn": 20, "max_sure_sn": 45, "son_pay_sn": 5}
    gec = [kn.Seg(0, "0.ts", 10.0, an + 60, an + 70)]
    monkeypatch.setattr(kn, "playlist_oku", lambda *a, **k: (gec, True))
    with pytest.raises(kn.OlayOncesi):
        mo.kaynaktan_al(j, "ytdlp", {"kalite": "x"}, 0, an - 60, an + 30, p, tmp_path, {"bayt": 0})
    VOD_TS[0] = an - 3600               # yayın daha önce başlamış, liste pencereli (DVR) olabilir: kesin vazgeçme YOK, bekle
    with pytest.raises(kn.VodYok):
        mo.kaynaktan_al(j, "ytdlp", {"kalite": "x"}, 0, an - 60, an + 30, p, tmp_path, {"bayt": 0})
    VOD_TS[0] = an + 60
    yakin = [kn.Seg(0, "0.ts", 10.0, an + 15, an + 25)]       # birkaç sn sonra: eldekiyle kes (OlayOncesi YOK; sıradaki adım ytdlp_bolum)
    monkeypatch.setattr(kn, "playlist_oku", lambda *a, **k: (yakin, True))
    with pytest.raises(kn.Gecici):
        mo.kaynaktan_al(j, "ytdlp", {"kalite": "x"}, 0, an - 60, an + 30, p, tmp_path, {"bayt": 0})


@pytest.mark.yavas
def test_kes_olaydan_sonra_baslayan_kaynak(mt, tmp_path, monkeypatch):
    """ilk_pdt > an (negatif on_var): geniş + kesit yine üretilir, kesit boş kalmaz."""
    pl = _hls_uret(tmp_path / "hls")
    ts = sorted(pl.parent.glob("p*.ts"))
    mo = mt.Motor()
    kl = tmp_path / "olay"
    kl.mkdir()
    an = 2_000_000.0
    ilk_pdt = an + 15
    j = {"an": an, "yayinci": "tstyay", "genis": True, "kesit": True, "yeniden": False}
    p = {"on_pay_sn": 25, "genis_on_sn": 60, "genis_son_sn": 30, "min_sure_sn": 20, "max_sure_sn": 45, "son_pay_sn": 5}
    from olayani import tespit
    monkeypatch.setattr(tespit, "normale_donus", lambda y, a: {"an": None, "neden": "veri_yok"})
    r = mo.kes(j, kl, ts, ilk_pdt, p, True)
    assert r and (kl / "kesit.mp4").is_file() and (kl / "kesit_genis.mp4").is_file()
    assert r["pencere_sonuc"]["kesit_bitis_sn"] >= 25 - 1e-6          # en az ilk_pdt - an + 10


# ---- 6) atomik yazıcı iş parçacığı çakışması
def test_atomik_yaz_es_zamanli(kok):
    hatalar = []
    yol = kok.root / "data" / "durum" / "yayin_bilgisi.json"

    def is_(n):
        try:
            for i in range(60):
                kok.dr.atomik_yaz(yol, {"n": n, "i": i})
        except Exception as e:
            hatalar.append(e)
    th = [threading.Thread(target=is_, args=(n,)) for n in range(8)]
    [t.start() for t in th]
    [t.join() for t in th]
    assert hatalar == [] and list(yol.parent.glob("*.tmp")) == []
    assert json.loads(yol.read_text())["i"] == 59


# ---- 7) bozuk JSONL satırları
def _chat_satir(sn, nick="a", icerik="x"):
    return json.dumps({"olay": "chat.message.sent", "veri": {"created_at": f"2026-11-28T10:00:{sn:02d}.000Z",
                                                            "sender": {"username": nick}, "content": icerik}})


def test_bozuk_satirli_chat_ve_klip_okunur(kok):
    d = kok.root / "data" / "chat_logs" / "tstyay"
    d.mkdir(parents=True)
    ham = (_chat_satir(1) + "\n").encode() + b"\x00" * 40 + b"\n" + b'{"olay": "chat.mess' + b"\n" + b"\xff\xfe bozuk utf8\n" + (_chat_satir(5) + "\n").encode()
    (d / "2026-11-28.jsonl").write_bytes(ham)
    assert [m[2] for m in kok.tp.mesajlari_oku("tstyay")] == ["x", "x"]
    k = kok.root / "data" / "klip_linkleri" / "tstyay"
    k.mkdir(parents=True)
    (k / "2026-11-28.jsonl").write_bytes(b'{"zaman": "2026-11-28T10:00:01.000Z", "link": "L"}\n\x00\x00\n{yarim')
    assert [x[1] for x in kok.tp.klipleri_oku("tstyay")] == ["L"]


def test_etiket_bozuk_satir_silinmez_ve_okunur(kok):
    p = kok.ol.ETIKETLER
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b'{"olay_id": "a", "etiket": "gercek"}\n\x00\x00\x00\n{"olay_id": "b", "et')       # yarım satırla bitiyor
    assert [e["olay_id"] for e in kok.ol.etiketleri_oku()] == ["a"]
    kok.ol.etiket_yaz({"yayinci": "tstyay", "an": 1.0, "tur": "hiz"}, "gercek", "") if hasattr(kok.ol, "etiket_yaz") else None
    ham = p.read_bytes()
    assert ham.startswith(b'{"olay_id": "a"') and b"\x00\x00\x00" in ham        # bozuk bölüm sessizce silinmedi


def test_chat_yazici_yarim_satira_yapismaz(kok, tmp_path):
    from datetime import datetime
    y = kok.wh.JSONLYazici(tmp_path / "cl")
    (tmp_path / "cl" / "tstyay").mkdir(parents=True)
    gun = datetime.now().strftime("%Y-%m-%d")
    f = tmp_path / "cl" / "tstyay" / f"{gun}.jsonl"
    f.write_bytes(b'{"a": 1}\n{"yarim": ')
    y.yaz("tstyay", {"b": 2})
    y.yaz("tstyay", {"c": 3})
    satir = f.read_text().splitlines()
    assert satir[0] == '{"a": 1}' and satir[1] == '{"yarim": ' and json.loads(satir[2]) == {"b": 2} and json.loads(satir[3]) == {"c": 3}


def test_yayin_jsonl_bozuk_satir(kok):
    kok.yayin.DOSYA.parent.mkdir(parents=True, exist_ok=True)
    kok.yayin.DOSYA.write_bytes(b'{"a": 1}\n\x00\x00\n{"b"')
    assert kok.yayin._oku() == [{"a": 1}]


# ---- dinle.py: bir yayıncının hatası diğerlerini durdurmaz
def test_canli_tespit_yayinci_hatasi_digerlerini_durdurmaz(dinle_mod, kok, monkeypatch):
    mod, _ = dinle_mod
    gorulen = []

    def sahte(slug, ayar, geri):
        gorulen.append(slug)
        if slug == "tstyay":
            raise RuntimeError("bozuk veri")
        return []
    monkeypatch.setattr(mod.tespit_mod, "tespit_et", sahte)
    d = mod.Dinleyici(["tstyay", "tstdiger"], 0)
    d.canli_tespit()
    assert gorulen == ["tstyay", "tstdiger"]


# ---- 8) uyku engeli
def test_uyku_engeli_komutlari_yalniz_idle_ve_pid_baglantili(monkeypatch):
    from olayani import uyku_engeli as ue
    monkeypatch.setattr(ue.sys, "platform", "linux")
    monkeypatch.setattr(ue.shutil, "which", lambda a: "/usr/bin/" + a)
    k = dict(ue.komutlar(1234, {"XDG_CURRENT_DESKTOP": "KDE"}))
    assert k["kde"][:2] == ["kde-inhibit", "--power"] and "--pid=1234" in k["kde"]
    assert "--what=idle" in k["logind"] and "--mode=block" in k["logind"] and "--pid=1234" in k["logind"]
    assert not any("sleep" in a.split("=")[-1] for a in k["logind"] if a.startswith("--what"))
    assert "kde" not in dict(ue.komutlar(1, {"XDG_CURRENT_DESKTOP": "GNOME"}))
    monkeypatch.setattr(ue.shutil, "which", lambda a: None)
    assert ue.komutlar(1, {}) == []                       # araç yoksa sessiz geç


def test_uyku_engeli_modlar_ve_birakma(monkeypatch):
    from olayani import uyku_engeli as ue
    acilan = []

    class P:
        def __init__(s):
            s.canli = True

        def poll(s):
            return None if s.canli else 0

        def terminate(s):
            s.canli = False

        def wait(s, timeout=None):
            pass
    monkeypatch.setattr(ue, "komutlar", lambda *a, **k: [("kde", ["x"]), ("logind", ["y"])])
    monkeypatch.setattr(ue.subprocess, "Popen", lambda argv, **kw: (acilan.append(argv), P())[1])
    e = ue.UykuEngeli()
    e.guncelle("canli", False)
    assert acilan == [] and not e.durum()["aktif"]
    e.guncelle("canli", True)
    assert len(acilan) == 2 and e.durum()["yontem"] == ["kde", "logind"]
    e.guncelle("canli", False)                          # yayın bitti → bırak
    assert not e.durum()["aktif"]
    e._son_deneme = 0
    e.guncelle("hep", False)
    assert e.durum()["aktif"]
    e.guncelle("kapali", True)
    assert not e.durum()["aktif"]
    assert ue.mod_temizle("saçma") == "hep"


def test_uyku_engeli_servis_ayari(kok):
    assert kok.sv.uyku_engeli_oku() == "hep"
    kok.sv.uyku_engeli_ayarla("canli")
    assert kok.sv.uyku_engeli_oku() == "canli"
    with pytest.raises(kok.sv.ServisHatasi):
        kok.sv.uyku_engeli_ayarla("belki")
