"""Rebuild the three-page design document (requires reportlab)."""
from pathlib import Path
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                               TableStyle, PageBreak)

OUT = Path(__file__).with_name("design.pdf")
NAVY = colors.HexColor("#233447")
styles = {
    "title": ParagraphStyle("title", fontName="Times-Bold", fontSize=22, leading=26,
                            spaceAfter=12, textColor=NAVY),
    "sub": ParagraphStyle("sub", fontName="Times-Italic", fontSize=11, leading=14,
                          spaceAfter=15),
    "h": ParagraphStyle("h", fontName="Times-Bold", fontSize=13, leading=16,
                        spaceBefore=10, spaceAfter=6, textColor=NAVY),
    "body": ParagraphStyle("body", fontName="Times-Roman", fontSize=11, leading=15,
                           alignment=TA_LEFT, spaceAfter=8),
    "small": ParagraphStyle("small", fontName="Times-Roman", fontSize=9, leading=12,
                            spaceAfter=5),
    "code": ParagraphStyle("code", fontName="Courier", fontSize=8.5, leading=12,
                           spaceAfter=7),
}
story = []


def p(text, style="body"):
    story.append(Paragraph(text, styles[style]))


def h(text):
    p(text, "h")


def code(text):
    p(escape(text).replace("\n", "<br/>"), "code")


def table(rows, widths):
    data = [[Paragraph(escape(cell), styles["small"]) for cell in row] for row in rows]
    obj = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    obj.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EDF1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, NAVY),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#CBD1D6")),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(obj)
    story.append(Spacer(1, 8))


p("Bazar.com: Design and Operation", "title")
p("Distributed and Operating Systems | Lab 1 | Fall 2026", "sub")
h("1. Overall design")
p("The store contains the four books listed in the assignment. The first two belong "
  "to distributed systems and the last two to undergraduate school. Initial prices "
  "and quantities are demonstration values. The program has two tiers and three "
  "independent Flask services. Each service can run as its own process or Linux container.")
table([
    ["Service", "Responsibility", "Own persistent data"],
    ["Frontend :5000", "Accept client requests and call the correct backend", "None"],
    ["Catalog :5001", "Find books and update stock or prices", "catalog.sqlite3"],
    ["Order :5002", "Process purchases and keep the order log", "orders.sqlite3"],
], [95, 245, 135])
p("Search and information requests go from the client through the front end to the "
  "catalog. A purchase goes from the client through the front end to the order "
  "service, which then contacts the catalog. All service communication uses HTTP "
  "and JSON. No service reads another service's database file.")
h("2. Search, information and purchase flow")
p("Search returns each matching book's ID and title. Information returns the title, "
  "topic, quantity and price. When buying, the order service first queries the catalog. "
  "If the book exists and is in stock, it requests a quantity change of minus one. "
  "The catalog checks the stock again inside a write transaction. This second check "
  "is necessary because another buyer may have purchased the last copy after the first query.")
p("After a successful stock update, the order service inserts an order containing a "
  "unique ID, the book ID, title, purchase price and UTC time. It logs the required "
  "message, for example: bought book RPCs for Noobs. The client prints the message "
  "and formatted JSON. Out-of-stock requests return status 409 without inserting an order.")
h("3. Concurrency and storage")
p("Waitress serves each Flask application with 16 threads. Every database operation "
  "opens its own SQLite connection. The catalog uses BEGIN IMMEDIATE so a stock check "
  "and change cannot interleave with another writer. A database constraint also "
  "prevents negative stock. Prices are stored as integer cents to avoid floating-point "
  "storage errors. Connections close after each operation. Existing data is retained "
  "on restart because seed records use INSERT OR IGNORE.")

story.append(PageBreak())
p("Interfaces and Deployment", "title")
h("4. REST interfaces")
table([
    ["Service", "Method and route", "Result"],
    ["Frontend", "GET /search/<topic>", "List of IDs and titles"],
    ["Frontend", "GET /info/<id>", "Book details"],
    ["Frontend", "POST /purchase/<id>", "Created order, status 201"],
    ["Catalog", "GET /search/<topic>", "Query by subject"],
    ["Catalog", "GET /info/<id>", "Query by item"],
    ["Catalog", "POST /update/<id>", "Updated book details"],
    ["Order", "POST /purchase/<id>", "Check, decrement and record"],
    ["Order", "GET /orders", "Inspect recorded orders"],
    ["All", "GET /health", "Process health response"],
], [77, 220, 178])
p("An update body may include quantity_delta, price, or both. For example, "
  '{"quantity_delta": 5, "price": 42.75} adds five copies and changes the price. '
  "Negative quantity changes are allowed only if enough stock remains. A periodic "
  "stock delivery can use this endpoint. Unknown items return 404, invalid input "
  "returns 400, and unavailable backends return 503. Search accepts a URL-encoded "
  "topic, such as distributed%20systems.")
h("5. How to run with Docker Compose")
p("Install and start Docker Desktop using Linux containers. Run the commands below "
  "from the project directory. Python on the host is needed only for the client; "
  "the services and their packages are installed in the images.")
code('docker compose up --build -d --wait\ndocker compose ps\npython client.py search "distributed systems"\npython client.py info 2\npython client.py purchase 2\npython client.py info 2\ndocker compose logs --no-color > docs/docker_output.txt')
p("Compose creates exactly three Debian-based Linux containers. The order and front "
  "end use the catalog service name for HTTP requests. The catalog and order databases "
  "use separate named volumes. Published ports bind to localhost. Health checks and "
  "startup dependencies delay dependent containers until their backends respond. "
  "docker compose down stops the services while retaining their data volumes.")
p("The same services can run on separate machines by setting CATALOG_URL, ORDER_URL, "
  "HOST, PORT and DB_PATH. For local development, install requirements.txt and run "
  "python run_local.py. That starts three host processes and is distinct from the "
  "required container deployment. README.md gives commands for Windows and Linux.")

story.append(PageBreak())
p("Tradeoffs and Verification", "title")
h("6. Design choices and known limits")
p("Flask keeps the service code small, and SQLite provides transactions without a "
  "separate database server. A CSV file would require careful locking and rewriting "
  "for concurrent updates. Sharing helper functions reduces repeated code, while "
  "independent databases keep service ownership clear. The front end stores no state "
  "and can be replaced without losing orders.")
p("The catalog transaction protects stock, but it does not make a purchase atomic "
  "across both backends. If the order service crashes after the catalog commits and "
  "before the order insert, stock may decrease without a saved order. A lost HTTP "
  "response can also leave the outcome unknown. This version does not automatically "
  "retry purchases because a retry could buy twice. It is a small lab application, "
  "with no login, payment processing, TLS, or authenticated administrative updates. "
  "These are explicit limitations rather than claimed production features.")
h("7. Improvements")
p("A useful extension is a client-generated idempotency key persisted by both "
  "backends. A reservation or saga protocol could track pending purchases and "
  "recover or compensate after failures. A recovery worker could reconcile catalog "
  "reservations with pending order records. Authentication should protect stock and "
  "price updates. Pagination, dependency-aware readiness checks, metrics and replica "
  "support would help if the store grows. SQLite serializes writers, so high write "
  "traffic would eventually need a different storage design.")
h("8. What was verified in this run")
p("Five route-level Flask/SQLite tests passed on Windows with Python 3.14.10, "
  "Flask 3.1.2 and Waitress 3.0.2 installed. The test adapter delivers calls in process. "
  "It exercises actual routes and database operations but does not test TCP or Docker. "
  "A concurrency case sent 30 purchases through 12 client threads with five copies "
  "available: exactly five succeeded, 25 returned a stock conflict, and the final "
  "stock was zero. Restocking, input rejection, searches and data persistence on "
  "application recreation also passed.")
p("The required deployment was then verified with Docker Desktop 4.99.0, Engine "
  "29.9.3 and Compose 5.7.0. All three Linux containers reported healthy. The host "
  "client searched distributed systems, requested book 2, purchased it with status "
  "201, and requested it again. The captured run shows quantity decreasing from "
  "four to three at a price of 50. The order log printed bought book RPCs for Noobs. "
  "Actual client output, service logs and container status are included in docs.")
p("The separate host-process integration suite could not start in the managed "
  "terminal because its sockets were denied (WinError 10013). This failed attempt "
  "is retained separately and is not presented as a passing test. It does not "
  "replace the successful three-container HTTP demonstration. Local Git commits "
  "and a history bundle are supplied; GitHub upload remains pending. Run both "
  "test suites using the README instructions, and use verify_windows.cmd to "
  "repeat the Docker demonstration.")
h("References")
p("Assignment: Lab1-v3.pdf. Framework and server references: "
  "https://flask.palletsprojects.com/en/stable/deploying/waitress/ and "
  "https://docs.docker.com/compose/ .", "small")


def footer(canvas, doc):
    canvas.setStrokeColor(colors.HexColor("#B7BFC6"))
    canvas.line(60, 44, A4[0] - 60, 44)
    canvas.setFont("Times-Roman", 9)
    canvas.drawString(60, 30, "Bazar.com | Lab 1 | 15 November 2026")
    canvas.drawRightString(A4[0] - 60, 30, str(doc.page))


SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=60, rightMargin=60,
                  topMargin=47, bottomMargin=58, title="Bazar.com Design and Operation",
                  author="").build(story, onFirstPage=footer, onLaterPages=footer)
print(OUT)
