import pytest

from cacheflow.commands import execute
from cacheflow.engine import CacheEngine


@pytest.fixture
def store():
    now = [100.0]
    return CacheEngine(clock=lambda: now[0]), now


def test_deadline(store):
    db, now = store
    assert execute(db, 'SET not "bir iki" ex 5') == "OK"
    assert execute(db, "TTL not") == 5
    now[0] += 4.9
    assert db.ttl("not") == 1
    assert db.get("not") == "bir iki"
    now[0] = 105
    assert db.get("not") is None
    assert db.ttl("not") == -2


def test_overwrite_resets_deadline(store):
    db, now = store
    db.set("a", "eski", 2)
    db.set("b", "eski", 2)
    db.set("a", "yeni")
    db.set("b", "yeni", 10)
    now[0] += 3
    assert db.ttl("a") == -1
    assert db.ttl("b") == 7


def test_cleanup(store):
    db, now = store
    db.set("a", "1", 2)
    db.set("b", "2", 4)
    now[0] += 3
    assert db.purge_expired() == 1
    assert db.keys() == ["b"]
    now[0] += 2
    assert db.keys() == []


def test_counters(store):
    db, now = store
    db.set("a", "3", 5)
    now[0] += 3
    assert db.increment("a") == 4
    assert db.ttl("a") == 2
    now[0] += 2
    assert db.decrement("a") == -1
    assert db.ttl("a") == -1


@pytest.mark.parametrize("seconds", ["0", "-3", "0.5", "abc", "2147483648"])
def test_invalid_duration_preserves_old_record(store, seconds):
    db, _ = store
    db.set("a", "old", 10)
    with pytest.raises(ValueError):
        execute(db, f"SET a new EX {seconds}")
    assert db.get("a") == "old"
    assert db.ttl("a") == 10


def test_delete_and_exists(store):
    db, now = store
    db.set("a", "", 1)
    db.set("b", "0", 1)
    now[0] += 1
    assert not db.exists("a")
    assert db.delete("b") == 0
