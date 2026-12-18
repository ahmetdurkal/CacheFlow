"""Versioned JSON snapshots, in least-to-most-recent order."""

import json
import math
import os
import tempfile
from pathlib import Path

from .engine import CacheEngine


class SnapshotError(Exception):
    """Refuse to replace an unreadable database with an empty one."""


def load(engine: CacheEngine, path: Path) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return
    except UnicodeError as exc:
        raise SnapshotError(f"Geçersiz UTF-8: {path}") from exc

    try:
        doc = json.loads(text)
        if not isinstance(doc, dict) or type(doc.get("version")) is not int or doc["version"] != 1:
            raise ValueError("Bilinmeyen dosya sürümü")
        if not isinstance(doc.get("entries"), list):
            raise ValueError("Kayıt listesi eksik")
        seen = set()
        rows = []
        for item in doc["entries"]:
            if not isinstance(item, list) or len(item) != 3:
                raise ValueError("Hatalı satır")
            key, value, expiry = item
            if not isinstance(key, str) or not isinstance(value, str) or key in seen:
                raise ValueError("Hatalı anahtar veya değer")
            key.encode("utf-8")
            value.encode("utf-8")
            if expiry is not None and (
                type(expiry) not in (float, int) or not math.isfinite(expiry)
            ):
                raise ValueError("Hatalı son kullanım zamanı")
            seen.add(key)
            rows.append((key, value, expiry))
        engine.restore(rows)
    except (ValueError, OverflowError, RecursionError) as exc:
        raise SnapshotError(f"{path} yüklenemedi. Dosya korundu. {exc}") from exc


def save(engine: CacheEngine, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {"version": 1, "entries": engine.snapshot()}
    # Same directory keeps the rename on the same filesystem.
    stream = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream as out:
            json.dump(doc, out, ensure_ascii=False, allow_nan=False, indent=2)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
        engine.dirty = False
    finally:
        temporary.unlink(missing_ok=True)
