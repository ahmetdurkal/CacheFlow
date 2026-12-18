import json
import socket
from unittest.mock import patch

import pytest

from cacheflow import client, healthcheck
from cacheflow.__main__ import main
from cacheflow.engine import CacheEngine
from cacheflow.server import answer, execute_text
from cacheflow.ui import HELP


def test_offline_session(capsys):
    commands = ["", "HELP", "SET dil Türkçe", "GET dil", "GET yok", "INCR dil", "PING", "EXIT"]
    with patch("builtins.input", side_effect=commands):
        main()
    output = capsys.readouterr().out
    assert HELP in output
    assert 'OK\n"Türkçe"\n(nil)\nHata · ' in output
    assert output.endswith("PONG\n")


@pytest.mark.parametrize("command", ["PING\nGET a", "ü" * (client.MAX_LINE // 2 + 1)])
def test_invalid_request_sends_nothing(command):
    sock, peer = socket.socketpair()
    with sock, peer, sock.makefile("rwb") as stream:
        with pytest.raises(ValueError, match="bayt"):
            client.request(stream, command)


def test_client_recovers_after_server_error(capsys):
    sock, peer = socket.socketpair()
    sock.settimeout(2)
    peer.settimeout(2)
    with sock, peer, patch("socket.create_connection", return_value=sock):
        peer.sendall(b'{"error":"invalid"}\n{"result":"PONG"}\n')
        with patch("builtins.input", side_effect=["BAD", "PING", "EXIT"]):
            client.main()
        with peer.makefile("rb") as incoming:
            assert incoming.read(9) == b"BAD\nPING\n"
    assert capsys.readouterr().out.endswith("Hata · invalid\nPONG\n")


def test_server_disconnect():
    sock, peer = socket.socketpair()
    with sock, peer, sock.makefile("rwb") as stream:
        peer.shutdown(socket.SHUT_WR)
        with pytest.raises(ConnectionError):
            client.request(stream, "PING")


@pytest.mark.parametrize("reply", [b"+PONG\r\n", b"-ERR\r\n"])
def test_health_probe(reply):
    sock, peer = socket.socketpair()
    sock.settimeout(2)
    peer.settimeout(2)
    with sock, peer, patch("socket.create_connection", return_value=sock):
        peer.sendall(reply)
        if reply.startswith(b"-"):
            with pytest.raises(SystemExit, match="PONG"):
                healthcheck.main()
        else:
            healthcheck.main()
        with peer.makefile("rb") as incoming:
            assert incoming.read(14) == b"*1\r\n$4\r\nPING\r\n"


@pytest.mark.parametrize("command", ["SAVE", "AOFINFO", "REWRITE"])
def test_admin_error_is_preserved_in_json(command):
    engine = CacheEngine()
    with pytest.raises(ValueError) as exc:
        execute_text(engine, command)
    assert json.loads(answer(engine, command.encode())) == {"error": str(exc.value)}
