# CacheFlow 0.10.0 benchmark

Local TCP on Apple M4, macOS 26.6.1 (arm64), Python 3.14.6. Redis server and redis-benchmark 7.2.7 were built locally with MALLOC=libc and BUILD_TLS=no. Both servers ran natively on loopback, one at a time, without persistence. No Docker networking, authentication or TLS.

| Clients | Operation | CacheFlow ops/s | Redis ops/s | CacheFlow P95 ms | CacheFlow P99 ms | Redis P99 ms |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1 | SET | 24,876 | 63,291 | 0.047 | 0.047 | 0.023 |
| 1 | GET | 25,707 | 63,492 | 0.047 | 0.047 | 0.023 |
| 10 | SET | 82,305 | 240,964 | 0.135 | 0.159 | 0.047 |
| 10 | GET | 93,897 | 232,558 | 0.119 | 0.159 | 0.055 |
| 100 | SET | 84,746 | 210,526 | 1.383 | 1.751 | 0.479 |
| 100 | GET | 102,564 | 208,333 | 1.079 | 1.279 | 0.559 |

Each cell is the median of three runs. Each run measures 20,000 requests per operation and concurrency level after 1,000 warm-up requests. SET overwrites existing values. GET reads existing keys. The workload uses 1,000 preloaded keys, 64-byte ASCII values and one outstanding request per connection. Neither expiry nor eviction is triggered. All keys are checked before and after each server run. The tool's optional Redis CONFIG probe is unsupported on CacheFlow.

[Raw runs](results/raw.csv) · [Summary](results/summary.csv)

The largest sampled resident set size was 28.83 MiB for CacheFlow and 7.84 MiB for Redis. The runner polls ps roughly every 50 ms. This includes runtime memory and can miss short peaks. Percentiles are medians of per-run percentiles, not pooled request statistics. These short runs characterize one local setup, not a sustained production capacity or persistence performance.

## Reproduce

Run from the project root with Python 3.12+ and redis-benchmark on PATH. Add redis-server for comparison. The runner starts isolated temporary processes on free local ports. No running database is required.

```sh
python3 benchmarks/run.py
python3 benchmarks/run.py --compare
```

Outputs go to benchmark-local/ by default. Pass --output to change the destination. For longer runs use --requests 100000 --rounds 5. Compare results only under matching conditions.
