import re


def parse_phenoage(text):
    """
    Extract the final PhenoAge value from model output.

    Returns:
        parsed_value: float | None
        parse_status: str
    """

    if not text or not text.strip():
        return None, "empty_response"

    # Prefer phrases that explicitly mention final PhenoAge / PhenoAge
    patterns = [
        r"final\s+phenoage[^-\d]*(-?\d+(?:\.\d+)?)",
        r"phenoage[^-\d]*(-?\d+(?:\.\d+)?)",
    ]

    matches = []

    for pattern in patterns:
        found = re.findall(pattern, text, flags=re.IGNORECASE)
        matches.extend(found)

    if not matches:
        return None, "no_number"

    # Remove duplicates while preserving order
    unique_matches = list(dict.fromkeys(matches))

    if len(unique_matches) == 1:
        return float(unique_matches[0]), "ok"

    # If multiple PhenoAge-like values appear, flag for review
    return float(unique_matches[-1]), "multiple_candidates"