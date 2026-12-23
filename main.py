import csv
import json
import os
import sys
from collections import defaultdict

from dotenv import load_dotenv

from extractor import Cancelled, Extractor
from paths import BASE_DIR
from policy import MANUAL_REVIEW, decide, document_key, main_category

CLAIMS_FILE = BASE_DIR / "claims.csv"
POLICY_FILE = BASE_DIR / "policy.json"
DOCUMENTS_DIR = BASE_DIR / "documents"
RESULTS_FILE = BASE_DIR / "results.csv"
COLUMNS = ["id", "category", "amount_eur", "decision", "reasoning"]


def load_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def load_api_key():
    load_dotenv(BASE_DIR / ".env")
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not set. Copy .env.example to .env and add your key.")
    return api_key


def show_progress(number, total, name):
    print(f"[{number}/{total}] {name}")


def read_documents(claims, extractor, on_progress):
    documents = {}
    for number, claim in enumerate(claims, start=1):
        on_progress(number, len(claims), claim["document"])
        try:
            documents[claim["id"]] = extractor.extract(
                DOCUMENTS_DIR / claim["document"], claim["description"]
            )
        except Cancelled:
            raise
        except Exception as error:
            print(f"  failed: {error}")
    return documents


def build_results(claims, documents, limits):
    claims_by_document = defaultdict(list)
    for claim_id, document in documents.items():
        claims_by_document[document_key(document)].append(claim_id)

    results = []
    for claim in claims:
        claim_id = claim["id"]
        amount = float(claim["amount_eur"])
        document = documents.get(claim_id)

        if document is None:
            category = "other"
            decision = MANUAL_REVIEW
            reasoning = "The document could not be processed automatically. Check the whole claim by hand."
        else:
            duplicates = [other for other in claims_by_document[document_key(document)] if other != claim_id]
            category = main_category(document)
            decision, reasoning = decide(amount, document, duplicates, limits)
            amount = document.total

        results.append([claim_id, category, f"{amount:.2f}", decision, reasoning])
    return results


def save_results(results):
    with RESULTS_FILE.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(COLUMNS)
        writer.writerows(results)


def run_pipeline(extractor, on_progress=show_progress):
    limits = json.loads(POLICY_FILE.read_text(encoding="utf-8"))
    claims = load_csv(CLAIMS_FILE)
    documents = read_documents(claims, extractor, on_progress)
    if not documents:
        raise RuntimeError("No document could be processed. Check the API key and the internet connection.")
    save_results(build_results(claims, documents, limits))
    return len(claims), len(claims) - len(documents)


def main():
    try:
        total, failed = run_pipeline(Extractor(load_api_key()))
    except RuntimeError as error:
        sys.exit(str(error))
    print(f"Saved {total} results to {RESULTS_FILE.name}, {failed} failed")


if __name__ == "__main__":
    main()
