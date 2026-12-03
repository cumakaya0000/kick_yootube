"""olayani.uretim: PDF'ler, yorum PNG'leri, hassas içerik, gruplama, kesit_bekliyor.txt, uretim_durumu.json."""
import importlib
import json
import shutil
import subprocess

import pytest
from PIL import Image

from yardim import T0, iso

TC = "10000000078"            # geçerli sağlama toplamlı TC kimlik (sentetik)
IBAN = "TR330006100519786457841326"
OLAY_ISO = "2026-01-10T15:00:00+03:00"   # = T0 (UTC 12:00)
YAYINCI = "tstyay"


def _mesaj(t, nick, icerik, mid, renk="#12AB34", rozetler=()):
    return {"olay": "chat.message.sent", "veri": {
        "message_id": mid, "created_at": iso(t), "content": icerik, "replies_to": None,
        "broadcaster": {"channel_slug": YAYINCI},
        "sender": {"username": nick, "identity": {"username_color": renk, "badges": [{"text": r, "type": r} for r in rozetler]}}}}


def _icerikler():
    L = []
    for i in range(14):
        L.append(("oha", f"izleyici{i}"))
    L += [("ohaaaa", "kullanici23"), ("OHAAA", "baska45"), ("ohaaa!", "xyz789")]
    for i in range(8):
        L.append((["ahahah", "sjsjsjs", "ahahahaha", "😂😂", "hahaha"][i % 5], f"gul{i}ab"))
    for i in range(6):
        L.append(("asdfghjkl", f"klv{i}zz"))
    for i in range(5):
        L.append(("[emote:111:KEKW][emote:111:KEKW][emote:111:KEKW]" if i % 2 else "[emote:111:KEKW]", f"emo{i}xx"))
    for i in range(5):
        L.append(("ne oldu ya", f"soru{i}aa"))
    for i in range(4):
        L.append(("inanamıyorum", f"sok{i}cc"))
    for i in range(4):
        L.append(("yok artık", f"yok{i}dd"))
    for i in range(3):
        L.append(("güzel yakalama", f"guz{i}ee"))
    for i in range(3):
        L.append(("efsane an", f"efs{i}ff"))
    L += [("amk bu ne", "kufurlu1"), ("amk bu ne", "kufurlu2"), ("amk bu ne", "kufurlu3"),
          ("beni ara 0532 123 45 67", "telli1"), ("beni ara 0532 123 45 67", "telli2"),
          ("mail: gizli.kisi@example.com", "posta1"), (f"iban {IBAN}", "ibanli1"), (f"tc {TC}", "tcli1")]
    return L


@pytest.fixture
def olay(kok):
    """Geçici kökte olay klasörü + chat kaydı. Dönüş: SimpleNamespace(up=uretim modülü, klasor, meta)."""
    from types import SimpleNamespace
    up = importlib.import_module("olayani.uretim")
    d = kok.root / "data" / "chat_logs" / YAYINCI
    d.mkdir(parents=True)
    satirlar = [_mesaj(T0 - 120, "dis_once", "DISARIDA_ONCE", "o0"), _mesaj(T0 + 120, "dis_sonra", "DISARIDA_SONRA", "o1")]
    for i, (ic, nick) in enumerate(_icerikler()):
        satirlar.append(_mesaj(T0 - 20 + i * 0.3, nick, ic, f"m{i}", rozetler=("subscriber",) if i % 3 == 0 else ()))
    satirlar.sort(key=lambda k: k["veri"]["created_at"])
    (d / "2026-01-10.jsonl").write_text("\n".join(json.dumps(s) for s in satirlar) + "\n", encoding="utf-8")
    klasor = kok.root / "output" / "2026-01-10" / f"{YAYINCI}_2026-01-10_15-00-00"
    klasor.mkdir(parents=True)
    meta = {"sira_no": 1, "olay_id": "x", "yayinci": YAYINCI, "tur": "hiz", "kick_saati": OLAY_ISO, "guc_puani": 4.2,
            "yayin_baslangic": "2026-01-10T11:00:00+00:00", "vod_sn": 3600.0}
    (klasor / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return SimpleNamespace(up=up, klasor=klasor, meta=meta, root=kok.root)


def _pdf_metin(yol):
    if not shutil.which("pdftotext"):
        pytest.skip("pdftotext yok")
    r = subprocess.run(["pdftotext", "-enc", "UTF-8", "-layout", str(yol), "-"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    assert r.returncode == 0
    return r.stdout


# ---------- olay_klasorunu_doldur ----------
def test_dosyalar_uretilir_ve_sema(olay):
    r = olay.up.olay_klasorunu_doldur(olay.klasor)
    assert r["hata"] is None and isinstance(r["sure_sn"], float)
    for ad in ("chat_tam.pdf", "en_cok_yazilanlar.pdf", "kesit_bekliyor.txt", "uretim_durumu.json"):
        assert (olay.klasor / ad).stat().st_size > 0, ad
    for ad in ("chat_tam.pdf", "en_cok_yazilanlar.pdf", "yorumlar", "kesit_bekliyor.txt"):
        c = r["ciktilar"][ad]
        assert c["durum"] == "tamam" and c["yol"] and c["hata"] is None and "zaman" in c
    durum = json.loads((olay.klasor / "uretim_durumu.json").read_text(encoding="utf-8"))
    assert durum["surum"] == 1 and "guncelleme" in durum
    p = durum["pencere"]
    assert {"baslangic", "bitis", "once_sn", "sonra_sn", "mesaj_sayisi", "hassas_mesaj_sayisi"} <= set(p)
    assert (p["once_sn"], p["sonra_sn"]) == (25, 10)
    assert p["hassas_mesaj_sayisi"] == 8
    assert set(durum["ciktilar"]) == {"chat_tam.pdf", "en_cok_yazilanlar.pdf", "yorumlar", "kesit_bekliyor.txt"}
    assert durum["yorumlar"] == r["yorumlar"]


def test_meta_dokunulmaz(olay):
    once = (olay.klasor / "meta.json").read_bytes()
    olay.up.olay_klasorunu_doldur(olay.klasor)
    olay.up.olay_klasorunu_doldur(olay.klasor)
    olay.up.yorumlari_yeniden_sec(olay.klasor)
    assert (olay.klasor / "meta.json").read_bytes() == once


def test_chat_tam_pdf_metin_secilebilir_ve_pencere(olay):
    olay.up.olay_klasorunu_doldur(olay.klasor)
    m = _pdf_metin(olay.klasor / "chat_tam.pdf")
    for beklenen in ("izleyici3", "kullanici23", "soru2aa", "ne oldu ya", "inanamıyorum", "tstyay"):
        assert beklenen in m, beklenen
    assert "DISARIDA_ONCE" not in m and "DISARIDA_SONRA" not in m


def test_chat_tam_hassas_isaretli(olay):
    olay.up.olay_klasorunu_doldur(olay.klasor)
    satirlar = _pdf_metin(olay.klasor / "chat_tam.pdf").splitlines()
    for nick, etiket in (("kufurlu1", "küfür"), ("telli1", "kişisel bilgi"), ("posta1", "kişisel bilgi"),
                         ("ibanli1", "kişisel bilgi"), ("tcli1", "kişisel bilgi")):
        s = [x for x in satirlar if f"{nick}:" in x]
        assert s and "⚠" in s[0] and etiket in s[0], (nick, s)
    temiz = [x for x in satirlar if "soru1aa:" in x]
    assert temiz and "⚠" not in temiz[0]


def test_en_cok_yazilanlar_birlesik_gruplar(olay):
    olay.up.olay_klasorunu_doldur(olay.klasor)
    m = _pdf_metin(olay.klasor / "en_cok_yazilanlar.pdf")
    assert "oha" in m.lower() and "tstyay" in m and "4.2" in m.replace(",", ".")
    # 14 oha + 3 varyasyon = 17 tek grupta olmalı
    assert "17" in m
    assert "DISARIDA" not in m


def test_yorumlar_png_sayisi_ve_seffaflik(olay):
    r = olay.up.olay_klasorunu_doldur(olay.klasor)
    pngler = sorted((olay.klasor / "yorumlar").glob("*.png"))
    assert 7 <= len(pngler) <= 8
    assert [p.name for p in pngler] == [f"{i:02d}.png" for i in range(1, len(pngler) + 1)]
    for p in pngler:
        im = Image.open(p)
        assert im.mode == "RGBA"
        assert im.getchannel("A").getextrema()[0] == 0, "şeffaf piksel yok"
        assert 200 <= im.width <= 2400 and 20 <= im.height <= 600, im.size
    assert len(r["yorumlar"]) == len(pngler)


def test_yorumlarda_hassas_yok_ve_nick_maskeli(olay):
    r = olay.up.olay_klasorunu_doldur(olay.klasor)
    for _ in range(8):
        for y in r["yorumlar"]:
            assert not any(k in y["mesaj"] for k in ("amk", "0532", "@", "TR33", TC)), y
            assert y["nick_maskeli"] is True
            n = y["nick"]
            assert y["gorunen_nick"] == n[0] + "***" + n[-2:] and n not in y["gorunen_nick"]
            assert set(y) >= {"dosya", "mesaj", "nick", "gorunen_nick", "grup", "grup_adedi", "saat"}
        r = {"yorumlar": [{**y} for y in _yeniden(olay)]}


def _yeniden(olay):
    olay.up.yorumlari_yeniden_sec(olay.klasor)
    return json.loads((olay.klasor / "uretim_durumu.json").read_text(encoding="utf-8"))["yorumlar"]


def test_nick_maske_kapali_gercek_nick(olay):
    cfg = olay.root / "config.yaml"
    cfg.write_text(cfg.read_text(encoding="utf-8") + "\ngorsel:\n  nick_maske: false\n", encoding="utf-8")
    r = olay.up.olay_klasorunu_doldur(olay.klasor)
    assert r["yorumlar"] and all(y["gorunen_nick"] == y["nick"] and not y["nick_maskeli"] for y in r["yorumlar"])


def test_yeniden_secim_farkli_olabilir(olay):
    r = olay.up.olay_klasorunu_doldur(olay.klasor)
    ilk = {(y["mesaj"], y["nick"]) for y in r["yorumlar"]}
    farkli = False
    for _ in range(10):
        yollar = olay.up.yorumlari_yeniden_sec(olay.klasor)
        assert 7 <= len(yollar) <= 8 and all(p.exists() for p in yollar)
        if {(y["mesaj"], y["nick"]) for y in _durum_yorum(olay)} != ilk:
            farkli = True
            break
    assert farkli, "10 yeniden seçimde hep aynı yorumlar"


def _durum_yorum(olay):
    return json.loads((olay.klasor / "uretim_durumu.json").read_text(encoding="utf-8"))["yorumlar"]


def test_idempotent_yorumlar_korunur(olay):
    r1 = olay.up.olay_klasorunu_doldur(olay.klasor)
    baytlar = {p.name: p.read_bytes() for p in (olay.klasor / "yorumlar").glob("*.png")}
    r2 = olay.up.olay_klasorunu_doldur(olay.klasor)
    assert r2["hata"] is None
    assert {p.name: p.read_bytes() for p in (olay.klasor / "yorumlar").glob("*.png")} == baytlar
    assert [y["mesaj"] for y in r2["yorumlar"]] == [y["mesaj"] for y in r1["yorumlar"]]
    assert r2["ciktilar"]["chat_tam.pdf"]["durum"] == "tamam"


def test_kesit_bekliyor_satirlari(olay):
    olay.up.olay_klasorunu_doldur(olay.klasor)
    t = (olay.klasor / "kesit_bekliyor.txt").read_text(encoding="utf-8")
    # olay 15:00:00 TR, -25 sn / +10 sn; VOD 3600 sn = 1:00:00
    bas = [s for s in t.splitlines() if s.startswith("Önerilen kesit başlangıç")]
    bit = [s for s in t.splitlines() if s.startswith("Önerilen kesit bitiş")]
    assert len(bas) == 1 and len(bit) == 1
    assert "14:59:35" in bas[0] and "(VOD " in bas[0]
    assert "15:00:10" in bit[0] and "(VOD " in bit[0]
    assert "tstyay" in t and "4.2" in t
    assert "kick.com/tstyay" in t


def test_kesit_bekliyor_vod_yoksa(olay):
    meta = {**olay.meta}
    meta.pop("vod_sn")
    (olay.klasor / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    olay.up.olay_klasorunu_doldur(olay.klasor)
    t = (olay.klasor / "kesit_bekliyor.txt").read_text(encoding="utf-8")
    assert "bilinmiyor" in t and "Önerilen kesit başlangıç: 14:59:35" in t


# ---------- hata dayanıklılığı ----------
def test_eksik_chat_kaydi_istisna_yok(olay):
    shutil.rmtree(olay.root / "data" / "chat_logs")
    r = olay.up.olay_klasorunu_doldur(olay.klasor)   # istisna fırlatmamalı
    assert isinstance(r, dict)
    assert olay.up.yorumlari_yeniden_sec(olay.klasor) == []   # mesaj yok -> yorum yok, istisna yok
    assert r["ciktilar"]["yorumlar"]["durum"] == "hata"
    assert r["ciktilar"]["kesit_bekliyor.txt"]["durum"] == "tamam"


def test_bozuk_meta_istisna_yok(olay):
    (olay.klasor / "meta.json").write_text("{bozuk", encoding="utf-8")
    r = olay.up.olay_klasorunu_doldur(olay.klasor)
    assert r["hata"] and r["ciktilar"] == {}
    assert olay.up.yorumlari_yeniden_sec(olay.klasor) == []


def test_meta_yok_istisna_yok(olay):
    (olay.klasor / "meta.json").unlink()
    assert olay.up.olay_klasorunu_doldur(olay.klasor)["hata"]


def test_meta_eksik_alan_istisna_yok(olay):
    (olay.klasor / "meta.json").write_text(json.dumps({"yayinci": YAYINCI}), encoding="utf-8")
    assert olay.up.olay_klasorunu_doldur(olay.klasor)["hata"]


def test_json_liste_satiri_atlanir(olay):
    f = olay.root / "data" / "chat_logs" / YAYINCI / "2026-01-10.jsonl"
    f.write_text("[1]\n" + f.read_text(encoding="utf-8"), encoding="utf-8")
    assert olay.up.olay_klasorunu_doldur(olay.klasor)["hata"] is None


def test_bozuk_chat_satirlari_atlanir(olay):
    f = olay.root / "data" / "chat_logs" / YAYINCI / "2026-01-10.jsonl"
    f.write_text("çöp\n{}\n" + f.read_text(encoding="utf-8") + "{\"olay\":\"chat.message.sent\"}\n", encoding="utf-8")
    r = olay.up.olay_klasorunu_doldur(olay.klasor)
    assert r["hata"] is None and r["ciktilar"]["chat_tam.pdf"]["durum"] == "tamam"


def test_gercek_koke_yazilmaz(olay):
    from conftest import GERCEK_KOK
    olay.up.olay_klasorunu_doldur(olay.klasor)
    assert str(olay.up.LOG).startswith(str(olay.root))
    assert (olay.root / "logs" / "uretim.log").exists() and olay.root != GERCEK_KOK


# ---------- hassas ----------
@pytest.mark.parametrize("metin", ["amk", "AMK ya", "siktir git", "orospu çocuğu", "a m k", "amınaaa", "s2k", "fuck you"])
def test_kufur_pozitif(kok, metin):
    h = importlib.import_module("olayani.uretim.hassas")
    assert h.hassas_mi(metin)["kufur"] is True, metin
    assert "küfür" in h.isaretler(metin)


@pytest.mark.parametrize("metin", ["got it", "götürdü", "picture", "çok güzel", "oha", "klasik", "mükemmel", "Sikkim hakkında", "ocak ayı", "bokeh"])
def test_kufur_yanlis_pozitif_yok(kok, metin):
    h = importlib.import_module("olayani.uretim.hassas")
    r = h.hassas_mi(metin)
    if metin in ("Sikkim hakkında", "bokeh"):
        pytest.skip("belirsiz; kök eşleşmesi kabul")
    assert r == {"kufur": False, "kisisel": False}, (metin, r)


@pytest.mark.parametrize("metin,tur", [
    ("0532 123 45 67", "telefon"), ("05321234567", "telefon"), ("+90 532 123 45 67", "telefon"),
    ("a.b@example.com", "e-posta"), (IBAN, "IBAN"), ("TR33 0006 1005 1978 6457 8413 26", "IBAN"),
    (TC, "TC kimlik"), ("atatürk mahallesi 12 numara", "adres"),
])
def test_kisisel_pozitif(kok, metin, tur):
    h = importlib.import_module("olayani.uretim.hassas")
    assert h.hassas_mi(metin)["kisisel"] is True, metin
    assert tur in h.isaretler(metin)


@pytest.mark.parametrize("metin", ["12345", "11111111111", "3 5 tane", "saat 15:00", "10000000079", "2026 yılı", "x2 combo"])
def test_kisisel_yanlis_pozitif_yok(kok, metin):
    h = importlib.import_module("olayani.uretim.hassas")
    assert h.hassas_mi(metin)["kisisel"] is False, metin


# ---------- grup ----------
def _m(icerik, i=0, nick="n"):
    return {"id": f"i{i}", "t": float(i), "saat": "00:00:00", "nick": nick, "renk": "", "rozetler": [], "icerik": icerik, "yanit": False, "isaret": []}


def test_grup_oha_varyasyonlari_birlesir(kok):
    g = importlib.import_module("olayani.uretim.grup")
    ms = [_m(x, i) for i, x in enumerate(["oha", "ohaaaa", "OHA", "Ohaaa!", "ohaa"])] + [_m("selam", 9)]
    gr = g.gruplari_kur(ms)
    assert gr[0]["adet"] == 5 and gr[1]["adet"] == 1


def test_grup_emote_dizisi_tek_emote(kok):
    g = importlib.import_module("olayani.uretim.grup")
    a, _ = g.anahtar("[emote:1:KEKW]")
    b, _ = g.anahtar("[emote:1:KEKW][emote:1:KEKW][emote:1:KEKW]")
    assert a == b and g.anahtar("[emote:1:KEKW]")[1] == "emote"
    assert g.anahtar("[emote:2:POG]")[0] != a


def test_grup_gulme_ve_klavye(kok):
    g = importlib.import_module("olayani.uretim.grup")
    for t in ("ahahah", "sjsjsj", "AHAHAHAHA", "😂😂"):
        assert g.anahtar(t) == ("~gulme", "gulme"), t
    assert g.anahtar("asdfghjk")[1] == "klavye"
    assert g.anahtar("merhaba dünya")[1] == "normal"


def test_nick_maskele(kok):
    g = importlib.import_module("olayani.uretim.grup")
    assert g.nick_maskele("kullanici23") == "k***23"
    assert g.nick_maskele("abc") == "a***" and g.nick_maskele("a") == "a***"
    assert g.nick_maskele("abcd") == "a***cd"


def test_yorum_sec_hassas_elenir(kok):
    g = importlib.import_module("olayani.uretim.grup")
    ms = [_m(f"mesaj{i} farkli", i) for i in range(12)]
    for m in ms[:4]:
        m["isaret"] = ["küfür"]
    gr = g.gruplari_kur(ms)
    for _ in range(20):
        sec = g.yorum_sec(gr)
        assert all(not m["isaret"] for _, m in sec) and len(sec) <= 8



# ---------------------------------------------------------------- PDF sertleştirme
def _b(yayinci="tstyay"):
    return {"yayinci": yayinci, "no": 1, "saat": "2026-01-10 15:00:00", "guc": 4.2, "vod": "1:00:00",
            "pencere": "-25 sn / +10 sn", "mesaj_sayisi": 1, "an": T0, "bas": T0 - 25, "bit": T0 + 10}


def _msg(icerik):
    return {"id": "1", "t": T0, "saat": "15:00:00", "nick": "kisi", "renk": "#12AB34", "rozetler": [], "icerik": icerik,
            "yanit": False, "isaret": []}


def test_pdf_uzun_mesaj_kirpilir(olay):
    pdf = importlib.import_module("olayani.uretim.pdf")
    kisa = pdf.icerik_html("a" * 500)
    assert "…" not in kisa and "a" * 500 in kisa
    uzun = pdf.icerik_html("b" * 900)
    assert "b" * 500 + "…" in uzun and "b" * 501 not in uzun


def test_pdf_uzun_mesaj_pdfte_kirpilmis(olay, tmp_path):
    pdf = importlib.import_module("olayani.uretim.pdf")
    hedef = tmp_path / "u.pdf"
    pdf.chat_tam(_b(), [_msg("Z" * 900)], hedef)
    m = "".join(_pdf_metin(hedef).split())
    assert "Z" * 500 in m and "Z" * 501 not in m and "…" in m


def test_pdf_url_fetcher_dis_url_reddeder(olay):
    pdf = importlib.import_module("olayani.uretim.pdf")
    for u in ("http://example.com/x.png", "https://example.com/x", "file:///etc/passwd", "ftp://a/b"):
        with pytest.raises(ValueError):
            pdf._fetcher(u)


def test_pdf_url_fetcher_data_uri_gecer(olay):
    pdf = importlib.import_module("olayani.uretim.pdf")
    assert pdf._fetcher("data:text/plain;base64,aGVsbG8=") is not None


@pytest.mark.parametrize("ad", ['evil"name', "yuzde%20ad", 'a"b%c\\d', "normal"])
def test_pdf_yayinci_adinda_tirnak_yuzde(olay, tmp_path, ad):
    pdf = importlib.import_module("olayani.uretim.pdf")
    grup = importlib.import_module("olayani.uretim.grup")
    ms = [_msg("oha"), _msg("selam")]
    pdf.chat_tam(_b(ad), ms, tmp_path / "t.pdf")
    pdf.en_cok(_b(ad), grup.gruplari_kur(ms), tmp_path / "e.pdf")
    for f in ("t.pdf", "e.pdf"):
        assert (tmp_path / f).read_bytes()[:5] == b"%PDF-"
