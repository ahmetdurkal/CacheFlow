"""Run after starting RESP-Sunucu.command. Requires redis-py."""

import redis

with redis.Redis(
    host="127.0.0.1", port=6387, decode_responses=True, socket_timeout=5, protocol=2
) as db:
    print("PING →", db.ping())
    print("SET →", db.set("demo:sehir", "İzmir"))
    print("GET →", db.get("demo:sehir"))
    db.set("demo:puan", 100)
    print("INCR →", db.incr("demo:puan"))
