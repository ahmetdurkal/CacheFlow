# CacheFlow

![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB)
[![RESP subset](https://img.shields.io/badge/RESP-2%20%2F%203%20subset-087F72)](docs/reference.md)
[![CI](https://github.com/ahmetdurkal/CacheFlow/actions/workflows/cacheflow.yml/badge.svg?branch=main)](https://github.com/ahmetdurkal/CacheFlow/actions/workflows/cacheflow.yml)
[![Release](https://img.shields.io/github/v/release/ahmetdurkal/CacheFlow)](https://github.com/ahmetdurkal/CacheFlow/releases/latest)

CacheFlow is a small in-memory key-value store built with the Python standard library. Run it in a terminal, share one store across TCP clients, or connect with a Redis client using a subset of RESP2 and RESP3.

**[Command reference](docs/reference.md) · [Benchmarks](benchmarks/README.md) · [Contributing](CONTRIBUTING.md)**

## Try it in a terminal

From the project root on macOS or Linux with Python 3.12+, start a private session without installing anything.

```sh
(cd src && python3 -m cacheflow)
```

The interface messages are in Turkish. Try these commands at the prompt.

```text
cacheflow> SET views 100
OK
cacheflow> INCR views
101
cacheflow> GET views
"101"
cacheflow> EXIT
```

The quotes tell you something about the data model. CacheFlow stores UTF-8 strings. INCR parses the string as an integer, adds one, stores the new string and returns the integer. EXIT discards this private session.

## Share a store across clients

In terminal A, give the server room for two keys.

```sh
(cd src && CACHEFLOW_CAPACITY=2 python3 -m cacheflow.server)
```

In terminal B, connect to the default address `127.0.0.1:6380`.

```sh
(cd src && python3 -m cacheflow.client)
```

Try predicting which key disappears when you insert C.

```text
cacheflow> SET A apple
OK
cacheflow> SET B berry
OK
cacheflow> GET A
"apple"
cacheflow> SET C cherry
OK
cacheflow> KEYS
["A", "C"]
```

Reading A moves it to the most recently used position. B becomes the eviction candidate. Open another client to see the same keys. EXIT disconnects one client. Ctrl+C in terminal A stops the server and clears this temporary store.

## How a request travels

```mermaid
flowchart LR
    CLI[Text client] -->|UTF-8 line| TCP[asyncio server]
    Redis[Redis client] -->|RESP array| TCP
    TCP --> Text[Text parser]
    TCP --> RESP[RESP session]
    Text --> Commands[Command dispatcher]
    RESP --> Commands
    Commands --> Engine[CacheEngine]
    Engine --> RAM[Ordered keys and deadlines]
    Engine -. optional .-> Log[Append-only log]
    Engine -. optional .-> Snap[Snapshot]
```

The [server](src/cacheflow/server.py) chooses a protocol from the first request on each connection. Both routes share the [dispatcher](src/cacheflow/commands.py) and [engine](src/cacheflow/engine.py).

A write can evict several keys to fit the byte budget. The engine plans the evictions first. With the [append-only log](src/cacheflow/aof.py) enabled, it records the write and its evictions together before removing any live keys. A failed journal write therefore leaves those keys in memory. See the [persistence tests](tests/test_aof.py).

## Run with Docker Compose

```sh
docker compose up --build -d --wait
docker compose exec -T cacheflow python -m cacheflow.healthcheck
docker compose exec cacheflow python -m cacheflow.client
```

Compose exposes `127.0.0.1:6388` on the host. The client above runs inside the container on port 6380. After EXIT, run `docker compose down` to stop the service. The named volume retains the append-only log.

For a local experiment, keep the server on loopback. CacheFlow has no authentication or TLS. It supports one database, UTF-8 values and a [limited command set](docs/reference.md). Synchronous disk operations can delay other clients.

## Measured performance

Recorded on an Apple M4 running macOS and Python 3.14.6 over local TCP, with persistence disabled. Each row summarizes three runs of 20,000 requests per operation against 1,000 existing keys with 64-byte values.

| Clients | GET ops/s | GET p99 | SET ops/s | SET p99 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 25,707 | 0.047 ms | 24,876 | 0.047 ms |
| 10 | 93,897 | 0.159 ms | 82,305 | 0.159 ms |
| 100 | 102,564 | 1.279 ms | 84,746 | 1.751 ms |

With 100 clients, GET throughput rose while tail latency increased. These historical measurements exclude expiration, eviction and disk writes. See the [Redis comparison and methodology](benchmarks/README.md), [raw results](benchmarks/results/raw.csv) and [profiling changes](benchmarks/profiling/README.md).
