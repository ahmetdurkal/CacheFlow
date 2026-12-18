# Contributing to CacheFlow

Start with the [quick start](README.md) and [command reference](docs/reference.md). For a bug report, include the Python version, operating system, persistence mode, smallest failing command sequence and expected response. Use synthetic data and omit journals or snapshots containing private values.

## Development setup

From the repository root on macOS or Linux with Python 3.12+ run the following.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test,quality]'
ruff check .
ruff format --check .
mypy
python -m pytest -q --cov=cacheflow --cov-branch --cov-report=term-missing --cov-fail-under=80
```

The redis package exercises client interoperability. Tests start local servers on temporary ports as needed. The suite includes a process termination test for AOF recovery.

## Make a focused change

1. Create a branch and add a regression test that fails for the original behavior. For example, check both the stored value and LRU order after a rejected write.
2. Keep storage rules in [engine.py](src/cacheflow/engine.py). Update [commands.py](src/cacheflow/commands.py) for shared syntax and [resp.py](src/cacheflow/resp.py) for wire compatibility.
3. Run the checks above. For performance changes, include the [workload](benchmarks/README.md) and comparable before and after results.
4. Update examples when behavior changes. In the pull request describe the user-visible change, tests run and any effect on existing data files.

The [workflow](.github/workflows/cacheflow.yml) runs tests on Python 3.12, 3.13 and 3.14. After the checks pass it builds an image and sends PING inside a temporary container. Pull requests do not publish packages.
