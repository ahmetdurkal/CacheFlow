"""A loopback-only TCP server. Each connection shares one in-memory store."""

import asyncio
import json
import os
from pathlib import Path

from .aof import Journal, LogError, replay
from .commands import CommandResult, execute
from .engine import DEFAULT_CAPACITY, DEFAULT_MAX_BYTES, CacheEngine
from .persistence import SnapshotError, load, save
from .resp import Session, error, read_request

HOST = "127.0.0.1"
PORT = int(os.environ.get("CACHEFLOW_PORT", "6380"))
MAX_LINE = 16_384


def execute_text(
    engine: CacheEngine, command: str, path: Path | None = None, journal: Journal | None = None
) -> CommandResult:
    """Handle server-only commands and delegate ordinary operations."""
    action = command.strip().upper()
    if action in {"AOFINFO", "REWRITE"}:
        if journal is None:
            raise ValueError("Bu komut AOF sunucusu gerektirir.")
        if action == "REWRITE":
            return journal.rewrite(engine)
        return {
            "bytes": journal.size,
            "keys": len(engine.keys()),
            "auto_at_bytes": journal.threshold,
        }
    if action == "SAVE":
        if engine.record:
            raise ValueError("AOF açık. Değişiklikler zaten kaydediliyor.")
        if path is None:
            raise ValueError("Bu sunucuda kalıcılık kapalı.")
        save(engine, path)
        return "OK"
    return execute(engine, command)


def answer(
    engine: CacheEngine, line: bytes, path: Path | None = None, journal: Journal | None = None
) -> bytes:
    """One UTF-8 command in, one newline-delimited JSON object out."""
    try:
        command = line.decode("utf-8")
        reply: dict[str, object] = {"result": execute_text(engine, command, path, journal)}
    except OSError as exc:
        reply = {"error": f"Kayıt başarısız: {exc.strerror or str(exc)}"}
    except UnicodeDecodeError:
        reply = {"error": "Komut UTF-8 olmalı."}
    except ValueError as exc:
        reply = {"error": str(exc)}
    return (json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8")


async def handle_client(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    engine: CacheEngine,
    path: Path | None = None,
    journal: Journal | None = None,
) -> None:
    peer = writer.get_extra_info("peername")
    print(f"Bağlandı · {peer}")
    mode = None
    session = Session(engine)
    try:
        while True:
            try:
                line = await reader.readline()
                if not line.endswith(b"\n"):
                    break
                if mode is None:
                    mode = "resp" if line.startswith(b"*") else "text"
                if mode == "resp":
                    reply = session.reply(await read_request(reader, line))
                else:
                    reply = answer(engine, line, path, journal)
            except asyncio.IncompleteReadError:
                break
            except ValueError:
                writer.write(
                    error("invalid RESP frame")
                    if mode == "resp"
                    else b'{"error":"Komut 16384 bayti asamaz."}\n'
                )
                await writer.drain()
                break
            writer.write(reply)
            await writer.drain()
    except ConnectionError:
        pass
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except ConnectionError:
            pass
        print(f"Ayrıldı · {peer}")


async def start_server(
    port: int = PORT,
    *,
    capacity: int = DEFAULT_CAPACITY,
    max_bytes: int = DEFAULT_MAX_BYTES,
    engine: CacheEngine | None = None,
    path: Path | None = None,
    journal: Journal | None = None,
) -> asyncio.Server:
    if engine is None:
        engine = CacheEngine(capacity=capacity, max_bytes=max_bytes)
    if path is not None:
        load(engine, path)

    async def connect(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        await handle_client(reader, writer, engine, path, journal)

    bind = os.environ.get("CACHEFLOW_BIND", HOST)
    server = await asyncio.start_server(connect, bind, port, limit=MAX_LINE)
    loop = asyncio.get_running_loop()

    next_save = loop.time() + 30

    retry_after = 0.0

    def sweep() -> None:
        nonlocal next_save, retry_after
        if server.is_serving():
            engine.purge_expired()
            if journal and loop.time() >= retry_after:
                try:
                    if journal.needs_rewrite():
                        print("Otomatik AOF yenileme", journal.rewrite(engine))
                except OSError as exc:
                    retry_after = loop.time() + 30
                    print(f"AOF yenilenemedi: {exc}")
            if path and loop.time() >= next_save:
                if engine.dirty:
                    try:
                        save(engine, path)
                    except OSError as exc:
                        print(f"Otomatik kayıt başarısız: {exc}")
                next_save = loop.time() + 30
            loop.call_later(1, sweep)

    loop.call_later(1, sweep)
    return server


async def serve() -> None:
    capacity = int(os.environ.get("CACHEFLOW_CAPACITY", DEFAULT_CAPACITY))
    max_bytes = int(os.environ.get("CACHEFLOW_MAX_BYTES", DEFAULT_MAX_BYTES))
    engine = CacheEngine(capacity=capacity, max_bytes=max_bytes)
    location = os.environ.get("CACHEFLOW_SNAPSHOT")
    path = Path(location) if location else None
    aof = os.environ.get("CACHEFLOW_AOF")
    if path and aof:
        raise LogError("Aynı anda tek kalıcılık modu seç.")
    journal = Journal(Path(aof)) if aof else None
    try:
        if journal:
            try:
                engine.restore(replay(journal.stream))
            except ValueError as exc:
                raise LogError(str(exc)) from exc
            engine.record = journal.append
        await run_server(engine, capacity, path, journal)
    finally:
        if journal:
            journal.close()


async def run_server(
    engine: CacheEngine, capacity: int, path: Path | None, journal: Journal | None
) -> None:
    server = await start_server(engine=engine, path=path, journal=journal)
    async with server:
        bind = server.sockets[0].getsockname()[0]
        print(
            f"CacheFlow 0.10 · Sunucu hazır · {bind}:{PORT} · LRU {capacity} kayıt · {engine.max_bytes} bayt"
        )
        if journal:
            print(f"AOF · {journal.path} · {len(engine.keys())} kayıt")
            print("Her değişiklik otomatik kaydedilir. Ctrl+C ile kapat.")
        elif path:
            print(f"Snapshot · {path} · {len(engine.keys())} kayıt")
            print("SAVE ile şimdi kaydet. Ctrl+C kaydeder ve kapatır.")
        else:
            print("Geçici mod. Ctrl+C sunucuyu durdurur ve verileri siler.")
        try:
            await server.serve_forever()
        finally:
            if path:
                try:
                    save(engine, path)
                except OSError as exc:
                    raise SnapshotError(f"Kapanışta kayıt başarısız: {exc}") from exc


def main() -> None:
    try:
        asyncio.run(serve())
    except (SnapshotError, LogError) as exc:
        raise SystemExit(str(exc)) from exc
    except KeyboardInterrupt:
        print("\nSunucu kapandı.")
    except ValueError as exc:
        raise SystemExit(
            "CACHEFLOW_CAPACITY ve CACHEFLOW_MAX_BYTES pozitif tam sayı olmalı."
        ) from exc
    except OSError as exc:
        raise SystemExit(f"Sunucu açılamadı · {HOST}:{PORT} · {exc}") from exc


if __name__ == "__main__":
    main()
