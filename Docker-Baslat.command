#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PATH="$HOME/.docker/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if ! docker info >/dev/null 2>&1; then
    echo "Docker Desktop'ı aç. Engine paused yazıyorsa Resume düğmesine bas."
    printf 'Hazır olduğunda Enter tuşuna bas. '
    read -r cevap
fi
docker compose up --build -d --wait --wait-timeout 60
echo "Docker · PING komutunu dene."
echo "EXIT istemciyi kapatır. Sunucuyu durdurmak için Docker-Durdur.command aç."
if [ -t 0 ]; then
    exec docker compose exec cacheflow python -m cacheflow.client
else
    exec docker compose exec -T cacheflow python -m cacheflow.client
fi
