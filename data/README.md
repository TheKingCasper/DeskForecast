# DeskForecast Test Data

This folder contains sample IT help desk tickets used to test the DeskForecast AI classification model.

## Purpose

- Test predictions across the eight DeskForecast categories.
- Help team members develop and test Flask and SQLite functionality.
- Evaluate model accuracy using ticket descriptions and expected categories.

## CSV Format

- `description` — The customer's submitted ticket description.
- `expected` — The correct DeskForecast category for comparison.

**Note:** Test tickets are intended for evaluation and should not be added to the model's training data unless they are retired from independent testing.
