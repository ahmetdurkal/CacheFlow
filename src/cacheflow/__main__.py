"""Offline mode keeps its own private engine."""

from .commands import execute
from .engine import CacheEngine
from .ui import prompt


def main() -> None:
    engine = CacheEngine()
    print("CacheFlow 0.10 · Yerel oturum · Çıkınca veriler silinir.")
    prompt(lambda line: execute(engine, line))


if __name__ == "__main__":
    main()
