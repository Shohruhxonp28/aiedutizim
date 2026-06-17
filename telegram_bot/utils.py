"""
Shared helper functions for the Telegram bot.
Python equivalent of various free-standing helper functions in telegram.ts:
mdToHtml, getAdminIds, registerAdminId, notifyAdminsDirectly, isTodayBirthday,
formatProfileInfo, registerTelegramId, fetchTelegramUsersCount,
trackTelegramUserActivity, sweepInactiveSessions, broadcastBotResumed.
"""
import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Optional

from . import config, state
from .firebase_client import field_filter, get_db, is_quota_error, server_timestamp

logger = logging.getLogger("tg_utils")


# ---------------------------------------------------------------------------
# Markdown -> Telegram HTML (very small subset, mirrors mdToHtml in telegram.ts)
# ---------------------------------------------------------------------------
def md_to_html(md: str) -> str:
    if not md:
        return ""
    text = (
        md.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    text = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\*(.*?)\*", r"<i>\1</i>", text)
    text = re.sub(r"`(.*?)`", r"<code>\1</code>", text)
    return text


# ---------------------------------------------------------------------------
# Admin id management (file-backed, mirrors getAdminIds/registerAdminId)
# ---------------------------------------------------------------------------
def get_admin_ids() -> list[int]:
    ids: list[int] = list(config.HARDCODED_ADMINS)

    if state.admin_telegram_ids:
        ids.extend(state.admin_telegram_ids)
    if state.admin_telegram_id and state.admin_telegram_id not in ids:
        ids.append(state.admin_telegram_id)

    try:
        if config.ADMIN_IDS_PATH.exists():
            stored = json.loads(config.ADMIN_IDS_PATH.read_text(encoding="utf-8"))
            if isinstance(stored, list):
                for item in stored:
                    try:
                        num = int(item)
                        if num > 0 and num not in ids:
                            ids.append(num)
                    except (TypeError, ValueError):
                        continue
    except Exception:  # noqa: BLE001
        pass

    # de-duplicate, preserve order
    seen = set()
    result = []
    for i in ids:
        if i not in seen:
            seen.add(i)
            result.append(i)
    return result


def register_admin_id(admin_id: int) -> None:
    try:
        ids = get_admin_ids()
        if admin_id not in ids:
            ids.append(admin_id)
            config.ADMIN_IDS_PATH.write_text(json.dumps(ids), encoding="utf-8")
            logger.info("[Telegram] Registered admin Telegram ID: %s", admin_id)
    except Exception:  # noqa: BLE001
        pass


async def notify_admins_directly(bot, text: str, **options) -> None:
    from .keyboards import get_keyboard

    ids = get_admin_ids()
    logger.info("[Telegram] Notifying admin Telegram IDs: %s", ids)
    for admin_id in ids:
        try:
            kb = await get_keyboard("admin", admin_id, True)
            full_options = dict(options)
            full_options["parse_mode"] = "HTML"
            full_options["reply_markup"] = {
                "keyboard": kb,
                "resize_keyboard": True,
            }
            await bot.send_message(admin_id, text, **full_options)
        except Exception as exc:  # noqa: BLE001
            logger.error("Direct notification failed for admin %s: %s", admin_id, exc)


# ---------------------------------------------------------------------------
# Birthday helper
# ---------------------------------------------------------------------------
def is_today_birthday(birth_date_str: Optional[str]) -> bool:
    if not birth_date_str:
        return False
    try:
        today = datetime.now()
        t_day, t_month = today.day, today.month

        b_day = b_month = 0
        if "-" in birth_date_str:
            parts = birth_date_str.split("-")
            b_day, b_month = int(parts[2]), int(parts[1])
        elif "." in birth_date_str:
            parts = birth_date_str.split(".")
            b_day, b_month = int(parts[0]), int(parts[1])
        elif "/" in birth_date_str:
            parts = birth_date_str.split("/")
            b_day, b_month = int(parts[1]), int(parts[0])

        return b_day == t_day and b_month == t_month
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------------------
# Profile rendering
# ---------------------------------------------------------------------------
def format_profile_info(u_data: Optional[dict], role: str, display_name: str, email: str) -> str:
    u_data = u_data or {}
    norm_role = (role or "").lower()
    lines = ["━━━━━━━━━━━━━━━━━━━━━━━━━"]

    def g(key, fallback="Kiritilmagan"):
        return u_data.get(key) or fallback

    if norm_role == "student":
        lines.append(f"✍️ <b>F.I.SH:</b> <code>{u_data.get('displayName') or display_name or 'Kiritilmagan'}</code>")
        lines.append("🛡️ <b>Roli:</b> <code>Talaba</code>")
        lines.append(f"🏢 <b>Yo'nalishi:</b> <code>{u_data.get('departmentName') or u_data.get('direction') or 'Kiritilmagan'}</code>")
        lines.append(f"👥 <b>Guruhi:</b> <code>{g('groupName')}</code>")
        lines.append(f"📞 <b>Tel raqami:</b> <code>{g('phone')}</code>")
        lines.append(f"📧 <b>Emaili:</b> <code>{u_data.get('email') or email or 'Kiritilmagan'}</code>")
    elif norm_role == "admin":
        lines.append(f"✍️ <b>F.I.SH:</b> <code>{u_data.get('displayName') or display_name or 'Kiritilmagan'}</code>")
        lines.append("🛡️ <b>Roli:</b> <code>Administrator</code>")
        lines.append(f"📧 <b>Emaili:</b> <code>{u_data.get('email') or email or 'Kiritilmagan'}</code>")
    elif norm_role == "subadmin":
        lines.append(f"✍️ <b>F.I.SH:</b> <code>{u_data.get('displayName') or display_name or 'Kiritilmagan'}</code>")
        lines.append("🛡️ <b>Roli:</b> <code>Kichik Administrator</code>")
        lines.append(f"📧 <b>Emaili:</b> <code>{u_data.get('email') or email or 'Kiritilmagan'}</code>")
        if u_data.get("phone"):
            lines.append(f"📞 <b>Tel raqami:</b> <code>{u_data['phone']}</code>")
    elif norm_role == "teacher":
        lines.append(f"🏫 <b>Tashkilot nomi:</b> <code>{u_data.get('displayName') or display_name or 'Kiritilmagan'}</code>")
        lines.append("🛡️ <b>Roli:</b> <code>Tashkilot</code>")
        lines.append(f"📞 <b>Tel raqami:</b> <code>{g('phone')}</code>")
        lines.append(f"📧 <b>Emaili:</b> <code>{u_data.get('email') or email or 'Kiritilmagan'}</code>")
    elif norm_role == "staff":
        lines.append(f"✍️ <b>F.I.SH:</b> <code>{u_data.get('displayName') or display_name or 'Kiritilmagan'}</code>")
        lines.append(f"🏫 <b>Qaysi tashkilotga tegishli:</b> <code>{g('teacherName')}</code>")
        lines.append("🛡️ <b>Roli:</b> <code>Xodim</code>")
        lines.append(f"📞 <b>Tel raqami:</b> <code>{g('phone')}</code>")
        lines.append(f"📧 <b>Emaili:</b> <code>{u_data.get('email') or email or 'Kiritilmagan'}</code>")
    else:
        lines.append(f"✍️ <b>F.I.SH:</b> <code>{u_data.get('displayName') or display_name or 'Kiritilmagan'}</code>")
        lines.append(f"🛡️ <b>Roli:</b> <code>{norm_role.upper()}</code>")
        lines.append(f"📧 <b>Emaili:</b> <code>{u_data.get('email') or email or 'Kiritilmagan'}</code>")
        if u_data.get("phone"):
            lines.append(f"📞 <b>Tel raqami:</b> <code>{u_data['phone']}</code>")

    lines.append("━━━━━━━━━━━━━━━━━━━━━━━━━")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Telegram user registration / counts
# ---------------------------------------------------------------------------
def _load_tg_users_list() -> list[int]:
    try:
        if config.TG_USERS_LIST_PATH.exists():
            return json.loads(config.TG_USERS_LIST_PATH.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    return []


def _save_tg_users_list(items: list[int]) -> None:
    try:
        config.TG_USERS_LIST_PATH.write_text(json.dumps(items), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


async def fetch_telegram_users_count() -> None:
    user_list = _load_tg_users_list()
    state.telegram_users_count = len(user_list)

    db = get_db()
    if not db:
        return

    try:
        snap = await db.collection("telegram_users").get()
        for d in snap:
            try:
                id_num = int(d.id)
            except (TypeError, ValueError):
                continue
            if id_num != 0 and id_num not in user_list:
                user_list.append(id_num)
        state.telegram_users_count = len(user_list)
        _save_tg_users_list(user_list)
        logger.info("[Telegram] Initialized telegramUsersCount from DB and cache: %d", state.telegram_users_count)
    except Exception as exc:  # noqa: BLE001
        if is_quota_error(exc):
            logger.info("[Telegram] Quota exceeded fetching tg users. Using local count: %d", state.telegram_users_count)
        else:
            logger.info("[Telegram] Failed to fetch initial telegram users count from Firestore: %s", exc)


async def register_telegram_id(target_register_id: int, chat_type: str = "private", chat_title: str = "", from_data: Optional[dict] = None) -> None:
    if not target_register_id:
        return
    from_data = from_data or {}

    user_list = _load_tg_users_list()
    if target_register_id not in user_list:
        user_list.append(target_register_id)
        _save_tg_users_list(user_list)
        state.telegram_users_count = len(user_list)
        logger.info("[Telegram] Registered new chat target ID: %s. Total: %d", target_register_id, state.telegram_users_count)

    db = get_db()
    if not db:
        return
    try:
        await db.collection("telegram_users").document(str(target_register_id)).set(
            {
                "telegramId": target_register_id,
                "firstName": from_data.get("first_name", ""),
                "lastName": from_data.get("last_name", ""),
                "username": from_data.get("username", ""),
                "type": chat_type or "private",
                "title": chat_title or "",
                "lastActive": datetime.now(timezone.utc).isoformat(),
                "isGroup": chat_type in ("group", "supergroup") or target_register_id < 0,
            },
            merge=True,
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to auto-register sender in Firestore: %s", exc)


# ---------------------------------------------------------------------------
# Activity session tracking (mirrors trackTelegramUserActivity / sweepInactiveSessions)
# ---------------------------------------------------------------------------
async def track_telegram_user_activity(user_id: int, from_data: dict, role: str) -> None:
    db = get_db()
    if not db:
        return
    now = time.time() * 1000

    session = state.active_tg_sessions.get(user_id)

    if not session:
        try:
            q = db.collection("activityLogs").where(filter=field_filter("userId", "==", f"tg_{user_id}")).where(
                filter=field_filter("logoutTime", "==", None)
            )
            snap = await q.get()
            if snap:
                d = snap[0]
                data = d.to_dict()
                session = {
                    "sessionId": d.id,
                    "lastActive": data.get("lastActiveTime", now),
                    "loginTime": data.get("loginTime", now),
                }
                state.active_tg_sessions[user_id] = session
        except Exception as exc:  # noqa: BLE001
            if is_quota_error(exc):
                return
            logger.error("Error checking open TG session in DB: %s", exc)

    display_name = f"{from_data.get('first_name', '')} {from_data.get('last_name', '')}".strip() or f"TG_{user_id}"

    if session:
        idle_time = now - session["lastActive"]
        if idle_time > 120000:
            try:
                duration = max(1, round((session["lastActive"] - session["loginTime"]) / 60000))
                await db.collection("activityLogs").document(session["sessionId"]).update({
                    "logoutTime": session["lastActive"],
                    "durationMinutes": duration,
                })
                logger.info("[TG Session] Closed stale session %s for tg_%s", session["sessionId"], user_id)
            except Exception as exc:  # noqa: BLE001
                if not is_quota_error(exc):
                    logger.error("Error closing stale TG session: %s", exc)

            try:
                doc_ref = await db.collection("activityLogs").add({
                    "userId": f"tg_{user_id}",
                    "userDisplayName": display_name + " (Bot)",
                    "role": role or "bot_user",
                    "loginTime": now,
                    "logoutTime": None,
                    "durationMinutes": 0,
                    "lastActiveTime": now,
                    "isTelegram": True,
                })
                new_id = doc_ref[1].id
                state.active_tg_sessions[user_id] = {"sessionId": new_id, "lastActive": now, "loginTime": now}
                logger.info("[TG Session] Created fresh session %s for tg_%s", new_id, user_id)
            except Exception as exc:  # noqa: BLE001
                if not is_quota_error(exc):
                    logger.error("Error creating fresh TG session: %s", exc)
        else:
            session["lastActive"] = now
            try:
                await db.collection("activityLogs").document(session["sessionId"]).update({"lastActiveTime": now})
            except Exception as exc:  # noqa: BLE001
                if not is_quota_error(exc):
                    logger.error("Error updating TG session heartbeat: %s", exc)
    else:
        try:
            doc_ref = await db.collection("activityLogs").add({
                "userId": f"tg_{user_id}",
                "userDisplayName": display_name + " (Bot)",
                "role": role or "bot_user",
                "loginTime": now,
                "logoutTime": None,
                "durationMinutes": 0,
                "lastActiveTime": now,
                "isTelegram": True,
            })
            new_id = doc_ref[1].id
            state.active_tg_sessions[user_id] = {"sessionId": new_id, "lastActive": now, "loginTime": now}
            logger.info("[TG Session] Spawning brand new session %s for tg_%s", new_id, user_id)
        except Exception as exc:  # noqa: BLE001
            if not is_quota_error(exc):
                logger.error("Error spawning brand new TG session: %s", exc)


async def sweep_inactive_sessions() -> None:
    db = get_db()
    if not db:
        return
    now = time.time() * 1000
    try:
        q = db.collection("activityLogs").where(filter=field_filter("logoutTime", "==", None))
        snap = await q.get()
        for d in snap:
            data = d.to_dict()
            last_active = data.get("lastActiveTime") or data.get("loginTime") or now
            idle_time = now - last_active
            if idle_time > 120000:
                login_time = data.get("loginTime") or now
                duration = max(1, round((last_active - login_time) / 60000))
                await db.collection("activityLogs").document(d.id).update({
                    "logoutTime": last_active,
                    "durationMinutes": duration,
                })
                user_id = data.get("userId", "")
                if isinstance(user_id, str) and user_id.startswith("tg_"):
                    try:
                        tg_id = int(user_id.replace("tg_", ""))
                        state.active_tg_sessions.pop(tg_id, None)
                    except ValueError:
                        pass
                logger.info("[Sweeper] Closed inactive session %s for %s (Idle: %ds)", d.id, user_id, int(idle_time / 1000))
    except Exception as exc:  # noqa: BLE001
        if is_quota_error(exc):
            return
        logger.error("[Sweeper] Error sweeping inactive sessions: %s", exc)


# ---------------------------------------------------------------------------
# Broadcast notice when the bot resumes after a pause
# ---------------------------------------------------------------------------
async def broadcast_bot_resumed(bot) -> None:
    db = get_db()
    if not db:
        return
    try:
        snap = await db.collection("telegram_users").get()
        logger.info("[Broadcast Resumed] Broadcasting bot active state to %d users...", len(snap))

        broadcast_text = (
            "⚡️ <b>TIZIM QAYTA ISHGA TUSHIRILDI!</b>\n\n"
            "Assalomu alaykum! Hurmatli foydalanuvchi, <b>AIEDUTIZIM</b> Telegram boti tizimdagi yangilanish ishlaridan so'ng qayta ishga tushirildi.\n\n"
            "🤖 <b>Barcha xizmatlar va buyruqlar to'liq faol:</b>\n"
            "• Sun'iy intellekt (AI) yordamchisidan bemalol foydalanishingiz mumkin.\n"
            "• Profilni tekshirish, savol-javob, tarjimon, tezis hamda maqola tayyorlash xizmatlari ishlamoqda.\n\n"
            "💡 <i>Botdan bemalol foydalanishingiz mumkin! Yangi menyuni ko'rish uchun /start buyrug'ini yuboring.</i>"
        )

        for u_doc in snap:
            try:
                user_id = int(u_doc.id)
            except (TypeError, ValueError):
                continue
            if user_id > 0:
                try:
                    await bot.send_message(user_id, broadcast_text, parse_mode="HTML")
                    logger.info("[Broadcast Resumed] Sent notice to %s", user_id)
                except Exception as send_err:  # noqa: BLE001
                    msg = str(send_err)
                    if not any(s in msg for s in ("chat not found", "bot was blocked", "bot was kicked", "user is deactivated")):
                        logger.error("[Broadcast Resumed] Failed to send to %s: %s", user_id, send_err)
                import asyncio
                await asyncio.sleep(0.08)
    except Exception as exc:  # noqa: BLE001
        logger.error("[Broadcast Resumed] Error reading telegram_users: %s", exc)
