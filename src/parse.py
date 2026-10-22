import re


def parse_phenoage(text):
    """
    Extract PhenoAge from model output.

    Returns:
        (float | None, status)
    """

    if not text or not text.strip():
        return None, "empty_response"

    text = text.strip()

    # Case 1:
    # Explicitly labeled PhenoAge.
    #
    # Examples:
    # "PhenoAge: 43.62 years"
    # "The calculated PhenoAge is 12.4 years"

    labeled = re.findall(
        r"\bpheno[\s-]*age\b\s*(?:is|=|:)?\s*\*{0,2}\s*(-?\d+(?:\.\d+)?)",
        text,
        flags=re.IGNORECASE,
    )

    if len(labeled) == 1:
        return float(labeled[0]), "ok"

    if len(labeled) > 1:
        return None, "ambiguous"

    # Case 2:
    # Standalone numerical response.
    #
    # Examples:
    # "80.02 years"
    # "55.1 years"
    # "**43.62 years**"

    standalone = re.fullmatch(
        r"\*{0,2}\s*(-?\d+(?:\.\d+)?)\s*(?:years?|yrs?)?\s*\*{0,2}\.?",
        text,
        flags=re.IGNORECASE,
    )

    if standalone:
        return float(standalone.group(1)), "ok_standalone"

    return None, "no_number"