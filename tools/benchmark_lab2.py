"""Measure a running integrated lab using HTTP; no synthetic timing results.

Purchases change stock. Run against isolated demo databases with enough stock.
Use identical settings and fresh equivalent data for cache-on and cache-off runs.
"""
import argparse
import csv
import json
import os
import statistics
import time
import uuid
from collections import Counter, defaultdict
from html import escape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


def measure(base, path, method="GET", body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = Request(base.rstrip("/") + path, method=method, headers=headers,
                      data=None if body is None else json.dumps(body).encode())
    start = time.perf_counter()
    try:
        try:
            response = urlopen(request, timeout=20)
        except HTTPError as error:
            response = error
        with response:
            data = json.loads(response.read())
            status, cache = response.code, response.headers.get("X-Cache", "")
    except (URLError, OSError, ValueError) as error:
        data, status, cache = {"error": str(error)}, 0, ""
    return dict(status=status, cache=cache,
                latency_ms=(time.perf_counter() - start) * 1000), data


def export(rows, directory, label, metadata):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / f"{label}.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=["label", "phase", "sample", "status", "cache", "latency_ms"])
        writer.writeheader()
        writer.writerows(rows)
    groups = defaultdict(list)
    for row in rows:
        groups[row["phase"]].append(row)
    summary = {}
    for phase, samples in groups.items():
        success = [row["latency_ms"] for row in samples if 200 <= row["status"] < 300]
        summary[phase] = dict(attempts=len(samples), successful=len(success),
                              mean_success_ms=statistics.mean(success) if success else None,
                              statuses=dict(Counter(str(row["status"]) for row in samples)),
                              cache=dict(Counter(row["cache"] for row in samples)))
    (directory / f"{label}.json").write_text(json.dumps(dict(metadata=metadata, results=summary), indent=2), encoding="utf-8")
    chart = [(phase, result["mean_success_ms"]) for phase, result in summary.items()
             if result["mean_success_ms"] is not None]
    maximum = max((mean for _, mean in chart), default=1) or 1
    height = max(100, 55 + len(chart) * 45)
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="850" height="{height}" viewBox="0 0 850 {height}">',
           '<rect width="100%" height="100%" fill="white"/>',
           f'<text x="15" y="24" font-family="sans-serif">{escape(label)}: mean successful HTTP latency (ms)</text>']
    for i, (phase, mean) in enumerate(chart):
        y = 42 + i * 45
        svg.extend([f'<text x="15" y="{y+18}" font-family="sans-serif">{escape(phase)}</text>',
                    f'<rect x="255" y="{y}" width="{mean/maximum*460:.2f}" height="25" fill="#2864c8"/>',
                    f'<text x="{265+mean/maximum*460:.2f}" y="{y+18}" font-family="sans-serif">{mean:.3f}</text>'])
    svg.append('</svg>')
    (directory / f"{label}.svg").write_text("\n".join(svg), encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:5000")
    parser.add_argument("--label", required=True, choices=("cache-on", "cache-off"))
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--buy-count", type=int, default=0)
    parser.add_argument("--barrier-samples", type=int, default=0,
                        help="Measure no-op begin/end callbacks; needs INTERNAL_TOKEN")
    parser.add_argument("--item", type=int, default=2)
    parser.add_argument("--topic", default="distributed systems")
    parser.add_argument("--output", type=Path, default=Path("tmp/lab2-performance"))
    args = parser.parse_args()
    if args.samples < 1 or args.buy_count < 0 or args.barrier_samples < 0:
        parser.error("samples must be positive and counts nonnegative")
    token = os.getenv("INTERNAL_TOKEN")
    if args.barrier_samples and not token:
        parser.error("Set INTERNAL_TOKEN to measure callbacks; never pass it on the command line")
    rows = []

    def sample(phase, index, path, method="GET", body=None, internal=False):
        result, data = measure(args.url, path, method, body, token if internal else None)
        rows.append(dict(label=args.label, phase=phase, sample=index, **result))
        return result, data

    paths = ["/info/" + str(args.item), "/search/" + quote(args.topic, safe="")]
    # Warm both query types equally in both runs, and confirm cache mode.
    for path in paths:
        result, _ = measure(args.url, path)
        expected = ("MISS", "HIT") if args.label == "cache-on" else ("BYPASS",)
        if result["status"] != 200 or result["cache"] not in expected:
            parser.error("Frontend unavailable or X-Cache does not match the run label")
    _, book = measure(args.url, paths[0])
    if args.buy_count and (not isinstance(book, dict) or book.get("quantity", -1) < args.buy_count):
        parser.error("Insufficient stock: restock the isolated demo consistently before this run")
    failure = None
    try:
        for i in range(args.samples):
            for phase, path in zip(("info", "search"), paths):
                sample(phase, i, path)
        for i in range(args.buy_count):
            result, _ = sample("purchase", i, "/purchase/" + str(args.item), "POST")
            if result["status"] != 201:
                raise RuntimeError("Purchase failed/unknown; stopped without retrying")
            result, updated = sample("first-info-after-purchase", i, paths[0])
            expected_cache = "MISS" if args.label == "cache-on" else "BYPASS"
            if (result["status"] != 200 or result["cache"] != expected_cache
                    or not isinstance(updated, dict)
                    or updated.get("quantity") != book["quantity"] - 1):
                raise RuntimeError("Post-purchase read did not show an invalidated cache and decremented stock")
            book = updated
        for i in range(args.barrier_samples):
            body = {"operation_id": "benchmark-" + str(uuid.uuid4())}
            result, _ = sample("begin-invalidation", i, "/internal/cache/begin", "POST", body, True)
            if result["status"] != 200:
                raise RuntimeError("Begin not confirmed; stopped. Resolve the benchmark operation before resuming: " + body["operation_id"])
            # No DB change: both replicas stay equal; safe to release our own gate.
            result, _ = sample("end-noop-write", i, "/internal/cache/end", "POST", body, True)
            if result["status"] != 200:
                raise RuntimeError("End not confirmed; resolve operation: " + body["operation_id"])
            result, _ = sample("first-info-after-invalidation", i, paths[0])
            expected_cache = "MISS" if args.label == "cache-on" else "BYPASS"
            if result["status"] != 200 or result["cache"] != expected_cache:
                raise RuntimeError("First read after invalidation did not match expected cache behavior")
    except RuntimeError as error:
        failure = str(error)
    metadata = dict(url=args.url, label=args.label, samples=args.samples,
                    buy_count=args.buy_count, barrier_samples=args.barrier_samples,
                    topic=args.topic, item=args.item, failure=failure,
                    timestamp_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    summary = export(rows, args.output, args.label, metadata)
    print(json.dumps(summary, indent=2))
    if failure:
        raise SystemExit(failure)
    if any(not 200 <= row["status"] < 300 for row in rows):
        raise SystemExit("Run contains failed requests; inspect status counts before reporting performance")


if __name__ == "__main__":
    main()
