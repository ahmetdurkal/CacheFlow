"""Alternate the two builds to limit order effects. See profiling/README.md."""

import csv
import statistics
import sys
from pathlib import Path

import run


def main(baseline, output):
    roots = {"before": baseline.resolve(), "after": run.ROOT}
    for root in roots.values():
        if not (root / "src/cacheflow/server.py").exists():
            raise ValueError(f"Missing server under {root}")
    rows = []
    for trial in range(1, 5):
        order = ["before", "after"] if trial % 2 else ["after", "before"]
        for version in order:
            run.ROOT = roots[version]
            with run.server("CacheFlow") as (port, pid):
                for clients in (1, 10, 100):
                    for op in ("SET", "GET"):
                        run.measure(port, pid, clients, op, 1000)
                        metrics = run.measure(port, pid, clients, op, 20000)
                        rows.append(
                            dict(
                                version=version,
                                trial=trial,
                                clients=clients,
                                operation=op,
                                requests=20000,
                                **metrics,
                            )
                        )
                run.check_data(port)
            print(trial, version, flush=True)
    summary = []
    for clients in (1, 10, 100):
        for op in ("SET", "GET"):
            item = dict(clients=clients, operation=op)
            for version in roots:
                group = [
                    r
                    for r in rows
                    if (r["version"], r["clients"], r["operation"]) == (version, clients, op)
                ]
                for key in ("rps", "avg_latency_ms", "p95_latency_ms", "p99_latency_ms"):
                    item[version + "_" + key] = round(
                        statistics.median(float(r[key]) for r in group), 5
                    )
            item["rps_change_pct"] = round(100 * (item["after_rps"] / item["before_rps"] - 1), 2)
            summary.append(item)
    output.mkdir(exist_ok=True, parents=True)
    for name, data in [("raw", rows), ("summary", summary)]:
        with (output / f"{name}.csv").open("w", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=data[0].keys())
            writer.writeheader()
            writer.writerows(data)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python3 benchmarks/compare.py BASELINE_ROOT OUTPUT_DIR")
    main(Path(sys.argv[1]), Path(sys.argv[2]))
