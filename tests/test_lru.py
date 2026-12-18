import pytest

from cacheflow.engine import CacheEngine


def test_read_changes_eviction_order():
    db = CacheEngine(capacity=3)
    for key in "ABC":
        db.set(key, key)
    assert db.get("A") == "A"
    assert db.keys() == ["B", "C", "A"]
    db.set("D", "4")
    assert db.keys() == ["C", "A", "D"]
    assert db.get("B") is None


def test_inspection_does_not_promote():
    db = CacheEngine(capacity=2)
    db.set("a", "")
    db.set("b", "2")
    assert db.exists("a") and db.ttl("a") == -1
    assert db.keys("a") == ["a"]
    db.set("c", "3")
    assert db.keys() == ["b", "c"]


def test_expired_newer_item_is_removed_first():
    db = CacheEngine(clock=lambda: now, capacity=2)
    now = 0
    db.set("a", "1")
    db.set("b", "2", 3)
    now = 3
    db.set("c", "3", 5)
    assert db.keys() == ["a", "c"]
    assert db.ttl("c") == 5


def test_eviction_cleans_deadline():
    db = CacheEngine(capacity=1)
    db.set("a", "1", 60)
    db.increment("b")
    assert db.increment("a") == 1
    assert db.ttl("a") == -1


def test_updates_and_counters():
    db = CacheEngine(capacity=2)
    db.set("x", "1")
    db.set("y", "2")
    db.set("x", "3")
    assert db.keys() == ["y", "x"]
    db.decrement("y")
    assert db.keys() == ["x", "y"]
    db.increment("z")
    assert db.keys() == ["y", "z"]


def test_rejected_writes_preserve_order():
    db = CacheEngine(capacity=2)
    db.set("a", "text")
    db.set("b", "2")
    with pytest.raises(ValueError):
        db.increment("a")
    with pytest.raises(ValueError):
        db.set("c", "3", 0)
    assert db.keys() == ["a", "b"]


@pytest.mark.parametrize("bad", [0, -1, True, 1.5])
def test_invalid_capacity(bad):
    with pytest.raises(ValueError):
        CacheEngine(capacity=bad)
