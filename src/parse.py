import math
import re


NUMBER = r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)"

AGE_LABEL = r"\bpheno(?:typic)?[\s-]*age\b"


def parse_phenoage(text):
    """
    Extract the reported PhenoAge from model output.

    Returns:
        (float | None, status)
    """

    if not isinstance(text, str) or not text.strip():
        return None, "empty_response"

    # Normalize common formatting.
    text = text.strip()

    text = text.replace("**", "")
    text = text.replace("__", "")
    text = text.replace("`", "")
    text = text.replace("−", "-")
    text = text.replace("≈", "=")

    # Case 1: Explicitly labeled PhenoAge.
    labeled = re.findall(
        AGE_LABEL
        + r"\s*(?:(?:is|was)\s+)?"
        + r"(?:approximately\s+|about\s+)?"
        + r"[:=~]?\s*"
        + r"(?:approximately\s+|about\s+)?"
        + rf"({NUMBER})(?!\d|\.\d|[eE][+-]?\d)",
        text,
        flags=re.IGNORECASE,
    )

    if labeled:

        values = {float(value) for value in labeled}

        if len(values) > 1:
            return None, "ambiguous"

        value = values.pop()

        if not math.isfinite(value):
            return None, "non_finite"

        return value, "ok"

    # Case 2: Standalone numerical response.
    standalone = re.fullmatch(
        rf"\s*({NUMBER})"
        r"\s*(?:years?|yrs?)?\s*\.?",
        text,
        flags=re.IGNORECASE,
    )

    if standalone:

        value = float(standalone.group(1))

        if not math.isfinite(value):
            return None, "non_finite"

        return value, "ok_standalone"

    return None, "no_number"