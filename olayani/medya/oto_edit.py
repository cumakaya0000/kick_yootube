"""Oto edit: kesit.mp4 (DEĞİŞMEZ) -> oto_edit.mp4 + oto_edit.json (+ oto_edit.ass, oto_edit_kelimeler.json).

Akış: [kanca 1-2 sn] -> [olay: normal akış, ölü anlar kesilmiş, tepki anlarında hafif zoom, kelime zamanlı altyazı]
      -> [tepki tekrar + 7-8 chat yorumu tek tek düşer]. Yüz kamerası bulunursa dikeyde kamera üstte, oyun altta.
Çeşitlilik (kanca süresi, zoom miktarı, yorum zamanlaması) tohumlu rastgele: aynı tohum = aynı çıktı.

Servis: oto_edit_uret(olay_klasoru, ayar=None, ilerleme=None) -> dict  (ilerleme(adim:str, yuzde:int))
"""
import copy, hashlib, json, os, random, threading, time, zlib
from pathlib import Path

from . import altyazi as _alt, bosluk as _bos, tepki as _tepki
from .arac import kesit_bilgisi, log, mp4_mu_gecerli, kodla_calistir, video_kodlayici, Iptal, iptal_ayarla, iptal_kontrol, iptal_mi
from .kapak import olay_sn_oku
from .taslak import yorum_yerlesim
from .arac import KOK as KOK_CFG

SURUM = 2
_KILIT = threading.Lock()   # tek iş

VARSAYILAN = {
    "tohum": None,                   # None -> klasör adından türetilir (tekrar üretilebilir); sayı verilirse farklı çeşitlilik
    "genislik": 1080, "yukseklik": 1920,
    "crf": 17, "preset": "medium", "ses_bit_hizi": "256k",
    "kanca_sn": [1.0, 2.0],
    "kanca_kaynak": "tepki",         # "tepki" (ses tepesi, VARSAYILAN) | "kanca_ani" (neden_olay.json saniyesi)
    "son_alan_sn": 2.5,              # 0..6; 0 = son alan yok. Yalnız "sirali" modda yorum sayısına göre uzayabilir
    "min_toplam_sn": 15.0,
    "ana_maks_sn": 40.0,
    "gecis_ses_sn": 0.02,            # kesim noktalarında ses tık önleyici ince geçiş
    "bosluk": {"aktif": True, "min_sn": 0.8, "pay_sn": 0.12, "olay_once_sn": 4.0, "olay_sonra_sn": 3.0, "esik_db": None},
    "zoom": {"aktif": True, "oran": [0.05, 0.08], "sure_sn": [1.6, 2.2], "rampa_sn": 0.45, "en_cok": 3},
    "altyazi": {"aktif": True, "kelime_en_az": 2, "kelime_en_cok": 4, "boyut": 64, "kelimeler": None},
    "yorum": {"aktif": True, "mod": "yagmur",    # "yagmur" | "sirali" (eski alt alta) | "yok" (son alan boş, tepki tekrar eder); aktif=False = "yok"
              "ses": True, "dolsun": True, "tohum": None, "yagmur_klasor": None,
              "ilk_sn": [0.3, 0.5], "aralik_sn": [0.5, 0.75], "son_ek_sn": 1.2, "en_cok": 8, "klasor": None},
    "yuz_kutusu": None,              # elle: {"x","y","w","h"} piksel ya da 0-1 oran; "yok" -> yüz kamerası yok say
    "yuz_ara": True,
    "zorla": False,                  # güncel çıktı olsa da yeniden üret
    "yerlesim": {                    # 1080x1920 tuvalde (piksel)
        "kamera_ust": 100, "kamera_maks_en": 1000, "kamera_maks_boy": 520,
        "oyun_ust": 650, "oyun_boy": 960,
        "yatay_video_ust": 360,
        "yorum_ust_kamerali": 980, "yorum_alt_kamerali": 1600, "yorum_ust_yatay": 1060, "yorum_alt_yatay": 1660,
        "yorum_maks_genislik": 960, "yorum_aralik_px": 12,
        "altyazi_ust_kamerali": 1440, "altyazi_ust_yatay": 1000, "altyazi_ust_dikey": 1380,
        "arka_plan_parlaklik": -0.30, "arka_plan_bulaniklik": 7,
    },
}


def _birlestir(a, ek):
    for k, v in (ek or {}).items():
        if isinstance(v, dict) and isinstance(a.get(k), dict):
            a[k].update(v)
        else:
            a[k] = v
    return a


def config_varsayilani():
    """config.yaml `oto_edit` bölümünden kullanıcı varsayılanları: altyazi/zoom/bosluk/yorum (sözlük; yalnız bilinen anahtarlar, aynı türde)
    ve kanca (liste [en_az, en_cok] sn, tek sayı ya da {sn: [..]}) -> kanca_sn. Okunamazsa / yoksa {}. Çağrıdaki ayar bunları ezer."""
    try:
        import yaml
        with open(KOK_CFG / "config.yaml", encoding="utf-8") as f:
            c = (yaml.safe_load(f) or {}).get("oto_edit") or {}
    except Exception:       # noqa
        return {}
    out = {}
    for bol in ("altyazi", "zoom", "bosluk", "yorum"):
        v = c.get(bol)
        if isinstance(v, dict):
            ok = {k: x for k, x in v.items() if k in VARSAYILAN[bol] and (x is None or VARSAYILAN[bol][k] is None
                                                                          or type(x) is type(VARSAYILAN[bol][k]) or (isinstance(x, (int, float)) and not isinstance(x, bool) and isinstance(VARSAYILAN[bol][k], (int, float))))}
            if ok:
                out[bol] = ok
    sa = c.get("son_alan_sn")
    if isinstance(sa, (int, float)) and not isinstance(sa, bool) and 0 <= sa <= 6:
        out["son_alan_sn"] = float(sa)
    if c.get("kanca_kaynak") in ("tepki", "kanca_ani"):
        out["kanca_kaynak"] = c["kanca_kaynak"]
    if isinstance(out.get("yorum"), dict) and out["yorum"].get("mod") not in (None, "yagmur", "sirali", "yok"):
        out["yorum"].pop("mod")
    k = c.get("kanca")
    k = k.get("sn") if isinstance(k, dict) else k
    if isinstance(k, (int, float)) and not isinstance(k, bool):
        k = [k, k]
    if isinstance(k, list) and len(k) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) and x > 0 for x in k) and k[0] <= k[1]:
        out["kanca_sn"] = [float(k[0]), float(k[1])]
    return out


def ayar_birlestir(ek=None):
    """VARSAYILAN < config.yaml oto_edit < çağrıdaki ek."""
    a = _birlestir(_birlestir(copy.deepcopy(VARSAYILAN), config_varsayilani()), ek)
    y = a["yorum"]
    if not y.get("aktif", True) or y.get("mod") not in ("yagmur", "sirali", "yok"):
        y["mod"] = "yok" if not y.get("aktif", True) else "yagmur"
    a["son_alan_sn"] = max(0.0, min(6.0, float(a.get("son_alan_sn") or 0.0)))
    if a.get("kanca_kaynak") not in ("tepki", "kanca_ani"):
        a["kanca_kaynak"] = "tepki"
    return a


def _json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _yaz_json(yol, d):
    g = Path(str(yol) + ".gecici")
    g.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(g, yol)


# ---------- saf hesap (testlenebilir) ----------

def zoom_ifade(olaylar, T="t"):
    """olaylar=[(bas, bit, oran, rampa)] bölüm-yerel sn -> ffmpeg ifadesi (yumuşak giriş/çıkış, sin^2)."""
    if not olaylar:
        return "1"
    t = []
    for s, e, A, r in olaylar:
        r = max(0.05, min(r, (e - s) / 2))
        t.append(f"{A:.4f}*pow(sin(PI/2*clip(min(({T}-{s:.3f})/{r:.3f},({e:.3f}-{T})/{r:.3f}),0,1)),2)")
    return "(1+" + "+".join(t) + ")"


def tepe_bul(db, adim, en_cok, aralik_sn=6.0, min_artis=8.0, yasak=()):
    """Ses enerjisinde ani yükselme tepeleri [(sn, artis_db)] (en güçlü önce)."""
    n = len(db)
    w = int(1.0 / adim)
    adaylar = []
    for i in range(w, n - 1):
        if db[i] < max(db[max(0, i - w):i + w + 1]):
            continue
        k = sorted(db[max(0, i - 30):i])
        med = k[len(k) // 2] if k else db[i]
        art = db[i] - med
        if art >= min_artis and db[i] > -45:
            adaylar.append((art, i * adim))
    adaylar.sort(reverse=True)
    sec = []
    for art, t in adaylar:
        if all(abs(t - s) >= aralik_sn for s, _ in sec) and all(abs(t - y) >= aralik_sn / 2 for y in yasak):
            sec.append((t, art))
        if len(sec) >= en_cok:
            break
    return sec


def plan_kur(D, kare, tepki, olay_sn, hook_sn, db, adim, kelimeler, a, rng, yorum_sayisi):
    """Kaynak süresi D, kare süresi, tepki {'baslangic_sn','bitis_sn','tepe_sn'}, olay_sn|None, hook_sn|None -> plan dict."""
    t0, t1 = tepki["baslangic_sn"], tepki["bitis_sn"]
    d = t1 - t0
    # kanca
    hd = rng.uniform(*a["kanca_sn"])
    hook_kaynak = "neden_olay" if hook_sn is not None else "tepki"
    hc = hook_sn if hook_sn is not None else tepki.get("tepe_sn", t0)
    hs = max(0.0, hc - 0.4)
    if hook_sn is None and db:
        # tepki kancası sessiz anla başlamasın: tepeden geriye bak, sessizleşen son noktadan hemen sonra başla
        tp = int(hc / adim)
        seviye = max(db[max(0, tp - 2):tp + 6] or [-60.0])
        hs = max(0.0, hc - 0.25)
        for i in range(min(tp, len(db) - 1), max(0, tp - int(1.2 / adim)) - 1, -1):
            if db[i] < seviye - 14:
                hs = max(0.0, (i + 1) * adim - 0.05)
                break
    he = min(D, hs + hd)
    hs = max(0.0, he - hd)
    hd = he - hs
    # ana akış penceresi
    ana = a["ana_maks_sn"]
    if D <= ana:
        m0, m1 = 0.0, D
    else:
        m1 = min(D, max(t1, olay_sn or t1) + 6.0)
        m0 = max(0.0, m1 - ana)
    # tepki tekrar (kuyruk)
    y = a["yorum"]
    ilk, aralik = rng.uniform(*y["ilk_sn"]), rng.uniform(*y["aralik_sn"])
    mod = y.get("mod", "sirali")
    kb = t0
    if mod == "sirali":
        C = max(d, ilk + (yorum_sayisi - 1) * aralik + y["son_ek_sn"]) if yorum_sayisi else d
    else:
        # son alan: tepki klibi kısaysa kaynak doğal sürsün (donuk kare yalnız kaynak bitince); kaynak yetmezse başlangıç geri alınır
        C = float(a.get("son_alan_sn", 2.5))
        if C > 0:
            if kb + C > D:
                kb = max(0.0, D - C)
            C = min(C, D - kb)
    # boşluk kesimi
    koru = [(t0 - 1.0, t1 + 1.0)]
    if olay_sn is not None:
        koru.append((olay_sn - a["bosluk"]["olay_once_sn"], olay_sn + a["bosluk"]["olay_sonra_sn"]))
    kesilen = []
    parcalar = [(m0, m1)]
    if a["bosluk"]["aktif"]:
        ses = _bos.sessiz_araliklar(db, adim, kelimeler, a["bosluk"]["esik_db"], a["bosluk"]["min_sn"])
        min_kalan = max(0.0, a["min_toplam_sn"] - hd - C)
        parcalar = _bos.kesim_plani((m0, m1), ses, koru, a["bosluk"]["pay_sn"], 0.5, min_kalan, kare)
        if not parcalar:
            parcalar = [(m0, m1)]
        imle = m0
        for pa, pb in parcalar + [(m1, m1)]:
            if pa - imle > 0.01:
                kesilen.append({"kaynak_bas": round(imle, 2), "kaynak_bit": round(pa, 2), "sure_sn": round(pa - imle, 2)})
            imle = pb
    ana_sure = sum(b - x for x, b in parcalar)
    # zoom
    zm = a["zoom"]
    zoomlar = {"kanca": [], "ana": [], "kuyruk": []}
    if zm["aktif"]:
        oran = lambda: rng.uniform(*zm["oran"])
        sur = lambda: rng.uniform(*zm["sure_sn"])
        rp = zm["rampa_sn"]
        zoomlar["kanca"].append((0.0, hd, oran() * 0.8, hd * 0.5))
        adaylar = [(t0, t0 + max(sur(), min(d, 2.4)), oran())]
        for tp, _art in tepe_bul(db, adim, zm["en_cok"] - 1, yasak=[(t0 + t1) / 2]):
            adaylar.append((max(m0, tp - 0.4), max(m0, tp - 0.4) + sur(), oran()))
        for s, e, A in adaylar:
            os_, oe = _bos.kaynaktan_cikti(parcalar, s), _bos.kaynaktan_cikti(parcalar, min(e, m1))
            if os_ is not None and oe is not None and oe - os_ > 0.8:
                zoomlar["ana"].append((os_, oe, A, rp))
        zq = (0.15, 0.15 + max(sur(), d), oran(), rp)
        if C > 0.6:
            zoomlar["kuyruk"].append((zq[0], min(zq[1], C), zq[2], zq[3]))
    return {"kanca": {"kaynak": hook_kaynak, "saniye": round(hc, 2), "bas": round(hs, 3), "bit": round(he, 3), "sure": round(hd, 3)},
            "ana": {"pencere": [round(m0, 3), round(m1, 3)], "parcalar": parcalar, "kesilen": kesilen, "sure": round(ana_sure, 3)},
            "kuyruk": {"bas": round(kb, 3), "sure": round(C, 3), "mod": mod if C > 0 else "yok", "yorum_ilk_sn": round(ilk, 3), "yorum_aralik_sn": round(aralik, 3)},
            "zoom": zoomlar, "toplam": round(hd + ana_sure + C, 3)}


# ---------- yerleşim + filtre ----------

def _kare_alan(kutu, W, H, yer):
    """Yüz kamerası kutusundan kamera bloğu + oyun kırpması."""
    kw, kh, kx, ky = kutu["w"], kutu["h"], kutu["x"], kutu["y"]
    r = min(yer["kamera_maks_en"] / kw, yer["kamera_maks_boy"] / kh)
    cw, ch = int(kw * r) // 2 * 2, int(kh * r) // 2 * 2
    oyun_en = int(round(min(W, H * 1080 / yer["oyun_boy"]) / 2) * 2)
    orta = (W - oyun_en) // 2
    if kx + kw / 2 < W / 2:
        gx = max(orta, min(kx + kw + 28, W - oyun_en))
    else:
        gx = min(orta, max(kx - 28 - oyun_en, 0))
    return {"cw": cw, "ch": ch, "cx": (1080 - cw) // 2, "cy": yer["kamera_ust"], "gw": oyun_en, "gh": H, "gx": int(gx) // 2 * 2}


def filtre_kur(ctx, plan, yer_png, ses_var):
    """ffmpeg filter_complex metni. Girdiler: 0 kesit (ana, select), 1 kesit (kanca, -ss/-t), 2 kesit (kuyruk), 3.. yorum PNG."""
    G, Y, F = ctx["G"], ctx["Y"], ctx["fps"]
    W, H, dikey, kutu, yer = ctx["W"], ctx["H"], ctx["dikey"], ctx["kutu"], ctx["yer"]
    f = []
    eps = 0.5 / ctx["fps_f"]

    def yerlesim(girdi, ad, zex):
        """girdi: kareleri hazır akış etiketi -> [ad] (1080x1920 yuv420p)."""
        zw = lambda w: f"w='trunc({w}*{zex}/2)*2':h='trunc({{h}}*{zex}/2)*2'"
        if dikey:
            f.append(f"[{girdi}]scale={G}:{Y}:force_original_aspect_ratio=increase,crop={G}:{Y},"
                     f"scale=w='trunc({G}*{zex}/2)*2':h='trunc({Y}*{zex}/2)*2':eval=frame:flags=bicubic,crop={G}:{Y},setsar=1,format=yuv420p[{ad}]")
            return
        bg = (f"scale={G//4}:{Y//4}:force_original_aspect_ratio=increase,crop={G//4}:{Y//4},gblur=sigma={yer['arka_plan_bulaniklik']},"
              f"eq=brightness={yer['arka_plan_parlaklik']},scale={G}:{Y}:flags=bicubic,setsar=1")
        if kutu:
            k = ctx["kamera"]
            f.append(f"[{girdi}]split=3[{ad}b][{ad}g][{ad}c]")
            f.append(f"[{ad}b]{bg}[{ad}bg]")
            f.append(f"[{ad}c]crop={kutu['w']}:{kutu['h']}:{kutu['x']}:{kutu['y']},scale={k['cw']}:{k['ch']}:flags=lanczos,setsar=1[{ad}cam]")
            gh = yer["oyun_boy"]
            f.append(f"[{ad}g]crop={k['gw']}:{k['gh']}:{k['gx']}:0,scale=w='trunc({G}*{zex}/2)*2':h='trunc({gh}*{zex}/2)*2':eval=frame:flags=bicubic,"
                     f"crop={G}:{gh},setsar=1[{ad}oyun]")
            f.append(f"[{ad}bg][{ad}cam]overlay={k['cx']}:{k['cy']}[{ad}o1]")
            f.append(f"[{ad}o1][{ad}oyun]overlay=0:{yer['oyun_ust']},format=yuv420p[{ad}]")
        else:
            fh = int(round(G * H / W / 2) * 2)
            f.append(f"[{girdi}]split=2[{ad}b][{ad}f]")
            f.append(f"[{ad}b]{bg}[{ad}bg]")
            f.append(f"[{ad}f]scale=w='trunc({G}*{zex}/2)*2':h='trunc({fh}*{zex}/2)*2':eval=frame:flags=bicubic,crop={G}:{fh},setsar=1[{ad}fg]")
            f.append(f"[{ad}bg][{ad}fg]overlay=0:{yer['yatay_video_ust']},format=yuv420p[{ad}]")

    # --- kanca (girdi 1) ---
    kn, an_, kq = plan["kanca"], plan["ana"], plan["kuyruk"]
    f.append(f"[1:v]setpts=PTS-STARTPTS,fps={F},trim=duration={kn['sure']:.3f},setpts=PTS-STARTPTS[kv]")
    yerlesim("kv", "K", zoom_ifade(plan["zoom"]["kanca"]))
    # --- ana (girdi 0) ---
    sel = "+".join(f"gte(t,{a-eps:.4f})*lt(t,{b-eps:.4f})" for a, b in an_["parcalar"])
    f.append(f"[0:v]fps={F},select='{sel}',setpts=N/({F})/TB[av]")
    yerlesim("av", "A", zoom_ifade(plan["zoom"]["ana"]))
    # --- kuyruk / son alan (girdi 2) ---
    kuyruk_var = kq["sure"] > 0.05
    cur = "Q"
    gir = ctx["yorum_giris"]
    if kuyruk_var:
        pad = max(0.0, kq["bas"] + kq["sure"] - ctx["D"]) + 0.2
        f.append(f"[2:v]setpts=PTS-STARTPTS,fps={F},tpad=stop_mode=clone:stop_duration={pad:.2f},trim=duration={kq['sure']:.3f},setpts=PTS-STARTPTS[qv]")
        yerlesim("qv", "Q", zoom_ifade(plan["zoom"]["kuyruk"]))
    if kuyruk_var and ctx.get("yagmur"):
        L = ctx["yagmur"]
        f.append(f"[{L}:v]format=rgba,setpts=PTS-STARTPTS[yl]")
        f.append("[Q][yl]overlay=0:0:format=auto:eof_action=pass,format=yuv420p[Qy]")
        cur = "Qy"
    for i, y in enumerate([] if ctx.get("yagmur") or not kuyruk_var else yer_png):
        T = kq["yorum_ilk_sn"] + i * kq["yorum_aralik_sn"]
        f.append(f"[{3+i}:v]format=rgba,scale={y['w']}:{y['h']},loop=loop=-1:size=1,setpts=N/({F})/TB,"
                 f"trim=duration={kq['sure']+1:.2f},fade=in:st={T:.2f}:d={gir}:alpha=1[c{i}]")
        f.append(f"[{cur}][c{i}]overlay=x='(W-w)/2':y='{y['y']}-{ctx['yorum_kayma']}*max(0,1-(t-{T:.2f})/{gir})':"
                 f"enable='gte(t,{T:.2f})':format=auto[m{i}]")
        cur = f"m{i}"
    if kuyruk_var:
        f.append(f"[{cur}]format=yuv420p[Qf]")
    # --- ses ---
    if ses_var:
        fmt = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
        g = ctx["gecis_ses"]
        f.append(f"[1:a]{fmt},asetpts=PTS-STARTPTS,apad,atrim=duration={kn['sure']:.3f},asetpts=PTS-STARTPTS,"
                 f"afade=t=in:d={g},afade=t=out:st={max(0, kn['sure']-g):.3f}:d={g}[ka]")
        n = len(an_["parcalar"])
        if n == 1:
            a, b = an_["parcalar"][0]
            f.append(f"[0:a]{fmt},atrim={a:.4f}:{b:.4f},asetpts=PTS-STARTPTS[aa]")
        else:
            f.append(f"[0:a]{fmt},asplit={n}" + "".join(f"[s{i}]" for i in range(n)))
            for i, (a, b) in enumerate(an_["parcalar"]):
                f.append(f"[s{i}]atrim={a:.4f}:{b:.4f},asetpts=PTS-STARTPTS,afade=t=in:d={g},afade=t=out:st={max(0, b-a-g):.4f}:d={g}[p{i}]")
            f.append("".join(f"[p{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[aa]")
        if kuyruk_var:
            qa = "qa0" if ctx.get("yagmur_ses") else "qa"
            f.append(f"[2:a]{fmt},asetpts=PTS-STARTPTS,apad,atrim=duration={kq['sure']:.3f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d={g},afade=t=out:st={max(0, kq['sure']-g):.3f}:d=0.08[{qa}]")
            if ctx.get("yagmur_ses"):
                f.append(f"[{ctx['yagmur']}:a]{fmt},asetpts=PTS-STARTPTS,apad,atrim=duration={kq['sure']:.3f},asetpts=PTS-STARTPTS[tk]")
                f.append("[qa0][tk]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[qa]")
            f.append("[K][ka][A][aa][Qf][qa]concat=n=3:v=1:a=1[cv][aout]")
        else:
            f.append("[K][ka][A][aa]concat=n=2:v=1:a=1[cv][aout]")
    else:
        f.append("[K][A][Qf]concat=n=3:v=1:a=0[cv]" if kuyruk_var else "[K][A]concat=n=2:v=1:a=0[cv]")
    son = "cv"
    if ctx.get("ass"):
        f.append(f"[cv]ass='{ctx['ass']}'[vout]")
    else:
        f.append("[cv]null[vout]")
    return ";".join(f)


# ---------- servis ----------

def _tepki_oku(klasor, kesit, bilgi, db, adim, a_tepki, olay_sn=None):
    """Ses varsa kesitin KENDİ ses tepesi (kesit başı sessizliği aday değil; olay anı biliniyorsa onun çevresi: -14..+8 sn).
    Ses yoksa uretim_medya.json'daki tepki, o da yoksa varsayılan."""
    if db:
        aralik = (max(0.0, olay_sn - 14.0), olay_sn + 8.0) if olay_sn is not None else None
        t = _tepki.tepki_bul(db, adim, a_tepki["sure_sn"], a_tepki["onceki_sn"], a_tepki["sicrama_agirlik"], a_tepki["onset_pay_sn"],
                             a_tepki.get("bas_min_sn", 2.0), aralik)
        return t, "ses analizi (olay çevresi)" if aralik else "ses analizi"
    j = _json(Path(klasor) / "uretim_medya.json").get("tepki") or {}
    if isinstance(j.get("baslangic_sn"), (int, float)) and isinstance(j.get("bitis_sn"), (int, float)):
        return {"baslangic_sn": j["baslangic_sn"], "bitis_sn": j["bitis_sn"], "tepe_sn": j.get("tepe_sn", j["baslangic_sn"] + 0.25)}, "uretim_medya.json"
    return {"baslangic_sn": 0.0, "bitis_sn": min(1.5, bilgi["sure_sn"]), "tepe_sn": 0.3}, "varsayılan (ses yok)"


def _hook_oku(klasor, D):
    j = _json(Path(klasor) / "neden_olay.json")
    s = j.get("saniye")
    metin = ""
    try:
        metin = (Path(klasor) / "hook.txt").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    if isinstance(s, (int, float)) and 0 < s < D:
        return float(s), metin
    return None, metin


def _guncel_mi(klasor, anahtar):
    mp4, js = Path(klasor) / "oto_edit.mp4", Path(klasor) / "oto_edit.json"
    if not (mp4.is_file() and js.is_file()):
        return False
    d = _json(js)
    if d.get("anahtar") != anahtar or d.get("durum") != "tamam":
        return False
    mt = mp4.stat().st_mtime
    girdi = [Path(klasor) / "kesit.mp4"] + list((Path(klasor) / "yorumlar").glob("*.png")) + list((Path(klasor) / "yorumlar" / "yagmur").glob("*.png"))
    return all(p.stat().st_mtime <= mt for p in girdi if p.exists())


def oto_edit_uret(olay_klasoru, ayar=None, ilerleme=None, iptal=None):
    """Olay klasöründeki kesit.mp4'ten oto_edit.mp4 üretir (kesit.mp4'e dokunmaz). -> sonuç dict (durum: tamam|hata|atlandi|iptal).
    Ayar önceliği: varsayılan < config.yaml oto_edit < `ayar`. iptal: threading.Event ya da çağrılabilir (True dönünce iptal); iptalde ffmpeg/whisper
    alt süreç ağaçları sonlandırılır, yarım çıktılar silinir, durum 'iptal' (oto_edit.json yazılmaz; önceki tam çıktı varsa korunur)."""
    with _KILIT:
        iptal_ayarla(iptal)
        try:
            return _uret(Path(olay_klasoru), ayar_birlestir(ayar), ilerleme)
        finally:
            iptal_ayarla(None)


def _uret(klasor, a, ilerleme):
    t_basla = time.time()
    sonuc = {"surum": SURUM, "durum": "uretiliyor", "hatalar": [], "uyarilar": []}
    jyol = klasor / "oto_edit.json"

    def bildir(adim, yuzde):
        if ilerleme:
            try:
                ilerleme(adim, int(yuzde))
            except Exception:
                pass

    def bitir(durum):
        sonuc["durum"] = durum
        sonuc["islem_sn"] = round(time.time() - t_basla, 1)
        if durum not in ("atlandi", "iptal"):
            try:
                _yaz_json(jyol, sonuc)
            except OSError:
                pass
        bildir({"hata": "hata", "iptal": "iptal"}.get(durum, "bitti"), 100)
        log(f"oto_edit {klasor.name}: {durum} {sonuc['islem_sn']}s {sonuc['hatalar']}")
        return sonuc

    kesit = klasor / "kesit.mp4"
    ass_yazildi = []
    bildir("basliyor", 0)
    if iptal_mi():
        return bitir("iptal")
    if not kesit.is_file():
        sonuc["hatalar"].append("kesit.mp4 yok")
        return bitir("hata")
    ayar_ozet = {k: v for k, v in a.items() if k != "zorla"}
    anahtar = hashlib.sha1(json.dumps(ayar_ozet, sort_keys=True, default=str).encode()).hexdigest()[:16]
    sonuc["anahtar"] = anahtar
    if not a["zorla"] and _guncel_mi(klasor, anahtar):
        d = _json(jyol)
        d["durum_not"] = "zaten güncel, atlandı"
        bildir("bitti", 100)
        return {**d, "durum": "atlandi"}
    try:
        bilgi = kesit_bilgisi(kesit)
        v = bilgi["video"]
        if not v:
            raise RuntimeError("videoda görüntü akışı yok")
        D = bilgi["sure_sn"]
        sonuc["kaynak"] = {"sure_sn": D, "genislik": v["genislik"], "yukseklik": v["yukseklik"], "fps": round(v["fps"], 3), "ses": bool(bilgi["ses"])}
        seed = a["tohum"] if a["tohum"] is not None else zlib.crc32(klasor.name.encode())
        rng = random.Random(seed)
        sonuc["tohum"] = seed
        fps_f = v["fps"]
        # 1) ses analizi
        bildir("ses_analiz", 3)
        db, adim = [], 0.1
        if bilgi["ses"]:
            db = _tepki.enerji_serisi(kesit, adim)
        from .ayar import AYAR
        olay_sn = olay_sn_oku(klasor)
        tepki, tepki_kaynak = _tepki_oku(klasor, kesit, bilgi, db, adim, AYAR["tepki"], olay_sn)
        hook_sn, hook_metin = _hook_oku(klasor, D)
        if a["kanca_kaynak"] != "kanca_ani":
            hook_sn = None
        # 2) kelimeler (altyazı + konuşma var mı)
        kelimeler, k_not = [], "kapalı"
        if a["altyazi"]["aktif"] and bilgi["ses"]:
            bildir("transkript", 8)
            if a["altyazi"]["kelimeler"] is not None:
                kelimeler, k_not = a["altyazi"]["kelimeler"], "verilen"
            else:
                kelimeler, k_not = _alt.kelimeler_al(kesit, klasor / "oto_edit_kelimeler.json")
        # 3) yüz kamerası
        iptal_kontrol()
        bildir("yuz_kamerasi", 20)
        kutu, k_kaynak = None, "yok"
        if v["yukseklik"] > v["genislik"]:
            k_kaynak = "dikey kaynak"
        elif a["yuz_kutusu"] == "yok" or not a["yuz_ara"] and a["yuz_kutusu"] is None:
            k_kaynak = "kapalı"
        elif a["yuz_kutusu"]:
            from . import yuz_kamera
            kutu, k_kaynak = yuz_kamera.kutu_coz(a["yuz_kutusu"], v["genislik"], v["yukseklik"]), "elle"
        else:
            from . import yuz_kamera
            kutu = yuz_kamera.bul(kesit, v["genislik"], v["yukseklik"])
            k_kaynak = "otomatik" if kutu else "bulunamadı"
        # 4) plan
        iptal_kontrol()
        bildir("plan", 24)
        mod = a["yorum"]["mod"]
        pngler = []
        if mod == "yagmur":
            yd = Path(a["yorum"]["yagmur_klasor"] or (klasor / "yorumlar" / "yagmur"))
            pngler = sorted(yd.glob("*.png")) if yd.is_dir() else []
            if not pngler:
                pngler = sorted((klasor / "yorumlar").glob("*.png"))
            if not pngler:
                mod = "yok"
                sonuc["uyarilar"].append("yorum PNG'si yok: yağmur yerine son alan boş (tepki tekrar)")
        elif mod == "sirali":
            yk = a["yorum"]["klasor"] or (klasor / "yorumlar")
            pngler = sorted(Path(yk).glob("*.png"))[: a["yorum"]["en_cok"]] if Path(yk).is_dir() else []
        a = {**a, "yorum": {**a["yorum"], "mod": mod}}
        plan = plan_kur(D, 1.0 / fps_f, tepki, olay_sn, hook_sn, db, adim, kelimeler, a, rng, len(pngler))
        if plan["toplam"] < a["min_toplam_sn"] - 0.5:
            sonuc["uyarilar"].append(f"toplam {plan['toplam']} sn < {a['min_toplam_sn']} (kaynak kısa)")
        G, Y = a["genislik"], a["yukseklik"]
        yer = a["yerlesim"]
        dikey = v["yukseklik"] > v["genislik"]
        ctx = {"G": G, "Y": Y, "fps": v["fps_kesir"], "fps_f": fps_f, "W": v["genislik"], "H": v["yukseklik"], "dikey": dikey, "D": D,
               "kutu": kutu, "yer": yer, "yorum_giris": 0.25, "yorum_kayma": 45, "gecis_ses": a["gecis_ses_sn"]}
        if kutu:
            ctx["kamera"] = _kare_alan(kutu, v["genislik"], v["yukseklik"], yer)
        yorum_ay = {"dikey_yorum_ust": yer["yorum_ust_kamerali"] if kutu else yer["yorum_ust_yatay"],
                    "dikey_yorum_alt": yer["yorum_alt_kamerali"] if kutu else yer["yorum_alt_yatay"],
                    "yorum_maks_genislik": yer["yorum_maks_genislik"], "yorum_aralik_px": yer["yorum_aralik_px"]}
        yer_png = yorum_yerlesim(pngler, yorum_ay, True) if mod == "sirali" and pngler else []
        yagmur_bilgi, katman_yol = None, klasor / "oto_edit.yagmur.gecici.mov"
        ses_yagmur = bool(a["yorum"]["ses"]) and bool(bilgi["ses"])
        # 5) altyazı (ASS) — çıktı zamanına eşle
        parcalar_alt, kanca_o, ana_o = [], plan["kanca"], plan["ana"]
        ass_yolu = None
        if kelimeler:
            ac = a["altyazi"]
            kw = [w for w in kelimeler if kanca_o["bas"] <= w["b"] and w["e"] <= kanca_o["bit"]]
            parcalar_alt += _alt.gruplar([{**w, "b": w["b"] - kanca_o["bas"], "e": w["e"] - kanca_o["bas"]} for w in kw], ac["kelime_en_az"], ac["kelime_en_cok"])
            mw = []
            for w in kelimeler:
                ob, oe = _bos.kaynaktan_cikti(ana_o["parcalar"], w["b"]), _bos.kaynaktan_cikti(ana_o["parcalar"], w["e"])
                if ob is not None and oe is not None and oe >= ob:
                    mw.append({**w, "b": kanca_o["sure"] + ob, "e": kanca_o["sure"] + oe})
            parcalar_alt += _alt.gruplar(mw, ac["kelime_en_az"], ac["kelime_en_cok"])
            ust = yer["altyazi_ust_dikey"] if dikey else (yer["altyazi_ust_kamerali"] if kutu else yer["altyazi_ust_yatay"])
            ass_yolu = _alt.ass_yaz(klasor / "oto_edit.ass", parcalar_alt, G, Y, ac["boyut"], ust)
            ctx["ass"] = ass_yolu
            ass_yazildi.append(ass_yolu)
        # 6) kodla
        hedef_g = klasor / "oto_edit.gecici.mp4"
        sure = plan["toplam"]
        ses_var = bool(bilgi["ses"])
        kq, kn = plan["kuyruk"], plan["kanca"]

        if mod == "yagmur" and plan["kuyruk"]["sure"] > 0.05:
            from . import yagmur as _yg
            iptal_kontrol()
            bildir("yorum_yagmuru", 26)
            yt = a["yorum"]["tohum"] if a["yorum"]["tohum"] is not None else seed
            yagmur_bilgi = _yg.katman_uret(pngler, katman_yol, plan["kuyruk"]["sure"] + 0.15, v["fps_kesir"], yt, a["yorum"]["dolsun"],
                                           ses_yagmur, G, Y, iptal_kontrol=iptal_kontrol)
            ctx["yagmur"] = 3
            ctx["yagmur_ses"] = ses_yagmur

        def komut(nv):
            girdi = ["-threads", "2", "-f", "mov", "-i", str(kesit),
                     "-threads", "2", "-ss", f"{kn['bas']:.3f}", "-t", f"{kn['sure']+0.1:.3f}", "-f", "mov", "-i", str(kesit),
                     "-threads", "2", "-ss", f"{kq['bas']:.3f}", "-t", f"{min(kq['sure'], max(0.1, D-kq['bas']))+0.1:.3f}", "-f", "mov", "-i", str(kesit)]
            if ctx.get("yagmur"):
                girdi += ["-i", str(katman_yol)]
            for y in yer_png:
                girdi += ["-i", y["png"]]
            c = girdi + ["-filter_complex_threads", "2", "-filter_complex", filtre_kur(ctx, plan, yer_png, ses_var), "-map", "[vout]"]
            if ses_var:
                c += ["-map", "[aout]"]
            c += video_kodlayici(a["crf"], a["preset"], nv) + ["-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709"]
            if ses_var:
                c += ["-c:a", "aac", "-b:a", a["ses_bit_hizi"], "-ar", "48000"]
            return c + ["-t", f"{sure:.3f}", "-movflags", "+faststart", "-f", "mp4", str(hedef_g)]

        iptal_kontrol()
        bildir("kodlama", 28)
        kodla_calistir(komut, "oto_edit", sure, lambda y: bildir("kodlama", 28 + y * 0.7))
        if not mp4_mu_gecerli(hedef_g):
            raise RuntimeError("üretilen oto_edit doğrulanamadı")
        out = kesit_bilgisi(hedef_g)
        ov = out["video"]
        dog = {"genislik": ov["genislik"], "yukseklik": ov["yukseklik"], "fps": round(ov["fps"], 3), "sure_sn": out["sure_sn"], "ses": out["ses"]["codec"] if out["ses"] else None}
        if (ov["genislik"], ov["yukseklik"]) != (G, Y) or abs(out["sure_sn"] - sure) > 0.8:
            raise RuntimeError(f"doğrulama: beklenmeyen çıktı {dog} (beklenen {G}x{Y}, {sure:.1f} sn)")
        os.replace(hedef_g, klasor / "oto_edit.mp4")
        katman_yol.unlink(missing_ok=True)
        z = lambda ad, liste: [{"bolum": ad, "bas_sn": round(s, 2), "bit_sn": round(e, 2), "oran": round(A, 3)} for s, e, A, _r in liste]
        sonuc.update({
            "durum": "tamam", "dosya": str(klasor / "oto_edit.mp4"), "sure_sn": out["sure_sn"], "dogrulama": dog,
            "tepki": {**tepki, "kaynak": tepki_kaynak}, "olay_sn": olay_sn,
            "kanca": {**plan["kanca"], "metin": hook_metin},
            "bolumler": [{"ad": "kanca", "kaynak_bas": kn["bas"], "kaynak_bit": kn["bit"], "cikti_bas": 0.0, "cikti_bit": kn["sure"]},
                         {"ad": "olay", "kaynak_pencere": ana_o["pencere"], "cikti_bas": kn["sure"], "cikti_bit": round(kn["sure"] + ana_o["sure"], 3)},
                         {"ad": "son_alan", "mod": kq["mod"], "kaynak_bas": kq["bas"], "cikti_bas": round(kn["sure"] + ana_o["sure"], 3), "cikti_bit": plan["toplam"]}],
            "kesimler": ana_o["kesilen"], "tutulan_parcalar": ana_o["parcalar"],
            "zoom": z("kanca", plan["zoom"]["kanca"]) + z("olay", plan["zoom"]["ana"]) + z("tepki_yorum", plan["zoom"]["kuyruk"]),
            "altyazi": {"durum": k_not, "kelime": len(kelimeler), "grup": len(parcalar_alt), "dosya": ass_yolu,
                        "gruplar": [{"bas_sn": round(g["b"], 2), "bit_sn": round(g["e"], 2), "metin": g["metin"]} for g in parcalar_alt]},
            "yerlesim": {"tur": "dikey kaynak" if dikey else ("yuz_kamerali" if kutu else "yatay_bulanik"),
                         "yuz_kutusu": kutu, "yuz_kutusu_kaynak": k_kaynak,
                         "kamera_blogu": ctx.get("kamera"), "tuval": [G, Y]},
            "yorum_yagmuru": ({"tohum": a["yorum"]["tohum"] if a["yorum"]["tohum"] is not None else seed, "adet": yagmur_bilgi["adet"],
                               "kaplama": yagmur_bilgi["kaplama"], "kaplama_plan": yagmur_bilgi["kaplama_plan"], "son_alan_sn": kq["sure"],
                               "ses": ses_yagmur} if yagmur_bilgi else None),
            "yorumlar": ([{"png": pngler[l["i"]].name, "dusus_sn": round(kn["sure"] + ana_o["sure"] + l["t"], 2), "yon": l["yon"], "aci": l["aci"]}
                          for l in yagmur_bilgi["plan"]] if yagmur_bilgi else
                         [{"png": Path(y["png"]).name, "y": y["y"], "dusus_sn": round(kn["sure"] + ana_o["sure"] + kq["yorum_ilk_sn"] + i * kq["yorum_aralik_sn"], 2)}
                          for i, y in enumerate(yer_png)]),
            "kodlayici": "nvenc" if "nvenc" in " ".join(video_kodlayici(1, "veryfast", True)) else "libx264",
            "ayar": ayar_ozet,
        })
        return bitir("tamam")
    except Iptal:
        log(f"oto_edit {klasor.name}: iptal edildi")
        (klasor / "oto_edit.gecici.mp4").unlink(missing_ok=True)
        (klasor / "oto_edit.yagmur.gecici.mov").unlink(missing_ok=True)
        (klasor / "oto_edit_kelimeler.gecici").unlink(missing_ok=True)
        for y in ass_yazildi:
            Path(y).unlink(missing_ok=True)
        return bitir("iptal")
    except Exception as e:
        log(f"oto_edit HATA {klasor}: {e}")
        sonuc["hatalar"].append(str(e)[:400])
        (klasor / "oto_edit.gecici.mp4").unlink(missing_ok=True)
        (klasor / "oto_edit.yagmur.gecici.mov").unlink(missing_ok=True)
        return bitir("hata")


def kuyruk_girisi(klasor, ilerleme=None, ayar=None):
    """Mevcut üretim akışına (kesit_isle sonrası) bağlanacak giriş: kesit ve (varsa) yorumlar hazırsa oto edit üretir; güncelse atlar.
    Hatada exception FIRLATMAZ (dict döner)."""
    k = Path(klasor)
    if not (k / "kesit.mp4").is_file():
        return {"durum": "atlandi", "durum_not": "kesit.mp4 yok", "hatalar": []}
    return oto_edit_uret(k, ayar, ilerleme)
