"""Storage only. This module knows nothing about terminals or networking."""

import math
import re
import time
from collections import OrderedDict
from collections.abc import Callable
from fnmatch import fnmatchcase

DEFAULT_CAPACITY = 1024
DEFAULT_MAX_BYTES = 256 * 1024 * 1024


type SnapshotRow = tuple[str, str, float | None]


def entry_size(key: str, value: str) -> int:
    """UTF-8 payload size, excluding Python object overhead."""
    return len(key.encode("utf-8")) + len(value.encode("utf-8"))


class CacheEngine:
    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        *,
        capacity: int = DEFAULT_CAPACITY,
        max_bytes: int = DEFAULT_MAX_BYTES,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        if type(capacity) is not int or capacity < 1:
            raise ValueError("Kapasite pozitif tam sayı olmalı.")
        if type(max_bytes) is not int or max_bytes < 1:
            raise ValueError("Bayt sınırı pozitif tam sayı olmalı.")
        self.max_bytes = max_bytes
        self._used = 0
        self.record: Callable[..., None] | None = None
        self._capacity = capacity
        # Oldest on the left, most recently used on the right.
        self._data: OrderedDict[str, str] = OrderedDict()

        self._wall_clock = wall_clock
        self.dirty = False
        self._clock = clock
        self._deadlines: dict[str, float] = {}

    def memory(self) -> dict[str, int]:
        self.purge_expired()
        return {
            "used_bytes": self._used,
            "free_bytes": self.max_bytes - self._used,
            "max_bytes": self.max_bytes,
            "keys": len(self._data),
        }

    def _remove(self, key: str) -> None:
        self._used -= entry_size(key, self._data.pop(key))
        self._deadlines.pop(key, None)
        self.dirty = True

    def _expire_if_due(self, key: str, now: float) -> None:
        deadline = self._deadlines.get(key)
        if deadline is not None and now >= deadline:
            self._remove(key)

    def purge_expired(self) -> int:
        now = self._clock()
        before = len(self._deadlines)
        for key in list(self._deadlines):
            self._expire_if_due(key, now)
        return before - len(self._deadlines)

    def ttl(self, key: str) -> int:
        now = self._clock()
        self._expire_if_due(key, now)
        if key not in self._data:
            return -2
        if key not in self._deadlines:
            return -1
        return math.ceil(self._deadlines[key] - now)

    def _store(self, key: str, value: str, deadline: float | None) -> None:
        size = entry_size(key, value)
        if size > self.max_bytes:
            raise ValueError(f"Kayıt {size} bayt. Sınır {self.max_bytes} bayt.")

        old = self._data.get(key)
        total = self._used + size
        if old is not None:
            total -= entry_size(key, old)
        count = len(self._data) + int(old is None)
        if total > self.max_bytes or count > self._capacity:
            # Only expiration can invalidate the projection before eviction.
            if self.purge_expired():
                total = self._used + size
                if key in self._data:
                    total -= entry_size(key, self._data[key])
                count = len(self._data) + int(key not in self._data)

        # Plan first: a rejected journal write must not evict live entries.
        victims: list[str] = []
        if total > self.max_bytes or count > self._capacity:
            for candidate, previous in self._data.items():
                if candidate == key:
                    continue
                victims.append(candidate)
                total -= entry_size(candidate, previous)
                count -= 1
                if total <= self.max_bytes and count <= self._capacity:
                    break
        if self.record:
            end = None if deadline is None else self._wall_clock() + (deadline - self._clock())
            # Keep the original log format for zero or one eviction.
            if len(victims) > 1:
                self.record("SET_MANY_EVICTIONS", key, value, end, victims)
            else:
                self.record("SET", key, value, end, victims[0] if victims else None)
        for victim in victims:
            self._remove(victim)
        self._used = total
        if deadline is None:
            self._deadlines.pop(key, None)
        else:
            self._deadlines[key] = deadline
        self._data[key] = value
        self._data.move_to_end(key)
        self.dirty = True

    def set(self, key: str, value: str, seconds: int | None = None) -> None:
        if seconds is not None and (type(seconds) is not int or not 1 <= seconds <= 2_147_483_647):
            raise ValueError("EX süresi 1 ile 2147483647 arasında tam sayı olmalı.")
        deadline = None if seconds is None else self._clock() + seconds
        self._store(key, value, deadline)

    def get(self, key: str) -> str | None:
        self._expire_if_due(key, self._clock())
        if key not in self._data:
            return None
        if next(reversed(self._data)) != key:
            if self.record:
                self.record("TOUCH", key)
            self._data.move_to_end(key)
            self.dirty = True
        return self._data[key]

    def delete(self, key: str) -> int:
        # An empty string is still a stored value.
        self._expire_if_due(key, self._clock())
        if key not in self._data:
            return 0
        if self.record:
            self.record("DEL", key)
        self._remove(key)
        return 1

    def exists(self, key: str) -> bool:
        self._expire_if_due(key, self._clock())
        return key in self._data

    def keys(self, pattern: str = "*") -> list[str]:
        self.purge_expired()
        return [key for key in self._data if fnmatchcase(key, pattern)]

    def increment(self, key: str) -> int:
        return self.change(key, 1)

    def decrement(self, key: str) -> int:
        return self.change(key, -1)

    def change(self, key: str, step: int) -> int:
        self._expire_if_due(key, self._clock())
        current = self._data.get(key, "0")
        if not re.fullmatch(r"-?[0-9]+", current):
            raise ValueError("Sayaç değeri tam sayı olmalı.")
        # Validate and calculate before writing, so errors preserve the old value.
        updated = int(current) + step
        self._store(key, str(updated), self._deadlines.get(key))
        return updated

    def snapshot(self) -> list[SnapshotRow]:
        """Convert process-local deadlines to Unix seconds for disk."""
        self.purge_expired()
        offset = self._wall_clock() - self._clock()
        return [
            (
                key,
                value,
                round(self._deadlines[key] + offset, 5) if key in self._deadlines else None,
            )
            for key, value in self._data.items()
        ]

    def restore(self, rows: list[SnapshotRow]) -> None:
        wall, now = self._wall_clock(), self._clock()
        live = [(k, v, end) for k, v, end in rows if end is None or end > wall]
        if len(live) > self._capacity:
            raise ValueError("Kapasite yetersiz. CACHEFLOW_CAPACITY değerini artır.")
        total = sum(entry_size(k, v) for k, v, _ in live)
        if total > self.max_bytes:
            raise ValueError(f"{total} bayt gerekli. CACHEFLOW_MAX_BYTES değerini artır.")
        self._used = total
        self._data = OrderedDict((k, v) for k, v, _ in live)
        self._deadlines = {k: now + (end - wall) for k, _, end in live if end is not None}
        self.dirty = len(live) != len(rows)
