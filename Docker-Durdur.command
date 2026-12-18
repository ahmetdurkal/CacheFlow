#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PATH="$HOME/.docker/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
docker compose down
echo "CacheFlow durdu. Docker volume ve içindeki AOF dosyası korundu."
