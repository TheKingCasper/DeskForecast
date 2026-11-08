"""
DeskForecast - Flask application (Alpha)

Ties the Intake, Classification, and Routing pieces together:
  1. A user submits a ticket (web form or JSON API).
  2. The ticket text is sent to classifier.prediction_model().
  3. The ticket is saved to SQLite with a category, confidence, and status.
  4. Technicians can list and view tickets.

See docs/api-spec.md for the full interface definitions.

Run:
    pip install -r requirements.txt
    python app.py
Then open http://127.0.0.1:5000
"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from flask import (Flask, abort, g, jsonify, redirect, render_template,
                   request, url_for)

from classifier import prediction_model

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "deskforecast.db"

# Tickets classified at or above this confidence are routed automatically.
# Anything below goes to the manual review queue (see pitch: routing algorithm).
CONFIDENCE_THRESHOLD = 0.70

MAX_TITLE_LEN = 200
MAX_DESCRIPTION_LEN = 5000

# Ticket status values (see docs/api-spec.md, "Ticket statuses")
STATUS_NEEDS_INFO = "needs_info"      # description too vague to classify
STATUS_NEEDS_REVIEW = "needs_review"  # low confidence -> manual override queue
STATUS_OPEN = "open"                  # classified, ready for a technician
STATUS_ASSIGNED = "assigned"          # a technician has taken it
STATUS_CLOSED = "closed"
VALID_STATUSES = {STATUS_NEEDS_INFO, STATUS_NEEDS_REVIEW, STATUS_OPEN,
                  STATUS_ASSIGNED, STATUS_CLOSED}

app = Flask(__name__)


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------
def get_db():
    """Return a SQLite connection for the current request."""
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    """Create the tickets table if it does not exist."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tickets (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                title       TEXT    NOT NULL,
                description TEXT    NOT NULL,
                requester   TEXT    NOT NULL,
                category    TEXT,
                confidence  REAL,
                status      TEXT    NOT NULL,
                assigned_to TEXT,
                created_at  TEXT    NOT NULL,
                updated_at  TEXT    NOT NULL
            )
        """)


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def row_to_dict(row):
    return dict(row) if row is not None else None


# ---------------------------------------------------------------------------
# Intake: validation
# ---------------------------------------------------------------------------
def validate_ticket_input(data):
    """
    Check required fields. Returns (cleaned_dict, errors_list).
    """
    errors = []
    title = str(data.get("title", "")).strip()
    description = str(data.get("description", "")).strip()
    requester = str(data.get("requester", "")).strip()

    if not title:
        errors.append("title is required")
    elif len(title) > MAX_TITLE_LEN:
        errors.append(f"title must be {MAX_TITLE_LEN} characters or fewer")

    if not description:
        errors.append("description is required")
    elif len(description) > MAX_DESCRIPTION_LEN:
        errors.append(
            f"description must be {MAX_DESCRIPTION_LEN} characters or fewer")

    if not requester:
        errors.append("requester is required")

    return {"title": title, "description": description,
            "requester": requester}, errors


# ---------------------------------------------------------------------------
# Classification + Routing
# ---------------------------------------------------------------------------
def classify_ticket(description):
    """
    Wraps classifier.prediction_model().

    Returns (category, confidence, status):
      - (None, None, "needs_info")          if the description is too vague
      - (category, conf, "needs_review")    if conf < CONFIDENCE_THRESHOLD
      - (category, conf, "open")            otherwise
    If the model raises an error, the ticket is still saved and sent to
    manual review so no ticket is ever lost.
    """
    try:
        result = prediction_model(description)
    except Exception as exc:  # model file missing, version mismatch, etc.
        app.logger.error("Classifier failed: %s", exc)
        return None, None, STATUS_NEEDS_REVIEW

    if result is None:
        return None, None, STATUS_NEEDS_INFO

    category, confidence = result
    category, confidence = str(category), float(confidence)
    status = STATUS_OPEN if confidence >= CONFIDENCE_THRESHOLD \
        else STATUS_NEEDS_REVIEW
    return category, confidence, status


def create_ticket(title, description, requester):
    """Classify, route, and store a new ticket. Returns the saved ticket."""
    category, confidence, status = classify_ticket(description)
    ts = now_iso()
    db = get_db()
    cur = db.execute(
        """INSERT INTO tickets (title, description, requester, category,
                                confidence, status, assigned_to,
                                created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, NULL, ?, ?)""",
        (title, description, requester, category, confidence, status, ts, ts),
    )
    db.commit()
    return get_ticket(cur.lastrowid)


def get_ticket(ticket_id):
    row = get_db().execute(
        "SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    return row_to_dict(row)


def list_tickets(status=None, category=None):
    sql = "SELECT * FROM tickets"
    clauses, params = [], []
    if status:
        clauses.append("status = ?")
        params.append(status)
    if category:
        clauses.append("category = ?")
        params.append(category)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY id DESC"
    return [row_to_dict(r) for r in get_db().execute(sql, params).fetchall()]


def update_ticket(ticket_id, changes):
    """
    Apply allowed changes (status, category, assigned_to).
    Returns (ticket, errors).
    """
    ticket = get_ticket(ticket_id)
    if ticket is None:
        return None, ["ticket not found"]

    allowed = {"status", "category", "assigned_to"}
    unknown = set(changes) - allowed
    if unknown:
        return None, [f"cannot update field(s): {', '.join(sorted(unknown))}"]

    updates = {}
    if "status" in changes:
        if changes["status"] not in VALID_STATUSES:
            return None, [f"status must be one of {sorted(VALID_STATUSES)}"]
        updates["status"] = changes["status"]
    if "category" in changes:
        # Manual override by a technician
        updates["category"] = str(changes["category"]).strip() or None
    if "assigned_to" in changes:
        assignee = str(changes["assigned_to"] or "").strip() or None
        updates["assigned_to"] = assignee
        if assignee and "status" not in changes:
            updates["status"] = STATUS_ASSIGNED

    if not updates:
        return ticket, []

    updates["updated_at"] = now_iso()
    set_sql = ", ".join(f"{col} = ?" for col in updates)
    db = get_db()
    db.execute(f"UPDATE tickets SET {set_sql} WHERE id = ?",
               (*updates.values(), ticket_id))
    db.commit()
    return get_ticket(ticket_id), []


# ---------------------------------------------------------------------------
# HTML pages (Jinja templates)
# ---------------------------------------------------------------------------
@app.route("/", methods=["GET"])
def index():
    return render_template("submit.html", errors=[], form={})


@app.route("/submit", methods=["POST"])
def submit_form():
    cleaned, errors = validate_ticket_input(request.form)
    if errors:
        return render_template("submit.html", errors=errors,
                               form=cleaned), 400
    ticket = create_ticket(**cleaned)
    return redirect(url_for("ticket_page", ticket_id=ticket["id"]))


@app.route("/tickets", methods=["GET"])
def tickets_page():
    status = request.args.get("status") or None
    return render_template("tickets.html", tickets=list_tickets(status=status),
                           status_filter=status,
                           statuses=sorted(VALID_STATUSES))


@app.route("/tickets/<int:ticket_id>", methods=["GET"])
def ticket_page(ticket_id):
    ticket = get_ticket(ticket_id)
    if ticket is None:
        abort(404)
    return render_template("ticket.html", ticket=ticket,
                           threshold=CONFIDENCE_THRESHOLD)


# ---------------------------------------------------------------------------
# JSON API (see docs/api-spec.md)
# ---------------------------------------------------------------------------
def api_error(status_code, errors):
    return jsonify({"errors": errors}), status_code


@app.route("/api/health", methods=["GET"])
def api_health():
    return jsonify({"status": "ok"})


@app.route("/api/tickets", methods=["POST"])
def api_create_ticket():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return api_error(400, ["request body must be a JSON object"])
    cleaned, errors = validate_ticket_input(data)
    if errors:
        return api_error(400, errors)
    ticket = create_ticket(**cleaned)
    return jsonify(ticket), 201


@app.route("/api/tickets", methods=["GET"])
def api_list_tickets():
    status = request.args.get("status") or None
    if status and status not in VALID_STATUSES:
        return api_error(400, [f"status must be one of {sorted(VALID_STATUSES)}"])
    category = request.args.get("category") or None
    return jsonify(list_tickets(status=status, category=category))


@app.route("/api/tickets/<int:ticket_id>", methods=["GET"])
def api_get_ticket(ticket_id):
    ticket = get_ticket(ticket_id)
    if ticket is None:
        return api_error(404, ["ticket not found"])
    return jsonify(ticket)


@app.route("/api/tickets/<int:ticket_id>", methods=["PATCH"])
def api_update_ticket(ticket_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return api_error(400, ["request body must be a JSON object"])
    ticket, errors = update_ticket(ticket_id, data)
    if errors:
        code = 404 if errors == ["ticket not found"] else 400
        return api_error(code, errors)
    return jsonify(ticket)


@app.errorhandler(404)
def not_found(_exc):
    if request.path.startswith("/api/"):
        return api_error(404, ["not found"])
    return render_template("base.html", message="Page not found."), 404


init_db()

if __name__ == "__main__":
    app.run(debug=True)
