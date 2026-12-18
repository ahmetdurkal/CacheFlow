#!/bin/sh
export CACHEFLOW_PORT=6382
export CACHEFLOW_CAPACITY=3
exec "$(dirname "$0")/Sunucu.command"
