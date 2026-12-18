#!/bin/sh
export CACHEFLOW_PORT=6383
export CACHEFLOW_SNAPSHOT="$(cd "$(dirname "$0")" && pwd)/data/cacheflow.json"
exec "$(dirname "$0")/Sunucu.command"
