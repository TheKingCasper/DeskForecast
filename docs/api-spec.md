# DeskForecast — API Specification & Component Interfaces

**Version:** 0.1 (Alpha)
**Owner:** Jason (Interface Designer)
**Stack:** Flask (web/API) · scikit-learn (classifier) · SQLite (storage)

This document defines (1) the HTTP endpoints the application exposes and (2) the
Python interfaces between the internal modules, so each team member can build
their part independently.

---

## 1. System overview

```
User ──► Intake ──► Classification ──► Routing ──► SQLite ──► Technician views
        (app.py)    (classifier.py)    (app.py)    (tickets)   (HTML + /api)
                                                        │
                                                        └──► Forecast (Beta)
```

| Module | File | Responsibility | Alpha status |
|---|---|---|---|
| Intake | `app.py` | Accept tickets from web form or API, validate input | Done |
| Classification | `classifier.py` | Predict category + confidence; reject vague descriptions | Done (Alyson) |
| Routing | `app.py` | Apply confidence threshold, set status, allow manual assignment | Basic |
| Storage | `app.py` → `deskforecast.db` | Persist tickets | Done |
| Forecast | — | Predict ticket volume from history | Planned for Beta |

---

## 2. Data model

### Ticket

| Field | Type | Set by | Notes |
|---|---|---|---|
| `id` | integer | system | Auto-increment primary key |
| `title` | string (1–200) | user | Required |
| `description` | string (1–5000) | user | Required; this text is sent to the classifier |
| `requester` | string | user | Required; name or email |
| `category` | string \| null | classifier / technician | `null` if too vague or classifier error |
| `confidence` | float 0–1 \| null | classifier | Rounded to 2 decimals |
| `status` | string | system / technician | See statuses below |
| `assigned_to` | string \| null | technician | Technician name |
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

## 3. HTTP endpoints

All JSON endpoints live under `/api`. Requests and responses use
`Content-Type: application/json`.

### Error format (all endpoints)

```json
{ "errors": ["description is required", "requester is required"] }
```

| Code | When |
|---|---|
| 400 | Missing/invalid fields, bad JSON, invalid status value |
| 404 | Ticket or route not found |

---

### `GET /api/health`
Liveness check.
**200** → `{ "status": "ok" }`

---

### `POST /api/tickets`
Create a ticket. The description is classified and routed immediately.

**Request body**
```json
{
  "title": "Can't log in",
  "description": "I cant log into my account after the password reset",
  "requester": "jdoe@school.edu"
}
```

**201 Created**
```json
{
  "id": 12,
  "title": "Can't log in",
  "description": "I cant log into my account after the password reset",
  "requester": "jdoe@school.edu",
  "category": "Account Access",
  "confidence": 0.86,
  "status": "open",
  "assigned_to": null,
  "created_at": "2026-11-08T18:40:02+00:00",
  "updated_at": "2026-11-08T18:40:02+00:00"
}
```

A vague description (e.g. `"help"`) still creates the ticket, with
`category: null`, `confidence: null`, `status: "needs_info"`.

**400** if `title`, `description`, or `requester` is missing/empty or too long.

---

### `GET /api/tickets`
List tickets, newest first.

| Query param | Optional | Example |
|---|---|---|
| `status` | yes | `?status=needs_review` (manual review queue) |
| `category` | yes | `?category=Hardware` |

**200** → array of Ticket objects.
**400** if `status` is not a valid status.

---

### `GET /api/tickets/<id>`
**200** → Ticket object · **404** if not found.

---

### `PATCH /api/tickets/<id>`
Technician actions: assign, override category, change status.
Only these fields may be sent: `assigned_to`, `category`, `status`.

```json
{ "assigned_to": "Megan", "category": "Network" }
```

- Setting `assigned_to` without `status` automatically sets `status` to `assigned`.
- Setting `category` is a manual override of the classifier's prediction.

**200** → updated Ticket · **400** invalid field/status · **404** not found.

---

### HTML pages (Jinja templates)

| Route | Method | Template | Purpose |
|---|---|---|---|
| `/` | GET | `submit.html` | Ticket submission form |
| `/submit` | POST | — | Handles form; redirects to the new ticket |
| `/tickets` | GET | `tickets.html` | Ticket list, filter by `?status=` |
| `/tickets/<id>` | GET | `ticket.html` | Ticket detail |

---

## 4. Component interfaces (Python)

### Classification — `classifier.py` (Alyson)

```python
prediction_model(userinput: str) -> tuple[str, float] | None
```
- Returns `(category, confidence)` where `confidence` is 0–1, rounded to 2 decimals.
- Returns `None` if the description is empty or matches a phrase in `vague_phrases.txt`.
- May raise if the model file is missing or incompatible; the caller must handle this.

```python
check_description(description: str) -> str
```
- Returns `"AI Ready."` or `"Please add more details to ticket"`.

### Intake / Routing — `app.py` (Jason)

```python
validate_ticket_input(data: Mapping) -> tuple[dict, list[str]]
```
Returns cleaned `{title, description, requester}` and a list of error messages
(empty if valid).

```python
classify_ticket(description: str) -> tuple[str | None, float | None, str]
```
Calls `prediction_model()` and returns `(category, confidence, status)`.
- `None` result → `(None, None, "needs_info")`
- confidence ≥ `CONFIDENCE_THRESHOLD` → `(cat, conf, "open")`
- confidence < threshold → `(cat, conf, "needs_review")`
- exception → `(None, None, "needs_review")` — the ticket is never lost.

```python
create_ticket(title: str, description: str, requester: str) -> dict
list_tickets(status: str | None = None, category: str | None = None) -> list[dict]
get_ticket(ticket_id: int) -> dict | None
update_ticket(ticket_id: int, changes: dict) -> tuple[dict | None, list[str]]
```

### Forecast — planned for Beta

```python
forecast_volume(start_date: date, days: int) -> list[dict]
# [{ "date": "2027-01-20", "predicted_tickets": 42 }, ...]
```
Exposed as `GET /api/forecast?days=14`. Will be trained on `created_at` history
from the `tickets` table plus any historical data the team collects.

---

## 5. Planned for Beta

- `technicians` table (name, skills/categories, availability) and automatic
  assignment of `open` tickets to an available technician whose skills match
  the category.
- `GET /api/forecast` (see above).
- Login/roles (requester vs technician vs manager views).
- Consider PostgreSQL if SQLite write locking becomes an issue.

---

## 6. Configuration

| Setting | Location | Default |
|---|---|---|
| `CONFIDENCE_THRESHOLD` | `app.py` | `0.70` |
| `DB_PATH` | `app.py` | `deskforecast.db` in project folder |
| Max title / description length | `app.py` | 200 / 5000 |
