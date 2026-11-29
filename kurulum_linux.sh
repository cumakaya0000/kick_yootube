#!/usr/bin/env bash
set -euo pipefail

if [[ "$(id -u)" -eq 0 ]]; then
    echo "Bu betiği sudo ile değil, normal kullanıcı olarak çalıştır. Gerekli paket adımlarında sudo istenir."
    exit 1
fi

PROJE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJE"

if [[ -f /etc/arch-release ]]; then
    sudo pacman -Syu --needed git python python-pip ffmpeg mpv cloudflared
    PYTHON=python
elif [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    if [[ "${ID:-}" != "ubuntu" ]]; then
        echo "Desteklenen dağıtımlar Arch Linux ve Ubuntu. Bulunan: ${PRETTY_NAME:-bilinmiyor}"
        exit 1
    fi
    sudo apt-get update
    sudo apt-get install -y git python3 python3-venv python3-pip ffmpeg mpv ca-certificates curl
    sudo install -d -m 0755 /usr/share/keyrings
    curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg \
        | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
    printf '%s\n' \
        'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' \
        | sudo tee /etc/apt/sources.list.d/cloudflared.list >/dev/null
    sudo apt-get update
    sudo apt-get install -y cloudflared
    PYTHON=python3
else
    echo "Desteklenen dağıtımlar Arch Linux ve Ubuntu."
    exit 1
fi

[[ -f config.yaml ]] || cp config.example.yaml config.yaml
[[ -f .env ]] || cp .env.example .env
"$PYTHON" -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python kur.py

echo
echo "Kurulum tamamlandı. Uygulamayı başlatmak için:"
echo "  .venv/bin/python uygulama.py"
