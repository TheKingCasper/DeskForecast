# DeskForecast
**AI-Powered Help Desk Routing and Forecasting**

DeskForecast is a college-campus IT help desk project designed to automatically classify incoming support tickets and organize them into categories for technicians.

The project uses Python, Flask, scikit-learn, and SQLite.

## AI Ticket Classification

The AI classifier is trained to recognize eight categories:

- Account Management
- Customer service
- SharePoint (websites, web portals, and related services)
- Software
- Cyber security
- Networks
- Printer
- Hardware

## AI Files

The repository includes:

| File | Purpose |
|---|---|
| `classifier.py` | Contains the `prediction_model()` function |
| `ticket_classifier.joblib` | Trained scikit-learn classification model |
| `vague_phrases.txt` | Identifies ticket descriptions that need more information |
| `data/` | Contains sample tickets for testing and integration |

Keep the three AI files together in the same directory.

## Required Python Packages

Install the dependencies using:

```bash
python -m pip install scikit-learn joblib
```

For Linux systems where Python 3 is invoked explicitly:

```bash
python3 -m pip install scikit-learn joblib
```

Use compatible package versions with the saved model.

## Using the AI Classifier

Import the prediction function:

```python
from classifier import prediction_model

result = prediction_model("My student account is locked")

if result is None:
    print("Please provide more information.")
else:
    category, confidence = result
    print("Category:", category)
    print(f"Confidence: {confidence * 100:.2f}%")
```

The function accepts a ticket description as a string and returns:

- `category` — The predicted DeskForecast category.
- `confidence` — The model's estimated probability for its selected category, between 0 and 1.

If the description is rejected for insufficient information, the function returns `None`.

## Flask and Database Integration

The Flask application should collect the ticket description and pass it to `prediction_model()`.

The returned category can then be saved in SQLite and displayed on the technician dashboard.

The AI classifier handles ticket categorization. Flask handles user interactions, while SQLite handles ticket storage.

**Integration note:** Teammates should call the existing prediction function rather than creating a separate classification system.

## Test Data

The `data/` directory contains sample ticket CSV files for testing.

These files help developers test ticket submission, category filtering, database imports, and prediction accuracy.

Test tickets should remain separate from the model's training data to preserve meaningful evaluation results.

## Development Status

DeskForecast is currently under development. The classification model is functional but continues to undergo training, testing, and accuracy improvements. Forecasting and additional dashboard features are planned.
