"""
Firestore client wrapper.
Python equivalent of the Firebase client SDK setup at the top of telegram.ts.

Uses google-cloud-firestore's AsyncClient. Requires either:
  - GOOGLE_APPLICATION_CREDENTIALS pointing to a service account JSON file, or
  - FIREBASE_SERVICE_ACCOUNT_JSON containing the service account JSON inline.

If neither is configured, `get_db()` returns None and every caller in this
package degrades gracefully (mirroring the many `if (db) { ... }` /
try/except guards present throughout telegram.ts).
"""
import json
import logging
import os
from pathlib import Path

logger = logging.getLogger("firebase_client")

_FIREBASE_CONFIG_PATH = Path(__file__).resolve().parent.parent / "firebase-applet-config.json"


def _load_firebase_config() -> dict:
    try:
        with open(_FIREBASE_CONFIG_PATH, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        raw = {}
    return {
        "apiKey": os.environ.get("FIREBASE_API_KEY") or raw.get("apiKey", ""),
        "projectId": os.environ.get("FIREBASE_PROJECT_ID") or raw.get("projectId", ""),
        "databaseId": os.environ.get("FIREBASE_DATABASE_ID") or raw.get("firestoreDatabaseId", "(default)"),
    }


FIREBASE_CONFIG = _load_firebase_config()
FIREBASE_API_KEY = FIREBASE_CONFIG["apiKey"]
FIREBASE_PROJECT_ID = FIREBASE_CONFIG["projectId"]

_client = None
_client_init_attempted = False


def get_db():
    """Return a cached AsyncClient instance, or None if not configured."""
    global _client, _client_init_attempted

    if _client is not None:
        return _client
    if _client_init_attempted:
        return None
    _client_init_attempted = True

    try:
        from google.cloud.firestore_v1.async_client import AsyncClient
        from google.oauth2 import service_account

        credentials = None
        sa_json = os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON")
        if sa_json:
            info = json.loads(sa_json)
            credentials = service_account.Credentials.from_service_account_info(info)
        elif os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
            credentials = service_account.Credentials.from_service_account_file(
                os.environ["GOOGLE_APPLICATION_CREDENTIALS"]
            )

        project_id = FIREBASE_PROJECT_ID or (credentials.project_id if credentials else None)
        database_id = FIREBASE_CONFIG.get("databaseId") or "(default)"

        if credentials is None:
            logger.warning(
                "[Firestore] No service account credentials found "
                "(set GOOGLE_APPLICATION_CREDENTIALS or FIREBASE_SERVICE_ACCOUNT_JSON). "
                "Firestore features will be disabled."
            )
            return None

        _client = AsyncClient(project=project_id, credentials=credentials, database=database_id)
        logger.info("[Firestore] Connected to project=%s database=%s", project_id, database_id)
        return _client
    except Exception as exc:  # noqa: BLE001
        logger.error("[Firestore] Failed to initialize client: %s", exc)
        return None


# Re-export commonly used helpers/sentinels for convenience.
def server_timestamp():
    from google.cloud import firestore
    return firestore.SERVER_TIMESTAMP


def delete_field():
    from google.cloud import firestore
    return firestore.DELETE_FIELD


def field_filter(field: str, op: str, value):
    from google.cloud.firestore_v1.base_query import FieldFilter
    return FieldFilter(field, op, value)


async def count_query(query) -> int:
    """Run a `.count()` aggregation query and return the integer result."""
    agg = query.count()
    result = await agg.get()
    try:
        return int(result[0][0].value)
    except Exception:  # noqa: BLE001
        return 0


def is_quota_error(err: Exception) -> bool:
    msg = str(err).lower()
    return "quota" in msg or "resource_exhausted" in msg
