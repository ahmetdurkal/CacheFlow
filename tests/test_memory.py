from unittest.mock import Mock

import pytest

from cacheflow.aof import Journal, replay
from cacheflow.commands import execute
from cacheflow.engine import CacheEngine
from cacheflow.persistence import SnapshotError, load, save


def test_utf8_includes_both_key_and_value():
    db = CacheEngine(max_bytes=6)
    db.set("ş", "🚀")
    assert execute(db, "MEMORY") == {"used_bytes": 6, "free_bytes": 0, "max_bytes": 6, "keys": 1}
    db.delete("ş")
    assert db.memory()["used_bytes"] == 0


def test_multiple_evictions():
    db = CacheEngine(max_bytes=16)
    for k in "ABCD":
        db.set(k, "123")
    db.get("A")
    db.set("E", "1234567")
    assert db.keys() == ["D", "A", "E"]
    assert db.memory()["free_bytes"] == 0


def test_grow_oldest_and_shrink():
    db = CacheEngine(max_bytes=8)
    db.set("a", "123")
    db.set("b", "123")
    db.set("a", "1234")
    assert db.keys() == ["a"]
    db.set("a", "")
    assert db.memory()["used_bytes"] == 1


def test_counter_at_boundary():
    db = CacheEngine(max_bytes=4)
    db.set("a", "9")
    db.set("b", "0")
    assert db.increment("a") == 10
    assert db.keys() == ["a"]
    assert db.memory()["used_bytes"] == 3


def test_expiration_before_lru():
    t = 0
    db = CacheEngine(clock=lambda: t, max_bytes=6)
    db.set("a", "1")
    db.set("b", "123", 2)
    t = 2
    db.set("c", "12")
    assert db.keys() == ["a", "c"]
    assert db.memory()["free_bytes"] == 1


def test_reject_before_eviction():
    db = CacheEngine(max_bytes=6)
    db.set("a", "1", 20)
    db.set("b", "2")
    db.record = Mock()
    with pytest.raises(ValueError):
        db.set("a", "123456")
    assert db.keys() == ["a", "b"]
    assert db.ttl("a") > 0
    db.record.assert_not_called()


def test_log_failure_does_not_evict():
    db = CacheEngine(max_bytes=4)
    db.set("x", "1")
    db.set("y", "2")
    db.record = Mock(side_effect=OSError("disk full"))
    with pytest.raises(OSError):
        db.set("z", "123")
    assert db.keys() == ["x", "y"]
    assert db.memory()["used_bytes"] == 4


def test_multi_eviction_replay_and_rewrite(tmp_path):
    path = tmp_path / "data.aof"
    for stage in range(3):
        db = CacheEngine(max_bytes=6)
        journal = Journal(path)
        try:
            db.restore(replay(journal.stream))
            db.record = journal.append
            if stage == 0:
                for k in "abc":
                    db.set(k, "1")
                db.set("d", "123")
            assert db.keys() == ["c", "d"]
            assert db.memory()["used_bytes"] == 6
            if stage == 1:
                journal.rewrite(db)
        finally:
            journal.close()


def test_snapshot_limits(tmp_path):
    path = tmp_path / "db.json"
    db = CacheEngine()
    db.set("a", "123")
    save(db, path)
    small = CacheEngine(max_bytes=3)
    with pytest.raises(SnapshotError):
        load(small, path)
    assert small.keys() == []
    restored = CacheEngine(max_bytes=4)
    load(restored, path)
    assert restored.memory()["free_bytes"] == 0


@pytest.mark.parametrize("bad", [0, -1, True, 1.2])
def test_invalid_limit(bad):
    with pytest.raises(ValueError):
        CacheEngine(max_bytes=bad)


def test_expired_target_replaced_under_byte_pressure():
    now = 0
    db = CacheEngine(clock=lambda: now, max_bytes=8)
    db.set("a", "1", 1)
    db.set("b", "12", 1)
    db.set("c", "34")
    now = 2
    db.set("a", "1234")
    assert db.keys() == ["c", "a"]
    assert db.memory()["used_bytes"] == 8


def test_overwrite_empty_value_at_full_capacity():
    db = CacheEngine(max_bytes=4, capacity=2)
    db.set("a", "")
    db.set("b", "1")
    db.set("a", "2")
    assert db.keys() == ["b", "a"]
    assert db.memory()["used_bytes"] == 4
