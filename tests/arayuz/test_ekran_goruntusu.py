"""8: ekran görüntüleri (GERÇEK veri kopyası) -> scratchpad/ss_test/. Boş/tek renkli olmadığını doğrular."""
import pytest

from conftest import SS_KLASOR


def _renk_sayisi(img):
    img = img.scaled(160, 100)
    return len({img.pixel(x, y) for x in range(img.width()) for y in range(img.height())})


@pytest.mark.parametrize("boyut", [(1280, 800), (1920, 1080)], ids=lambda b: f"{b[0]}x{b[1]}")
@pytest.mark.parametrize("sayfa", ["ana", "yayinci"])
def test_ekran_goruntusu(pencere_yap, qtbot, boyut, sayfa):
    SS_KLASOR.mkdir(parents=True, exist_ok=True)
    p = pencere_yap(boyut)
    if sayfa == "yayinci":
        p.yayinciya_git("rraenee"); s = p.sayfa("yayinci")
        qtbot.waitUntil(lambda: s.chat.mesaj_sayisi() > 0, timeout=10000)
    qtbot.wait(1200)
    img = p.grab().toImage()
    assert (img.width(), img.height()) == boyut
    assert _renk_sayisi(img) > 40
    assert img.save(str(SS_KLASOR / f"{sayfa}_{boyut[0]}x{boyut[1]}.png"))
