"""
Automated tests for DeskForecast (Alpha).

Run locally from the project folder:
    pip install -r requirements.txt pytest
    pytest -v

Most tests replace the AI model with a fake one so they check the app's
logic (auth, validation, routing, storage, API) quickly and predictably.
The last section runs the REAL classifier to prove the AI feature works.
"""

import base64

import pytest

import app as app_module
import classifier

PASSWORD = "correct-horse-battery"


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------
@pytest.fixture
def client(tmp_path, monkeypatch):
    """A Flask test client using a fresh, temporary database."""
    monkeypatch.setattr(app_module, "DB_PATH", tmp_path / "test.db")
    app_module.init_db()
    app_module.app.config["TESTING"] = True
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(("Hardware", 0.91)))
    with app_module.app.test_client() as c:
        yield c


@pytest.fixture
def users(client):
    """Create one user of each role (plus a second requester and tech)."""
    made = {}
    with app_module.app.app_context():
        for key, email, role in [
            ("alice", "alice@school.edu", "requester"),
            ("bob", "bob@school.edu", "requester"),
            ("tech", "tech@school.edu", "technician"),
            ("tech2", "tech2@school.edu", "technician"),
            ("mgr", "mgr@school.edu", "manager"),
        ]:
            user, errors = app_module.create_user(email, key.title(),
                                                  PASSWORD, role)
            assert not errors
            made[key] = user
    return made


def fake_model(result):
    """Replace prediction_model() with a function that returns `result`."""
    def _predict(_text):
        if isinstance(result, Exception):
            raise result
        return result
    return _predict


def auth(user):
    """HTTP Basic auth header for an API request as `user`."""
    token = base64.b64encode(
        f"{user['email']}:{PASSWORD}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def new_ticket(client, user, description="My laptop screen is cracked",
               title="Broken screen"):
    return client.post("/api/tickets", headers=auth(user),
                       json={"title": title, "description": description})


def login(client, user):
    return client.post("/login", data={"email": user["email"],
                                       "password": PASSWORD})


# ---------------------------------------------------------------------------
# Accounts and login
# ---------------------------------------------------------------------------
def test_passwords_are_stored_hashed(users):
    assert users["alice"]["password_hash"] != PASSWORD
    assert PASSWORD not in users["alice"]["password_hash"]


def test_register_creates_requester_and_logs_in(client):
    r = client.post("/register", data={"name": "Carol",
                                       "email": "Carol@School.edu",
                                       "password": PASSWORD})
    assert r.status_code == 302
    me = client.get("/api/me").get_json()
    assert me["email"] == "carol@school.edu"
    assert me["role"] == "requester"


def test_register_cannot_choose_staff_role(client):
    client.post("/register", data={"name": "Eve", "email": "eve@x.edu",
                                   "password": PASSWORD,
                                   "role": "manager"})
    assert client.get("/api/me").get_json()["role"] == "requester"


@pytest.mark.parametrize("data, message", [
    ({"name": "A", "email": "not-an-email", "password": PASSWORD},
     "a valid email is required"),
    ({"name": "A", "email": "a@x.edu", "password": "short"},
     "password must be at least 8 characters"),
    ({"name": "", "email": "a@x.edu", "password": PASSWORD},
     "name is required"),
])
def test_register_validation(client, data, message):
    r = client.post("/register", data=data)
    assert r.status_code == 400
    assert message in r.get_data(as_text=True)


def test_duplicate_email_rejected(client, users):
    r = client.post("/register", data={"name": "A",
                                       "email": "alice@school.edu",
                                       "password": PASSWORD})
    assert r.status_code == 400


def test_login_and_logout(client, users):
    assert login(client, users["alice"]).status_code == 302
    assert client.get("/tickets").status_code == 200
    client.post("/logout")
    assert client.get("/tickets").status_code == 302  # back to login


def test_wrong_password_rejected(client, users):
    r = client.post("/login", data={"email": "alice@school.edu",
                                    "password": "wrong-password"})
    assert r.status_code == 401
    assert "invalid email or password" in r.get_data(as_text=True)


def test_api_rejects_bad_credentials(client, users):
    bad = base64.b64encode(b"alice@school.edu:nope").decode()
    r = client.get("/api/tickets",
                   headers={"Authorization": f"Basic {bad}"})
    assert r.status_code == 401


# ---------------------------------------------------------------------------
# PR #1 review finding: anonymous users must not see tickets
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("path", ["/", "/tickets", "/tickets/1"])
def test_html_pages_require_login(client, users, path):
    new_ticket(client, users["alice"])
    r = client.get(path)
    assert r.status_code == 302
    assert "/login" in r.headers["Location"]


@pytest.mark.parametrize("method, path", [
    ("get", "/api/tickets"), ("get", "/api/tickets/1"),
    ("post", "/api/tickets"), ("patch", "/api/tickets/1"),
])
def test_api_requires_authentication(client, method, path):
    r = getattr(client, method)(path, json={})
    assert r.status_code == 401
    assert "WWW-Authenticate" in r.headers


# ---------------------------------------------------------------------------
# PR #1 review finding: requesters see only their own tickets
# ---------------------------------------------------------------------------
def test_requester_lists_only_own_tickets(client, users):
    new_ticket(client, users["alice"], title="Alice ticket")
    new_ticket(client, users["bob"], title="Bob ticket")
    titles = [t["title"] for t in client.get(
        "/api/tickets", headers=auth(users["alice"])).get_json()]
    assert titles == ["Alice ticket"]


def test_requester_cannot_view_others_ticket(client, users):
    bob_id = new_ticket(client, users["bob"]).get_json()["id"]
    r = client.get(f"/api/tickets/{bob_id}", headers=auth(users["alice"]))
    assert r.status_code == 404
    login(client, users["alice"])
    assert client.get(f"/tickets/{bob_id}").status_code == 404


def test_requester_html_list_hides_others(client, users):
    new_ticket(client, users["alice"], title="Alice ticket")
    new_ticket(client, users["bob"], title="Bob ticket")
    login(client, users["alice"])
    html = client.get("/tickets").get_data(as_text=True)
    assert "Alice ticket" in html and "Bob ticket" not in html


def test_staff_see_shared_queue(client, users):
    new_ticket(client, users["alice"])
    new_ticket(client, users["bob"])
    for staff in ("tech", "mgr"):
        r = client.get("/api/tickets", headers=auth(users[staff]))
        assert len(r.get_json()) == 2


def test_ticket_records_signed_in_requester(client, users):
    body = new_ticket(client, users["alice"]).get_json()
    assert body["requester"] == "alice@school.edu"
    assert body["requester_id"] == users["alice"]["id"]


# ---------------------------------------------------------------------------
# PR #1 review finding: only authorized staff may update tickets
# ---------------------------------------------------------------------------
def test_requester_cannot_update_ticket(client, users):
    ticket_id = new_ticket(client, users["alice"]).get_json()["id"]
    r = client.patch(f"/api/tickets/{ticket_id}",
                     headers=auth(users["alice"]), json={"status": "closed"})
    assert r.status_code == 403


def test_technician_can_assign_to_self(client, users):
    ticket_id = new_ticket(client, users["alice"]).get_json()["id"]
    r = client.patch(f"/api/tickets/{ticket_id}", headers=auth(users["tech"]),
                     json={"assigned_to": "tech@school.edu",
                           "category": "Network"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["assigned_to"] == "tech@school.edu"
    assert body["category"] == "Network"      # manual override
    assert body["status"] == "assigned"
    assert body["updated_by"] == "tech@school.edu"  # audit trail


def test_technician_cannot_assign_to_someone_else(client, users):
    ticket_id = new_ticket(client, users["alice"]).get_json()["id"]
    r = client.patch(f"/api/tickets/{ticket_id}", headers=auth(users["tech"]),
                     json={"assigned_to": "tech2@school.edu"})
    assert r.status_code == 403


def test_technician_cannot_unassign_another_tech(client, users):
    ticket_id = new_ticket(client, users["alice"]).get_json()["id"]
    client.patch(f"/api/tickets/{ticket_id}", headers=auth(users["tech2"]),
                 json={"assigned_to": "tech2@school.edu"})
    r = client.patch(f"/api/tickets/{ticket_id}", headers=auth(users["tech"]),
                     json={"assigned_to": None})
    assert r.status_code == 403


def test_manager_can_assign_to_any_technician(client, users):
    ticket_id = new_ticket(client, users["alice"]).get_json()["id"]
    r = client.patch(f"/api/tickets/{ticket_id}", headers=auth(users["mgr"]),
                     json={"assigned_to": "tech2@school.edu"})
    assert r.status_code == 200
    assert r.get_json()["assigned_to"] == "tech2@school.edu"


def test_cannot_assign_to_requester_or_unknown(client, users):
    ticket_id = new_ticket(client, users["alice"]).get_json()["id"]
    for email in ("bob@school.edu", "nobody@school.edu"):
        r = client.patch(f"/api/tickets/{ticket_id}",
                         headers=auth(users["mgr"]),
                         json={"assigned_to": email})
        assert r.status_code == 400


def test_cannot_update_protected_fields(client, users):
    ticket_id = new_ticket(client, users["alice"]).get_json()["id"]
    for field in ("title", "requester", "requester_id"):
        r = client.patch(f"/api/tickets/{ticket_id}",
                         headers=auth(users["mgr"]), json={field: "x"})
        assert r.status_code == 400


def test_update_missing_ticket_returns_404(client, users):
    r = client.patch("/api/tickets/999", headers=auth(users["tech"]),
                     json={"status": "closed"})
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# Routing logic (Classification -> Routing interface)
# ---------------------------------------------------------------------------
def test_high_confidence_ticket_is_open(client, users, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(("Hardware", 0.91)))
    r = new_ticket(client, users["alice"])
    assert r.status_code == 201
    body = r.get_json()
    assert body["category"] == "Hardware"
    assert body["confidence"] == 0.91
    assert body["status"] == "open"


def test_low_confidence_ticket_goes_to_manual_review(client, users,
                                                     monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(("Network", 0.40)))
    body = new_ticket(client, users["alice"]).get_json()
    assert body["status"] == "needs_review"
    assert body["category"] == "Network"


def test_threshold_boundary_counts_as_confident(client, users, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(("Network", app_module.CONFIDENCE_THRESHOLD)))
    assert new_ticket(client, users["alice"]).get_json()["status"] == "open"


def test_vague_ticket_needs_more_info(client, users, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model", fake_model(None))
    body = new_ticket(client, users["alice"], description="help").get_json()
    assert body["status"] == "needs_info"
    assert body["category"] is None
    assert body["confidence"] is None


def test_classifier_crash_still_saves_ticket(client, users, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(RuntimeError("model file missing")))
    r = new_ticket(client, users["alice"])
    assert r.status_code == 201
    assert r.get_json()["status"] == "needs_review"


# ---------------------------------------------------------------------------
# Intake validation
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("missing", ["title", "description"])
def test_missing_required_field_is_rejected(client, users, missing):
    data = {"title": "t", "description": "d"}
    data[missing] = "   "
    r = client.post("/api/tickets", headers=auth(users["alice"]), json=data)
    assert r.status_code == 400
    assert f"{missing} is required" in r.get_json()["errors"]


def test_too_long_description_is_rejected(client, users):
    r = new_ticket(client, users["alice"],
                   description="x" * (app_module.MAX_DESCRIPTION_LEN + 1))
    assert r.status_code == 400


def test_non_json_body_is_rejected(client, users):
    r = client.post("/api/tickets", headers=auth(users["alice"]),
                    data="not json", content_type="text/plain")
    assert r.status_code == 400


def test_invalid_status_filter_rejected(client, users):
    r = client.get("/api/tickets?status=bogus", headers=auth(users["tech"]))
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# HTML flow
# ---------------------------------------------------------------------------
def test_html_submit_flow(client, users):
    login(client, users["alice"])
    assert client.get("/").status_code == 200
    r = client.post("/submit", data={"title": "Printer",
                                     "description": "printer jammed"})
    assert r.status_code == 302
    assert client.get(r.headers["Location"]).status_code == 200
    assert "Printer" in client.get("/tickets").get_data(as_text=True)


def test_html_escapes_user_input(client, users):
    """Security: script tags typed into a ticket must not run in the page."""
    new_ticket(client, users["alice"], title="<script>alert(1)</script>")
    login(client, users["tech"])
    html = client.get("/tickets").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_create_user_cli_command(client):
    runner = app_module.app.test_cli_runner()
    result = runner.invoke(args=[
        "create-user", "--email", "newtech@school.edu", "--name", "New Tech",
        "--role", "technician", "--password", PASSWORD])
    assert result.exit_code == 0, result.output
    with app_module.app.app_context():
        assert app_module.get_user_by_email(
            "newtech@school.edu")["role"] == "technician"


# ---------------------------------------------------------------------------
# Real AI model (integration test with classifier.py + ticket_classifier.joblib)
# ---------------------------------------------------------------------------
def test_real_classifier_returns_category_and_confidence():
    result = classifier.prediction_model(
        "I cant log into my account after resetting my password")
    assert result is not None
    category, confidence = result
    assert isinstance(category, str) and category
    assert 0.0 <= confidence <= 1.0


def test_real_classifier_rejects_empty_description():
    assert classifier.prediction_model("   ") is None
