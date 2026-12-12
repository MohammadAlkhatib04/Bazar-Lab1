"""Build once, test five Docker services, measure equivalent fresh deployments.

Creates two UNIQUE Compose projects with independent fresh volumes. Uses ports
5100/5101/5111/5102/5112 so Lab 1 on 5000 is untouched. Never deletes any volume.
Only projects created by this run are stopped; --leave-running reopens cache-on.
"""
import argparse
import csv
import json
import os
import platform
import secrets
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
URLS = dict(frontend="http://127.0.0.1:5100", catalog1="http://127.0.0.1:5101",
            catalog2="http://127.0.0.1:5111", order1="http://127.0.0.1:5102", order2="http://127.0.0.1:5112")


def api(base, path, method="GET", body=None, token=None, key=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    if key:
        headers["Idempotency-Key"] = key
    req = Request(base + path, method=method, headers=headers,
                  data=None if body is None else json.dumps(body).encode())
    try:
        response = urlopen(req, timeout=30)
    except HTTPError as error:
        response = error
    with response:
        return dict(status=response.status, body=json.load(response),
                    cache=response.headers.get("X-Cache", ""))


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify_states(states, revision=None):
    require(len(states) == 4, "Expected four independent participants")
    require([s.get("kind") for s in states] == ["catalog", "catalog", "order", "order"], "Wrong participant roles")
    require(all(s.get("pending_operation") is None for s in states), "Unresolved participant write")
    require(len({s.get("revision") for s in states}) == 1, "Participant revisions differ")
    if revision is not None:
        require(all(s.get("revision") == revision for s in states), "Unexpected revision/baseline")
    require(states[0].get("data_digest") == states[1].get("data_digest"), "Catalog contents differ")
    require(states[2].get("data_digest") == states[3].get("data_digest"), "Order logs differ")


def compare(directory):
    runs = {mode: json.loads((directory / (mode + ".json")).read_text(encoding="utf-8"))
            for mode in ("cache-on", "cache-off")}
    require(all(run["metadata"]["failure"] is None for run in runs.values()), "A benchmark run failed")
    rows = []
    for phase, on_result in runs["cache-on"]["results"].items():
        off_result = runs["cache-off"]["results"].get(phase)
        require(off_result is not None, "Benchmark phases differ")
        require(on_result["attempts"] == on_result["successful"] and off_result["attempts"] == off_result["successful"],
                "Failed samples cannot be hidden in a comparison")
        on, off = on_result["mean_success_ms"], off_result["mean_success_ms"]
        require(on is not None and off is not None and on > 0 and off > 0, "No valid positive timing mean")
        rows.append(dict(phase=phase, cache_on_ms=on, cache_off_ms=off,
                         speedup=off / on, improvement_percent=(off - on) / off * 100,
                         samples_on=on_result["successful"], samples_off=off_result["successful"]))
    require(rows, "No measured phases")
    with (directory / "comparison.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (directory / "comparison.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=100)
    parser.add_argument("--buys", type=int, default=20)
    parser.add_argument("--invalidations", type=int, default=20)
    parser.add_argument("--leave-running", action="store_true")
    args = parser.parse_args()
    require(args.samples > 0 and args.buys > 0 and args.invalidations > 0, "All sample counts must be positive")
    docker = shutil.which("docker") or str(Path(os.getenv("LOCALAPPDATA", "")) / "Programs/DockerDesktop/resources/bin/docker.exe")
    require(Path(docker).is_file(), "Docker CLI not found")
    run_id = time.strftime("run-%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + uuid.uuid4().hex[:6]
    directory = ROOT / "docs" / "lab2" / "results" / run_id
    directory.mkdir(parents=True)
    token = secrets.token_urlsafe(32)
    environment = os.environ.copy()
    environment.update(INTERNAL_TOKEN=token, LAB2_IMAGE="bazar-lab2:" + run_id,
                       FRONTEND_HOST_PORT="5100", CATALOG1_HOST_PORT="5101", CATALOG2_HOST_PORT="5111",
                       ORDER1_HOST_PORT="5102", ORDER2_HOST_PORT="5112")
    run_log = (directory / "workflow.txt").open("w", encoding="utf-8")
    projects = {}
    active = None

    def write_json(name, value):
        (directory / name).write_text(json.dumps(value, indent=2), encoding="utf-8")

    def command(arguments, filename, env=None, check=True):
        # Commands contain no secrets. Environment interpolation supplies token.
        print("Running: " + " ".join(str(arg) for arg in arguments), flush=True)
        result = subprocess.run([str(arg) for arg in arguments], cwd=ROOT, env=env or environment,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                encoding="utf-8", errors="replace")
        (directory / filename).write_text(result.stdout, encoding="utf-8")
        run_log.write(filename + ": exit " + str(result.returncode) + "\n")
        run_log.flush()
        if check and result.returncode:
            raise RuntimeError("Command failed; inspect " + str(directory / filename))
        return result.stdout

    def compose(project, *arguments):
        return [docker, "compose", "-p", project, "-f", "compose.lab2.yaml", *arguments]

    def states():
        replies = [api(URLS[node], "/internal/replication/state", token=token)
                   for node in ("catalog1", "catalog2", "order1", "order2")]
        require(all(reply["status"] == 200 for reply in replies), "Cannot read replica states")
        return [reply["body"] for reply in replies]

    try:
        info_format = '{"server_version":{{json .ServerVersion}},"os":{{json .OperatingSystem}},"architecture":{{json .Architecture}},"cpus":{{.NCPU}},"memory_bytes":{{.MemTotal}}}'
        server = command([docker, "info", "--format", info_format], "docker-info.json")
        command([docker, "compose", "version"], "compose-version.txt")
        git = shutil.which("git") or r"C:\Program Files\WindowsApps\OpenAI.CodexPrimaryRuntime.v26-1210-742-0_26.1210.742.0_x64__3k8sg7r9htsxt\dependencies\native\git\cmd\git.exe"
        source_commit = "unavailable"
        if Path(git).is_file():
            source_commit = command([git, "rev-parse", "HEAD"], "source-commit.txt").strip()
        write_json("environment.json", dict(run_id=run_id, os=platform.platform(), python=sys.version,
                                          logical_cpu_count=os.cpu_count(), docker_server=json.loads(server), source_commit=source_commit,
                                          topology="Five Linux containers on one Windows Docker Desktop host; client on host",
                                          ports=URLS, samples=args.samples, buys=args.buys, invalidations=args.invalidations))
        command([docker, "build", "-t", environment["LAB2_IMAGE"], "."], "build.txt")
        command([docker, "image", "inspect", "--format", "{{.Id}}", environment["LAB2_IMAGE"]], "image-id.txt")
        for mode in ("cache-on", "cache-off"):
            environment["CACHE_ENABLED"] = "1" if mode == "cache-on" else "0"
            project = "bazar-lab2-" + run_id.lower() + ("-on" if mode == "cache-on" else "-off")
            projects[mode] = project
            active = project
            command(compose(project, "up", "--no-build", "-d", "--wait", "--wait-timeout", "120"), mode + "-startup.txt")
            command(compose(project, "ps", "--format", "json"), mode + "-containers.json")
            baseline = states()
            verify_states(baseline, 0)
            require(all(api(URLS[node], "/orders")["body"] == [] for node in ("order1", "order2")), "Expected fresh empty order databases")
            books = [api(URLS["frontend"], "/info/" + str(item))["body"] for item in range(1, 8)]
            require(all(book.get("id") == item for item, book in enumerate(books, 1)), "Seven book catalog incomplete")
            target = max(100, args.buys + 10)
            setup = api(URLS["frontend"], "/update/2", "POST", {"quantity_delta": target - books[1]["quantity"]}, key="baseline-restock")
            require(setup["status"] == 200, "Baseline restock failed")
            evidence = dict(books=books, fresh_states=baseline, setup=setup)
            # Demonstrate fill -> purchase invalidation -> miss -> restock -> miss.
            api(URLS["frontend"], "/info/2")
            evidence["warm_info"] = api(URLS["frontend"], "/info/2")
            api(URLS["frontend"], "/search/distributed%20systems")
            evidence["warm_search"] = api(URLS["frontend"], "/search/distributed%20systems")
            expected_warm = "HIT" if mode == "cache-on" else "BYPASS"
            require(evidence["warm_info"]["cache"] == expected_warm and evidence["warm_search"]["cache"] == expected_warm, "Cache mode/fill mismatch")
            evidence["purchase"] = api(URLS["frontend"], "/purchase/2", "POST", key="demonstration-sale")
            require(evidence["purchase"]["status"] == 201, "Demonstration purchase failed/unknown")
            evidence["first_info_after_purchase"] = api(URLS["frontend"], "/info/2")
            evidence["first_search_after_purchase"] = api(URLS["frontend"], "/search/distributed%20systems")
            expected_miss = "MISS" if mode == "cache-on" else "BYPASS"
            require(evidence["first_info_after_purchase"]["cache"] == expected_miss and evidence["first_info_after_purchase"]["body"].get("quantity") == target - 1, "Stale info after purchase")
            require(evidence["first_search_after_purchase"]["cache"] == expected_miss, "Search not invalidated")
            evidence["purchase_replay"] = api(URLS["frontend"], "/purchase/2", "POST", key="demonstration-sale")
            require(evidence["purchase_replay"]["body"] == evidence["purchase"]["body"], "Idempotent purchase result changed")
            evidence["restock"] = api(URLS["frontend"], "/update/2", "POST", {"quantity_delta": 1}, key="demonstration-restock")
            require(evidence["restock"]["status"] == 200, "Demonstration restock failed")
            evidence["first_info_after_restock"] = api(URLS["frontend"], "/info/2")
            require(evidence["first_info_after_restock"]["cache"] == expected_miss and evidence["first_info_after_restock"]["body"].get("quantity") == target, "Restock cache coherence failed")
            evidence["premeasurement_states"] = states()
            verify_states(evidence["premeasurement_states"], 3)
            write_json(mode + "-consistency.json", evidence)
            command([sys.executable, "tools/benchmark_lab2.py", "--url", URLS["frontend"], "--label", mode,
                     "--samples", str(args.samples), "--buy-count", str(args.buys), "--barrier-samples", str(args.invalidations),
                     "--output", directory], mode + "-benchmark-output.txt")
            final = states()
            verify_states(final, 3 + args.buys)
            require(api(URLS["catalog1"], "/info/2")["body"].get("quantity") == target - args.buys, "Final stock disagrees")
            require(all(len(api(URLS[node], "/orders")["body"]) == args.buys + 1 for node in ("order1", "order2")), "Final order logs disagree")
            write_json(mode + "-final-states.json", final)
            command(compose(project, "logs", "--no-color", "--timestamps"), mode + "-component-logs.txt")
            command(compose(project, "stop"), mode + "-stop.txt")
            active = None
        comparison = compare(directory)
        write_json("workflow-status.json", dict(status="complete", projects=projects, run_id=run_id,
                                                baseline_stock=target, premeasurement_orders=1,
                                                note="Two fresh independent deployments; no volume deleted"))
        if args.leave_running:
            environment["CACHE_ENABLED"] = "1"
            active = projects["cache-on"]
            command(compose(active, "up", "--no-build", "-d", "--wait", "--wait-timeout", "120"), "cache-on-reopened.txt")
            active = None  # Intentionally leave this verified project running.
        print("SUCCESS: five-container checks and cache-on/off measurements completed.", flush=True)
        print("Results: " + str(directory), flush=True)
        print("Measured info speedup: " + str(next(row["speedup"] for row in comparison if row["phase"] == "info")), flush=True)
        if args.leave_running:
            print("Running cache-on frontend: " + URLS["frontend"], flush=True)
    except (RuntimeError, OSError, ValueError) as error:
        write_json("workflow-status.json", dict(status="failed", error=str(error), projects=projects, run_id=run_id))
        if active:
            command(compose(active, "logs", "--no-color", "--timestamps"), "failure-logs.txt", check=False)
            command(compose(active, "stop"), "failure-stop.txt", check=False)
        raise SystemExit("STOPPED: " + str(error))
    finally:
        run_log.close()


if __name__ == "__main__":
    main()
