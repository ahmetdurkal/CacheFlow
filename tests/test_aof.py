import json
import os
import socket
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

from cacheflow.aof import Journal, LogError, replay
from cacheflow.engine import CacheEngine


@contextmanager
def session(path, **options):
    log = Journal(path)
    try:
        db = CacheEngine(**options)
        db.restore(replay(log.stream))
        db.record = log.append
        yield db
    finally:
        log.close()


def test_replay_unicode_deletion_and_counters(tmp_path):
    path = tmp_path / "db"
    with session(path) as db:
        db.set("şehir", "İzmir")
        db.set("puan", "10")
        db.increment("puan")
        db.delete("şehir")
    for _ in range(2):
        with session(path) as db:
            assert db.keys() == ["puan"]
            assert db.get("puan") == "11"


def test_expiry_and_eviction_are_not_recalculated(tmp_path):
    path = tmp_path / "db"
    with session(path, capacity=2, clock=lambda: 0, wall_clock=lambda: 100) as db:
        db.set("a", "1")
        db.set("b", "2", 5)
        db.set("c", "3")
    with session(path, capacity=2, wall_clock=lambda: 110) as db:
        assert db.keys() == ["c"]


def test_counter_keeps_original_deadline(tmp_path):
    path = tmp_path / "db"
    with session(path, clock=lambda: 0, wall_clock=lambda: 100) as db:
        db.set("a", "1", 10)
        db.increment("a")
    with session(path, clock=lambda: 5, wall_clock=lambda: 107) as db:
        assert db.ttl("a") == 3
        assert db.get("a") == "2"


def test_lru_survives_restart(tmp_path):
    path = tmp_path / "db"
    with session(path, capacity=2) as db:
        db.set("a", "1")
        db.set("b", "2")
        db.get("a")
    with session(path, capacity=2) as db:
        db.set("c", "3")
        assert db.keys() == ["a", "c"]


def test_partial_tail_is_preserved_separately(tmp_path):
    path = tmp_path / "db"
    with session(path) as db:
        db.set("x", "1")
    with path.open("ab") as out:
        out.write(b'["v1", "SET",')
    with session(path) as db:
        assert db.increment("x") == 2
    assert next(tmp_path.glob("db.partial-*")).read_bytes() == b'["v1", "SET",'
    with session(path) as db:
        assert db.get("x") == "2"


def test_bad_complete_line_stops_recovery(tmp_path):
    path = tmp_path / "db"
    path.write_bytes(b"bad\n")
    with pytest.raises(LogError):
        with session(path):
            pass
    assert path.read_bytes() == b"bad\n"


def test_exclusive_writer(tmp_path):
    path = tmp_path / "db"
    with session(path), pytest.raises(BlockingIOError):
        Journal(path)


def test_disk_failure_does_not_evict(tmp_path, monkeypatch):
    path = tmp_path / "db"
    with session(path, capacity=1) as db:
        db.set("a", "1")
        with monkeypatch.context() as m:

            def fail(fd):
                raise OSError("full")

            m.setattr(os, "fsync", fail)
            with pytest.raises(OSError):
                db.set("b", "2")
        assert db.keys() == ["a"]
    with session(path) as db:
        assert db.keys() == ["a"]


def test_process_kill_after_acknowledgement(tmp_path):
    with socket.socket() as port_picker:
        port_picker.bind(("127.0.0.1", 0))
        port = port_picker.getsockname()[1]
    env = dict(os.environ, CACHEFLOW_AOF=str(tmp_path / "db"), CACHEFLOW_PORT=str(port))
    env.pop("CACHEFLOW_SNAPSHOT", None)

    def run(commands):
        proc = subprocess.Popen(
            [sys.executable, "-u", "-m", "cacheflow.server"],
            cwd=Path(__file__).resolve().parents[1] / "src",
            env=env,
            stdout=subprocess.PIPE,
        )
        try:
            assert proc.stdout.readline()
            with socket.create_connection(("127.0.0.1", port), timeout=3) as sock:
                with sock.makefile("rwb") as wire:
                    results = []
                    for command in commands:
                        wire.write(command + b"\n")
                        wire.flush()
                        results.append(json.loads(wire.readline())["result"])
                    proc.kill()
                    return results
        finally:
            proc.kill()
            proc.wait(timeout=5)
            proc.stdout.close()

    assert run([b"SET puan 10", b"INCR puan"]) == ["OK", 11]
    assert run([b"GET puan"]) == ["11"]
