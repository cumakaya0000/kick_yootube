"""libmpv (sistem libav) Qt Multimedia'nın FFmpeg'inden ÖNCE yüklenmeli (yoksa 'undefined symbol: av_gain_map_params_validate').
Açılışta yüklenmesin diye (≈20 MB) tembel: QtMultimedia'yı da mpv'yi de kullanan her yer önce `once()` çağırır."""
_yapildi = [False]


def once():
    if not _yapildi[0]:
        _yapildi[0] = True
        try:
            import mpv      # noqa
        except Exception:       # noqa — python-mpv/libmpv yok: video "kapalı" davranır
            pass
