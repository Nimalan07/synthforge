import re
from typing import Any

import pandas as pd

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^\+?\d[\d\s\-\(\)]{6,}\d$")
SSN_RE = re.compile(r"^\d{3}-\d{2}-\d{4}$")

NAME_HINTS = re.compile(r"(^|_)(name|first_name|last_name|full_name|fname|lname)(_|$)", re.I)
EMAIL_HINTS = re.compile(r"(email|e_mail|mail)", re.I)
PHONE_HINTS = re.compile(r"(phone|mobile|tel|cell|contact_number)", re.I)
ADDRESS_HINTS = re.compile(r"(address|street|addr|zip|postal|postcode)", re.I)
GOV_ID_HINTS = re.compile(r"(ssn|passport|national_id|tax_id|aadhaar|pan_number|license)", re.I)


def detect_pii(
    df: pd.DataFrame,
    schema: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Screen columns for potential PII using column-name and value-pattern heuristics."""
    findings: list[dict[str, Any]] = []

    for col in df.columns:
        col_name = str(col)
        non_null = df[col].dropna().astype(str).str.strip().head(200)
        if len(non_null) == 0:
            continue

        detected_types: list[str] = []
        max_ratio = 0.0

        email_ratio = float(non_null.str.match(EMAIL_RE).mean())
        if email_ratio >= 0.5 or EMAIL_HINTS.search(col_name):
            detected_types.append("email")
            max_ratio = max(max_ratio, email_ratio)

        phone_ratio = float(non_null.str.match(PHONE_RE).mean())
        if phone_ratio >= 0.5 or PHONE_HINTS.search(col_name):
            detected_types.append("phone")
            max_ratio = max(max_ratio, phone_ratio)

        ssn_ratio = float(non_null.str.match(SSN_RE).mean())
        if ssn_ratio >= 0.5 or GOV_ID_HINTS.search(col_name):
            detected_types.append("government_id")
            max_ratio = max(max_ratio, ssn_ratio)

        if NAME_HINTS.search(col_name) and schema[col_name]["inferred_type"] in {"categorical", "text"}:
            detected_types.append("name")

        if ADDRESS_HINTS.search(col_name):
            detected_types.append("address")

        if detected_types:
            findings.append(
                {
                    "column": col_name,
                    "pii_types": sorted(set(detected_types)),
                    "confidence": "high" if max_ratio >= 0.5 else "medium",
                    "match_ratio": round(max_ratio, 4),
                }
            )

    return findings
