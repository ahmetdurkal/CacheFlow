import json
import os

import pytest

from cacheflow.engine import CacheEngine
from cacheflow.persistence import SnapshotError, load, save
from cacheflow.server import answer


def test_order_and_expiry_after_restart(tmp_path):
    path = tmp_path / "db.json"
    db = CacheEngine(clock=lambda: 30, wall_clock=lambda: 1000)
    db.set("a", "Öğrenci", 10)
    db.set("b", "")
    db.set("c", "gone", 2)
    db.get("a")
    save(db, path)
    new = CacheEngine(clock=lambda: 1, wall_clock=lambda: 1004, capacity=2)
    load(new, path)
    assert new.keys() == ["b", "a"]
    assert new.ttl("a") == 6
    assert new.ttl("c") == -2
    assert new.get("a") == "Öğrenci"
    new.set("d", "4")
    assert not new.exists("b")


def test_save_command(tmp_path):
    path = tmp_path / "db.json"
    db = CacheEngine()
    db.set("x", "1")
    assert "error" in json.loads(answer(db, b"SAVE"))
    assert json.loads(answer(db, b"SAVE", path)) == {"result": "OK"}
    assert not db.dirty
    db.delete("x")
    assert db.dirty
    save(db, path)
    assert json.loads(path.read_text())["entries"] == []


@pytest.mark.parametrize(
    "raw",
    [
        b"{",
        b"\xff",
        b'{"version":2,"entries":[]}',
        b'{"version":1,"entries":[["a","x",null],["a","y",null]]}',
        b'{"version":1,"entries":[["a","x",NaN]]}',
    ],
)
def test_invalid_file_remains_intact(tmp_path, raw):
    path = tmp_path / "db.json"
    path.write_bytes(raw)
    db = CacheEngine()
    db.set("original", "ok")
    with pytest.raises(SnapshotError):
        load(db, path)
    assert path.read_bytes() == raw
    assert db.keys() == ["original"]


def test_failed_replace_preserves_old_file(tmp_path, monkeypatch):
    path = tmp_path / "db.json"
    db = CacheEngine()
    db.set("x", "1")
    save(db, path)
    old = path.read_bytes()
    db.increment("x")

    def fail(*args):
        raise OSError("disk error")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        save(db, path)
    assert path.read_bytes() == old
    assert db.dirty
    assert list(tmp_path.iterdir()) == [path]


def test_smaller_capacity_refuses_data_loss(tmp_path):
    path = tmp_path / "db.json"
    db = CacheEngine()
    db.set("a", "1")
    db.set("b", "2")
    save(db, path)
    with pytest.raises(SnapshotError):
        load(CacheEngine(capacity=1), path)
