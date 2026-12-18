# CacheFlow reference

[Quick start](../README.md) · [Source](../src/cacheflow) · [Tests](../tests)

## Install the command-line tools

Run these commands from the project root on macOS or Linux with Python 3.12+. AOF file locking uses the Unix fcntl module.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
cacheflow
```

Use EXIT to leave the private session. Start `cacheflow-server` for a shared store and run `cacheflow-cli` from another terminal with the same environment activated. If port 6380 is busy, set `export CACHEFLOW_PORT=6390` in both terminals before starting either command.

## Commands

Keys and values are case-sensitive UTF-8 strings. Command names are case-insensitive. In the text client, quote values that contain spaces, as in `SET city "New York"`.

| Command | Result or effect |
| --- | --- |
| `PING` | PONG |
| `SET key value [EX seconds]` | Replaces the value and its expiry. Without EX, the new value has no deadline. EX accepts 1 through 2,147,483,647 seconds. |
| `GET key` | String or nil. A hit refreshes LRU order. |
| `TTL key` | Seconds remaining, -1 for no expiration, -2 for a missing key. |
| `DEL key` | 1 if removed, otherwise 0. |
| `EXISTS key` | 1 if present, otherwise 0. Leaves LRU order unchanged. |
| `KEYS [pattern]` | Oldest to newest by use. Case-sensitive shell patterns such as `user:*`. Scans the store. |
| `INCR key`, `DECR key` | Adds or subtracts one. A missing counter starts at zero. |
| `INCRBY key n`, `DECRBY key n` | Adjusts an integer string by n and preserves the expiry. Invalid numbers leave the value unchanged. |

The text interface also accepts MEMORY for payload accounting. HELP and EXIT are handled by the interactive prompt. SAVE, AOFINFO and REWRITE are server commands for the corresponding persistence mode.

## Server configuration

| Environment variable | Default | Purpose |
| --- | --- | --- |
| CACHEFLOW_BIND | 127.0.0.1 | TCP listen address |
| CACHEFLOW_PORT | 6380 | Server and local client port |
| CACHEFLOW_CAPACITY | 1024 | Maximum key count |
| CACHEFLOW_MAX_BYTES | 268435456 | UTF-8 key and value bytes, excluding Python object overhead |
| CACHEFLOW_SNAPSHOT | unset | Snapshot file path |
| CACHEFLOW_AOF | unset | Append-only journal path |
| CACHEFLOW_HOST_PORT | 6388 | Compose host port only |

Both limits must be positive integers. A single oversized entry is rejected. Under pressure the engine purges expired entries before evicting live keys in LRU order. A server sweep also checks for expiry once per second.

## Restart with data

Choose one mode per server. Run one of the following commands from the project root after installation.

```sh
CACHEFLOW_SNAPSHOT=data/demo.json cacheflow-server
```

In the client, run `SET city İzmir` and `SAVE`. Stop the server with Ctrl+C, repeat the same startup command and reconnect. `GET city` should return "İzmir". The server checks for changed data every 30 seconds and saves on orderly shutdown. An abrupt exit can lose changes since the last snapshot.

```sh
CACHEFLOW_AOF=data/demo.aof cacheflow-server
```

In this mode the server appends and syncs changes before acknowledging them. Even a GET can write a TOUCH record if it changes LRU order. AOFINFO shows the file size and rewrite threshold. REWRITE compacts the journal. The automatic threshold starts at 1 MiB and after a rewrite becomes the larger of 1 MiB and twice the compacted size. Use a separate file for each mode.

## Wire formats

The first line selects the protocol for the connection. A leading asterisk selects RESP arrays of bulk strings. Otherwise send one UTF-8 text command per line and read one JSON object per line.

```text
SET city İzmir
{"result": "OK"}
GET city
{"result": "İzmir"}
```

Text commands are limited to 16,384 bytes. RESP accepts up to 128 arguments including the command, with a combined bulk payload of 16,384 bytes. Malformed frames can close the connection. RESP also supports HELLO negotiation, ECHO, PING with a message, multi-key DEL and EXISTS, SELECT 0 and CLIENT SETINFO. Binary values, other databases and general Redis compatibility are outside this subset.

With a temporary server running on port 6380 and the optional redis-py package installed, try the following in Python.

```python
import redis

with redis.Redis(port=6380, protocol=2, decode_responses=True, socket_timeout=5) as db:
    assert db.ping()
    db.set("demo:views", 100)
    assert db.incr("demo:views") == 101
    assert db.get("demo:views") == "101"
```

The [redis-py example](../examples/redis_demo.py) uses port 6387 for its dedicated launcher. For the Compose service use port 6388 from the host.
