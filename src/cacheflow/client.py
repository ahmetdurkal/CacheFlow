"""One interactive terminal sends one command at a time."""

import json
import socket
from typing import Protocol

from .server import HOST, MAX_LINE, PORT
from .ui import prompt


class RequestStream(Protocol):
    def write(self, data: bytes, /) -> int | None: ...
    def flush(self) -> None: ...
    def readline(self) -> bytes: ...


def request(stream: RequestStream, command: str) -> object:
    data = command.encode("utf-8")
    if b"\n" in data or len(data) > MAX_LINE:
        raise ValueError(f"Tek satırda en fazla {MAX_LINE} bayt gönderilebilir.")
    stream.write(data + b"\n")
    stream.flush()
    line = stream.readline()
    if not line:
        raise ConnectionError("Sunucu bağlantıyı kapattı.")
    reply = json.loads(line)
    if "error" in reply:
        raise ValueError(reply["error"])
    return reply["result"]


def main() -> None:
    try:
        with socket.create_connection((HOST, PORT), timeout=10) as sock:
            with sock.makefile("rwb") as stream:
                print(f"CacheFlow 0.10 · İstemci · {HOST}:{PORT}")
                print("EXIT yalnızca bu bağlantıyı kapatır. Veriler sunucuda kalır.")
                prompt(lambda line: request(stream, line))
    except ConnectionRefusedError:
        raise SystemExit("Önce Sunucu.command dosyasını aç.") from None
    except OSError as exc:
        raise SystemExit(f"Bağlantı kesildi · {exc}") from None


if __name__ == "__main__":
    main()
