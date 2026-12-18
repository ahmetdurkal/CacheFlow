import asyncio
import json
from contextlib import asynccontextmanager

from cacheflow.server import HOST, MAX_LINE, start_server


@asynccontextmanager
async def session(port):
    reader, writer = await asyncio.open_connection(HOST, port)
    try:
        yield reader, writer
    finally:
        writer.close()
        await writer.wait_closed()


def run(scenario):
    async def exercise():
        async with await start_server(0) as server:
            port = server.sockets[0].getsockname()[1]
            await asyncio.wait_for(scenario(port), timeout=5)

    asyncio.run(exercise())


async def send(pair, cmd):
    reader, writer = pair
    writer.write((cmd + "\n").encode())
    await writer.drain()
    return json.loads(await reader.readline())


def test_shared_store_and_reconnect():
    async def scenario(port):
        async with session(port) as first, session(port) as second:
            assert await send(first, 'SET ad "Çağrı Şen"') == {"result": "OK"}
            assert await send(second, "GET ad") == {"result": "Çağrı Şen"}
        async with session(port) as third:
            assert await send(third, "GET ad") == {"result": "Çağrı Şen"}

    run(scenario)


def test_concurrent_counters():
    async def scenario(port):
        async def worker():
            async with session(port) as pair:
                return [(await send(pair, "INCR score"))["result"] for _ in range(20)]

        values = await asyncio.gather(*(worker() for _ in range(5)))
        assert sorted(n for group in values for n in group) == list(range(1, 101))

    run(scenario)


def test_split_and_pipelined_commands():
    async def scenario(port):
        async with session(port) as (reader, writer):
            writer.write(b"SET x ")
            await writer.drain()
            writer.write(b"42\nGET x\nGET missing\n")
            await writer.drain()
            assert [json.loads(await reader.readline())["result"] for _ in range(3)] == [
                "OK",
                "42",
                None,
            ]

    run(scenario)


def test_error_does_not_disconnect():
    async def scenario(port):
        async with session(port) as pair:
            assert "error" in await send(pair, "SET x")
            assert await send(pair, "PING") == {"result": "PONG"}

    run(scenario)


def test_oversized_line_only_closes_its_connection():
    async def scenario(port):
        async with session(port) as pair:
            assert "error" in await send(pair, "x" * (MAX_LINE + 1))
            assert await pair[0].read() == b""
        async with session(port) as other:
            assert await send(other, "PING") == {"result": "PONG"}

    run(scenario)


def test_shared_ttl():
    async def scenario(port):
        async with session(port) as a, session(port) as b:
            assert await send(a, "SET kod 5821 EX 1") == {"result": "OK"}
            assert await send(b, "GET kod") == {"result": "5821"}
            await asyncio.sleep(1.1)
            assert await send(b, "TTL kod") == {"result": -2}
            assert await send(a, "GET kod") == {"result": None}

    run(scenario)


def test_two_clients_share_lru_order():
    async def exercise():
        async with await start_server(0, capacity=2) as server:
            port = server.sockets[0].getsockname()[1]
            async with session(port) as a, session(port) as b:
                await send(a, "SET x 1")
                await send(a, "SET y 2")
                assert await send(b, "GET x") == {"result": "1"}
                await send(a, "SET z 3")
                assert await send(b, "KEYS") == {"result": ["x", "z"]}

    asyncio.run(asyncio.wait_for(exercise(), timeout=5))
