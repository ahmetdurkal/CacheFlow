import pytest

from cacheflow import CacheEngine
from cacheflow.commands import execute


def test_overwrite():
    db = CacheEngine()
    db.set("name", "Ahmet")
    db.set("name", "Emir")
    assert db.get("name") == "Emir"
    assert db.keys() == ["name"]


def test_instances_do_not_share_data():
    first = CacheEngine()
    first.set("name", "Emir")
    assert CacheEngine().get("name") is None


def test_empty_value_is_not_missing():
    db = CacheEngine()
    db.set("key", "")
    assert db.exists("key")
    assert db.get("key") == ""
    assert db.delete("key") == 1
    assert db.delete("key") == 0
    assert db.get("key") is None


def test_counters_start_at_zero_and_store_text():
    db = CacheEngine()
    assert db.decrement("balance") == -1
    assert db.increment("balance") == 0
    assert db.get("balance") == "0"


@pytest.mark.parametrize("value", ["Ahmet", "2.5", "", "1_000"])
def test_failed_increment_preserves_original(value):
    db = CacheEngine()
    db.set("score", value)
    with pytest.raises(ValueError):
        db.increment("score")
    assert db.get("score") == value


def test_local_session():
    db = CacheEngine()
    assert execute(db, "ping") == "PONG"
    assert execute(db, 'SET user:1 "Ahmet Emir"') == "OK"
    assert execute(db, "GET user:1") == "Ahmet Emir"
    assert execute(db, "EXISTS user:1") == 1
    assert execute(db, "INCR score") == 1
    assert execute(db, "DECR score") == 0
    assert execute(db, "KEYS user:*") == ["user:1"]
    assert execute(db, "DEL user:1") == 1
    assert execute(db, "GET user:1") is None


@pytest.mark.parametrize("line", ["SET key", "GET a b", "UNKNOWN", 'SET x "oops'])
def test_invalid_command_does_not_change_store(line):
    db = CacheEngine()
    with pytest.raises(ValueError):
        execute(db, line)
    assert db.keys() == []
