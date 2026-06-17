"""
Authentication / balance helpers.
Python equivalent of getAuthedUser() and checkAndDeductBalance() in telegram.ts.
"""
import logging
from typing import Optional

from . import state
from .firebase_client import field_filter, get_db, is_quota_error, server_timestamp
from .utils import get_admin_ids

logger = logging.getLogger("auth")


async def get_authed_user(user_id: int) -> Optional[dict]:
    """
    Resolve the locally-cached authenticated user, with a Firestore-backed
    fallback/self-heal for admins (mirrors getAuthedUser in telegram.ts).
    """
    cached = state.authed_users.get(user_id)
    if cached:
        return cached

    admin_ids = get_admin_ids()
    if user_id in admin_ids:
        db = get_db()
        if db:
            try:
                snap = await db.collection("users").where(filter=field_filter("telegramId", "==", user_id)).limit(1).get()
                if snap:
                    data = snap[0].to_dict()
                    authed = {
                        "uid": data.get("uid") or snap[0].id,
                        "displayName": data.get("displayName") or "Administrator",
                        "role": "admin",
                        "email": data.get("email") or "",
                        "docId": snap[0].id,
                    }
                    state.authed_users.set(user_id, authed)
                    return authed
            except Exception as exc:  # noqa: BLE001
                logger.error("[getAuthedUser] Failed admin lookup for %s: %s", user_id, exc)

        # Fallback: minimal admin record, even without DB confirmation.
        authed = {
            "uid": f"admin_{user_id}",
            "displayName": "Administrator",
            "role": "admin",
            "email": "",
            "docId": "",
        }
        state.authed_users.set(user_id, authed)
        return authed

    return None


async def check_and_deduct_balance(user_id: int, cost: int) -> bool:
    """Check the user's balance and deduct `cost` if sufficient. Returns True on success."""
    db = get_db()
    if not db:
        return False

    try:
        snap = await db.collection("users").where(filter=field_filter("telegramId", "==", user_id)).limit(1).get()
        if not snap:
            return False

        user_doc = snap[0]
        data = user_doc.to_dict()
        ball = data.get("ball", 0) or 0
        balance = data.get("balance", 0) or 0
        spent = data.get("spentBalls", 0) or 0

        current_ball = balance if balance else ball
        available = current_ball - spent

        if available < cost:
            return False

        await db.collection("users").document(user_doc.id).update({
            "spentBalls": spent + cost,
            "updatedAt": server_timestamp(),
        })
        return True
    except Exception as exc:  # noqa: BLE001
        if is_quota_error(exc):
            logger.warning("[checkAndDeductBalance] Quota exceeded for %s, allowing through.", user_id)
            return True
        logger.error("[checkAndDeductBalance] Error for %s: %s", user_id, exc)
        return False
