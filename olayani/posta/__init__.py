"""Sabit webhook adresi: kullanıcının ücretsiz Cloudflare hesabında çalışan "posta kutusu" (Worker + Durable Object).

Kick → https://<ad>.<hesap>.workers.dev/kick/webhook (HİÇ değişmez) → kutu → (WebSocket, içeriden dışarı) → bu bilgisayar.
Bilgisayar kapalı/uykudaysa mesajlar kutuda 36 saat bekler, açılınca teslim edilir. Tünel gerekmez.
  worker.js   Cloudflare tarafı      kur.py   resmi Cloudflare API ile kurulum      istemci.py   bu bilgisayardaki alıcı
"""
