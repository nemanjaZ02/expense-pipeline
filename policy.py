from collections import defaultdict

APPROVED = "APPROVED"
REJECTED = "REJECTED"
MANUAL_REVIEW = "MANUAL_REVIEW"


def totals_by_category(document):
    totals = defaultdict(float)
    for item in document.items:
        totals[item.category] += item.amount
    return totals


def main_category(document):
    totals = totals_by_category(document)
    if not totals:
        return "other"
    return max(totals, key=lambda category: abs(totals[category]))


def document_key(document):
    return document.document_number, document.date, round(document.total, 2)


def is_night_ride(document, limits):
    if document.transport_type != "taxi" or not document.time:
        return False
    hour = int(document.time.split(":")[0])
    return hour >= limits["night_starts_at"] or hour < limits["night_ends_at"]


def approval_reason(document, limits):
    totals = totals_by_category(document)
    category = main_category(document)
    if category == "meal":
        limit = limits["client_meal_limit"] if document.client_name else limits["meal_limit"]
        return f"The meal costs {totals['meal']:.2f} EUR, within the {limit} EUR limit."
    if category == "accommodation":
        per_night = totals["accommodation"] / document.nights
        limit = limits["accommodation_limit_per_night"]
        return f"The room costs {per_night:.2f} EUR per night, within the {limit} EUR limit."
    if category == "transport":
        if document.transport_type == "public":
            return "Public transport is always approved."
        return "The ride has a business purpose."
    if category == "other":
        return "The business purpose is clear and the amount matches the claim."
    return f"The purchase is within the {limits['purchase_limit']} EUR limit."


def decide(claim_amount, document, duplicate_ids, limits):
    totals = totals_by_category(document)
    total = document.total

    if duplicate_ids:
        ids = ", ".join(duplicate_ids)
        return MANUAL_REVIEW, (
            f"Document {document.document_number} from {document.vendor} is also attached to claim {ids}. "
            "Check which claim is valid and make sure it is paid only once."
        )

    if total < 0:
        return MANUAL_REVIEW, (
            f"This is a credit note for {total:.2f} EUR. "
            "Check that the original purchase was reimbursed and that the refund is deducted."
        )

    if document.currency.upper() != "EUR":
        return MANUAL_REVIEW, (
            f"The document is in {document.currency}, not in EUR. "
            "Check the exchange rate and the converted amount."
        )

    if abs(sum(item.amount for item in document.items) - total) > 0.01:
        return MANUAL_REVIEW, (
            f"The line items do not add up to the total of {total:.2f} EUR. "
            "Check the amounts on the document."
        )

    alcohol = [item.description for item in document.items if item.is_alcohol]
    if alcohol:
        return REJECTED, f"Alcohol is not reimbursed and the receipt contains: {', '.join(alcohol)}."

    personal = [item.description for item in document.items if item.is_personal]
    if personal:
        reason = f"Personal expenses are not reimbursed and the receipt contains: {', '.join(personal)}."
        if not document.matches_claim:
            reason += " The document also does not match the claim description."
        return REJECTED, reason

    if document.client_name:
        meal_limit, meal_type = limits["client_meal_limit"], "a meal with a client"
    else:
        meal_limit, meal_type = limits["meal_limit"], "a meal without a named client"
    if totals["meal"] > meal_limit:
        return REJECTED, (
            f"The meal costs {totals['meal']:.2f} EUR, "
            f"which is over the {meal_limit} EUR limit for {meal_type}."
        )

    if totals["accommodation"] > 0:
        if not document.nights:
            return MANUAL_REVIEW, (
                "The number of nights is not visible on the document. "
                "Check the length of the stay and the price per night."
            )
        per_night = totals["accommodation"] / document.nights
        limit = limits["accommodation_limit_per_night"]
        if per_night > limit:
            return REJECTED, f"Accommodation costs {per_night:.2f} EUR per night, which is over the {limit} EUR limit."

    if abs(claim_amount - total) > 0.005:
        return MANUAL_REVIEW, (
            f"The claim is for {claim_amount:.2f} EUR but the document shows {total:.2f} EUR. "
            "Check with the employee which amount is correct."
        )

    if not document.matches_claim:
        return MANUAL_REVIEW, (
            f"The document does not match the claim description. {document.note} "
            "Check with the employee what was bought."
        )

    if is_night_ride(document, limits):
        return MANUAL_REVIEW, (
            f"The taxi ride was at {document.time}, which is unusual for a business trip. "
            "Check the reason for the ride with the employee."
        )

    categories = {item.category for item in document.items}
    public_transport_only = categories == {"transport"} and document.transport_type == "public"
    if not document.has_clear_purpose and not public_transport_only:
        return MANUAL_REVIEW, (
            "The business purpose is not clear from the claim or the document. "
            "Check what was bought and why it was needed for work."
        )

    purchases = totals["equipment"] + totals["software"] + totals["services"]
    if purchases > limits["purchase_limit"]:
        return MANUAL_REVIEW, (
            f"{document.note} The total of {purchases:.2f} EUR is over the {limits['purchase_limit']} EUR limit. "
            "Check that it was needed and agreed in advance."
        )

    return APPROVED, f"{document.note} {approval_reason(document, limits)}"
