#!/bin/sh
export CACHEFLOW_PORT=6386
export CACHEFLOW_MAX_BYTES=16
unset CACHEFLOW_AOF CACHEFLOW_SNAPSHOT
exec "$(dirname "$0")/Sunucu.command"
