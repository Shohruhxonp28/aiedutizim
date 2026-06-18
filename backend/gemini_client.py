"""
Gemini AI client with API key rotation.
Python equivalent of src/lib/gemini.ts
"""
import os
import json
import time
import asyncio
import logging
from pathlib import Path
from typing import Any, Optional

from google import genai
from google.genai import types

logger = logging.getLogger("gemini_client")

# ---------------------------------------------------------------------------
# Module level state (mirrors the module-level caches in gemini.ts)
# ---------------------------------------------------------------------------
_keys_cache: list[str] = []
_bad_keys: set[str] = set()
_current_key_index: int = 0

# ---------------------------------------------------------------------------
# Firebase config (used as a fallback API key source, same as gemini.ts)
# ---------------------------------------------------------------------------
_FIREBASE_CONFIG_PATH = Path(__file__).resolve().parent.parent / "firebase-applet-config.json"


def _load_firebase_config() -> dict:
    try:
        with open(_FIREBASE_CONFIG_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        raw = {}

    return {
        "apiKey": os.environ.get("FIREBASE_API_KEY") or raw.get("apiKey", ""),
        "authDomain": os.environ.get("FIREBASE_AUTH_DOMAIN") or raw.get("authDomain", ""),
        "projectId": os.environ.get("FIREBASE_PROJECT_ID") or raw.get("projectId", ""),
        "storageBucket": os.environ.get("FIREBASE_STORAGE_BUCKET") or raw.get("storageBucket", ""),
        "messagingSenderId": os.environ.get("FIREBASE_MESSAGING_SENDER_ID") or raw.get("messagingSenderId", ""),
        "appId": os.environ.get("FIREBASE_APP_ID") or raw.get("appId", ""),
    }


FIREBASE_CONFIG = _load_firebase_config()


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------
async def sync_gemini_keys_with_firestore() -> None:
    """
    Robust background synchronization of Gemini keys.

    NOTE: Just like the original TypeScript implementation, Firestore syncing
    is intentionally disabled to avoid slow/flaky Firestore round trips. We
    simply (re)build the pool from local environment variables.
    """
    global _keys_cache
    local_keys = get_gemini_keys_pool()
    if local_keys:
        _keys_cache = local_keys


def get_gemini_keys_pool() -> list[str]:
    """Build (or return cached) pool of usable Gemini API keys."""
    global _keys_cache

    if _keys_cache:
        return _keys_cache

    keys: set[str] = set()
    sources: list[str] = []

    raw_multi = os.environ.get("GEMINI_API_KEYS")
    if raw_multi:
        sources.append("GEMINI_API_KEYS")
        for chunk in raw_multi.replace(";", ",").split(","):
            tk = chunk.strip()
            if len(tk) > 5:
                keys.add(tk)

    for env_name, env_val in os.environ.items():
        if (
            "GEMINI_API_KEY" in env_name
            or "GOOGLE_GENAI_API_KEY" in env_name
            or env_name == "VITE_API_KEY"
            or env_name == "GOOGLE_API_KEY"
        ):
            val = (env_val or "").strip()
            if len(val) > 5:
                keys.add(val)
                sources.append(env_name)

    fb_key = (FIREBASE_CONFIG.get("apiKey") or "").strip()
    if len(fb_key) > 5:
        keys.add(fb_key)
        sources.append("Firestore Config API Key")

    all_keys = list(keys)

    is_vercel = os.environ.get("VERCEL") == "1"
    is_render = os.environ.get("RENDER") == "true" or bool(os.environ.get("RENDER_EXTERNAL_URL"))
    env_type = "Vercel" if is_vercel else ("Render" if is_render else "Local/Server")

    if not _keys_cache:
        logger.info("[Gemini Keys] Environment: %s. Found %d potential keys.", env_type, len(all_keys))
        for s in sources:
            logger.info("   - Source: %s", s)

    # Prioritize keys coming from environment variables over the Firebase
    # fallback key, which is often restricted and can return 403 errors.
    env_keys = [k for k in all_keys if k != fb_key and k not in _bad_keys]

    if env_keys:
        _keys_cache = env_keys
    elif fb_key and fb_key not in _bad_keys:
        _keys_cache = [fb_key]
    else:
        _keys_cache = [k for k in all_keys if k not in _bad_keys]

    if not _keys_cache and all_keys:
        # If every key is "bad", try them all anyway as a last resort.
        _keys_cache = all_keys

    return _keys_cache


def clear_keys_cache() -> None:
    global _keys_cache, _bad_keys
    _keys_cache = []
    _bad_keys = set()


def _rotate_key_index(pool_size: int) -> None:
    global _current_key_index
    if pool_size <= 1:
        return
    _current_key_index = (_current_key_index + 1) % pool_size


def get_rotational_client(index: Optional[int] = None) -> tuple[genai.Client, int, int]:
    """Return (client, key_index, total_keys) for the requested/rotated key."""
    pool = get_gemini_keys_pool()
    if not pool:
        raise RuntimeError("Gemini API kaliti topilmadi. Iltimos environment variablelarni tekshiring.")

    active_index = (index % len(pool)) if index is not None else (_current_key_index % len(pool))
    client = genai.Client(api_key=pool[active_index])
    return client, active_index, len(pool)


# ---------------------------------------------------------------------------
# Default safety settings (BLOCK_NONE for everything, same as gemini.ts)
# ---------------------------------------------------------------------------
DEFAULT_SAFETY_SETTINGS = [
    types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_HARASSMENT, threshold=types.HarmBlockThreshold.BLOCK_NONE),
    types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH, threshold=types.HarmBlockThreshold.BLOCK_NONE),
    types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT, threshold=types.HarmBlockThreshold.BLOCK_NONE),
    types.SafetySetting(category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT, threshold=types.HarmBlockThreshold.BLOCK_NONE),
]

# Valid models used for retry rotation logic.
_MODEL_OPTIONS = ["gemini-3.5-flash", "gemini-3.1-flash-lite", "gemini-3.1-pro-preview"]


class GenerateResult:
    """Lightweight result object exposing .text and .function_calls (camelCase alias too)."""

    def __init__(self, text: str = "", function_calls: Optional[list] = None, raw: Any = None):
        self.text = text or ""
        self.function_calls = function_calls or []
        self.raw = raw

    # Allow attribute-style access similar to the JS `response.functionCalls`
    @property
    def functionCalls(self):  # noqa: N802 - kept for parity with TS naming
        return self.function_calls


async def generate_content_with_rotation(
    model: str,
    contents: Any,
    config: Optional[dict] = None,
    safety_settings: Optional[list] = None,
) -> GenerateResult:
    """
    Python equivalent of generateContentWithRotation() in gemini.ts.

    `contents` may be:
      - a plain string
      - a list of dicts shaped like {"role": ..., "parts": [...]}
    `config` is a plain dict that may contain: maxOutputTokens / max_output_tokens,
    temperature, topP / top_p, responseMimeType / response_mime_type,
    responseSchema / response_schema, systemInstruction / system_instruction, tools.
    """
    global _current_key_index

    await sync_gemini_keys_with_firestore()
    pool = get_gemini_keys_pool()

    if not pool:
        clear_keys_cache()
        await sync_gemini_keys_with_firestore()
        pool = get_gemini_keys_pool()

    if not pool:
        raw_keys: set[str] = set()
        for env_name, env_val in os.environ.items():
            if "GEMINI_API_KEY" in env_name or "GOOGLE_GENAI_API_KEY" in env_name:
                val = (env_val or "").strip()
                if val:
                    raw_keys.add(val)
        pool = list(raw_keys)
        if not pool:
            raise RuntimeError("Gemini API kaliti topilmadi (Rotation).")

    # Normalize `contents` into a list of {"role", "parts"} dicts (SDK accepts plain
    # strings too, but we keep the same normalization behaviour as the TS version).
    normalized_contents = contents
    if isinstance(normalized_contents, str):
        normalized_contents = [{"role": "user", "parts": [{"text": normalized_contents}]}]
    elif isinstance(normalized_contents, list):
        norm = []
        for c in normalized_contents:
            if isinstance(c, str):
                norm.append({"role": "user", "parts": [{"text": c}]})
            elif isinstance(c, dict) and "parts" in c:
                norm.append(c)
            elif isinstance(c, dict) and "text" in c:
                norm.append({"role": "user", "parts": [{"text": c["text"]}]})
            else:
                norm.append(c)
        normalized_contents = norm

    max_attempts = min(10, len(pool) * 2 + 3)
    attempts = 0
    last_error: Optional[Exception] = None

    cfg = config or {}

    while attempts < max_attempts:
        active_index = (_current_key_index + attempts) % len(pool)
        api_key = pool[active_index]

        if api_key in _bad_keys and len(pool) > 1 and attempts < len(pool):
            attempts += 1
            continue

        client = genai.Client(api_key=api_key)
        masked_key = f"{api_key[:6]}...{api_key[-4:]}"

        requested_model = model or "gemini-3.5-flash"
        if attempts == 0:
            if "pro" in requested_model:
                model_to_use = "gemini-3.1-pro-preview"
            elif "image" in requested_model:
                model_to_use = "gemini-2.5-flash-image"
            elif "lite" in requested_model:
                model_to_use = "gemini-3.1-flash-lite"
            else:
                model_to_use = "gemini-3.5-flash"
        elif attempts in (1, 2):
            model_to_use = "gemini-3.1-flash-lite"
        elif attempts == 3:
            model_to_use = "gemini-3.1-pro-preview"
        else:
            model_to_use = _MODEL_OPTIONS[attempts % len(_MODEL_OPTIONS)]

        try:
            logger.info(
                "[Gemini Rotator] Attempt %d with %s (Key: %s, Index: %d)",
                attempts + 1, model_to_use, masked_key, active_index,
            )

            gen_config = _build_generate_config(cfg, safety_settings)

            async def _call():
                return await client.aio.models.generate_content(
                    model=model_to_use,
                    contents=normalized_contents,
                    config=gen_config,
                )

            response = await asyncio.wait_for(_call(), timeout=45)

            _current_key_index = active_index
            return GenerateResult(
                text=getattr(response, "text", "") or "",
                function_calls=getattr(response, "function_calls", None) or [],
                raw=response,
            )
        except Exception as error:  # noqa: BLE001
            attempts += 1
            last_error = error
            error_detail = str(error)
            status_code = _extract_status_code(error, error_detail)

            logger.error(
                "[Gemini Rotator] Step %d failed on index %d (Status: %s): %s",
                attempts, active_index, status_code, error_detail,
            )

            is_blocked = status_code == 403 or "PERMISSION_DENIED" in error_detail or "API_KEY_SERVICE_BLOCKED" in error_detail or "blocked" in error_detail
            is_invalid = status_code == 401 or "authentication credentials" in error_detail or "API key not valid" in error_detail
            is_not_found = status_code == 404 or "not found" in error_detail

            if is_blocked or is_invalid or is_not_found:
                reason = "BLOCKED" if is_blocked else ("INVALID" if is_invalid else "INCOMPATIBLE")
                logger.warning(
                    "[Gemini Rotator] Key at index %d is %s (%s). Blacklisting.",
                    active_index, reason, status_code,
                )
                _bad_keys.add(api_key)

            _rotate_key_index(len(pool))

            err_msg = error_detail.lower()
            if "400" in err_msg and "not found" not in err_msg:
                raise error

            if any(code in err_msg for code in ("503", "429", "quota", "unavailable")):
                delay = min(2.0, 0.5 * attempts)
                await asyncio.sleep(delay)

    raise last_error or RuntimeError("AI generation failed after multiple attempts.")


def _extract_status_code(error: Exception, error_detail: str) -> int:
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    if isinstance(status, int):
        return status
    if "403" in error_detail:
        return 403
    if "404" in error_detail:
        return 404
    return 500


def _build_generate_config(cfg: dict, safety_settings: Optional[list]) -> types.GenerateContentConfig:
    """Translate a TS-style config dict into a types.GenerateContentConfig."""
    kwargs: dict[str, Any] = {}

    max_tokens = cfg.get("maxOutputTokens", cfg.get("max_output_tokens"))
    if max_tokens is not None:
        kwargs["max_output_tokens"] = max_tokens

    temperature = cfg.get("temperature")
    if temperature is not None:
        kwargs["temperature"] = temperature

    top_p = cfg.get("topP", cfg.get("top_p"))
    if top_p is not None:
        kwargs["top_p"] = top_p

    response_mime_type = cfg.get("responseMimeType", cfg.get("response_mime_type"))
    if response_mime_type:
        kwargs["response_mime_type"] = response_mime_type

    response_schema = cfg.get("responseSchema", cfg.get("response_schema"))
    if response_schema is not None:
        kwargs["response_schema"] = response_schema

    system_instruction = cfg.get("systemInstruction", cfg.get("system_instruction"))
    if system_instruction:
        kwargs["system_instruction"] = system_instruction

    tools = cfg.get("tools")
    if tools:
        kwargs["tools"] = tools

    kwargs["safety_settings"] = safety_settings or DEFAULT_SAFETY_SETTINGS

    return types.GenerateContentConfig(**kwargs)
