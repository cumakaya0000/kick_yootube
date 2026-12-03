#!/usr/bin/env bash
# Olay Anı — Linux tek komut kurulum (sudo YOK, her şey kullanıcı klasörüne).
#
#   curl -fsSL https://raw.githubusercontent.com/cumakaya0000/kick_yootube/main/paket/linux/kur.sh | bash
#   bash kur.sh [--otomatik-baslat] [--cuda] [--modeller] [--acma]
#     --acma: kurulum bitince programı açma
#     --modeller: yapay zekâ modellerini de indirir (~5 GB, kaldığı yerden sürer). Yarıda kalırsa komutu aynen tekrar çalıştır.
#   bash kur.sh --kaldir [--veriyi-de-sil]        (kurulumdan sonra: olayani-kaldir [--veriyi-de-sil])
#
# Ortam değişkenleri:
#   OLAYANI_KAYNAK   yerel klasör ya da .tar.gz dosyası/adresi (yerel test; yoksa GitHub'dan indirilir)
#   OLAYANI_ARSIV    indirilecek .tar.gz adresi (varsayılan: depo ana dalı)
#   OLAYANI_DEPO     GitHub "sahip/depo" (varsayılan: cumakaya0000/kick_yootube)
#   XDG_DATA_HOME    kurulum kökü (varsayılan ~/.local/share/olayani); HTTPS_PROXY/HTTP_PROXY/ALL_PROXY saygı görür
# Kurulanlar: <kök>/{app,venv,veri,araclar}, ~/.local/bin/{olayani,olayani-kaldir}, ~/.local/share/applications/olay-ani.desktop, simgeler.
# Kaldırma, kullanıcı verisini (veri/: config, .env, chat kayıtları, modeller, çıktılar) SORMADAN silmez; yalnız --veriyi-de-sil ile siler.
set -euo pipefail

VERI_KOKU="${XDG_DATA_HOME:-$HOME/.local/share}"
KOK="$VERI_KOKU/olayani"
BIN="$HOME/.local/bin"
UYG="$VERI_KOKU/applications"
SIMGELER="$VERI_KOKU/icons/hicolor"
OTO="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/olay-ani.desktop"
DEPO="${OLAYANI_DEPO:-cumakaya0000/kick_yootube}"
BOYUTLAR="16 24 32 48 64 128 256 512"

bilgi() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
uyari() { printf '\033[1;33mUyarı:\033[0m %s\n' "$*" >&2; }
hata()  { printf '\033[1;31mHata:\033[0m %s\n' "$*" >&2; exit 1; }

dene() {   # dene <sayi> komut... : zayıf internette yeniden dener (kaldığı yerden: uv/curl önbelleği ve -C -)
  local n="$1"; shift; local i
  for i in $(seq 1 "$n"); do "$@" && return 0; uyari "Deneme $i/$n başarısız, 5 sn sonra tekrar: $1"; sleep 5; done
  return 1
}

sistem_eksikleri() {   # sudo ÇALIŞTIRMAZ; eksik sistem paketi için TEK komutu yazar
  local id="" like="" eksik=0 pk=""
  [ -r /etc/os-release ] && { id="$(. /etc/os-release; echo "${ID:-}")"; like="$(. /etc/os-release; echo "${ID_LIKE:-}")"; }
  command -v mpv >/dev/null 2>&1 || ldconfig -p 2>/dev/null | grep -q libmpv || eksik=1
  ldconfig -p 2>/dev/null | grep -q 'libpango-1.0' || eksik=1
  [ -x "$KOK/araclar/ffmpeg" ] || command -v ffmpeg >/dev/null 2>&1 || eksik=1
  [ "$eksik" = 0 ] && return 0
  case " $id $like " in
    *" arch "*|*" manjaro "*|*" endeavouros "*) pk="sudo pacman -S --needed ffmpeg mpv pango" ;;
    *" debian "*|*" ubuntu "*) pk="sudo apt install -y ffmpeg libmpv2 libpango-1.0-0 libpangoft2-1.0-0 libegl1 libxkbcommon-x11-0 libdbus-1-3" ;;
    *" fedora "*|*" rhel "*) pk="sudo dnf install -y ffmpeg-free mpv-libs pango libxkbcommon-x11" ;;
    *) pk="(dağıtımına göre) ffmpeg, libmpv, pango paketlerini kur" ;;
  esac
  uyari "Eksik sistem paketleri var (video önizleme/PDF/kesit için gerekli). Bir kez şunu çalıştır (kendin onaylarsın, betik sudo çalıştırmaz):"
  printf '    %s\n' "$pk" >&2
}

arac_indir() {   # arac_indir <ad> <url> : kullanıcı klasörüne (araclar/), kaldığı yerden
  local ad="$1" url="$2"
  mkdir -p "$KOK/araclar"
  dene 4 curl -fL -C - --retry 3 -o "$KOK/araclar/$ad.part" "$url" && mv "$KOK/araclar/$ad.part" "$KOK/araclar/$ad" && chmod 755 "$KOK/araclar/$ad"
}

araclari_hazirla() {   # sistemde yoksa sudo'suz tek dosyalık araçlar
  local mimari; mimari="$(uname -m)"
  if ! command -v cloudflared >/dev/null 2>&1 && [ ! -x "$KOK/araclar/cloudflared" ]; then
    case "$mimari" in x86_64) m=amd64 ;; aarch64|arm64) m=arm64 ;; *) m="" ;; esac
    [ -n "$m" ] && { bilgi "cloudflared indiriliyor (kullanıcı klasörüne)"; arac_indir cloudflared "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$m" || uyari "cloudflared indirilemedi; sonra tekrar çalıştır."; }
  fi
  if ! command -v ffmpeg >/dev/null 2>&1 && [ ! -x "$KOK/araclar/ffmpeg" ] && [ "$mimari" = x86_64 ]; then
    bilgi "ffmpeg yok; statik sürüm indiriliyor (kullanıcı klasörüne, ~100 MB)"
    local t="$TMP/ff.tar.xz"
    if dene 4 curl -fL -C - --retry 3 -o "$t" "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz"; then
      tar -xJf "$t" -C "$TMP" --wildcards '*/bin/ffmpeg' '*/bin/ffprobe' && cp "$TMP"/ffmpeg-*/bin/ffmpeg "$TMP"/ffmpeg-*/bin/ffprobe "$KOK/araclar/" || uyari "ffmpeg açılamadı."
    else uyari "ffmpeg indirilemedi; dağıtım paketiyle kur."; fi
  fi
}

onbellek_yenile() {
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$UYG" >/dev/null 2>&1 || true
  command -v gtk-update-icon-cache  >/dev/null 2>&1 && gtk-update-icon-cache -f -t "$SIMGELER" >/dev/null 2>&1 || true
  command -v kbuildsycoca6          >/dev/null 2>&1 && kbuildsycoca6 --noincremental >/dev/null 2>&1 || true
}

guvenli_kok() {   # rm -rf'den önce: yol gerçekten .../olayani ile mi bitiyor, boş/kök değil mi
  case "$KOK" in */olayani) [ "${#KOK}" -gt 12 ] || hata "Güvensiz kurulum yolu: $KOK" ;; *) hata "Güvensiz kurulum yolu: $KOK" ;; esac
}

# ---------------------------------------------------------------- kaldırma
kaldir() {
  local veriyi_sil=0
  for a in "$@"; do [ "$a" = "--veriyi-de-sil" ] && veriyi_sil=1; done
  guvenli_kok
  bilgi "Olay Anı kaldırılıyor"
  rm -f "$BIN/olayani" "$BIN/olayani-kaldir" "$UYG/olay-ani.desktop" "$OTO"
  for b in $BOYUTLAR; do rm -f "$SIMGELER/${b}x${b}/apps/olay-ani.png"; done
  rm -f "$SIMGELER/scalable/apps/olay-ani.svg"
  local mk; mk="$(command -v xdg-user-dir >/dev/null 2>&1 && xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")"
  rm -f "$mk/olay-ani.desktop"
  rm -rf "$KOK/app" "$KOK/venv" "$KOK/araclar"
  if [ "$veriyi_sil" = 1 ]; then
    rm -rf "$KOK"
    bilgi "Kullanıcı verisi de silindi: $KOK"
  else
    rm -f "$KOK/kur.sh"
    [ -d "$KOK/veri" ] && bilgi "Verin KORUNDU: $KOK/veri  (tamamen silmek için: olayani-kaldir --veriyi-de-sil, ya da elle rm -rf)" || rmdir "$KOK" 2>/dev/null || true
  fi
  onbellek_yenile
  bilgi "Kaldırma bitti."
}

# ---------------------------------------------------------------- kurulum
uv_bul_ya_da_kur() {
  if command -v uv >/dev/null 2>&1; then UV="$(command -v uv)"; return; fi
  for d in "$HOME/.local/bin/uv" "$KOK/uv-bin/uv"; do [ -x "$d" ] && { UV="$d"; return; }; done
  bilgi "uv indiriliyor (kullanıcı klasörüne, sudo yok)"
  command -v curl >/dev/null 2>&1 || hata "curl gerekli."
  curl -fsSL https://astral.sh/uv/install.sh | UV_UNMANAGED_INSTALL="$KOK/uv-bin" UV_NO_MODIFY_PATH=1 sh >/dev/null
  UV="$KOK/uv-bin/uv"; [ -x "$UV" ] || hata "uv kurulamadı (ağ/proxy kontrol et)."
}

kaynagi_hazirla() {   # TMP/kaynak altına kod ağacını koyar
  local src="${OLAYANI_KAYNAK:-}" dst="$TMP/kaynak"
  mkdir -p "$dst"
  if [ -n "$src" ] && [ -d "$src" ]; then
    bilgi "Kaynak: yerel klasör $src"
    tar -C "$src" \
      --exclude=./.git --exclude=./.github --exclude=./.claude --exclude=./.venv --exclude=./data --exclude=./output --exclude=./logs \
      --exclude=./referans --exclude=./docs --exclude=./tests --exclude=./modeller --exclude=./config.yaml --exclude=./.env --exclude='./.env.*' \
      --exclude=__pycache__ --exclude='*.pyc' --exclude='*.gguf' --exclude=./araclar -cf - . | tar -C "$dst" -xf -
    return
  fi
  local arsiv="${OLAYANI_ARSIV:-}"
  [ -n "$src" ] && arsiv="$src"
  [ -n "$arsiv" ] || arsiv="https://github.com/$DEPO/archive/refs/heads/main.tar.gz"
  case "$arsiv" in
    http://*|https://*) bilgi "Kod indiriliyor: $arsiv"; command -v curl >/dev/null 2>&1 || hata "curl gerekli."
                        curl -fSL --retry 3 -o "$TMP/kod.tar.gz" "$arsiv" || hata "Kod indirilemedi: $arsiv"; arsiv="$TMP/kod.tar.gz" ;;
    *) [ -f "$arsiv" ] || hata "Kaynak bulunamadı: $arsiv" ;;
  esac
  tar -xzf "$arsiv" -C "$dst" --strip-components=1
}

kur() {
  local oto=0 cuda=0 modeller=0 ac=1
  for a in "$@"; do case "$a" in --otomatik-baslat) oto=1 ;; --cuda) cuda=1 ;; --modeller) modeller=1 ;; --acma) ac=0 ;; esac; done
  guvenli_kok
  [ "$(id -u)" -ne 0 ] || hata "root olarak çalıştırma; normal kullanıcıyla çalıştır (sudo gerekmez)."
  mkdir -p "$KOK" "$BIN" "$UYG" "$KOK/veri" "$KOK/araclar"
  TMP="$(mktemp -d "${TMPDIR:-/tmp}/olayani-kur.XXXXXX")"; trap 'rm -rf "$TMP"' EXIT
  kaynagi_hazirla
  [ -f "$TMP/kaynak/uygulama.py" ] || hata "Kaynakta uygulama.py yok; arşiv/klasör yanlış."
  # 1) kod
  bilgi "Uygulama kodu kuruluyor: $KOK/app"
  rm -rf "$KOK/app"; mkdir -p "$KOK/app"
  cp -a "$TMP/kaynak/." "$KOK/app/"
  [ -f "$KOK/app/paket/SURUM" ] && cp "$KOK/app/paket/SURUM" "$KOK/app/SURUM"
  cp "$KOK/app/SURUM" "$KOK/app/KURULU" 2>/dev/null || echo kurulu > "$KOK/app/KURULU"
  [ -f "$KOK/veri/config.yaml" ] || cp "$KOK/app/paket/config.varsayilan.yaml" "$KOK/veri/config.yaml" 2>/dev/null || true
  # 2) python + venv (uv)
  uv_bul_ya_da_kur
  bilgi "Python 3.14 + sanal ortam (uv): $KOK/venv"
  "$UV" python find 3.14 >/dev/null 2>&1 || dene 3 "$UV" python install 3.14 >/dev/null 2>&1 || hata "Python 3.14 kurulamadı."
  "$UV" venv --python 3.14 --allow-existing "$KOK/venv" >/dev/null
  bilgi "Paketler kuruluyor (ilk seferde indirme büyük olabilir)"
  dene 4 "$UV" pip install --python "$KOK/venv/bin/python" -r "$KOK/app/requirements.txt" || hata "Paket kurulumu başarısız (ağ/proxy?). Aynı komutu tekrar çalıştır: kaldığı yerden sürer."
  if [ "$cuda" = 1 ]; then dene 3 "$UV" pip install --python "$KOK/venv/bin/python" -r "$KOK/app/requirements-cuda.txt" || uyari "CUDA paketleri kurulamadı (isteğe bağlı)."; fi
  # 3) başlatıcı + kaldırıcı
  cp "$0" "$KOK/kur.sh" 2>/dev/null || cp "$KOK/app/paket/linux/kur.sh" "$KOK/kur.sh"
  chmod 755 "$KOK/kur.sh"
  cat > "$BIN/olayani" <<EOF
#!/bin/sh
# Olay Anı başlatıcı (kur.sh yazdı). Seçenekler: --surum | --duman | --kaldir [--veriyi-de-sil] | (diğerleri uygulamaya gider)
K="$KOK"
export OLAYANI_KURULU=1 OLAYANI_KOK="\$K/veri"
export PATH="\$K/araclar:\$PATH"
cd "\$K/app" || exit 1
case "\$1" in
  --surum) cat "\$K/app/SURUM" 2>/dev/null || echo ?; exit 0 ;;
  --duman) exec "\$K/venv/bin/python" -m olayani.sistem --duman ;;
  --kaldir) shift; exec bash "\$K/kur.sh" --kaldir "\$@" ;;
esac
exec "\$K/venv/bin/python" "\$K/app/uygulama.py" "\$@"
EOF
  printf '#!/bin/sh\nexec bash "%s/kur.sh" --kaldir "$@"\n' "$KOK" > "$BIN/olayani-kaldir"
  chmod 755 "$BIN/olayani" "$BIN/olayani-kaldir"
  # 4) simgeler + .desktop (KDE/GNOME)
  for b in $BOYUTLAR; do
    mkdir -p "$SIMGELER/${b}x${b}/apps"; cp "$KOK/app/paket/simge/olay-ani-$b.png" "$SIMGELER/${b}x${b}/apps/olay-ani.png"
  done
  mkdir -p "$SIMGELER/scalable/apps"; cp "$KOK/app/paket/simge/olay-ani.svg" "$SIMGELER/scalable/apps/olay-ani.svg"
  masaustu_yaz() {  # $1 hedef, $2 ek argüman
    sed -e "s|^Exec=.*|Exec=\"$BIN/olayani\"$2|" -e "s|^Path=.*|Path=$KOK/veri|" "$KOK/app/paket/olay-ani.desktop.sablon" > "$1"
    chmod 644 "$1"
  }
  masaustu_yaz "$UYG/olay-ani.desktop" ""
  if [ "$oto" = 1 ]; then mkdir -p "$(dirname "$OTO")"; masaustu_yaz "$OTO" " --tepside"; fi
  onbellek_yenile
  # 5) doğrulama
  bilgi "Doğrulama"
  "$BIN/olayani" --surum
  "$BIN/olayani" --duman >/dev/null || hata "Kurulum doğrulaması başarısız."
  QT_QPA_PLATFORM=offscreen "$KOK/venv/bin/python" -c "from PySide6.QtWidgets import QApplication; QApplication([]); print('Qt tamam')" \
    || hata "PySide6 açılamadı."
  case ":$PATH:" in *":$BIN:"*) ;; *) uyari "$BIN PATH'inde değil; uygulama menüsünden aç ya da: export PATH=\"$BIN:\$PATH\"" ;; esac
  araclari_hazirla
  sistem_eksikleri
  if [ "$modeller" = 1 ]; then
    bilgi "Modeller indiriliyor (~5 GB; kopsa da aynı komut kaldığı yerden sürer)"
    ( cd "$KOK/app" && OLAYANI_KURULU=1 OLAYANI_KOK="$KOK/veri" PATH="$KOK/araclar:$PATH" "$KOK/venv/bin/python" modelleri_kur.py --pip-yok ) || uyari "Model indirme yarıda kaldı; komutu tekrar çalıştır ya da uygulamadaki sihirbazdan sürdür."
  else
    bilgi "Yapay zekâ modelleri (~5 GB) kurulmadı. İstersen: bash $KOK/kur.sh --modeller  ya da uygulamadaki ilk kurulum sihirbazı."
  fi
  bilgi "Bitti. Uygulama menüsünde 'Olay Anı' diye aranabilir, ya da terminalde: olayani"
  bilgi "Kaldırmak için: olayani-kaldir   (verini silmek için: olayani-kaldir --veriyi-de-sil)"
  if [ "$ac" = 1 ] && { [ -n "${WAYLAND_DISPLAY:-}" ] || [ -n "${DISPLAY:-}" ]; }; then
    bilgi "Program açılıyor; kurulum sihirbazı gerisini anlatır."
    nohup "$BIN/olayani" >/dev/null 2>&1 &
  fi
}

main() {
  case "${1:-}" in
    --kaldir) shift; kaldir "$@" ;;
    -h|--yardim|--help) sed -n '2,18p' "$0" 2>/dev/null || true ;;
    *) kur "$@" ;;
  esac
}
main "$@"
exit $?
