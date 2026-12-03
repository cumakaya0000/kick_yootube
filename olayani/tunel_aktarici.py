"""Yerel TCP aktarıcı: 127.0.0.1:<port> → HTTP proxy (CONNECT) → hedef:port.

Neden var: bu makinenin proxy dışında internet çıkışı yok; cloudflared ise Cloudflare
kenar sunucusuna (port 7844) bağlanırken proxy ayarını okumuyor. cloudflared'ı bu
aktarıcıya bağlarız, aktarıcı trafiği proxy üzerinden olduğu gibi (şifreli) iletir.
"""
import asyncio
import logging
import sys

from olayani import ag

log = logging.getLogger("aktarici")


async def _boru(okuyucu, yazici):
    try:
        while True:
            veri = await okuyucu.read(65536)
            if not veri:
                break
            yazici.write(veri)
            await yazici.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    finally:
        try:
            yazici.close()
        except Exception:
            pass


def _guncel_proxy(proxy_host, proxy_port, taze=False):
    """Her yeni bağlantıda config/ağ geçidinden güncel proxy; çözülemezse başlangıç argümanı."""
    try:
        if taze:
            ag.tazele()
        p = ag.proxy_adresi()
        if p:
            return ag.host_port(p)
    except Exception:
        pass
    return proxy_host, proxy_port


async def _baglanti(yerel_r, yerel_w, proxy_host, proxy_port, hedef):
    try:
        proxy_host, proxy_port = _guncel_proxy(proxy_host, proxy_port)
        pr, pw = await asyncio.wait_for(asyncio.open_connection(proxy_host, proxy_port), 20)
        pw.write(f"CONNECT {hedef} HTTP/1.1\r\nHost: {hedef}\r\n\r\n".encode())
        await pw.drain()
        cevap = await asyncio.wait_for(pr.readuntil(b"\r\n\r\n"), 20)
        if b" 200" not in cevap.split(b"\r\n", 1)[0]:
            raise ConnectionError(cevap[:80])
    except Exception as e:
        log.warning("proxy CONNECT %s başarısız: %s", hedef, e)
        ag.tazele()   # bir sonraki bağlantı yeni ağ geçidini okusun
        yerel_w.close()
        return
    await asyncio.gather(_boru(yerel_r, pw), _boru(pr, yerel_w))


async def calistir(yerel_port, proxy_host, proxy_port, hedef):
    sunucu = await asyncio.start_server(
        lambda r, w: _baglanti(r, w, proxy_host, proxy_port, hedef), "127.0.0.1", yerel_port)
    log.info("aktarıcı 127.0.0.1:%s → %s (proxy %s:%s)", yerel_port, hedef, proxy_host, proxy_port)
    async with sunucu:
        await sunucu.serve_forever()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    # kullanım: python -m olayani.tunel_aktarici 7844 <proxy_adresi> <proxy_port> region1.v2.argotunnel.com:7844
    asyncio.run(calistir(int(sys.argv[1]), sys.argv[2], int(sys.argv[3]), sys.argv[4]))
