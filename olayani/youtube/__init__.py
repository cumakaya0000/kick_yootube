# Mantık cumakaya0000/kick (Apache-2.0) YouTube servislerinden uyarlanmıştır; kod yeniden yazılmıştır.
"""YouTube entegrasyonu (HEDEF D servis katmanı). Arayüz yalnız buradaki ad alanlarını kullanır:
kimlik, panel, kuyruk, yukleme, kucuk_resim, oneri, kota, sinirlar, guvenlik. Ayrıntı: docs/servis_api.md 'YouTube'."""
from . import guvenlik, kimlik, kota, kucuk_resim, kuyruk, oneri, panel, sinirlar, yukleme  # noqa: F401
