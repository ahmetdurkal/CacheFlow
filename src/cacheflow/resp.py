"""A bounded subset of RESP2/3 for UTF-8 string commands."""

import asyncio
import itertools

from .commands import dispatch
from .engine import CacheEngine

CRLF = b"\r\n"
MAX_ARGS = 128
MAX_PAYLOAD = 16_384
_ids = itertools.count(1)


class ProtocolError(ValueError):
    """Framing errors require closing the connection."""


def length(header: bytes, prefix: bytes) -> int:
    digits = header[1:-2]
    if not (
        header.startswith(prefix)
        and header.endswith(CRLF)
        and len(digits) <= 8
        and digits.isdigit()
    ):
        raise ProtocolError("invalid length header")
    return int(digits)


async def read_request(reader: asyncio.StreamReader, header: bytes) -> list[bytes]:
    count = length(header, b"*")
    if not 1 <= count <= MAX_ARGS:
        raise ProtocolError("invalid argument count")
    remaining = MAX_PAYLOAD
    args = []
    for _ in range(count):
        size = length(await reader.readline(), b"$")
        if size > remaining:
            raise ProtocolError("request too large")
        remaining -= size
        # The payload may itself contain CRLF.
        # One buffered read per argument, including its two delimiter bytes.
        frame = await reader.readexactly(size + 2)
        if not frame.endswith(CRLF):
            raise ProtocolError("missing CRLF")
        args.append(frame[:-2])
    return args


def bulk(value: str) -> bytes:
    data = value.encode("utf-8")
    return b"$%d\r\n" % len(data) + data + CRLF


def error(message: str) -> bytes:
    return b"-ERR " + message.replace("\r", " ").replace("\n", " ").encode() + CRLF


class Session:
    """Protocol version belongs to the connection; data belongs to the server."""

    def __init__(self, engine: CacheEngine):
        self.engine = engine
        self.version = 2
        self.id = next(_ids)

    def hello(self, args: list[str]) -> bytes:
        if args not in ([], ["2"], ["3"]):
            return b"-NOPROTO unsupported HELLO options\r\n"
        if args:
            self.version = int(args[0])
        header = b"%7\r\n" if self.version == 3 else b"*14\r\n"
        return b"".join(
            [
                header,
                bulk("server"),
                bulk("cacheflow"),
                bulk("version"),
                bulk("0.10.0"),
                bulk("proto"),
                b":%d\r\n" % self.version,
                bulk("id"),
                b":%d\r\n" % self.id,
                bulk("mode"),
                bulk("standalone"),
                bulk("role"),
                bulk("master"),
                bulk("modules"),
                b"*0\r\n",
            ]
        )

    def reply(self, raw: list[bytes]) -> bytes:
        try:
            name, *args = [item.decode("utf-8") for item in raw]
            name = name.upper()
            if name == "HELLO":
                return self.hello(args)
            if name == "CLIENT" and len(args) == 3 and args[0].upper() == "SETINFO":
                return b"+OK\r\n"
            if name == "SELECT" and args == ["0"]:
                return b"+OK\r\n"
            if name == "PING" and not args:
                return b"+PONG\r\n"
            if name in {"PING", "ECHO"} and len(args) == 1:
                return bulk(args[0])
            if name in {"DEL", "EXISTS"} and args:
                action = self.engine.delete if name == "DEL" else self.engine.exists
                return b":%d\r\n" % sum(action(k) for k in args)
            if name not in {"GET", "SET", "INCR", "DECR", "INCRBY", "DECRBY", "KEYS", "TTL"}:
                return error("unsupported command or arguments")
            result = dispatch(self.engine, [name, *args])
            if name == "SET":
                return b"+OK\r\n"
            if result is None:
                return b"_\r\n" if self.version == 3 else b"$-1\r\n"
            if isinstance(result, int):
                return b":%d\r\n" % result
            if isinstance(result, list):
                return b"*%d\r\n" % len(result) + b"".join(map(bulk, result))
            if isinstance(result, str):
                return bulk(result)
            return error("unsupported reply type")
        except UnicodeDecodeError:
            return error("only UTF-8 strings are supported")
        except ValueError as exc:
            return error(str(exc))
        except OSError:
            return error("persistence failed")
