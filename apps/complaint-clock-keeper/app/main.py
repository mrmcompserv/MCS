from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


GREETING = "Complaint Clock Keeper | Team MCS"
BUILD_TAG = os.environ.get("BUILD_TAG", "local")
DATABASE_PATH = Path(os.environ.get("DATABASE_PATH", "complaints.db"))
CONTROLLED_LABELS = {
    "chequing_savings": ("chequing", "account", "overdraft", "fee"),
    "fees_charges": ("fee", "charge", "overdraft"),
}


def classify(text: str) -> list[str]:
    normalized = text.lower()
    labels = [
        label
        for label, terms in CONTROLLED_LABELS.items()
        if any(term in normalized for term in terms)
    ]
    return labels or ["general_inquiry"]


def parse_received_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("received_date must be a valid ISO date (YYYY-MM-DD)") from exc


class ComplaintStore:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS tickets (
                    id TEXT PRIMARY KEY,
                    text TEXT NOT NULL,
                    received_date TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    labels TEXT NOT NULL,
                    deadline TEXT NOT NULL,
                    status TEXT NOT NULL,
                    acknowledgement_draft TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    details TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(ticket_id) REFERENCES tickets(id)
                );
                """
            )

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def create_ticket(self, text: str, received_date: date, channel: str) -> dict:
        ticket_id = f"CLK-{uuid.uuid4().hex[:10].upper()}"
        labels = classify(text)
        deadline = received_date + timedelta(days=56)
        acknowledgement = (
            "We received your complaint and will review it. "
            "A human reviewer will follow up before the response deadline."
        )
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO tickets (
                    id, text, received_date, channel, labels, deadline, status,
                    acknowledgement_draft, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_id,
                    text,
                    received_date.isoformat(),
                    channel,
                    json.dumps(labels),
                    deadline.isoformat(),
                    "pending_human_review",
                    acknowledgement,
                    created_at,
                ),
            )
            connection.execute(
                """
                INSERT INTO audit_events (
                    ticket_id, action, actor, details, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    ticket_id,
                    "ticket_created",
                    "system",
                    json.dumps({"labels": labels, "deadline": deadline.isoformat()}),
                    created_at,
                ),
            )
        return self.get_ticket(ticket_id)

    def get_ticket(self, ticket_id: str) -> dict | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM tickets WHERE id = ?", (ticket_id,)
            ).fetchone()
            if row is None:
                return None
            ticket = dict(row)
            ticket["labels"] = json.loads(ticket["labels"])
            ticket["audit"] = [
                dict(event)
                for event in connection.execute(
                    """
                    SELECT action, actor, details, created_at
                    FROM audit_events
                    WHERE ticket_id = ?
                    ORDER BY id
                    """,
                    (ticket_id,),
                ).fetchall()
            ]
            return ticket

    def list_tickets(self) -> list[dict]:
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT id FROM tickets ORDER BY created_at DESC"
            ).fetchall()
        return [ticket for row in rows if (ticket := self.get_ticket(row["id"]))]

    def approve_ticket(self, ticket_id: str, actor: str) -> dict | None:
        now = datetime.now(timezone.utc).isoformat()
        with self._connection() as connection:
            updated = connection.execute(
                """
                UPDATE tickets SET status = 'approved'
                WHERE id = ? AND status = 'pending_human_review'
                """,
                (ticket_id,),
            ).rowcount
            if updated == 0:
                return None
            connection.execute(
                """
                INSERT INTO audit_events (
                    ticket_id, action, actor, details, created_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (ticket_id, "human_approval", actor, "{}", now),
            )
        return self.get_ticket(ticket_id)


STORE = ComplaintStore(DATABASE_PATH)


def page_html() -> str:
    tickets = STORE.list_tickets()
    if tickets:
        ticket_rows = "".join(
            (
                "<tr>"
                f"<td><code>{escape(ticket['id'])}</code></td>"
                f"<td>{escape(', '.join(ticket['labels']))}</td>"
                f"<td>{escape(ticket['deadline'])}</td>"
                f"<td><span class=\"status-pill status-{escape(ticket['status'])}\">{escape(ticket['status'].replace('_', ' ').title())}</span></td>"
                f"<td>{'<button class=\"review-button\" data-review=\"' + escape(ticket['id']) + '\">Approve</button>' if ticket['status'] == 'pending_human_review' else '<span class=\"reviewed\">Reviewed</span>'}</td>"
                "</tr>"
            )
            for ticket in tickets
        )
    else:
        ticket_rows = '<tr><td class="empty-state" colspan="5">No complaints yet. Create the first ticket above.</td></tr>'
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(GREETING)}</title>
<style>
:root{{color-scheme:light;--navy:#071a33;--blue:#1769e0;--blue-dark:#0e50ad;--ink:#14243a;--muted:#596880;--line:#d9e2ee;--surface:#fff;--canvas:#f3f6fa;--success:#176b45;--warning:#9a6100}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--canvas);color:var(--ink);font:16px/1.55 system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}}
header{{background:linear-gradient(120deg,var(--navy),#12345f);color:#fff;padding:2.25rem max(1rem,calc((100vw - 72rem)/2));border-bottom:.4rem solid var(--blue)}}
header h1{{margin:0;font-size:clamp(1.75rem,4vw,2.75rem);line-height:1.12;letter-spacing:-.025em}}
header p{{margin:.55rem 0 1rem;color:#d8e7f7;max-width:46rem}}
main{{max-width:72rem;margin:auto;padding:1.5rem 1rem 2.5rem}}
.grid{{display:grid;grid-template-columns:minmax(0,1.35fr) minmax(18rem,.65fr);gap:1.25rem}}
.panel{{background:var(--surface);border:1px solid var(--line);border-radius:.9rem;padding:1.35rem;box-shadow:0 12px 30px #10243a12}}
.panel h2{{margin:.1rem 0 .35rem;font-size:1.35rem}}
.panel-intro{{margin:.15rem 0 1.1rem;color:var(--muted)}}
.field{{margin-top:1rem}}label{{display:block;font-weight:750;margin-bottom:.35rem}}
input,textarea,select{{width:100%;padding:.78rem .85rem;border:1px solid #9baac0;border-radius:.55rem;background:#fff;color:var(--ink);font:inherit}}
textarea{{min-height:8.5rem;resize:vertical}}
input:hover,textarea:hover,select:hover{{border-color:#6f829d}}
button{{border:0;border-radius:.55rem;padding:.8rem 1.1rem;background:var(--blue);color:#fff;font-weight:750;cursor:pointer}}
button:hover{{background:var(--blue-dark)}}button:focus-visible,input:focus-visible,textarea:focus-visible,select:focus-visible{{outline:3px solid #f2b544;outline-offset:2px}}
.primary-button{{width:100%;margin-top:1.1rem}}
.badge{{display:inline-flex;align-items:center;background:#dcecff;color:#0c458f;padding:.38rem .72rem;border-radius:99px;font-weight:750;font-size:.85rem}}
.review-panel{{background:#f7faff;border-left:.32rem solid var(--blue)}}.review-panel ol{{padding-left:1.25rem;margin:.8rem 0 1.2rem;color:var(--muted)}}
.health{{border-top:1px solid var(--line);padding-top:1rem;margin:1.25rem 0 0}}.health a{{color:var(--blue-dark);font-weight:700}}
.status{{min-height:1.55rem;margin:.75rem 0 0;color:var(--success);font-weight:700}}
.tickets{{margin-top:1.25rem;overflow:hidden}}.table-wrap{{overflow-x:auto;margin-top:.8rem}}
table{{width:100%;border-collapse:collapse;min-width:45rem}}th,td{{padding:.78rem;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}}
th{{color:var(--muted);font-size:.78rem;text-transform:uppercase;letter-spacing:.055em}}tbody tr:last-child td{{border-bottom:0}}
code{{font-family:ui-monospace,Consolas,monospace;font-weight:750;color:#173e70}}
.status-pill{{display:inline-flex;padding:.28rem .58rem;border-radius:99px;background:#edf1f7;color:#45556d;font-size:.82rem;font-weight:750;white-space:nowrap}}
.status-pending_human_review{{background:#fff2d6;color:var(--warning)}}.status-approved{{background:#daf4e6;color:var(--success)}}
.review-button{{padding:.48rem .72rem}}.reviewed{{color:var(--muted);font-weight:700}}.empty-state{{padding:2.2rem;text-align:center;color:var(--muted)}}
@media(max-width:760px){{header{{padding-top:1.6rem;padding-bottom:1.6rem}}main{{padding-top:1rem}}.grid{{grid-template-columns:1fr}}.panel{{padding:1.1rem}}.tickets{{padding:0}}.tickets h2{{padding:1.1rem 1.1rem 0;margin:0}}.table-wrap{{margin-top:.6rem}}}}
</style>
</head>
<body>
<header><h1>{escape(GREETING)}</h1><p>A controlled complaint intake desk with deterministic classification, transparent deadlines, and human review.</p><span class="badge">Build {escape(BUILD_TAG)}</span></header>
<main>
<div class="grid">
<section class="panel" aria-labelledby="intake-heading"><h2 id="intake-heading">Log a complaint</h2><p class="panel-intro">Enter synthetic complaint details. The app will create a ticket without sending anything.</p>
<form id="ticket-form">
<div class="field"><label for="text">Complaint text</label><textarea id="text" name="text" required minlength="3" placeholder="Describe the synthetic complaint"></textarea></div>
<div class="field"><label for="received_date">Received date</label><input id="received_date" name="received_date" type="date" required></div>
<div class="field"><label for="channel">Channel</label><select id="channel" name="channel"><option>web</option><option>phone</option><option>email</option></select></div>
<button class="primary-button" type="submit">Create ticket</button><p id="form-status" class="status" role="status" aria-live="polite"></p>
</form>
</section>
<section class="panel review-panel" aria-labelledby="review-heading"><h2 id="review-heading">Review boundary</h2><p class="panel-intro">The workflow stays in human review by design.</p><ol><li>Controlled labels are assigned locally.</li><li>The response deadline is 56 calendar days.</li><li>A draft is available but cannot be sent.</li><li>Approval creates an append-only audit event.</li></ol><p class="health"><strong>Service health:</strong> <a href="/health">/health</a></p></section>
</div>
<section class="panel tickets" aria-labelledby="tickets-heading"><h2 id="tickets-heading">Tickets</h2><div class="table-wrap"><table><thead><tr><th scope="col">ID</th><th scope="col">Labels</th><th scope="col">Deadline</th><th scope="col">Status</th><th scope="col">Action</th></tr></thead><tbody>{ticket_rows}</tbody></table></div></section>
</main>
<script>
const form=document.querySelector("#ticket-form"), status=document.querySelector("#form-status");
form.addEventListener("submit",async event=>{{event.preventDefault();status.textContent="Creating ticket...";const data=Object.fromEntries(new FormData(form));try{{const response=await fetch("/api/tickets",{{method:"POST",headers:{{"Content-Type":"application/json"}},body:JSON.stringify(data)}});const result=await response.json();if(!response.ok)throw new Error(result.error);status.textContent=`Created ${{result.id}}`;location.reload();}}catch(error){{status.textContent=error.message;}}}});
document.querySelectorAll("[data-review]").forEach(button=>button.addEventListener("click",async()=>{{const response=await fetch(`/api/tickets/${{button.dataset.review}}/approve`,{{method:"POST",headers:{{"Content-Type":"application/json"}},body:JSON.stringify({{"actor":"workshop-reviewer"}})}});if(response.ok)location.reload();else{{const result=await response.json();alert(result.error);}}}}));
</script>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: HTTPStatus, payload: object, content_type: str = "application/json") -> None:
        body = (
            payload.encode()
            if isinstance(payload, str)
            else json.dumps(payload).encode()
        )
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 1_000_000:
            raise ValueError("request body is too large")
        try:
            return json.loads(self.rfile.read(length) or "{}")
        except json.JSONDecodeError as exc:
            raise ValueError("request body must be valid JSON") from exc

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/":
            self._send(HTTPStatus.OK, page_html(), "text/html; charset=utf-8")
        elif path == "/health":
            self._send(HTTPStatus.OK, {"status": "ok", "build": BUILD_TAG})
        elif path == "/api/tickets":
            self._send(HTTPStatus.OK, {"tickets": STORE.list_tickets()})
        elif path.startswith("/api/tickets/"):
            ticket = STORE.get_ticket(path.rsplit("/", 1)[-1])
            if ticket is None:
                self._send(HTTPStatus.NOT_FOUND, {"error": "ticket not found"})
            else:
                self._send(HTTPStatus.OK, ticket)
        else:
            self._send(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            data = self._read_json()
            if path == "/api/tickets":
                text = data.get("text", "").strip()
                channel = data.get("channel", "").strip()
                if len(text) < 3:
                    raise ValueError("text must contain at least 3 characters")
                if channel not in {"web", "phone", "email"}:
                    raise ValueError("channel must be web, phone, or email")
                received_date = parse_received_date(data.get("received_date", ""))
                ticket = STORE.create_ticket(text, received_date, channel)
                self._send(HTTPStatus.CREATED, ticket)
            elif path.endswith("/approve"):
                ticket_id = path.split("/")[-2]
                actor = data.get("actor", "").strip()
                if len(actor) < 3:
                    raise ValueError("actor must contain at least 3 characters")
                ticket = STORE.approve_ticket(ticket_id, actor)
                if ticket is None:
                    self._send(HTTPStatus.CONFLICT, {"error": "ticket cannot be approved"})
                else:
                    self._send(HTTPStatus.OK, ticket)
            else:
                self._send(HTTPStatus.NOT_FOUND, {"error": "not found"})
        except ValueError as exc:
            self._send(HTTPStatus.BAD_REQUEST, {"error": str(exc)})

    def log_message(self, format: str, *args: object) -> None:
        return


def run() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("PORT", "8000"))), Handler)
    print(f"Complaint Clock Keeper listening on {server.server_address}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    run()
