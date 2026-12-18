import asyncio
import json

import pytest

from cacheflow.engine import CacheEngine
from cacheflow.resp import Session, bulk
from cacheflow.server import HOST, start_server


def run(scenario):
    async def exercise():
        async with await start_server(0) as server:
            port = server.sockets[0].getsockname()[1]
            await asyncio.wait_for(scenario(port), timeout=10)

    asyncio.run(exercise())


def test_bulk_size():
    assert bulk("İzmir") == b"$6\r\n\xc4\xb0zmir\r\n"


def test_protocol_version_is_local():
    db = CacheEngine()
    a, b = Session(db), Session(db)
    assert a.reply([b"HELLO", b"3"]).startswith(b"%7")
    assert a.reply([b"GET", b"x"]) == b"_\r\n"
    assert b.reply([b"GET", b"x"]) == b"$-1\r\n"


def test_fragmented_and_pipelined():
    async def exercise(port):
        reader, writer = await asyncio.open_connection(HOST, port)
        writer.write(b"*3\r\n$3\r\nSET\r\n$1\r\nx\r\n$4\r\na\r")
        await writer.drain()
        await asyncio.sleep(0.01)
        writer.write(b"\nb\r\n*2\r\n$3\r\nGET\r\n$1\r\nx\r\n")
        expected = b"+OK\r\n$4\r\na\r\nb\r\n"
        assert await reader.readexactly(len(expected)) == expected
        writer.close()
        await writer.wait_closed()

    run(exercise)


@pytest.mark.parametrize(
    "bad",
    [
        b"*0\r\n",
        b"*129\r\n",
        b"*1\r\n$16385\r\n",
        b"*1\r\n$-1\r\n",
        b"*1\r\n$4\r\nPING!!",
        b"*2\r\n$1\r\nx\r\n$16384\r\n",
    ],
)
def test_bad_frames(bad):
    async def exercise(port):
        reader, writer = await asyncio.open_connection(HOST, port)
        writer.write(bad)
        assert (await reader.readline()).startswith(b"-ERR ")
        assert await reader.read() == b""
        writer.close()
        await writer.wait_closed()

    run(exercise)


@pytest.mark.parametrize("protocol", [2, 3, None])
def test_real_redis_client(protocol):
    redis = pytest.importorskip("redis.asyncio")

    async def exercise(port):
        opts = {} if protocol is None else {"protocol": protocol}
        async with redis.Redis(host=HOST, port=port, decode_responses=True, **opts) as client:
            assert await client.ping()
            assert await client.set("mesaj", 'İzmir "merhaba"\r\n🚀', ex=30)
            assert await client.get("mesaj") == 'İzmir "merhaba"\r\n🚀'
            assert 0 < await client.ttl("mesaj") <= 30
            assert await client.set("empty", "")
            assert await client.get("empty") == ""
            assert await client.get("missing") is None
            async with client.pipeline(transaction=False) as pipe:
                assert await pipe.set("puan", 10).incr("puan").decr("puan", 3).execute() == [
                    True,
                    11,
                    8,
                ]
            reader, writer = await asyncio.open_connection(HOST, port)
            writer.write(b"GET puan\nINCR puan\n")
            assert json.loads(await reader.readline()) == {"result": "8"}
            assert json.loads(await reader.readline()) == {"result": 9}
            writer.close()
            await writer.wait_closed()
            assert await client.get("puan") == "9"
            assert await client.keys("p*") == ["puan"]
            assert await client.exists("puan", "empty") == 2
            assert await client.delete("puan", "empty") == 2

    run(exercise)


def test_semantic_errors_leave_session_usable():
    session = Session(CacheEngine())
    assert session.reply([b"SET", b"x", b"\xff"]).startswith(b"-ERR ")
    assert session.reply([b"GET", b"x"]) == b"$-1\r\n"
    assert session.reply([b"SET", b"x", b"a"]) == b"+OK\r\n"
    assert session.reply([b"INCRBY", b"x", b"1"]).startswith(b"-ERR ")
    assert session.reply([b"GET", b"x"]) == b"$1\r\na\r\n"


def test_split_delimiter_and_embedded_crlf():
    async def exercise(port):
        reader, writer = await asyncio.open_connection(HOST, port)
        try:
            writer.write(b"*2\r\n$4\r\nECHO\r\n$4\r\na\r\nb\r")
            await writer.drain()
            await asyncio.sleep(0.01)
            writer.write(b"\n*2\r\n$4\r\nECHO\r\n$0\r\n\r\n")
            expected = b"$4\r\na\r\nb\r\n$0\r\n\r\n"
            assert await reader.readexactly(len(expected)) == expected
        finally:
            writer.close()
            await writer.wait_closed()

    run(exercise)
