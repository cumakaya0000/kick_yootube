"""Faz 0: config.yaml'daki yayıncıları resmi Kick API ile doğrular, kim yayında gösterir."""
from olayani.kick_api import KickAPI, ayar_oku

api = KickAPI()
api.token()
print("Token alındı (resmi API, client credentials).\n")
sluglar = [s.lower() for s in ayar_oku()["yayincilar"]]
bulunan = {k.get("slug", "").lower(): k for k in api.kanallar(sluglar)}
for s in sluglar:
    k = bulunan.get(s)
    if not k:
        print(f"✗ {s:12} Kick'te BULUNAMADI")
        continue
    st = k.get("stream") or {}
    durum = "🔴 CANLI" if st.get("is_live") else "çevrimdışı"
    ek = ""
    if st.get("is_live"):
        ek = f" | izleyici: {st.get('viewer_count')} | başlangıç: {st.get('start_time')} | {k.get('stream_title','')[:50]}"
    print(f"✓ {s:12} id={k.get('broadcaster_user_id')} | {durum}{ek}")
