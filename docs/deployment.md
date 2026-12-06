# DeskForecast Deployment Guide

## Requirements

- Access to the DeskForecast GitHub repository
- Python 3.11 or 3.12 for local installation
- Files from the `main` branch, including `requirements.txt` and `ticket_classifier.joblib`

## Install and run locally

### Windows (Command Prompt)

Open Command Prompt in the DeskForecast project folder. Create and activate a Python 3.12 virtual environment, then install the project dependencies.

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

### macOS / Linux

On Linux or macOS, open a terminal in the DeskForecast project folder. Create and activate a virtual environment, then install the project dependencies.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The repository pins scikit-learn to the version used to train the bundled classifier. Installing from `requirements.txt` keeps the runtime aligned with the saved model.

### Create staff accounts and start the app

Create a technician account and a manager account for the initial setup. Run the following command once per account and enter the email, name, role, and password when prompted.

```bash
flask --app app create-user
```

Start the app and open [DeskForecast locally](http://127.0.0.1:5000/) in your browser.

```bash
python app.py
```

DeskForecast creates `deskforecast.db` automatically. The SQLite database stores local accounts and tickets. Back it up before replacing or moving an installation if you want to keep that data.

### Verify the local installation

1. Select **Create account** to register as a requester. Submit a test ticket and confirm it appears under **My tickets**.
2. Sign in as a technician and confirm the ticket appears in **Ticket queue** with a predicted category and status.
3. Sign in as a manager, assign the test ticket to the technician, then refresh the queue and confirm the assignment was saved.

## Hosted deployment on PythonAnywhere

**Deployment target**  
[DeskForecast on PythonAnywhere](https://deskforecastumgc.pythonanywhere.com/)

**Deployment trigger**  
Manual. GitHub Actions runs the automated checks. To deploy an update, a team member downloads the latest ZIP from `main`, uploads and extracts it on PythonAnywhere, and clicks **Reload** on the **Web** tab. If `requirements.txt` changed, reinstall the dependencies in the hosted virtual environment before reloading.

### Configuration

| Setting | Value |
| --- | --- |
| Python version | 3.11 |
| Project directory | `/home/deskforecastUMGC/DeskForecast-main` |
| Virtual environment | `/home/deskforecastUMGC/DeskForecast-main/.venv` |
| Dependencies | Installed from `requirements.txt` |
| WSGI entry point | Imports the Flask `app` from `app.py` as `application` |
| Database | `deskforecast.db`, a SQLite file that stores hosted accounts and tickets |

The WSGI configuration sets the working directory to the project directory.

### Verify the hosted deployment

1. After deploying an update, click **Reload** on the PythonAnywhere **Web** tab and open the [live DeskForecast site](https://deskforecastumgc.pythonanywhere.com/).
2. Sign in as a test requester and submit a ticket with a clear description, such as “The printer on the second floor is jammed.” The expected category is **Printer**. Confirm the ticket appears under **My tickets**.
3. Sign in as a technician or manager and find the same ticket. Confirm the predicted category matches the expected category, assign the ticket through the **Assign ticket** dropdown, then refresh the queue and confirm the assignment was saved.

## Continuous Integration Evidence

The GitHub Actions CI workflow ran automatically after a push to `main`. Both test jobs passed, one on Python 3.11 and one on Python 3.12.

[View the DeskForecast GitHub Actions workflow runs](https://github.com/TheKingCasper/DeskForecast/actions)

![Successful GitHub Actions CI run on main with passing Python 3.11 and 3.12 test jobs](images/ci-success.png)

*Figure 1. Successful CI run on `main` for Python 3.11 and 3.12.*
