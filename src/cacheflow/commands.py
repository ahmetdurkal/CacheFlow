"""Translate one line of terminal input into a storage operation."""

import re
import shlex

from .engine import CacheEngine

type CommandResult = str | int | list[str] | dict[str, int] | None


def execute(engine: CacheEngine, line: str) -> CommandResult:
    try:
        parts = shlex.split(line)
    except ValueError as exc:
        raise ValueError("Tırnakları ve kaçış karakterlerini kontrol et.") from exc

    return dispatch(engine, parts)


def dispatch(engine: CacheEngine, parts: list[str]) -> CommandResult:
    if not parts:
        raise ValueError("Komut boş olamaz.")

    command, *args = parts
    match [command.upper(), *args]:
        case ["MEMORY"]:
            return engine.memory()
        case ["PING"]:
            return "PONG"
        case ["SET", key, value]:
            engine.set(key, value)
            return "OK"
        case ["SET", key, value, option, seconds] if option.upper() == "EX":
            if not seconds.isascii() or not seconds.isdecimal() or len(seconds) > 10:
                raise ValueError("EX süresi saniye cinsinden pozitif tam sayı olmalı.")
            engine.set(key, value, int(seconds))
            return "OK"
        case ["TTL", key]:
            return engine.ttl(key)
        case ["GET", key]:
            return engine.get(key)
        case ["DEL", key]:
            return engine.delete(key)
        case ["EXISTS", key]:
            return int(engine.exists(key))
        case ["KEYS"]:
            return engine.keys()
        case ["KEYS", pattern]:
            return engine.keys(pattern)
        case ["INCRBY" | "DECRBY", key, amount]:
            if not re.fullmatch(r"-?[0-9]+", amount):
                raise ValueError("Artış miktarı tam sayı olmalı.")
            step = int(amount)
            return engine.change(key, step if command.upper() == "INCRBY" else -step)
        case ["INCR", key]:
            return engine.increment(key)
        case ["DECR", key]:
            return engine.decrement(key)
        case _:
            raise ValueError("Komut veya argüman sayısı hatalı. HELP yaz.")
