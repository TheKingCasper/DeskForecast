# DeskForecast — API Specification & Component Interfaces

**Version:** 0.3 (Alpha, assignment form added)
**Owner:** Jason (Interface Designer)
**Stack:** Flask (web/API) · scikit-learn 1.3.2 (classifier) · SQLite (storage)

This document defines (1) the HTTP endpoints the application exposes, (2) who
may call each one, and (3) the Python interfaces between the internal modules,
so each team member can build their part independently.

### Changes in 0.3
- Added an assignment dropdown to the ticket page (`POST /tickets/<id>/assign`)
  so staff can assign tickets from the browser, including tickets in the
  `needs_review` manual queue. Same permission rules as `PATCH /api/tickets/<id>`.

### Changes in 0.2
- Added user accounts, login, and role-based access control (PR #1 review:
  the update endpoint lacked authentication/authorization).
- Requesters now see only their own tickets; the shared queue is staff-only
  (PR #1 review: tickets were visible from an unauthenticated session).
- `requester` is taken from the signed-in user instead of a free-text field.
- Added `requester_id` and `updated_by` (audit trail) to tickets.
- Pinned scikit-learn 1.3.2 to match the trained model.

---

## 1. System overview

```
User ──► Auth ──► Intake ──► Classification ──► Routing ──► SQLite ──► Views
        (app.py)  (app.py)   (classifier.py)    (app.py)   (users,     (HTML + /api,
                                                            tickets)    filtered by role)
                                                                │
                                                                └──► Forecast (Beta)
```

| Module | File | Responsibility | Alpha status |
|---|---|---|---|
| Auth | `app.py` | Accounts, login sessions, HTTP Basic for API, role checks | Done |
| Intake | `app.py` | Accept tickets from signed-in users, validate input | Done |
| Classification | `classifier.py` | Predict category + confidence; reject vague descriptions | Done (Alyson) |
| Routing | `app.py` | Apply confidence threshold, set status, staff assignment rules | Basic |
| Storage | `app.py` → `deskforecast.db` | Persist users and tickets | Done |
| Forecast | — | Predict ticket volume from history | Planned for Beta |

---

## 2. Roles and permissions

| Role | How created | Can do |
|---|---|---|
| `requester` | Self sign-up at `/register` | Submit tickets; view **only their own** tickets |
| `technician` | Admin command `flask --app app create-user` | View all tickets; update status/category; assign tickets **to themselves** |
| `manager` | Admin command | Everything a technician can, plus assign tickets to **any** technician or manager |

Sign-up always creates a `requester`; a role sent in the sign-up form is ignored.

### Authentication
- **Browser:** log in at `/login`; the server stores the user ID in a signed,
  HTTP-only, `SameSite=Lax` session cookie.
- **API clients:** send HTTP Basic credentials (`email:password`) on each
  request, or use the browser session. Use HTTPS outside local development.
- Passwords are stored only as salted hashes (Werkzeug `generate_password_hash`).

---

## 3. Data model

### User

| Field | Type | Notes |
|---|---|---|
| `id` | integer | Primary key |
| `email` | string, unique | Stored lowercase; used to log in |
| `name` | string | Display name |
| `role` | string | `requester` \| `technician` \| `manager` |
| `password_hash` | string | Never returned by the API |
| `created_at` | ISO-8601 UTC | |

### Ticket

| Field | Type | Set by | Notes |
|---|---|---|---|
| `id` | integer | system | Auto-increment primary key |
| `title` | string (1–200) | requester | Required |
| `description` | string (1–5000) | requester | Required; this text is sent to the classifier |
| `requester` | string | system | Email of the signed-in user who submitted it |
| `requester_id` | integer \| null | system | Owner; `null` only for tickets created before accounts existed |
| `category` | string \| null | classifier / staff | `null` if too vague or classifier error |
| `confidence` | float 0–1 \| null | classifier | Rounded to 2 decimals |
| `status` | string | system / staff | See statuses below |
| `assigned_to` | string \| null | staff | Email of a technician or manager |
| `updated_by` | string \| null | system | Email of the staff member who last changed it |
| `created_at` | ISO-8601 UTC string | system | |
| `updated_at` | ISO-8601 UTC string | system | |

### Ticket statuses

| Status | Meaning | How it gets set |
|---|---|---|
| `needs_info` | Description too vague to classify | `prediction_model()` returned `None` |
| `needs_review` | Low confidence — manual override queue | confidence < `CONFIDENCE_THRESHOLD` (0.70), or classifier error |
| `open` | Classified, waiting for a technician | confidence ≥ 0.70 |
| `assigned` | A technician has taken the ticket | `assigned_to` set via PATCH |
| `closed` | Resolved | PATCH |

---

## 4. HTTP endpoints

All JSON endpoints live under `/api`. Requests and responses use
`Content-Type: application/json`.

### Error format (all endpoints)

```json
{ "errors": ["description is required"] }
```

| Code | When |
|---|---|
| 400 | Missing/invalid fields, bad JSON, invalid status, invalid assignee |
| 401 | Not signed in / bad credentials (response includes `WWW-Authenticate: Basic`) |
| 403 | Signed in, but the role is not allowed to do this |
| 404 | Ticket or route not found — **also returned when a requester asks for someone else's ticket**, so ticket IDs can't be probed |

### Endpoint summary

| Method & path | Who may call | Purpose |
|---|---|---|
| `GET /api/health` | anyone | Liveness check → `{ "status": "ok" }` |
| `GET /api/me` | signed in | Current user: `{id, email, name, role}` |
| `POST /api/tickets` | signed in | Create a ticket as the current user |
| `GET /api/tickets` | signed in | Requesters: own tickets · Staff: all tickets |
| `GET /api/tickets/<id>` | owner or staff | One ticket |
| `PATCH /api/tickets/<id>` | technician, manager | Assign, override category, change status |

---

### `POST /api/tickets`
Create a ticket. The requester is the signed-in user. The description is
classified and routed immediately.

**Request body**
```json
{
  "title": "Can't log in",
  "description": "I cant log into my account after the password reset"
}
```

**201 Created**
```json
{
  "id": 12,
  "title": "Can't log in",
  "description": "I cant log into my account after the password reset",
  "requester": "jdoe@school.edu",
  "requester_id": 4,
  "category": "Account Access",
  "confidence": 0.86,
  "status": "open",
  "assigned_to": null,
  "updated_by": null,
  "created_at": "2026-11-14T15:40:02+00:00",
  "updated_at": "2026-11-14T15:40:02+00:00"
}
```

A vague description (e.g. `"help"`) still creates the ticket, with
`category: null`, `confidence: null`, `status: "needs_info"`.

**400** if `title` or `description` is missing/empty or too long · **401** if not signed in.

---

### `GET /api/tickets`
List tickets visible to the caller, newest first.

| Query param | Optional | Example |
|---|---|---|
| `status` | yes | `?status=needs_review` (manual review queue) |
| `category` | yes | `?category=Hardware` |

**200** → array of Ticket objects · **400** invalid `status` · **401** not signed in.

---

### `GET /api/tickets/<id>`
**200** → Ticket · **401** not signed in · **404** not found or not yours.

---

### `PATCH /api/tickets/<id>`
Staff actions. Only these fields may be sent: `assigned_to`, `category`, `status`.

```json
{ "assigned_to": "tech@school.edu", "category": "Network" }
```

Rules:
- `assigned_to` must be the email of an existing technician or manager (or `null` to unassign).
- A **technician** may assign a ticket only to themselves, and may not unassign another technician's ticket.
- A **manager** may assign to any technician or manager.
- Setting `assigned_to` without `status` automatically sets `status` to `assigned`.
- Setting `category` is a manual override of the classifier's prediction.
- `updated_by` and `updated_at` are recorded automatically.

**200** → updated Ticket · **400** invalid field/status/assignee · **401** not signed in ·
**403** requester, or technician breaking an assignment rule · **404** not found.

---

### HTML pages (Jinja templates)

| Route | Method | Access | Template | Purpose |
|---|---|---|---|---|
| `/register` | GET, POST | anyone | `register.html` | Create a requester account |
| `/login` | GET, POST | anyone | `login.html` | Log in |
| `/logout` | POST | signed in | — | Log out |
| `/` | GET | signed in | `submit.html` | Ticket submission form |
| `/submit` | POST | signed in | — | Handles form; redirects to the new ticket |
| `/tickets` | GET | signed in | `tickets.html` | "My tickets" (requester) or "Ticket queue" (staff) |
| `/tickets/<id>` | GET | owner or staff | `ticket.html` | Ticket detail; staff also see the assignment dropdown |
| `/tickets/<id>/assign` | POST | technician, manager | — | Form field `assigned_to` (staff email, or empty to unassign). Calls `update_ticket()`, so the PATCH rules apply. Redirects to the ticket on success; re-renders it with errors (400/403) otherwise |

Anonymous visitors to a signed-in page are redirected to `/login`.

---

## 5. Component interfaces (Python)

### Classification — `classifier.py` (Alyson)

```python
prediction_model(userinput: str) -> tuple[str, float] | None
```
- Returns `(category, confidence)` where `confidence` is 0–1, rounded to 2 decimals.
- Returns `None` if the description is empty or matches a phrase in `vague_phrases.txt`.
- May raise if the model file is missing or incompatible; the caller must handle this.

### Auth — `app.py` (Jason)

```python
create_user(email: str, name: str, password: str, role: str = "requester") -> tuple[dict | None, list[str]]
authenticate(email: str, password: str) -> dict | None
current_user() -> dict | None          # from session cookie or HTTP Basic
is_staff(user: dict | None) -> bool
can_view_ticket(user: dict, ticket: dict) -> bool
assignable_staff(actor: dict) -> list[dict]   # dropdown choices: managers get all staff, technicians only themselves
```

### Intake / Routing — `app.py` (Jason)

```python
validate_ticket_input(data: Mapping) -> tuple[dict, list[str]]
classify_ticket(description: str) -> tuple[str | None, float | None, str]
create_ticket(title: str, description: str, requester_user: dict) -> dict
tickets_visible_to(user: dict, status=None, category=None) -> list[dict]
update_ticket(ticket_id: int, changes: dict, actor: dict) -> tuple[dict | None, list[str], int]
```
`classify_ticket` maps the classifier result to a status:
- `None` result → `(None, None, "needs_info")`
- confidence ≥ `CONFIDENCE_THRESHOLD` → `(cat, conf, "open")`
- confidence < threshold → `(cat, conf, "needs_review")`
- exception → `(None, None, "needs_review")` — the ticket is never lost.

`update_ticket` returns the HTTP status to use alongside any errors.

### Forecast — planned for Beta

```python
forecast_volume(start_date: date, days: int) -> list[dict]
# [{ "date": "2027-01-20", "predicted_tickets": 42 }, ...]
```
Exposed as `GET /api/forecast?days=14` (manager only).

---

## 6. Known limitations (technical debt) and Beta plan

| Item | Risk | Plan |
|---|---|---|
| No CSRF tokens on HTML forms | Cross-site form submission (partly mitigated by `SameSite=Lax` cookies) | Add Flask-WTF CSRF protection |
| No login rate limiting / lockout | Password guessing | Add Flask-Limiter on `/login` and API auth |
| Configuration hardcoded in `app.py` | Changes require code edits | Move to `config.py` + environment variables |
| SQLite | Write locking under concurrent submissions | PostgreSQL (pitch backup plan) |
| Routing sets status only | Tickets aren't auto-assigned by skill | Technician skills/availability table + auto-assignment |
| No password reset | Users locked out must be recreated by an admin | Email-based reset |

---

## 7. Configuration

| Setting | Location | Default |
|---|---|---|
| `DESKFORECAST_SECRET_KEY` | environment variable | random per run (sessions reset on restart) — **set it for any shared deployment** |
| `FLASK_DEBUG` | environment variable | off; `1` enables debug mode (local development only) |
| `CONFIDENCE_THRESHOLD` | `app.py` | `0.70` |
| `DB_PATH` | `app.py` | `deskforecast.db` in project folder |
| Max title / description length | `app.py` | 200 / 5000 |
| Minimum password length | `app.py` | 8 |
