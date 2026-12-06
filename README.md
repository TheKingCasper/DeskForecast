# DeskForecast

AI-powered help desk ticket classification and routing for small IT teams
(schools, universities, small businesses). CMSC 495 capstone project.

Users submit tickets through a web form. A scikit-learn model predicts each
ticket's category and confidence; confident tickets go to the technician
queue, uncertain ones go to a manual review queue, and vague ones are flagged
for more detail.

**Team:** Megan Larimer (Lead Architect) · Jason (Interface Designer) ·
Alyson King (Integration Lead)

---

## Documentation

- [Installation and local setup](#installation)
- [API specification](docs/api-spec.md)
- [User manual](docs/user-manual.md) — Instructions for requesters, technicians, and managers
- [Deployment guide](docs/deployment.md) — PythonAnywhere setup, verification, and GitHub Actions CI evidence
- [Testing and code quality metrics](docs/metrics.md) — Test results, coverage, linting, code review, and load testing

**Hosted demo:** [DeskForecast on PythonAnywhere](https://deskforecastumgc.pythonanywhere.com/)
## Documentation

- [Installation and local setup](#installation)
- [API specification](docs/api-spec.md)
- [User manual](docs/user-manual.md) — Instructions for requesters, technicians, and managers
- [Deployment guide](docs/deployment.md) — PythonAnywhere setup, verification, and GitHub Actions CI evidence
- [Testing and code quality metrics](docs/metrics.md) — Test results, coverage, linting, code review, and load testing

**Hosted demo:** [DeskForecast on PythonAnywhere](https://deskforecastumgc.pythonanywhere.com/)

---

## Requirements

- Python **3.11 or 3.12** (scikit-learn 1.3.2 has no builds for 3.13+)
- pip

## Installation

From the project folder:

**Windows (Command Prompt)**
```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

**macOS / Linux**
```
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` pins **scikit-learn 1.3.2** (the version used to train
`ticket_classifier.joblib`) and **NumPy < 2**. Please don't upgrade these
without retraining the model.

## Running the app

1. **Create a staff account** (once). Prompts for email, name, role, and password:
   ```
   flask --app app create-user
   ```
   Choose `technician` or `manager`. Requester accounts are created through
   the website's **Create account** page instead.

2. **Start the server:**
   ```
   python app.py
   ```

3. Open **http://127.0.0.1:5000** and log in. Press **Ctrl+C** in the
   terminal to stop the server.

### What each role sees

| Role | Sees | Can do |
|---|---|---|
| Requester | Only their own tickets ("My tickets") | Submit tickets |
| Technician | All tickets ("Ticket queue") | Update status/category (API); assign tickets to themselves (ticket page or API) |
| Manager | All tickets | Everything a technician can, plus assign to any technician or manager from the ticket page's **Assign ticket** dropdown |

### Optional settings (environment variables)

| Variable | Purpose |
|---|---|
| `DESKFORECAST_SECRET_KEY` | Signs login sessions. Without it, everyone is logged out when the server restarts. Set it to a long random value for any shared deployment. |
| `FLASK_DEBUG=1` | Turns on Flask debug mode. Local development only — never on a shared server. |

Windows example: `set FLASK_DEBUG=1` before `python app.py`.

## Running the tests

```
pip install pytest
pytest -v
```

The suite covers accounts and login, role-based access, ticket routing,
input validation, HTML escaping, and two tests that run the real classifier.

GitHub Actions runs the same tests plus a flake8 lint check on every push and
pull request (`.github/workflows/ci.yml`).

## Using the API

JSON endpoints live under `/api`. API clients authenticate with HTTP Basic
(email and password). Example:

```
curl -u tech@school.edu:yourpassword http://127.0.0.1:5000/api/tickets
```

See **[docs/api-spec.md](docs/api-spec.md)** for every endpoint, the data
model, permission rules, and module interfaces.

## Project structure

```
app.py                     Flask app: auth, intake, routing, storage, API
classifier.py              AI module: vague-input check + category prediction
ticket_classifier.joblib   Trained scikit-learn model
vague_phrases.txt          Phrases treated as too vague to classify
data/                      Training data
templates/                 Jinja HTML pages
tests/test_app.py          pytest suite
docs/api-spec.md           API specification and component interfaces
.github/workflows/ci.yml   CI pipeline (flake8 + pytest)
requirements.txt           Pinned dependencies
```

`deskforecast.db` (SQLite) is created automatically on first run and is not
committed to the repository.

## Known limitations (Alpha)

See section 6 of [docs/api-spec.md](docs/api-spec.md). Highlights: no CSRF
tokens or login rate limiting yet, SQLite instead of PostgreSQL, and routing
sets a status but does not yet auto-assign technicians. Volume forecasting is
planned for Beta.
