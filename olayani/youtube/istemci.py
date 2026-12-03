# Mantık cumakaya0000/kick (Apache-2.0) YouTube servislerinden uyarlanmıştır; kod yeniden yazılmıştır.
"""YouTube API istemcileri: GercekIstemci (googleapiclient, resumable) ve TaklitIstemci (ağsız). Aynı arayüz.
Bu dosyada YouTube'dan bir şey SİLEN çağrı yoktur (bkz. guvenlik.py)."""
import json
import os
import random
import threading
import time
from datetime import timedelta
from pathlib import Path

from . import _ortak as o
from . import kimlik, kota


class Iptal(Exception):
    """Kullanıcı yüklemeyi durdurdu/iptal etti."""


class Kesildi(Exception):
    """Ağ/sunucu hatası; yükleme kaldığı yerden sürdürülebilir."""


# ================================================================= GERÇEK
class GercekIstemci:
    taklit = False

    def __init__(self, cred):
        from googleapiclient.discovery import build
        from google_auth_httplib2 import AuthorizedHttp
        self._http = AuthorizedHttp(cred, http=kimlik.httplib2_http())
        self.yt = build("youtube", "v3", http=self._http, cache_discovery=False)
        self._cred = cred

    # -- okuma
    def kanal(self):
        r = self.yt.channels().list(part="snippet,statistics,contentDetails", mine=True).execute()
        kota.harca("channels.list")
        if not r.get("items"):
            return {"kanal_id": None, "kanal_adi": None, "abone": 0, "izlenme": 0, "video_sayisi": 0, "abone_gizli": False, "yukleme_listesi": None}
        k = r["items"][0]
        s = k.get("statistics", {})
        return {"kanal_id": k["id"], "kanal_adi": k["snippet"].get("title"), "abone": int(s.get("subscriberCount", 0)),
                "izlenme": int(s.get("viewCount", 0)), "video_sayisi": int(s.get("videoCount", 0)),
                "abone_gizli": bool(s.get("hiddenSubscriberCount")),
                "yukleme_listesi": k["contentDetails"]["relatedPlaylists"].get("uploads")}

    def videolar(self, n=10):
        pl = self.kanal().get("yukleme_listesi")
        if not pl:
            return []
        r = self.yt.playlistItems().list(part="contentDetails", playlistId=pl, maxResults=min(50, n)).execute()
        kota.harca("playlistItems.list")
        ids = [i["contentDetails"]["videoId"] for i in r.get("items", [])]
        return self._video_ayrinti(ids)

    def _video_ayrinti(self, ids):
        if not ids:
            return []
        r = self.yt.videos().list(part="snippet,statistics,status", id=",".join(ids[:50])).execute()
        kota.harca("videos.list")
        out = []
        for v in r.get("items", []):
            s = v.get("statistics", {})
            out.append({"id": v["id"], "baslik": v["snippet"]["title"], "tarih": v["snippet"].get("publishedAt"),
                        "gizlilik": v["status"].get("privacyStatus"), "izlenme": int(s.get("viewCount", 0)),
                        "begeni": int(s.get("likeCount", 0)), "yorum": int(s.get("commentCount", 0)),
                        "url": "https://www.youtube.com/watch?v=" + v["id"]})
        return out

    def istatistik(self, ids):
        return {v["id"]: {"izlenme": v["izlenme"], "begeni": v["begeni"], "yorum": v["yorum"]} for v in self._video_ayrinti(ids)}

    def analytics(self, bas, bit):
        """[{gun, izlenme, dakika, ort_sure_sn}] ya da None (erişilemiyorsa). Analytics API kendi kotasındadır."""
        try:
            from googleapiclient.discovery import build
            a = build("youtubeAnalytics", "v2", http=self._http, cache_discovery=False)
            r = a.reports().query(ids="channel==MINE", startDate=bas, endDate=bit, metrics="views,estimatedMinutesWatched,averageViewDuration",
                                  dimensions="day", sort="day").execute()
            return [{"gun": s[0], "izlenme": s[1], "dakika": s[2], "ort_sure_sn": s[3]} for s in r.get("rows", [])]
        except Exception as e:      # noqa
            o.log.info("analytics yok: %s", type(e).__name__)
            return None

    # -- yazma (yalnız yükleme + kapak)
    def _durum_sorgula(self, uri, toplam):
        """Mevcut oturumda sunucunun aldığı bayt. (bayt, tamam_yanit|None); oturum ölmüşse (None, None)."""
        resp, icerik = self._http.request(uri, "PUT", headers={"Content-Range": "bytes */%d" % toplam, "Content-Length": "0"})
        if resp.status in (200, 201):
            return toplam, json.loads(icerik.decode("utf-8"))
        if resp.status == 308:
            rng = resp.get("range")
            return (int(rng.split("-")[-1]) + 1 if rng else 0), None
        return None, None

    def yukle(self, is_, ilerleme, iptal, oturum_uri=None, uri_kaydet=None):
        from googleapiclient.errors import HttpError
        from googleapiclient.http import MediaFileUpload
        yol = is_["video"]
        toplam = os.path.getsize(yol)
        govde = {"snippet": {"title": is_["baslik"], "description": is_.get("aciklama", ""), "tags": is_.get("etiketler") or [],
                             "categoryId": is_.get("kategori", "20"), "defaultLanguage": "tr"},
                 "status": {"privacyStatus": is_["gizlilik_etkin"], "selfDeclaredMadeForKids": False}}
        medya = MediaFileUpload(yol, mimetype="video/mp4", chunksize=o.CHUNK, resumable=True)
        istek = self.yt.videos().insert(part="snippet,status", body=govde, media_body=medya)
        if oturum_uri:
            try:
                bayt, tam = self._durum_sorgula(oturum_uri, toplam)
            except Exception:       # noqa
                raise Kesildi("Oturum sorgulanamadı (ağ).")
            if tam is not None:
                return tam["id"]
            if bayt is not None:
                istek.resumable_uri, istek.resumable_progress = oturum_uri, bayt
        kota.harca("videos.insert")
        deneme = 0
        while True:
            if iptal.is_set():
                raise Iptal()
            try:
                durum, yanit = istek.next_chunk()
                deneme = 0
                if istek.resumable_uri and uri_kaydet:
                    uri_kaydet(istek.resumable_uri)
                if durum:
                    ilerleme(int(durum.resumable_progress), toplam)
                if yanit is not None:
                    ilerleme(toplam, toplam)
                    return yanit["id"]
            except HttpError as e:
                if e.resp.status in (500, 502, 503, 504) and deneme < 8:
                    deneme += 1
                    self._bekle(iptal, min(2 ** deneme, 60))
                    continue
                raise
            except (OSError, ConnectionError, TimeoutError) as e:       # noqa  (ağ kopması dahil)
                if deneme < 8:
                    deneme += 1
                    self._bekle(iptal, min(2 ** deneme, 60))
                    continue
                raise Kesildi("Ağ hatası: %s" % type(e).__name__)

    @staticmethod
    def _bekle(iptal, sn):
        if iptal.wait(sn):
            raise Iptal()

    def kucuk_resim(self, video_id, yol):
        from googleapiclient.http import MediaFileUpload
        self.yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(yol, resumable=False)).execute()
        kota.harca("thumbnails.set")


# ================================================================= TAKLİT
class TaklitIstemci:
    """Ağsız sahte istemci. Durum data/youtube/taklit/ altında (kesintiden devam gösterilebilsin)."""
    taklit = True

    def __init__(self):
        self.k = o.klasor() / "taklit"
        self.k.mkdir(parents=True, exist_ok=True)

    def kanal(self):
        return {"kanal_id": "UCtaklit", "kanal_adi": "Olay Anı Kesit (taklit)", "abone": 1234, "izlenme": 56789, "video_sayisi": 12,
                "abone_gizli": False, "yukleme_listesi": "UUtaklit", "taklit": True}

    def _kayit(self):
        return o.json_oku(self.k / "videolar.json", [])

    def videolar(self, n=10):
        saat = int(time.time() // 3600)
        taban = []
        for i in range(min(n, 5)):
            vid = "taklit%02d" % i
            taban.append({"id": vid, "baslik": "Örnek kesit %d" % (i + 1), "tarih": (o.simdi() - timedelta(hours=6 * (i + 1))).isoformat(timespec="seconds"),
                          "gizlilik": "private", "izlenme": 100 * (i + 1) + (saat % 50) * (5 - i), "begeni": 10 * (i + 1), "yorum": i,
                          "url": "https://www.youtube.com/watch?v=" + vid, "taklit": True})
        return (self._kayit()[::-1] + taban)[:n]

    def istatistik(self, ids):
        by = {v["id"]: v for v in self.videolar(50)}
        return {i: {"izlenme": by[i]["izlenme"], "begeni": by[i]["begeni"], "yorum": by[i]["yorum"]} for i in ids if i in by}

    def analytics(self, bas, bit):
        return None

    def yukle(self, is_, ilerleme, iptal, oturum_uri=None, uri_kaydet=None):
        yol = is_["video"]
        toplam = os.path.getsize(yol)
        dosya = self.k / ("oturum_%s.json" % is_["id"])
        d = o.json_oku(dosya, None)
        yuklenen = d["yuklenen"] if (oturum_uri and d and d.get("uri") == oturum_uri) else 0
        uri = oturum_uri if yuklenen else "taklit://oturum/%s/%d" % (is_["id"], random.randrange(10**6))
        kota.harca("videos.insert")
        adim = max(1, min(o.CHUNK, toplam // 10 or 1))
        bekle = float(os.environ.get("OLAYANI_YOUTUBE_TAKLIT_BEKLE", "0") or 0)
        while yuklenen < toplam:
            if iptal.is_set():
                raise Iptal()
            if bekle and iptal.wait(bekle):
                raise Iptal()
            yuklenen = min(toplam, yuklenen + adim)
            o.json_yaz(dosya, {"uri": uri, "yuklenen": yuklenen, "toplam": toplam})
            if uri_kaydet:
                uri_kaydet(uri)
            ilerleme(yuklenen, toplam)
        vid = "taklit_" + is_["id"]
        kayit = self._kayit()
        kayit.append({"id": vid, "baslik": is_["baslik"], "tarih": o.simdi().isoformat(timespec="seconds"), "gizlilik": is_["gizlilik_etkin"],
                      "izlenme": 0, "begeni": 0, "yorum": 0, "url": "https://www.youtube.com/watch?v=" + vid, "taklit": True})
        o.json_yaz(self.k / "videolar.json", kayit)
        try:
            dosya.unlink()
        except OSError:
            pass
        return vid

    def kucuk_resim(self, video_id, yol):
        if not Path(yol).is_file():
            raise FileNotFoundError(yol)
        kota.harca("thumbnails.set")


# ================================================================= seçici
def istemci_al(taklit_zorla=False):
    """Gerçek istemci (hesap bağlıysa ve taklit istenmediyse) yoksa Taklit. Panel okumaları için; yükleme için bkz. yukleme.yukleme_istemcisi."""
    if taklit_zorla or o.taklit_istendi():
        return TaklitIstemci()
    c = kimlik.kimlik_bilgisi()
    return GercekIstemci(c) if c else TaklitIstemci()
