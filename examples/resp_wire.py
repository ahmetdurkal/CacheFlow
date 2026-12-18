"""Show the bytes on both sides of a single RESP2 exchange."""

import socket

with socket.create_connection(("127.0.0.1", 6387), timeout=5) as sock:
    with sock.makefile("rwb") as wire:
        for args in [("PING",), ("GET", "demo:sehir"), ("GET", "demo:puan")]:
            request = b"*%d\r\n" % len(args)
            for word in args:
                data = word.encode()
                request += b"$%d\r\n" % len(data) + data + b"\r\n"
            print("→", repr(request.decode()))
            wire.write(request)
            wire.flush()
            reply = wire.readline()
            if reply.startswith(b"$") and reply != b"$-1\r\n":
                reply += wire.read(int(reply[1:]) + 2)
            print("←", repr(reply.decode()))
