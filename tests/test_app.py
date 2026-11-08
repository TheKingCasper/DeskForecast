"""
Automated tests for DeskForecast (Alpha).

Run locally from the project folder:
    pip install -r requirements.txt pytest
    pytest -v

Most tests replace the AI model with a fake one so they check the app's
logic (validation, routing, storage, API) quickly and predictably.
The last section runs the REAL classifier to prove the AI feature works.
"""

import pytest

import app as app_module
import classifier


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------
@pytest.fixture
def client(tmp_path, monkeypatch):
    """A Flask test client using a fresh, temporary database."""
    monkeypatch.setattr(app_module, "DB_PATH", tmp_path / "test.db")
    app_module.init_db()
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as c:
        yield c


def fake_model(result):
    """Replace prediction_model() with a function that returns `result`."""
    def _predict(_text):
        if isinstance(result, Exception):
            raise result
        return result
    return _predict


def new_ticket(client, description="My laptop screen is cracked",
               title="Broken screen", requester="student@school.edu"):
    return client.post("/api/tickets", json={
        "title": title, "description": description, "requester": requester})


# ---------------------------------------------------------------------------
# Routing logic (Classification -> Routing interface)
# ---------------------------------------------------------------------------
def test_high_confidence_ticket_is_open(client, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(("Hardware", 0.91)))
    r = new_ticket(client)
    assert r.status_code == 201
    body = r.get_json()
    assert body["category"] == "Hardware"
    assert body["confidence"] == 0.91
    assert body["status"] == "open"


def test_low_confidence_ticket_goes_to_manual_review(client, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(("Network", 0.40)))
    body = new_ticket(client).get_json()
    assert body["status"] == "needs_review"
    assert body["category"] == "Network"


def test_threshold_boundary_counts_as_confident(client, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(("Network", app_module.CONFIDENCE_THRESHOLD)))
    assert new_ticket(client).get_json()["status"] == "open"


def test_vague_ticket_needs_more_info(client, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model", fake_model(None))
    body = new_ticket(client, description="help").get_json()
    assert body["status"] == "needs_info"
    assert body["category"] is None
    assert body["confidence"] is None


def test_classifier_crash_still_saves_ticket(client, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(RuntimeError("model file missing")))
    r = new_ticket(client)
    assert r.status_code == 201
    assert r.get_json()["status"] == "needs_review"


# ---------------------------------------------------------------------------
# Intake validation
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("missing", ["title", "description", "requester"])
def test_missing_required_field_is_rejected(client, missing):
    data = {"title": "t", "description": "d", "requester": "r"}
    data[missing] = "   "
    r = client.post("/api/tickets", json=data)
    assert r.status_code == 400
    assert f"{missing} is required" in r.get_json()["errors"]


def test_too_long_description_is_rejected(client):
    r = new_ticket(client,
                   description="x" * (app_module.MAX_DESCRIPTION_LEN + 1))
    assert r.status_code == 400


def test_non_json_body_is_rejected(client):
    r = client.post("/api/tickets", data="not json",
                    content_type="text/plain")
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# Listing, viewing, updating
# ---------------------------------------------------------------------------
def test_list_and_filter_tickets(client, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(("Hardware", 0.95)))
    new_ticket(client)
    monkeypatch.setattr(app_module, "prediction_model", fake_model(None))
    new_ticket(client, description="help")

    assert len(client.get("/api/tickets").get_json()) == 2
    vague = client.get("/api/tickets?status=needs_info").get_json()
    assert len(vague) == 1 and vague[0]["description"] == "help"
    assert client.get("/api/tickets?status=bogus").status_code == 400


def test_get_missing_ticket_returns_404(client):
    assert client.get("/api/tickets/999").status_code == 404


def test_assigning_ticket_sets_status(client, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(("Network", 0.30)))
    ticket_id = new_ticket(client).get_json()["id"]
    r = client.patch(f"/api/tickets/{ticket_id}",
                     json={"assigned_to": "Megan", "category": "Hardware"})
    assert r.status_code == 200
    body = r.get_json()
    assert body["assigned_to"] == "Megan"
    assert body["category"] == "Hardware"   # manual override
    assert body["status"] == "assigned"


def test_cannot_update_protected_fields(client, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(("Network", 0.9)))
    ticket_id = new_ticket(client).get_json()["id"]
    r = client.patch(f"/api/tickets/{ticket_id}", json={"title": "hacked"})
    assert r.status_code == 400


# ---------------------------------------------------------------------------
# HTML pages
# ---------------------------------------------------------------------------
def test_html_pages_load(client, monkeypatch):
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(("Hardware", 0.9)))
    assert client.get("/").status_code == 200
    r = client.post("/submit", data={"title": "Printer",
                                     "description": "printer jammed",
                                     "requester": "j"})
    assert r.status_code == 302
    assert client.get(r.headers["Location"]).status_code == 200
    assert client.get("/tickets").status_code == 200


def test_html_escapes_user_input(client, monkeypatch):
    """Security: script tags typed into a ticket must not run in the page."""
    monkeypatch.setattr(app_module, "prediction_model",
                        fake_model(("Hardware", 0.9)))
    new_ticket(client, title="<script>alert(1)</script>")
    html = client.get("/tickets").get_data(as_text=True)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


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
