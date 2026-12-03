"""Yüz kamerası kutusu bulma (hafif, OpenCV'siz): kareler arası SABİT kenarlar (kutunun çerçevesi) + kutu içinde ten rengi
+ kutu içinde hareket. Yoksa None. Elle düzeltme için kutu_coz() (yuz_kutusu parametresi) kullanılır."""
import numpy as np

from .arac import calistir

OR_W, OR_H = 480, 270
TEN_EN_COK = 0.6      # gerçek kameralar ~0,07-0,3; tümü ten renginde kutu = oyun haritası/kum/duvar


def kareler(kesit, en_cok=36):
    """Anahtar karelerden 480x270 RGB dizisi (n,270,480,3)."""
    r = calistir(["ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file", "-skip_frame", "nokey", "-f", "mov", "-i", str(kesit),
                  "-an", "-fps_mode", "passthrough", "-vf", f"scale={OR_W}:{OR_H}:flags=area", "-frames:v", str(en_cok), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                 ikili=True, timeout=180)
    n = len(r.stdout) // (OR_W * OR_H * 3)
    if r.returncode != 0 or n < 4:
        return None
    return np.frombuffer(r.stdout[: n * OR_W * OR_H * 3], dtype=np.uint8).reshape(n, OR_H, OR_W, 3)


def _bul(F):
    f = F.astype(np.float32)
    g = f[..., 0] * 0.299 + f[..., 1] * 0.587 + f[..., 2] * 0.114
    gx = np.abs(np.diff(g, axis=2))             # dikey çizgi kenarları  (n,H,W-1)
    gy = np.abs(np.diff(g, axis=1))             # yatay çizgi kenarları  (n,H-1,W)
    ex = (gx > 14).mean(0) >= 0.75
    ey = (gy > 14).mean(0) >= 0.75
    ex = np.pad(ex, ((0, 0), (0, 1)))
    ey = np.pad(ey, ((0, 1), (0, 0)))
    ex = ex | np.roll(ex, 1, 1) | np.roll(ex, -1, 1)   # 1 px dilate
    ey = ey | np.roll(ey, 1, 0) | np.roll(ey, -1, 0)
    cx = np.pad(np.cumsum(ex, axis=0), ((1, 0), (0, 0))).astype(np.float32)   # cx[y,x] = üstten toplam
    cy = np.pad(np.cumsum(ey, axis=1), ((0, 0), (1, 0))).astype(np.float32)
    m = f.mean(0)
    cb = 128 - 0.168736 * m[..., 0] - 0.331264 * m[..., 1] + 0.5 * m[..., 2]
    cr = 128 + 0.5 * m[..., 0] - 0.418688 * m[..., 1] - 0.081312 * m[..., 2]
    ten = ((cb > 77) & (cb < 127) & (cr > 133) & (cr < 173)).astype(np.float32)
    ci = np.pad(np.cumsum(np.cumsum(ten, 0), 1), ((1, 0), (1, 0)))
    hareket = np.abs(np.diff(g, axis=0)).mean(0)                              # piksel başına zaman farkı
    hi = np.pad(np.cumsum(np.cumsum(hareket, 0), 1), ((1, 0), (1, 0)))

    def alan(ii, x0, y0, x1, y1):
        return ii[y1, x1] - ii[y0, x1] - ii[y1, x0] + ii[y0, x0]

    en = None
    for kose in range(4):
        for x0 in range(0, 110, 2):
            for y0 in range(0, 70, 2):
                for ar in (1.333, 1.5, 1.778):
                    w = np.arange(64, 210, 2)
                    h = np.round(w / ar).astype(int)
                    # kutu köşeye göre: kose 0 sol-üst, 1 sağ-üst, 2 sol-alt, 3 sağ-alt
                    X0 = np.full_like(w, x0) if kose in (0, 2) else OR_W - x0 - w
                    Y0 = np.full_like(w, y0) if kose in (0, 1) else OR_H - y0 - h
                    X1, Y1 = X0 + w, Y0 + h
                    ok = (X0 >= 0) & (Y0 >= 0) & (X1 < OR_W - 1) & (Y1 < OR_H - 1)
                    if not ok.any():
                        continue
                    X0, Y0, X1, Y1, ww, hh = X0[ok], Y0[ok], X1[ok], Y1[ok], w[ok], h[ok]
                    sol = (cx[Y1, X0] - cx[Y0, X0]) / hh
                    sag = (cx[Y1, X1] - cx[Y0, X1]) / hh
                    ust = (cy[Y0, X1] - cy[Y0, X0]) / ww
                    alt = (cy[Y1, X1] - cy[Y1, X0]) / ww
                    mn = np.minimum(np.minimum(sol, sag), np.minimum(ust, alt))
                    ort = (sol + sag + ust + alt) / 4
                    skin = alan(ci, X0, Y0, X1, Y1) / (ww * hh)
                    hk = alan(hi, X0, Y0, X1, Y1) / (ww * hh)
                    puan = ort * (1 + 6 * np.minimum(skin, 0.25))
                    gecerli = (mn >= 0.55) & (ort >= 0.7) & (skin >= 0.03) & (skin <= TEN_EN_COK) & (hk >= 1.2)
                    if not gecerli.any():
                        continue
                    i = int(np.argmax(np.where(gecerli, puan, -1)))
                    if en is None or puan[i] > en[0]:
                        en = (float(puan[i]), int(X0[i]), int(Y0[i]), int(ww[i]), int(hh[i]), float(ort[i]), float(skin[i]))
    return en


def bul(kesit, genislik, yukseklik):
    """-> {'x','y','w','h' (kaynak piksel), 'guven', 'kaynak':'otomatik'} | None. Dikey kaynakta aranmaz."""
    if yukseklik > genislik:
        return None
    F = kareler(kesit)
    if F is None:
        return None
    en = _bul(F)
    if en is None:
        return None
    _p, x, y, w, h, ort, skin = en
    sx, sy = genislik / OR_W, yukseklik / OR_H
    ic = 2  # çerçeve çizgisini dışarıda bırak
    kx, ky = int(round((x + ic) * sx / 2) * 2), int(round((y + ic) * sy / 2) * 2)
    kw, kh = int(round((w - 2 * ic) * sx / 2) * 2), int(round((h - 2 * ic) * sy / 2) * 2)
    return {"x": kx, "y": ky, "w": kw, "h": kh, "guven": round(min(1.0, ort), 2), "ten_orani": round(skin, 3), "kaynak": "otomatik"}


def kutu_coz(kutu, genislik, yukseklik):
    """Elle verilen yuz_kutusu: dict {x,y,w,h} piksel ya da 0-1 oran (hepsi <=1), ya da (x,y,w,h). Geçersizse ValueError."""
    if isinstance(kutu, (list, tuple)):
        kutu = dict(zip("xywh", kutu))
    x, y, w, h = (float(kutu[k]) for k in "xywh")
    if max(x, y, w, h) <= 1.0:
        x, y, w, h = x * genislik, y * yukseklik, w * genislik, h * yukseklik
    x, y, w, h = (int(round(v / 2) * 2) for v in (x, y, w, h))
    x, y = max(0, x), max(0, y)
    w, h = min(w, genislik - x), min(h, yukseklik - y)
    if w < 64 or h < 64 or w > genislik * 0.6 or h > yukseklik * 0.6:
        raise ValueError("yuz_kutusu geçersiz (çok küçük/büyük)")
    return {"x": x, "y": y, "w": w, "h": h, "guven": 1.0, "kaynak": "elle"}
