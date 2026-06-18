"""Shared small utilities. Python equivalent of parseJSONResponse() in server.ts."""
import json
import logging
from typing import Any

logger = logging.getLogger("utils")


def parse_json_response(text: str | None, default_output: Any) -> Any:
    """
    Strip ```json fences, extract the JSON core via bracket matching, parse it,
    and fall back to default_output (with a truncated-array repair attempt)
    on failure. Mirrors the hardened parseJSONResponse() in server.ts.
    """
    if not text:
        return default_output

    cleaned = text.strip()
    cleaned = cleaned.replace("```json", "").replace("```JSON", "").replace("```", "").strip()

    first_bracket = cleaned.find("[")
    first_brace = cleaned.find("{")
    if first_bracket != -1 and first_brace != -1:
        start = min(first_bracket, first_brace)
    elif first_bracket != -1:
        start = first_bracket
    elif first_brace != -1:
        start = first_brace
    else:
        start = -1

    last_bracket = cleaned.rfind("]")
    last_brace = cleaned.rfind("}")
    end = max(last_bracket, last_brace)

    if start != -1 and end != -1 and end > start:
        cleaned = cleaned[start:end + 1]

    try:
        return json.loads(cleaned)
    except (json.JSONDecodeError, TypeError) as exc:
        logger.error("JSON parse error detail: %s", exc)
        snippet = (text[:200] + "...") if text and len(text) > 200 else text
        logger.error("Offending text snippet: %s", snippet)

        # Attempt to repair a truncated array of objects: [{"a": 1}, {"b": 2
        if text and text.strip().startswith("["):
            try:
                partial = text.strip()
                last_complete_object = partial.rfind("}")
                if last_complete_object != -1:
                    fixed = partial[:last_complete_object + 1] + "]"
                    fixed = fixed.replace("```json", "").replace("```", "").strip()
                    return json.loads(fixed)
            except (json.JSONDecodeError, TypeError):
                pass

        return default_output
