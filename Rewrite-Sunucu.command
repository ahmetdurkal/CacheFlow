#!/bin/sh
export CACHEFLOW_PORT=6385
export CACHEFLOW_AOF="$(cd "$(dirname "$0")" && pwd)/data/rewrite.aof"
exec "$(dirname "$0")/Sunucu.command"
