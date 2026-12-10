# tests

This folder holds the golden set of plan §11 and ticket T28. Decisions are in ADR 0030.

- `golden/` describes the golden set format and how the operators annotate it.
- `golden/synthetic/` holds the synthetic set: nine invented articles and the simulated model answers.
  Real golden sets are never here: they stay in `STORAGE_PATH/golden/` on the local machine.

The code that uses the set lives in the backend:

- `backend/evaluation/` holds the format and validator, the operator sheets, the plan §11 metrics, the
  calibration proposals and the prompt regression. These are manual tools, not copied into the image.
- `backend/tests/test_golden_pipeline.py` runs the whole search end to end on PostgreSQL over the synthetic set,
  with simulated scraper, OCR and model, then checks the metrics. It runs in CI with the other backend tests.
  The numbers are a **synthetic baseline**, never a calibration.
- `backend/tests/test_golden.py` covers the format, the sheets, the metrics and the tools, with no database.

Unit tests live inside each service: `backend/tests`, `scraper/tests` and `frontend/src/**/*.test.ts`.
