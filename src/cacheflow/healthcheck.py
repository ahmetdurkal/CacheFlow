"""Probe a running server using the RESP wire protocol."""

import socket

from .server import HOST, PORT


def main() -> None:
    with socket.create_connection((HOST, PORT), timeout=2) as sock:
        sock.sendall(b"*1\r\n$4\r\nPING\r\n")
        with sock.makefile("rb") as stream:
            if stream.readline(64) != b"+PONG\r\n":
                raise SystemExit("CacheFlow did not reply with PONG")


if __name__ == "__main__":
    main()
