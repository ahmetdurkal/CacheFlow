"""Compare fresh loopback servers. Never targets a user-supplied endpoint."""

import argparse
import csv
import io
import os
import platform
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1"
VALUE = "x" * 64
KEYS = 1000


def check_data(port, seed=False):
    """Prime the full random keyspace and check every GET outside the timer."""
    with socket.create_connection((HOST, port), timeout=5) as sock:
        with sock.makefile("rwb") as stream:
            for i in range(KEYS):
                key = f"cf:{i:012d}"
                args = ["SET", key, VALUE] if seed else ["GET", key]
                packet = f"*{len(args)}\r\n" + "".join(f"${len(arg)}\r\n{arg}\r\n" for arg in args)
                stream.write(packet.encode())
                stream.flush()
                expected = b"+OK\r\n" if seed else f"$64\r\n{VALUE}\r\n".encode()
                if stream.read(len(expected)) != expected:
                    raise RuntimeError(f"Unexpected reply for {key}")


@contextmanager
def server(name):
    with tempfile.TemporaryDirectory() as directory:
        with socket.socket() as probe:
            probe.bind((HOST, 0))
            port = probe.getsockname()[1]
        env = {k: v for k, v in os.environ.items() if not k.startswith("CACHEFLOW_")}
        if name == "CacheFlow":
            env.update(CACHEFLOW_PORT=str(port), PYTHONPATH=str(ROOT / "src"))
            cmd = [sys.executable, "-m", "cacheflow.server"]
        else:
            cmd = [
                "redis-server",
                "--port",
                str(port),
                "--bind",
                HOST,
                "--save",
                "",
                "--appendonly",
                "no",
                "--daemonize",
                "no",
            ]
        process = subprocess.Popen(cmd, cwd=directory, env=env, stdout=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError(f"{name} failed to start")
                try:
                    with socket.create_connection((HOST, port), timeout=1):
                        break
                except OSError:
                    time.sleep(0.05)
            else:
                raise TimeoutError(name)
            check_data(port, seed=True)
            check_data(port)
            yield port, process.pid
        finally:
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def measure(port, pid, clients, op, count):
    cmd = [
        "redis-benchmark",
        "-h",
        HOST,
        "-p",
        str(port),
        "-c",
        str(clients),
        "-n",
        str(count),
        "-P",
        "1",
        "-r",
        str(KEYS),
        "--csv",
        op,
        "cf:__rand_int__",
    ]
    if op == "SET":
        cmd.append(VALUE)
    rss = []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as p:
        try:
            deadline = time.monotonic() + 90
            while p.poll() is None:
                if time.monotonic() > deadline:
                    raise TimeoutError(op)
                rss.append(int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)])))
                time.sleep(0.05)
            out, err = p.communicate()
        finally:
            if p.poll() is None:
                p.kill()
    rows = list(csv.DictReader(io.StringIO(out)))
    # CacheFlow does not implement Redis CONFIG. The probe is not a timed request.
    if p.returncode or len(rows) != 1 or "error" in err.lower():
        raise RuntimeError((out, err))
    row = rows[0]
    if not row["test"].upper().startswith(op):
        raise RuntimeError(row)
    row.pop("test")
    return {**row, "sampled_rss_mib": round(max(rss) / 1024, 2)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--requests", type=int, default=20000)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--output", type=Path, default=Path("benchmark-local"))
    parser.add_argument("--compare", action="store_true")
    args = parser.parse_args()
    if args.requests < 1000 or args.rounds < 1:
        parser.error("Use at least 1000 requests and one round")
    tools = ["redis-benchmark"] + (["redis-server"] if args.compare else [])
    for tool in tools:
        if not shutil.which(tool):
            parser.error(f"{tool} missing from PATH")
        print(subprocess.check_output([tool, "--version"], text=True).strip())
    print(platform.system(), platform.machine(), platform.python_version())
    names = ["CacheFlow", "Redis"] if args.compare else ["CacheFlow"]
    rows = []
    for trial in range(1, args.rounds + 1):
        for name in names[:: 1 if trial % 2 else -1]:
            with server(name) as (port, pid):
                for clients in (1, 10, 100):
                    for op in ("SET", "GET"):
                        measure(port, pid, clients, op, 1000)
                        result = measure(port, pid, clients, op, args.requests)
                        rows.append(
                            dict(
                                server=name,
                                trial=trial,
                                clients=clients,
                                operation=op,
                                requests=args.requests,
                                **result,
                            )
                        )
                        print(trial, name, clients, op, result["rps"], flush=True)
                check_data(port)
    summary = []
    for name in names:
        for clients in (1, 10, 100):
            for op in ("SET", "GET"):
                group = [
                    r
                    for r in rows
                    if (r["server"], r["clients"], r["operation"]) == (name, clients, op)
                ]
                metrics = {
                    k: statistics.median(float(r[k]) for r in group)
                    for k in result
                    if k != "sampled_rss_mib"
                }
                summary.append(
                    dict(
                        server=name,
                        clients=clients,
                        operation=op,
                        **metrics,
                        sampled_rss_mib=max(r["sampled_rss_mib"] for r in group),
                    )
                )
    args.output.mkdir(parents=True, exist_ok=True)
    for filename, data in [("raw.csv", rows), ("summary.csv", summary)]:
        with (args.output / filename).open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=data[0].keys())
            writer.writeheader()
            writer.writerows(data)


if __name__ == "__main__":
    main()
