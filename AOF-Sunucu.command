#!/bin/sh
export CACHEFLOW_PORT=6384
export CACHEFLOW_AOF="$(cd "$(dirname "$0")" && pwd)/data/cacheflow.aof"
exec "$(dirname "$0")/Sunucu.command"
