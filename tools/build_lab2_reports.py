"""Generate the 3-page design and measured performance report using ReportLab.

Design can be generated before measurements. A performance report requires a
completed workflow with raw data; no invented results/placeholders are graphed.
"""
import argparse
import json
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics import renderSVG
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (PageBreak, Paragraph, Preformatted, SimpleDocTemplate,
                               Spacer, Table, TableStyle)

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "lab2"
NAVY, BLUE, GRAY = colors.HexColor("#173352"), colors.HexColor("#306cc5"), colors.HexColor("#f0f3f7")
ACADEMIC_DETAILS = ("An-Najah National University | Computer Engineering<br/>"
                    "Distributed Operating Systems | Instructor: Dr. Samer Al-Arandi<br/>"
                    "Mohammad Khatib - Student ID: 12241358 | Mosab Dawood - Student ID: 12217479")
STYLES = {
    "title": ParagraphStyle("title", fontName="Helvetica-Bold", fontSize=21, leading=25, textColor=NAVY, spaceAfter=9),
    "sub": ParagraphStyle("sub", fontName="Helvetica", fontSize=9, leading=12, textColor=colors.HexColor("#526274"), spaceAfter=12),
    "h": ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=11.5, leading=15, textColor=NAVY, spaceBefore=9, spaceAfter=5),
    "body": ParagraphStyle("body", fontName="Helvetica", fontSize=10, leading=13.5, spaceAfter=7),
    "small": ParagraphStyle("small", fontName="Helvetica", fontSize=8.5, leading=11, spaceAfter=3),
    "code": ParagraphStyle("code", fontName="Courier", fontSize=7.5, leading=10.5, spaceAfter=8),
}


def p(text, style="body"):
    return Paragraph(text, STYLES[style])


def table(rows, widths):
    cells = [[p(escape(str(cell)), "small") for cell in row] for row in rows]
    cells[0] = [p('<font color="#ffffff"><b>' + escape(str(cell)) + '</b></font>', "small") for cell in rows[0]]
    result = Table(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")
    result.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                               ("VALIGN", (0, 0), (-1, -1), "TOP"), ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#d5dce5")),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, GRAY]),
                               ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
                               ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    return result


def footer(canvas, doc):
    canvas.setStrokeColor(colors.HexColor("#d5dce5"))
    canvas.line(44, 39, A4[0] - 44, 39)
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(NAVY)
    canvas.drawString(44, 26, "Bazar Lab 2 | Replication, Caching and Consistency")
    canvas.drawRightString(A4[0] - 44, 26, str(doc.page))


def document(path, story, title):
    path.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(path), pagesize=A4, rightMargin=44, leftMargin=44,
                      topMargin=43, bottomMargin=51, title=title,
                      author="Mohammad Khatib and Mosab Dawood").build(story, onFirstPage=footer, onLaterPages=footer)


def latest_complete():
    candidates = []
    for status in (DOCS / "results").glob("*/workflow-status.json"):
        data = json.loads(status.read_text(encoding="utf-8"))
        if data.get("status") == "complete":
            candidates.append(status.parent)
    return max(candidates, default=None, key=lambda item: item.name)


def design(result):
    story = [p("Bazar Lab 2", "title"), p("Program design and execution guide<br/>" + ACADEMIC_DETAILS, "sub"),
             p("1. Architecture and data ownership", "h"),
             p("This extends Lab 1 with seven books, two catalog replicas, two order replicas, and one frontend. Python/Flask exposes JSON REST APIs; Waitress runs one process per service with multiple threads. Every backend has a separate persistent SQLite database. HTTP is the only cross-service data path."),
             table([["Component", "Responsibility"],
                    ["Frontend (one instance)", "Independent round-robin catalog/order pools; in-memory LRU/TTL read cache; authenticated write barrier."],
                    ["Catalog1 (fixed leader)", "Serialize mutations; persist coordination intent and commit decision; update stock/prices; coordinate all four DBs."],
                    ["Catalog2", "Serve local reads; forward public writes to catalog1; durably apply participant operations."],
                    ["Order1 and Order2", "Forward purchases to catalog1; store the same durable order receipt on both nodes."],
                    ["Persistence", "Four independent volumes. Journal and revision tables are local to each DB; no shared SQLite file."]], [125, 382]),
             p("2. Read path and cache policy", "h"),
             p("A search/info request first obtains read admission. A live cache entry returns locally (HIT); otherwise the next catalog replica is selected (MISS), and only a successful HTTP 200 result is cached. Disabled caching gives BYPASS. Purchases, updates, and errors are never cached or automatically retried. The cache is bounded at 256 entries by default, uses LRU eviction and a 30-second TTL, and copies values on insertion/read. Cache-Control: no-store prevents separate proxy caches."),
             p("3. Coordinated writes and strong consistency", "h"),
             p("Before any DB write, catalog1 calls frontend begin with a unique operation ID. The frontend clears cached reads, stops new read admission, and drains in-flight reads. Catalog1 persists intent, prepares all four participant journals, persists COMMIT, commits every copy, then finalizes and verifies matching revisions/content digests. Only then does it release frontend reads and acknowledge success. A sale decrements both stock copies and records the same order ID, title, price and timestamp in both order logs."),
             p("If an ACK or peer is unavailable, the operation stays pending and cache reads remain blocked. No timer silently unlocks an uncertain write. This also prevents an old in-flight cache miss from refilling data after the write barrier grants ownership."), PageBreak(),
             p("Execution and recovery", "title"),
             p("4. Public and internal APIs", "h"),
             table([["API", "Meaning"], ["GET /search/topic; GET /info/id", "Read catalog results through the frontend/cache."],
                    ["POST /purchase/id; POST /update/id", "Buy one item; change quantity_delta and/or price. Optional Idempotency-Key enables safe same-request replay."],
                    ["/internal/cache/begin, end, stats", "Authenticated frontend invalidation, ownership release and counters."],
                    ["/internal/replication/state, prepare, commit, finalize", "Authenticated participant snapshots and idempotent journal stages."],
                    ["/internal/cluster/ready, recover", "Leader verifies all four copies or replays durable pending work."],
                    ["GET /health; frontend GET /ready", "Process liveness; startup coherence readiness."]], [225, 282]),
             p("5. Run the five-container application", "h"),
             p("Install Docker Desktop with Linux containers and Python with requirements.txt. Use the integration checkout containing both feature branches. Seed/migrate only during quiesced startup. Generate the shared private token; it is ignored by Git and excluded from the Docker build context. Commands below use default ports 5000, 5001, 5011, 5002 and 5012; stop a conflicting Lab 1 deployment first."),
             Preformatted("python tools/lab2_env.py\ndocker compose --env-file .env.lab2 -f compose.lab2.yaml up --build -d --wait\npython tools/lab2_admin.py ready\npython client.py info 2\npython client.py purchase 2\npython client.py info 2", STYLES["code"]),
             p("All five services must use the same INTERNAL_TOKEN. Frontend uses CATALOG_URLS and ORDER_URLS; backend nodes use REPLICA_MODE=1 and distinct DB_PATH values. Catalog1 requires peer/order URLs and FRONTEND_URL; the other backends require CATALOG_LEADER_URL. Compose supplies these settings. Do not use multiple frontend processes or multiple writer-leader processes."),
             p("6. Failure handling and reproducibility", "h"),
             p("Preserve all volumes after a failed write. Restore the failed node with its original DB, then run python tools/lab2_admin.py recover and ready. A durable COMMIT is completed rather than rolled back after a participant might have applied it. Operation IDs and payload hashes reject conflicting replays. A retry with the same client key returns the original receipt without another decrement. Without a supplied key, do not retry an ambiguous purchase."),
             p("Drain writers before restarting the frontend: its gate has no durable epoch fencing. Startup readiness detects pending work but does not guarantee arbitrary crash recovery in the interval between begin ACK and intent persistence. The design intentionally has no automatic leader promotion or online empty-replica reseeding. Restore from backup/operator reconciliation after journal loss."), PageBreak(),
             p("Tradeoffs and validation", "title"),
             p("7. Design choices and limitations", "h"),
             table([["Choice", "Benefit and cost"],
                    ["Single writer; four-copy commit", "Prevents overselling and inconsistent receipts; adds REST/SQLite work and blocks when any participant is unavailable."],
                    ["Invalidate all cached reads", "Simple correctness for info and topic searches; lower hit rate than item/topic-specific invalidation."],
                    ["LRU + TTL", "Bounded memory and automatic expiry; TTL is not a substitute for write invalidation."],
                    ["Round robin without mutation retry", "Predictable distribution; deliberately no retry that could duplicate an unconfirmed sale."],
                    ["Blocking recovery", "Preserves a durable decision after lost ACKs; lower availability and manual recovery rather than split-brain writes."],
                    ["SQLite + shared internal token", "Small reproducible local lab; HTTP/private admin APIs are not a production security model."]], [144, 363]),
             p("8. Measured validation plan and evidence", "h"),
             p("The host verification completed 47 tests successfully, including real five-process HTTP requests, purchase/restock invalidation, replica equality, cross-order idempotency and peer restart. Unit/route tests additionally inject lost begin/commit/finalize/end ACKs, leader restart, divergence, and an in-flight read racing a real write. See integrated_test_output.txt. These tests do not by themselves prove Docker or separate-machine execution."),
             p("measure_lab2.cmd builds one image and uses two unique five-container projects with fresh independent volumes. The host client uses port 5100 to avoid Lab 1. Both modes receive the same preparation writes and starting stock/order counts. The workload measures 100 info and 100 search reads, 20 purchases, first reads after purchases, and 20 no-op invalidation/release cycles. Means use successful samples, while all status/cache counts and raw CSV are retained. No-op callback timing isolates cache/network overhead; purchase timing also includes DB/replication cost."),
             p("Docker/performance evidence: " + ("a complete measured run exists in results/" + escape(result.name) + "; see performance_report.pdf, raw CSV, component logs, image ID and environment metadata." if result else "not yet recorded. Run measure_lab2.cmd and regenerate reports before final submission; no performance result is claimed here.")),
             p("9. Improvements and extensions", "h"),
             p("Persist/fence the frontend coordinator epoch for arbitrary restarts; add item/topic-specific invalidation and read coalescing; use quorum replication with a consensus-based leader to improve availability; support authenticated snapshot transfer for replacement replicas; add health-aware read routing, metrics, TLS and authorized administration. Each requires explicit consistency/recovery tests. Five containers on one host demonstrate isolation, while a multi-host claim requires an actual independent-host run.")]
    document(DOCS / "design.pdf", story, "Bazar Lab 2 - Program Design")


def performance(result):
    status = json.loads((result / "workflow-status.json").read_text())
    if status.get("status") != "complete":
        raise ValueError("Performance PDF requires a complete observed workflow")
    rows = json.loads((result / "comparison.json").read_text())
    environment = json.loads((result / "environment.json").read_text())
    data = [["Phase", "Cache on (ms)", "Cache off (ms)", "Off / on", "Samples per mode"]]
    for row in rows:
        data.append([row["phase"], f'{row["cache_on_ms"]:.3f}', f'{row["cache_off_ms"]:.3f}', f'{row["speedup"]:.2f}x', str(row["samples_on"])])
    chart = Drawing(500, 245)
    # Separate axes keep fast query bars visible beside slower replicated buys.
    for x, width, phases, title in ((45, 195, ("info", "search"), "Queries (ms)"),
                                     (320, 145, ("purchase",), "Purchases (ms)")):
        selected = [row for row in rows if row["phase"] in phases]
        bars = VerticalBarChart()
        bars.x, bars.y, bars.width, bars.height = x, 52, width, 150
        bars.data = [[row["cache_on_ms"] for row in selected], [row["cache_off_ms"] for row in selected]]
        bars.categoryAxis.categoryNames = [row["phase"] for row in selected]
        bars.valueAxis.valueMin = 0
        bars.bars[0].fillColor, bars.bars[1].fillColor = BLUE, colors.HexColor("#dc8a2e")
        bars.groupSpacing = 12
        chart.add(bars)
        chart.add(String(x, 214, title, fontName="Helvetica-Bold", fontSize=10))
    chart.add(String(18, 234, "Mean successful HTTP latency - independent vertical axes", fontName="Helvetica", fontSize=9))
    chart.add(String(100, 14, "Blue: cache on     Orange: cache off", fontName="Helvetica", fontSize=9))
    story = [p("Observed performance", "title"), p("Bazar Lab 2<br/>" + ACADEMIC_DETAILS, "sub"),
             p("All numbers below are derived from the retained raw HTTP samples. Two fresh independent deployments used the same image and preparation workload. The client ran on the host; all five Linux containers ran on one Docker Desktop host. This is a sequential latency experiment, not a throughput or geographically distributed benchmark."),
             table(data, [181, 85, 85, 65, 91]), Spacer(1, 12), chart,
             p("Interpretation", "h"),
             p("Off/on greater than 1 indicates lower latency with cache enabled; less than 1 indicates overhead or run variation. Purchases always execute the full backend protocol and are not served from cache. First reads after writes/invalidation are deliberately misses, so they include backend query cost. No-op begin/end timings measure invalidation/barrier round trips without database mutation. All unsuccessful requests would prevent this comparison from being accepted."),
             PageBreak(), p("Method and consistency evidence", "title"),
             p("Observed findings", "h"),
             p("Info and search means were respectively " +
               ", ".join(f'{next(row for row in rows if row["phase"] == phase)["improvement_percent"]:.1f}%' for phase in ("info", "search")) +
               " lower with caching in this run. The seven-book dataset is small and host/network overhead remains, so the cache benefit is modest. "
               "Both purchase modes execute the same replicated write protocol. Their timing difference, and differences between no-op callback phases, "
               "must not be attributed directly to cached writes; mode order and machine conditions can affect all phases."),
             p("Environment", "h"),
             p(escape(environment["os"]) + "<br/>Logical host CPUs: " + str(environment["logical_cpu_count"]) +
               "<br/>Docker: " + escape(str(environment["docker_server"])) +
               "<br/>Source commit: " + escape(environment.get("source_commit", "unavailable"))),
             p("Both runs started from empty independent DB volumes, verified matching revision 0, then performed the same baseline restock, one demonstration sale, idempotent replay and restoring restock. Premeasurement revision was 3 and the initial order count was 1. Cache mode was the intended experimental difference. Each run warmed info/search before timing. All final revisions/digests, stock counts and order counts were checked."),
             p("Evidence files", "h"),
             p("cache-on/off.csv contain every measured status, cache header and latency. cache-on/off.json contain means and failure counts. The consistency JSON records fill, purchase invalidation, first miss, idempotent replay and restock. Final-state JSON verifies both catalog and both order copies. Component logs, container metadata, Docker/image identifiers, build output and environment.json record the actual execution."),
             p("Limitations", "h"),
             p("There is one run per mode, with cache-on preceding cache-off. OS scheduling, Docker warmup, CPU scaling and background activity may affect small differences. Workloads are sequential; no confidence intervals or saturation/throughput claims are made. The invalidation samples are no-op writes and exclude replicated SQL work. A stronger evaluation would repeat randomized mode order, use more seeds/workloads, and measure separate physical machines."),
             p("Reproduce", "h"), Preformatted("measure_lab2.cmd\n# Or: python tools/run_docker_experiments.py --leave-running\n# Rebuild PDF/standard vector chart after collecting results:\npython tools/build_lab2_reports.py", STYLES["code"])]
    document(DOCS / "performance_report.pdf", story, "Bazar Lab 2 - Measured Performance")
    renderSVG.drawToFile(chart, str(result / "response-time-comparison.svg"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path)
    args = parser.parse_args()
    selected = args.results or latest_complete()
    design(selected)
    print("Created " + str(DOCS / "design.pdf"))
    if selected:
        performance(selected)
        print("Created measured performance report and comparison chart from " + str(selected))
    else:
        print("Performance report not created: no complete measured run exists")
