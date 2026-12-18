import json
import os
from contextlib import contextmanager

import pytest

from cacheflow.aof import Journal, replay
from cacheflow.engine import CacheEngine
from cacheflow.server import answer


@contextmanager
def opened(path, **options):
    journal = Journal(path)
    try:
        engine = CacheEngine(**options)
        engine.restore(replay(journal.stream))
        engine.record = journal.append
        yield engine, journal
    finally:
        journal.close()


def test_compact_and_continue(tmp_path):
    path = tmp_path / "data.aof"
    with opened(path) as (db, log):
        db.set("puan", "10")
        for _ in range(100):
            db.increment("puan")
        info = json.loads(answer(db, b"REWRITE", journal=log))["result"]
        print(info)
        assert info["keys"] == 1
        assert info["after_bytes"] == log.size < info["before_bytes"]
        assert len(path.read_bytes().splitlines()) == 1
        assert log.rewrite(db)["after_bytes"] == log.size
        assert db.increment("puan") == 111
    with opened(path) as (db, _):
        assert db.get("puan") == "111"


def test_lru_and_ttl_survive(tmp_path):
    now = 0
    path = tmp_path / "data.aof"
    with opened(path, clock=lambda: now, wall_clock=lambda: 100 + now) as (db, log):
        db.set("a", "a", 10)
        db.set("b", "b")
        db.set("c", "c", 1)
        db.set("d", "d")
        db.delete("d")
        db.get("a")
        now = 3
        assert log.rewrite(db)["keys"] == 2
    with opened(path, clock=lambda: 0, wall_clock=lambda: 105, capacity=2) as (db, _):
        assert db.keys() == ["b", "a"]
        assert db.ttl("a") == 5
        db.set("ü", "İzmir")
        assert db.keys() == ["a", "ü"]


def test_rewrite_empty_and_locked(tmp_path):
    path = tmp_path / "data.aof"
    with opened(path) as (db, log):
        db.set("x", "")
        db.delete("x")
        assert log.rewrite(db)["after_bytes"] == 0
        with pytest.raises(BlockingIOError):
            Journal(path)
        db.set("y", "new")
    with opened(path) as (db, _):
        assert db.keys() == ["y"]


@pytest.mark.parametrize("operation", ["replace", "fsync"])
def test_failure_keeps_original_writable(tmp_path, monkeypatch, operation):
    path = tmp_path / "data.aof"
    with opened(path) as (db, log):
        db.set("x", "1")
        original = path.read_bytes()

        def fail(*args):
            raise OSError("disk error")

        with monkeypatch.context() as patch:
            patch.setattr(os, operation, fail)
            with pytest.raises(OSError):
                log.rewrite(db)
        assert path.read_bytes() == original
        assert list(tmp_path.iterdir()) == [path]
        db.increment("x")
    with opened(path) as (db, _):
        assert db.get("x") == "2"


def test_growth_threshold(tmp_path):
    with opened(tmp_path / "db") as (db, log):
        assert not log.needs_rewrite()
        for i in range(70):
            db.set(str(i), "a" * 16000)
        assert log.needs_rewrite()
        log.rewrite(db)
        assert log.threshold == log.size * 2
        assert not log.needs_rewrite()


def test_no_aof_mode():
    for line in (b"AOFINFO", b"REWRITE"):
        assert "error" in json.loads(answer(CacheEngine(), line))
