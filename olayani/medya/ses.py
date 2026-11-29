"""ses_ham (kopya) ve ses_kurgu (48 kHz PCM WAV)."""
from .arac import ffmpeg_calistir

_UZANTI = {"aac": ".m4a", "alac": ".m4a", "mp3": ".mp3", "opus": ".opus", "vorbis": ".ogg", "flac": ".flac",
           "ac3": ".ac3", "eac3": ".eac3"}


def ham_uzanti(codec):
    return _UZANTI.get(codec, ".mka")


def ham_kes(kesit, hedef, ilerle=None, sure=None):
    ffmpeg_calistir(["-f", "mov", "-i", kesit, "-map", "0:a:0", "-vn", "-c:a", "copy", "-f", "ipod" if str(hedef).endswith(".m4a") else
                     {".opus": "opus", ".ogg": "ogg", ".mp3": "mp3", ".flac": "flac", ".ac3": "ac3", ".eac3": "eac3"}.get(
                         "." + str(hedef).rsplit(".", 1)[-1], "matroska"), hedef], "ses_ham", sure, ilerle)


def kurgu_yaz(kesit, hedef, ornekleme=48000, codec="pcm_s16le", ilerle=None, sure=None):
    # kanal sayısı korunur (-ac verilmez)
    ffmpeg_calistir(["-f", "mov", "-i", kesit, "-map", "0:a:0", "-vn", "-ar", ornekleme, "-c:a", codec, "-f", "wav", hedef],
                    "ses_kurgu", sure, ilerle)
