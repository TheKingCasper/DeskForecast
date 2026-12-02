"""
DeskForecast - Flask application (Alpha)

Ties the Intake, Classification, and Routing pieces together:
  1. A signed-in user submits a ticket (web form or JSON API).
  2. The ticket text is sent to classifier.prediction_model().
  3. The ticket is saved to SQLite with a category, confidence, and status.
  4. Requesters see only their own tickets; technicians and managers see
     the shared queue and are the only users who can update tickets.

See docs/api-spec.md for the full interface definitions and README.md for
setup instructions.
"""

import os
import secrets
import sqlite3
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

import click
from flask import (Flask, abort, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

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
MIN_PASSWORD_LEN = 8

# Ticket status values (see docs/api-spec.md, "Ticket statuses")
STATUS_NEEDS_INFO = "needs_info"      # description too vague to classify
STATUS_NEEDS_REVIEW = "needs_review"  # low confidence -> manual override queue
STATUS_OPEN = "open"                  # classified, ready for a technician
STATUS_ASSIGNED = "assigned"          # a technician has taken it
STATUS_CLOSED = "closed"
VALID_STATUSES = {STATUS_NEEDS_INFO, STATUS_NEEDS_REVIEW, STATUS_OPEN,
                  STATUS_ASSIGNED, STATUS_CLOSED}

# User roles
ROLE_REQUESTER = "requester"    # submits tickets, sees only their own
ROLE_TECHNICIAN = "technician"  # sees the queue, updates tickets
ROLE_MANAGER = "manager"        # technician rights + assign to anyone
ROLES = {ROLE_REQUESTER, ROLE_TECHNICIAN, ROLE_MANAGER}
STAFF_ROLES = {ROLE_TECHNICIAN, ROLE_MANAGER}

app = Flask(__name__)

# Sessions are signed with SECRET_KEY. Set DESKFORECAST_SECRET_KEY in any
# shared or deployed environment; the random fallback logs everyone out
# whenever the app restarts.
app.config["SECRET_KEY"] = (os.environ.get("DESKFORECAST_SECRET_KEY")
                            or secrets.token_hex(32))
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"  # blocks most cross-site POSTs

# Used so a login for an unknown email takes as long as a wrong password.
_DUMMY_HASH = generate_password_hash("not-a-real-password")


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


def _ensure_column(conn, table, column, declaration):
    """Add a column to an existing table (upgrades older local databases)."""
    existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column not in existing:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


def init_db():
    """Create tables if they do not exist."""
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                email         TEXT    NOT NULL UNIQUE,
                name          TEXT    NOT NULL,
                role          TEXT    NOT NULL,
                password_hash TEXT    NOT NULL,
                created_at    TEXT    NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tickets (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                title        TEXT    NOT NULL,
                description  TEXT    NOT NULL,
                requester    TEXT    NOT NULL,
                requester_id INTEGER REFERENCES users(id),
                category     TEXT,
                confidence   REAL,
                status       TEXT    NOT NULL,
                assigned_to  TEXT,
                updated_by   TEXT,
                created_at   TEXT    NOT NULL,
                updated_at   TEXT    NOT NULL
            )
        """)
        # Databases created before login existed lack these columns.
        _ensure_column(conn, "tickets", "requester_id",
                       "INTEGER REFERENCES users(id)")
        _ensure_column(conn, "tickets", "updated_by", "TEXT")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def row_to_dict(row):
    return dict(row) if row is not None else None


# ---------------------------------------------------------------------------
# Users and authentication
# ---------------------------------------------------------------------------
def public_user(user):
    """User fields that are safe to send to the browser/API."""
    return {k: user[k] for k in ("id", "email", "name", "role")}


def get_user_by_id(user_id):
    return row_to_dict(get_db().execute(
        "SELECT * FROM users WHERE id = ?", (user_id,)).fetchone())


def get_user_by_email(email):
    return row_to_dict(get_db().execute(
        "SELECT * FROM users WHERE email = ?",
        (email.strip().lower(),)).fetchone())


def create_user(email, name, password, role=ROLE_REQUESTER):
    """
    Create a user. Returns (user, errors). Passwords are stored only as
    salted hashes (werkzeug / scrypt), never in plain text.
    """
    email = (email or "").strip().lower()
    name = (name or "").strip()
    errors = []
    if "@" not in email or len(email) > 254:
        errors.append("a valid email is required")
    if not name:
        errors.append("name is required")
    if len(password or "") < MIN_PASSWORD_LEN:
        errors.append(
            f"password must be at least {MIN_PASSWORD_LEN} characters")
    if role not in ROLES:
        errors.append(f"role must be one of {sorted(ROLES)}")
    if not errors and get_user_by_email(email):
        errors.append("an account with that email already exists")
    if errors:
        return None, errors

    db = get_db()
    cur = db.execute(
        """INSERT INTO users (email, name, role, password_hash, created_at)
           VALUES (?, ?, ?, ?, ?)""",
        (email, name, role, generate_password_hash(password), now_iso()))
    db.commit()
    return get_user_by_id(cur.lastrowid), []


def authenticate(email, password):
    """Return the user if the email/password pair is valid, else None."""
    user = get_user_by_email(email or "")
    if user is None:
        check_password_hash(_DUMMY_HASH, password or "")  # equalize timing
        return None
    if check_password_hash(user["password_hash"], password or ""):
        return user
    return None


def current_user():
    """
    The signed-in user for this request, or None.
    Browser users are identified by their session cookie; API clients may
    instead send HTTP Basic credentials (email + password) over HTTPS.
    """
    if "user_loaded" not in g:
        user = None
        user_id = session.get("user_id")
        if user_id is not None:
            user = get_user_by_id(user_id)
        elif request.authorization and \
                request.authorization.type == "basic":
            user = authenticate(request.authorization.username,
                                request.authorization.password)
        g.user = user
        g.user_loaded = True
    return g.user


def is_staff(user):
    return user is not None and user["role"] in STAFF_ROLES


def assignable_staff(actor):
    """
    Staff members `actor` may assign a ticket to (drives the assignment
    dropdown). Managers may pick any technician or manager; technicians may
    pick only themselves; everyone else gets an empty list. update_ticket()
    enforces the same rules on the server.
    """
    if not is_staff(actor):
        return []
    if actor["role"] == ROLE_TECHNICIAN:
        return [public_user(actor)]
    rows = get_db().execute(
        "SELECT * FROM users WHERE role IN (?, ?) ORDER BY name",
        (ROLE_TECHNICIAN, ROLE_MANAGER)).fetchall()
    return [public_user(row_to_dict(r)) for r in rows]


def can_view_ticket(user, ticket):
    """Staff see every ticket; requesters see only tickets they submitted."""
    return is_staff(user) or ticket["requester_id"] == user["id"]


@app.context_processor
def inject_user():
    return {"user": current_user(), "is_staff": is_staff(current_user())}


def login_required(view):
    """HTML pages: send anonymous visitors to the login page."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def api_auth_required(*roles):
    """
    JSON API: 401 if not signed in, 403 if signed in without a required role.
    With no roles listed, any signed-in user is allowed.
    """
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if user is None:
                response = jsonify({"errors": ["authentication required"]})
                response.status_code = 401
                response.headers["WWW-Authenticate"] = \
                    'Basic realm="DeskForecast"'
                return response
            if roles and user["role"] not in roles:
                return api_error(403, ["insufficient permissions"])
            return view(*args, **kwargs)
        return wrapped
    return decorator


# ---------------------------------------------------------------------------
# Intake: validation
# ---------------------------------------------------------------------------
def validate_ticket_input(data):
    """
    Check required fields. Returns (cleaned_dict, errors_list).
    The requester comes from the signed-in user, not from the form.
    """
    errors = []
    title = str(data.get("title", "")).strip()
    description = str(data.get("description", "")).strip()

    if not title:
        errors.append("title is required")
    elif len(title) > MAX_TITLE_LEN:
        errors.append(f"title must be {MAX_TITLE_LEN} characters or fewer")

    if not description:
        errors.append("description is required")
    elif len(description) > MAX_DESCRIPTION_LEN:
        errors.append(
            f"description must be {MAX_DESCRIPTION_LEN} characters or fewer")

    return {"title": title, "description": description}, errors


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


def create_ticket(title, description, requester_user):
    """Classify, route, and store a new ticket. Returns the saved ticket."""
    category, confidence, status = classify_ticket(description)
    ts = now_iso()
    db = get_db()
    cur = db.execute(
        """INSERT INTO tickets (title, description, requester, requester_id,
                                category, confidence, status, assigned_to,
                                created_at, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?, ?)""",
        (title, description, requester_user["email"], requester_user["id"],
         category, confidence, status, ts, ts),
    )
    db.commit()
    return get_ticket(cur.lastrowid)


def get_ticket(ticket_id):
    row = get_db().execute(
        "SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    return row_to_dict(row)


def list_tickets(status=None, category=None, requester_id=None):
    sql = "SELECT * FROM tickets"
    clauses, params = [], []
    if status:
        clauses.append("status = ?")
        params.append(status)
    if category:
        clauses.append("category = ?")
        params.append(category)
    if requester_id is not None:
        clauses.append("requester_id = ?")
        params.append(requester_id)
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)
    sql += " ORDER BY id DESC"
    return [row_to_dict(r) for r in get_db().execute(sql, params).fetchall()]


def tickets_visible_to(user, status=None, category=None):
    """Staff get the shared queue; requesters get only their own tickets."""
    if is_staff(user):
        return list_tickets(status=status, category=category)
    return list_tickets(status=status, category=category,
                        requester_id=user["id"])


def update_ticket(ticket_id, changes, actor):
    """
    Apply allowed changes (status, category, assigned_to) on behalf of a
    staff member. Returns (ticket, errors, http_status).

    Rules:
      - Only technicians and managers may update tickets (enforced by the
        route decorator and re-checked here).
      - assigned_to must be the email of an existing technician or manager.
      - Technicians may assign a ticket only to themselves; managers may
        assign to any staff member.
    """
    if not is_staff(actor):
        return None, ["insufficient permissions"], 403

    ticket = get_ticket(ticket_id)
    if ticket is None:
        return None, ["ticket not found"], 404

    allowed = {"status", "category", "assigned_to"}
    unknown = set(changes) - allowed
    if unknown:
        return None, [
            f"cannot update field(s): {', '.join(sorted(unknown))}"], 400

    updates = {}
    if "status" in changes:
        if changes["status"] not in VALID_STATUSES:
            return None, [
                f"status must be one of {sorted(VALID_STATUSES)}"], 400
        updates["status"] = changes["status"]

    if "category" in changes:
        # Manual override by a technician
        updates["category"] = str(changes["category"] or "").strip() or None

    if "assigned_to" in changes:
        assignee = str(changes["assigned_to"] or "").strip().lower() or None
        if assignee is not None:
            assignee_user = get_user_by_email(assignee)
            if assignee_user is None or not is_staff(assignee_user):
                return None, [
                    "assigned_to must be the email of a technician "
                    "or manager"], 400
        if actor["role"] == ROLE_TECHNICIAN and \
                assignee not in (None, actor["email"]):
            return None, [
                "technicians can only assign tickets to themselves"], 403
        if actor["role"] == ROLE_TECHNICIAN and assignee is None and \
                ticket["assigned_to"] not in (None, actor["email"]):
            return None, [
                "technicians cannot unassign another technician's "
                "ticket"], 403
        updates["assigned_to"] = assignee
        if assignee and "status" not in changes:
            updates["status"] = STATUS_ASSIGNED

    if not updates:
        return ticket, [], 200

    updates["updated_at"] = now_iso()
    updates["updated_by"] = actor["email"]
    set_sql = ", ".join(f"{col} = ?" for col in updates)
    db = get_db()
    db.execute(f"UPDATE tickets SET {set_sql} WHERE id = ?",
               (*updates.values(), ticket_id))
    db.commit()
    return get_ticket(ticket_id), [], 200


# ---------------------------------------------------------------------------
# HTML pages: accounts
# ---------------------------------------------------------------------------
@app.route("/register", methods=["GET", "POST"])
def register():
    """Self-service sign-up. Always creates a requester account."""
    if request.method == "GET":
        return render_template("register.html", errors=[], form={})
    user, errors = create_user(request.form.get("email"),
                               request.form.get("name"),
                               request.form.get("password"),
                               role=ROLE_REQUESTER)
    if errors:
        form = {"email": request.form.get("email", ""),
                "name": request.form.get("name", "")}
        return render_template("register.html", errors=errors,
                               form=form), 400
    session.clear()
    session["user_id"] = user["id"]
    return redirect(url_for("index"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html", errors=[], email="")
    email = request.form.get("email", "")
    user = authenticate(email, request.form.get("password", ""))
    if user is None:
        return render_template("login.html",
                               errors=["invalid email or password"],
                               email=email), 401
    session.clear()  # prevent session fixation
    session["user_id"] = user["id"]
    return redirect(url_for("index"))


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# HTML pages: tickets
# ---------------------------------------------------------------------------
@app.route("/", methods=["GET"])
@login_required
def index():
    return render_template("submit.html", errors=[], form={})


@app.route("/submit", methods=["POST"])
@login_required
def submit_form():
    cleaned, errors = validate_ticket_input(request.form)
    if errors:
        return render_template("submit.html", errors=errors,
                               form=cleaned), 400
    ticket = create_ticket(cleaned["title"], cleaned["description"],
                           current_user())
    return redirect(url_for("ticket_page", ticket_id=ticket["id"]))


@app.route("/tickets", methods=["GET"])
@login_required
def tickets_page():
    status = request.args.get("status") or None
    if status not in VALID_STATUSES:
        status = None
    return render_template(
        "tickets.html",
        tickets=tickets_visible_to(current_user(), status=status),
        status_filter=status, statuses=sorted(VALID_STATUSES))


@app.route("/tickets/<int:ticket_id>", methods=["GET"])
@login_required
def ticket_page(ticket_id):
    ticket = get_ticket(ticket_id)
    # 404 (not 403) so requesters can't probe which ticket IDs exist.
    if ticket is None or not can_view_ticket(current_user(), ticket):
        abort(404)
    return render_ticket_page(ticket)


def render_ticket_page(ticket, errors=None, status_code=200):
    """Ticket detail page, including the assignment form for staff."""
    return render_template("ticket.html", ticket=ticket,
                           threshold=CONFIDENCE_THRESHOLD,
                           assignees=assignable_staff(current_user()),
                           errors=errors or []), status_code


@app.route("/tickets/<int:ticket_id>/assign", methods=["POST"])
@login_required
def assign_ticket_form(ticket_id):
    """
    Assignment form on the ticket page (technicians and managers only).
    An empty selection unassigns the ticket. All permission rules live in
    update_ticket(), the same function the PATCH API uses.
    """
    user = current_user()
    if not is_staff(user):
        abort(403)
    assignee = request.form.get("assigned_to", "").strip().lower() or None
    ticket = get_ticket(ticket_id)
    if ticket is None:
        abort(404)
    if assignee == ticket["assigned_to"]:
        # Saved without changing the selection: nothing to do.
        return redirect(url_for("ticket_page", ticket_id=ticket_id))
    ticket, errors, code = update_ticket(
        ticket_id, {"assigned_to": assignee}, user)
    if code == 404:
        abort(404)
    if errors:
        return render_ticket_page(get_ticket(ticket_id), errors, code)
    return redirect(url_for("ticket_page", ticket_id=ticket_id))


# ---------------------------------------------------------------------------
# JSON API (see docs/api-spec.md)
# ---------------------------------------------------------------------------
def api_error(status_code, errors):
    return jsonify({"errors": errors}), status_code


@app.route("/api/health", methods=["GET"])
def api_health():
    return jsonify({"status": "ok"})


@app.route("/api/me", methods=["GET"])
@api_auth_required()
def api_me():
    return jsonify(public_user(current_user()))


@app.route("/api/tickets", methods=["POST"])
@api_auth_required()
def api_create_ticket():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return api_error(400, ["request body must be a JSON object"])
    cleaned, errors = validate_ticket_input(data)
    if errors:
        return api_error(400, errors)
    ticket = create_ticket(cleaned["title"], cleaned["description"],
                           current_user())
    return jsonify(ticket), 201


@app.route("/api/tickets", methods=["GET"])
@api_auth_required()
def api_list_tickets():
    status = request.args.get("status") or None
    if status and status not in VALID_STATUSES:
        return api_error(400, [
            f"status must be one of {sorted(VALID_STATUSES)}"])
    category = request.args.get("category") or None
    return jsonify(tickets_visible_to(current_user(), status=status,
                                      category=category))


@app.route("/api/tickets/<int:ticket_id>", methods=["GET"])
@api_auth_required()
def api_get_ticket(ticket_id):
    ticket = get_ticket(ticket_id)
    if ticket is None or not can_view_ticket(current_user(), ticket):
        return api_error(404, ["ticket not found"])
    return jsonify(ticket)


@app.route("/api/tickets/<int:ticket_id>", methods=["PATCH"])
@api_auth_required(ROLE_TECHNICIAN, ROLE_MANAGER)
def api_update_ticket(ticket_id):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return api_error(400, ["request body must be a JSON object"])
    ticket, errors, code = update_ticket(ticket_id, data, current_user())
    if errors:
        return api_error(code, errors)
    return jsonify(ticket)


@app.errorhandler(404)
def not_found(_exc):
    if request.path.startswith("/api/"):
        return api_error(404, ["not found"])
    return render_template("base.html", message="Page not found."), 404


# ---------------------------------------------------------------------------
# Admin command: create staff accounts
#   flask --app app create-user
# ---------------------------------------------------------------------------
@app.cli.command("create-user")
@click.option("--email", prompt=True)
@click.option("--name", prompt=True)
@click.option("--role", prompt=True, default=ROLE_TECHNICIAN,
              type=click.Choice(sorted(ROLES)))
@click.password_option()
def create_user_command(email, name, role, password):
    """Create a user account (use this for technicians and managers)."""
    user, errors = create_user(email, name, password, role=role)
    if errors:
        raise click.ClickException("; ".join(errors))
    click.echo(f"Created {user['role']} {user['email']} (id {user['id']})")


init_db()

if __name__ == "__main__":
    # Debug mode shows code and allows running Python from the browser on
    # errors, so it is off unless explicitly enabled: set FLASK_DEBUG=1.
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
