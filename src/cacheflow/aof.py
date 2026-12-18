"""One versioned JSON line per mutation, with exclusive ownership on Unix."""

import json
import math
import os
import tempfile
from collections import OrderedDict
from collections.abc import Iterator
from pathlib import Path
from typing import Protocol

from .engine import CacheEngine, SnapshotRow


class LogStream(Protocol):
    """Operations shared by the original log and its temporary replacement."""

    @property
    def name(self) -> str | int: ...
    def __iter__(self) -> Iterator[bytes]: ...
    def fileno(self) -> int: ...
    def tell(self) -> int: ...
    def seek(self, offset: int, /) -> int: ...
    def truncate(self, size: int, /) -> int: ...
    def write(self, data: bytes, /) -> int | None: ...
    def close(self) -> None: ...


class LogError(Exception):
    pass


def replay(stream: LogStream) -> list[SnapshotRow]:
    rows: OrderedDict[str, SnapshotRow] = OrderedDict()
    for number, line in enumerate(stream, 1):
        if not line.endswith(b"\n"):
            # Never append another operation to the fragment of a crashed write.
            name = stream.name
            if not isinstance(name, str):
                raise LogError("AOF dosya yolu eksik.")
            path = Path(name)
            with tempfile.NamedTemporaryFile(
                dir=path.parent, prefix=path.name + ".partial-", delete=False
            ) as backup:
                backup.write(line)
                backup.flush()
                os.fsync(backup.fileno())
            stream.truncate(stream.tell() - len(line))
            os.fsync(stream.fileno())
            print(f"Eksik son satır ayrıldı · {backup.name}")
            break
        try:
            record = json.loads(line.decode("utf-8"))
            match record:
                case [
                    "v1",
                    ("SET" | "SET_MANY_EVICTIONS") as op,
                    str(key),
                    str(value),
                    end,
                    removed,
                ]:
                    if end is not None and (
                        type(end) not in (int, float) or not math.isfinite(end)
                    ):
                        raise ValueError
                    if op == "SET":
                        victims = [] if removed is None else [removed]
                    elif isinstance(removed, list) and len(removed) >= 2:
                        victims = removed
                    else:
                        raise ValueError
                    for victim in victims:
                        if not isinstance(victim, str) or victim not in rows or victim == key:
                            raise ValueError
                        del rows[victim]
                    key.encode()
                    value.encode()
                    rows[key] = (key, value, end)
                    rows.move_to_end(key)
                case ["v1", "DEL", str(key)]:
                    del rows[key]
                case ["v1", "TOUCH", str(key)]:
                    rows.move_to_end(key)
                case _:
                    raise ValueError
        except (ValueError, KeyError, OverflowError, RecursionError) as exc:
            raise LogError(f"AOF satır {number} bozuk. Dosya korundu.") from exc
    return list(rows.values())


def encode(*operation: object) -> bytes:
    return (json.dumps(["v1", *operation], ensure_ascii=False, allow_nan=False) + "\n").encode()


class Journal:
    def __init__(self, path: Path):
        import fcntl

        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.threshold = 1_048_576
        self.stream: LogStream = path.open("a+b", buffering=0)
        self.failed = False
        try:
            fcntl.flock(self.stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if not os.path.samestat(path.stat(), os.fstat(self.stream.fileno())):
                raise OSError("AOF dosyası değişti. Tekrar dene.")
            self.stream.seek(0)
        except OSError:
            self.close()
            raise

    def close(self) -> None:
        self.stream.close()

    def append(self, *operation: object) -> None:
        if self.failed:
            raise OSError("AOF yazımı durdu. Günlüğü kontrol edip yeniden başlat.")
        data = encode(*operation)
        start = self.stream.tell()
        try:
            if self.stream.write(data) != len(data):
                raise OSError("Eksik AOF yazımı")
            os.fsync(self.stream.fileno())
        except OSError:
            self.failed = True
            self.stream.truncate(start)
            os.fsync(self.stream.fileno())
            raise

    @property
    def size(self) -> int:
        return os.fstat(self.stream.fileno()).st_size

    def needs_rewrite(self) -> bool:
        return not self.failed and self.size >= self.threshold

    def rewrite(self, engine: CacheEngine) -> dict[str, int]:
        """Run synchronously on the server loop so no command can interleave."""
        import fcntl

        if self.failed or engine.record != self.append:
            raise OSError("AOF bağlı değil veya yazım durdu.")
        before = self.size
        rows = engine.snapshot()
        old = self.stream
        fresh = tempfile.NamedTemporaryFile(
            mode="a+b",
            buffering=0,
            dir=self.path.parent,
            prefix=self.path.name + ".rewrite-",
            delete=False,
        )
        try:
            # Lock the replacement inode before it is visible at the public path.
            fcntl.flock(fresh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            for key, value, end in rows:
                line = encode("SET", key, value, end, None)
                if fresh.write(line) != len(line):
                    raise OSError("Eksik AOF yazımı")
            os.fsync(fresh.fileno())
            after = fresh.tell()
            os.replace(fresh.name, self.path)
        except BaseException:
            fresh.close()
            Path(fresh.name).unlink(missing_ok=True)
            raise
        self.stream = fresh
        old.close()
        self.threshold = max(1_048_576, after * 2)
        return {"before_bytes": before, "after_bytes": after, "keys": len(rows)}
