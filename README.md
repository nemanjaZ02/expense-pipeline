# Expense pipeline

Checks employee expense claims against their PDF receipts and marks each one as `APPROVED`, `REJECTED` or `MANUAL_REVIEW`. Results are saved to `results.csv` and can be viewed in a small desktop app.

![Expense Review](screenshot.png)

## Setup

1. Get a free Gemini API key from [AI Studio](https://aistudio.google.com/api-keys).
2. Copy `.env.example` to `.env` and add your key:

```
GEMINI_API_KEY=your_key_here
```

## Running

Double-click `Expense Review.exe`. Keep it in the project folder, it reads the data from there.

To process all documents again, choose **File -> Regenerate**. It takes 3 to 4 minutes and updates `results.csv`.

**Approve** and **Reject** change the decision of the selected claim and **Undo** brings the original back. Changed decisions are marked with `*` and saved in `reviews.json`, while `results.csv` keeps the original output.

## Running from source

You need Python 3.11.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

- `python main.py` generates `results.csv`
- `python app.py` opens the app
- `pytest` runs the tests

## About

1. Gemini reads each PDF and returns the items, total, category and details such as alcohol, number of nights or client name.
2. Python code checks that data against the expense policy and makes the decision. The model also flags things like an unclear purpose, but the final decision is always made by the code.
3. When something is unclear, like a vague description, a wrong amount or a taxi at 3 AM, the claim goes to `MANUAL_REVIEW` instead of being rejected.

Requests are spaced out to stay under the free limit (15 per minute) and repeated if the API returns a temporary error.

**Model:** `gemini-3.5-flash-lite`, because it is free, reads PDF files directly and returns structured JSON.

**With more time** I would double-check the extracted totals against the PDF text, accept photos of receipts (JPG, PNG) and let the reviewer add a comment to a changed decision.

**Regressions:** I would keep a file with the correct answers for all 40 claims and compare the results with it after every change to the prompt or model.
