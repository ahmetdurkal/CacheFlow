"""CPU and Python allocation profiles of the RESP path, excluding sockets."""

import asyncio
import cProfile
import gc
import pstats
import sys
import tracemalloc
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from cacheflow.engine import CacheEngine
from cacheflow.resp import Session, bulk, read_request


async def workload(session, cycles):
    reader = asyncio.StreamReader()
    for i in range(cycles):
        key = bulk(f"cf:{i % 1000:012d}")
        data = bulk(f"{i:064d}")
        reader.feed_data(b"*3\r\n$3\r\nSET\r\n" + key + data + b"*2\r\n$3\r\nGET\r\n" + key)
        for expected in (b"+OK\r\n", data):
            header = await reader.readline()
            reply = session.reply(await read_request(reader, header))
            if reply != expected:
                raise RuntimeError("Wrong reply")


async def main():
    session = Session(CacheEngine())
    await workload(session, 1000)
    with cProfile.Profile() as profiler:
        await workload(session, 20000)
    stats = pstats.Stats(profiler).strip_dirs()
    stats.sort_stats("tottime").print_stats(20)
    stats.sort_stats("cumulative").print_stats(r"(engine|resp|commands|streams)\.py", 24)
    del session, stats, profiler
    gc.collect()
    tracemalloc.start()
    session = Session(CacheEngine())
    await workload(session, 1000)
    initial, _ = tracemalloc.get_traced_memory()
    tracemalloc.reset_peak()
    await workload(session, 20000)
    final, peak = tracemalloc.get_traced_memory()
    snapshot = tracemalloc.take_snapshot()
    tracemalloc.stop()
    print(f"traced bytes: initial={initial} final={final} peak={peak}")
    for entry in snapshot.statistics("lineno")[:6]:
        frame = entry.traceback[0]
        print(Path(frame.filename).name, frame.lineno, entry.size, entry.count)


if __name__ == "__main__":
    asyncio.run(main())
