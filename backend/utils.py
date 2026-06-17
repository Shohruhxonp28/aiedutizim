"""Shared small utilities. Python equivalent of parseJSONResponse() in server.ts."""
import json
import logging
from typing import Any

logger = logging.getLogger("utils")


def parse_json_response(text: str | None, default_output: Any) -> Any:
    """Strip ```json fences and parse JSON, falling back to default_output on error."""
    if not text:
        return default_output
    try:
        cleaned = text.replace("```json", "").replace("```JSON", "").replace("```", "")
        cleaned = cleaned.strip()
        return json.loads(cleaned)
    except (json.JSONDecodeError, TypeError) as exc:
        logger.error("JSON parse error: %s", exc)
        return default_output
