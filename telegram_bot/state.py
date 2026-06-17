"""
Persistent, file-backed key/value state (Python equivalent of the
`PersistentMap` class and the various state Maps declared in telegram.ts).
"""
import asyncio
import json
import logging
from pathlib import Path
from typing import Any, Optional

from . import config
from .firebase_client import get_db, delete_field

logger = logging.getLogger("state")


class PersistentMap:
    """
    A dict-like object that:
      - persists its full contents to a local JSON file on every mutation
      - optionally mirrors individual key writes to
        `telegram_user_states/{key}` in Firestore under `sync_to_firestore_key`

    Mirrors the TypeScript `PersistentMap<K, V>` class.
    """

    def __init__(self, file_path: Path, sync_to_firestore_key: Optional[str] = None):
        self._file_path = Path(file_path)
        self._sync_key = sync_to_firestore_key
        self._data: dict[Any, Any] = {}
        self._load()

    # -- basic dict-like API -------------------------------------------------
    def get(self, key, default=None):
        return self._data.get(key, default)

    def has(self, key) -> bool:
        return key in self._data

    def __contains__(self, key) -> bool:
        return key in self._data

    @property
    def size(self) -> int:
        return len(self._data)

    def set(self, key, value):
        self._data[key] = value
        self._save(key, value, is_delete=False)
        return self

    def delete(self, key) -> bool:
        existed = key in self._data
        if existed:
            del self._data[key]
        self._save(key, None, is_delete=True)
        return existed

    def clear(self):
        self._data.clear()
        try:
            self._file_path.write_text(json.dumps([], indent=2), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass

    # -- local-only mutation (used when syncing FROM Firestore) -------------
    def set_local_only(self, key, value):
        self._data[key] = value

    def delete_local_only(self, key):
        self._data.pop(key, None)

    # -- persistence ----------------------------------------------------------
    def _load(self):
        try:
            if self._file_path.exists():
                raw = json.loads(self._file_path.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    for key, val in raw:
                        parsed_key = _maybe_int(key)
                        self._data[parsed_key] = val
                logger.info("[PersistentMap] Loaded %d keys from %s", len(self._data), self._file_path.name)
        except Exception as exc:  # noqa: BLE001
            logger.error("[PersistentMap] Failed to load data from %s: %s", self._file_path, exc)

    def _save(self, key_to_update=None, value_to_update=None, is_delete: bool = False):
        try:
            data = [[k, v] for k, v in self._data.items()]
            self._file_path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            logger.error("[PersistentMap] Failed to save data to %s: %s", self._file_path, exc)

        if self._sync_key and key_to_update is not None:
            _schedule(self._sync_to_firestore(key_to_update, value_to_update, is_delete))

    async def _sync_to_firestore(self, key, value, is_delete: bool):
        db = get_db()
        if not db:
            return
        try:
            doc_id = str(key)
            if is_delete:
                payload = {self._sync_key: delete_field()}
            else:
                # Sanitize to plain JSON-able structures (mirrors
                # JSON.parse(JSON.stringify(value)) in the TS version).
                payload = {self._sync_key: json.loads(json.dumps(value, default=str))}
            await db.collection("telegram_user_states").document(doc_id).set(payload, merge=True)
        except Exception as exc:  # noqa: BLE001
            logger.error("[PersistentMap Firestore Sync] Failed to write %s for %s: %s", self._sync_key, key, exc)


def _maybe_int(key):
    try:
        return int(key)
    except (TypeError, ValueError):
        return key


def _schedule(coro):
    """Fire-and-forget an async task if an event loop is running."""
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(coro)
    except RuntimeError:
        # No running loop (e.g. import time) - just drop it.
        coro.close()


# ---------------------------------------------------------------------------
# Module-level singletons (mirrors the module-scope Maps in telegram.ts)
# ---------------------------------------------------------------------------

# pendingLogins: plain in-memory dict (not persisted in the original code)
pending_logins: dict[int, dict] = {}

authed_users = PersistentMap(config.TELEGRAM_LOCAL_CACHE_PATH, "authed")
ai_assistant_active_users = PersistentMap(config.TELEGRAM_AI_ACTIVE_PATH, "aiActive")
ai_service_states = PersistentMap(config.TELEGRAM_AI_SERVICE_STATES_PATH, "aiState")
custom_menu_texts = PersistentMap(config.TELEGRAM_CUSTOM_MENUS_PATH, None)
user_wizard_states = PersistentMap(config.TELEGRAM_WIZARD_STATES_PATH, "wizard")

# Runtime-only state
active_tg_sessions: dict[int, dict] = {}
request_history: dict[int, list[float]] = {}
processed_update_ids: set[int] = set()
processing_users: set[int] = set()

# Bot-wide runtime flags (mirrors `botPaused`, `adminTelegramId`, `adminTelegramIds`)
bot_paused = False
admin_telegram_id: Optional[int] = None
admin_telegram_ids: list[int] = []

telegram_users_count = 0


def ai_mode_deactivate(user_id: int):
    ai_assistant_active_users.delete(user_id)
    ai_service_states.delete(user_id)
