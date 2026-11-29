"""Olay Anı çekirdek paketi.

Paket her içe aktarıldığında (arayüz, dinleyici, tünel/kesit servisleri) Windows'ta alt süreçlerin konsol
penceresi açması engellenir; bkz. `gizli_surec`."""
from . import gizli_surec as _gizli_surec

_gizli_surec.kur()
