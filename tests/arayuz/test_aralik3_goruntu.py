"""3 Aralık ekran görüntüleri (denetçi için): yalnız OLAYANI_EKRAN=1 ile çalışır; docs/denetim/aralik3_*.png yazar. Sahte servis, gizli bilgi yok."""
import os
from pathlib import Path

import pytest

from test_kick_baglanti_ui import ks  # noqa: F401  (fixture)

pytestmark = pytest.mark.skipif(os.environ.get("OLAYANI_EKRAN") != "1", reason="yalnız görüntü almak için")
HEDEF = Path(__file__).resolve().parents[2] / "docs" / "denetim"


@pytest.mark.parametrize("boyut", [(1280, 720), (800, 600)])
def test_goruntuler(ks, boyut, f2):  # noqa: F811
    p, s, q = ks.p, ks.s, ks.q
    HEDEF.mkdir(parents=True, exist_ok=True)
    p.resize(*boyut); q.wait(300)
    ad = lambda n: str(HEDEF / f"aralik3_{n}_{boyut[0]}x{boyut[1]}.png")
    # 1 Kick (hesap bağlı + kurulum denetimi)
    ks.hesap.update(bagli=True, durum="bagli", kullanici="deneme_hesap")
    s.git("kick"); q.wait(500); s.kick_denetim.denetle(); q.waitUntil(lambda: len(s.kick_denetim.adimlar) == 3, timeout=5000); q.wait(300)
    p.grab().save(ad("kick"))
    # 2 Yayıncılar (onay kartı)
    s.git("yayincilar"); s.yay_giris.setText("yenikanal"); s.yay_ekle_d.click()
    q.waitUntil(lambda: s.yay_onay.isVisibleTo(s), timeout=6000); q.wait(300)
    p.grab().save(ad("yayincilar"))
    s.yay_onay_vazgec.click()
    # 3 Sınırlar
    s.git("sinirlar"); q.wait(500); p.grab().save(ad("sinirlar"))
    # 4 Bağlantı / Tailscale (kurulu, giriş yapılmış, funnel bekliyor)
    ks.ts.update(kurulu=True, calisiyor=True, giris="tamam", arka_uc="Running", adres="https://ornek.tailnet.ts.net", webhook_url="https://ornek.tailnet.ts.net/kick/webhook")
    s.git("baglanti"); q.wait(1200); p.grab().save(ad("baglanti"))
    # 5 Sihirbaz Kick adımı
    from arayuz.sihirbaz import SihirbazDiyalogu
    d = SihirbazDiyalogu(p, adim=1, taklit=False); d.show(); q.wait(1200); d.grab().save(ad("sihirbaz")); d.close()
