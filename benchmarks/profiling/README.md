# CacheFlow 0.10 — profiling and optimization

The [patch](changes.patch) shows both changes. [Before](before/profile.txt) and [after](after/profile.txt) use the same in-process RESP workload in [profile_cache.py](../profile_cache.py). After 1,000 warm-up pairs, cProfile traces 20,000 SET/GET pairs without sockets. pstats reports internal and cumulative time. A separate tracemalloc pass measures Python allocations with a fresh engine, 1,000 resident keys and 64-byte values.

| Metric | Before | After |
| --- | ---: | ---: |
| readexactly calls | 200,000 | 100,000 |
| entry_size calls | 60,000 | 40,000 |
| read_request cumulative seconds | 0.414 | 0.365 |
| _store cumulative seconds | 0.065 | 0.045 |
| Total profiled seconds | 0.683 | 0.610 |
| Traced peak bytes | 239,850 | 239,836 |

Each profile is a single diagnostic run. Profiler overhead changes absolute times. Memory figures are traced allocations, not process RSS. No meaningful change in traced peak memory was observed.

## TCP comparison

[Raw runs](raw.csv) and [paired summary](summary.csv) are independent of the instrumented workloads. Apple M4, macOS 26.6.1, Python 3.14.6, redis-benchmark 7.2.7, loopback RESP2, no persistence, 1,000 preloaded keys, 64-byte values, pipeline depth 1. Each of four trials runs both versions in alternating order (AB, BA, AB, BA). Each row uses 1,000 warm-up and 20,000 measured requests. Summary columns use the median of four runs. Percent changes compare median throughput. The short trials do not measure sustained capacity, disk writes, or workloads with frequent expirations and evictions.

## Reproduce

Run these commands at the project root on macOS or Linux with Python 3.12+, patch, ps and redis-benchmark on PATH. Use a temporary copy for the old code. The comparison starts its own temporary servers.

```sh
baseline=$(mktemp -d)
optimized=$(mktemp -d)
cp -R src benchmarks "$optimized/"
patch -d "$optimized" -p1 -R < benchmarks/profiling/refactor.patch
cp -R "$optimized/src" "$baseline/"
patch -d "$baseline" -p1 -R < benchmarks/profiling/changes.patch
python3 "$optimized/benchmarks/profile_cache.py"
python3 "$optimized/benchmarks/compare.py" "$baseline" benchmark-local
```
