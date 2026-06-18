"""
Reply keyboard builders.
Python equivalent of getKeyboard() and getAiAssistantKeyboard() in telegram.ts.
"""
import logging
from typing import Optional

from . import state
from .firebase_client import get_db, is_quota_error
from .utils import get_admin_ids

logger = logging.getLogger("keyboards")


async def get_keyboard(role: Optional[str] = "student", user_id: Optional[int] = None, is_authenticated: bool = False) -> list[list[dict]]:
    from .auth import get_authed_user  # local import to avoid circular import

    authed = is_authenticated
    user_role = role or "student"

    # If userId is provided, try to find the user to determine their role,
    # UNLESS isAuthenticated is explicitly False (i.e. we're doing a logout).
    if user_id and is_authenticated is not False:
        user = await get_authed_user(user_id)
        admin_ids = get_admin_ids()
        if user:
            authed = True
            user_role = user.get("role") or role or "student"
        elif user_id in admin_ids:
            authed = True
            user_role = "admin"

    # Check for a dynamic menu stored in Firestore
    db = get_db()
    if db:
        try:
            menu_doc = await db.collection("botConfig").document("mainMenu").get()
            if menu_doc.exists:
                data = menu_doc.to_dict() or {}
                if data.get("keyboard"):
                    kb = [list(row) for row in data["keyboard"]]

                    always_exclude = ["🤖 AI yordamchi", "🤖 AI Yordamchi", "💬 Savol-javob"]

                    if authed and user_role in ("admin", "subadmin"):
                        exclude_for_admin = ["💬 Adminga murojaat", "💰 Balans", "💳 Balansni to'ldirish", *always_exclude]
                        kb = [[btn for btn in row if btn.get("text") not in exclude_for_admin] for row in kb]
                        kb = [row for row in kb if row]

                        admin_ids = get_admin_ids()
                        is_primary = len(admin_ids) == 0 or admin_ids[0] == user_id

                        admin_header = [
                            [{"text": "👤 Profil"}, {"text": "🚪 Chiqish"}],
                            [{"text": "🤖 AI Yordamchi"}, {"text": "💬 Savol-javob"}],
                            [{"text": "📢 E'lon yuborish"}, {"text": f"📊 Statistika ({state.telegram_users_count})"}],
                            ([{"text": "📥 Javob berilmaganlar"}, {"text": "⚙️ Menyu sozlamalari"}]
                             if is_primary else [{"text": "📥 Javob berilmaganlar"}]),
                            [{"text": "ℹ️ Tizim haqida"}],
                        ]
                        return admin_header + kb

                    if authed:
                        exclude_for_user = ["📢 E'lon yuborish", "📊 Statistika", "📥 Javob berilmaganlar", "⚙️ Menyu sozlamalari", "👤 Profil", "🚪 Chiqish", *always_exclude]
                        kb = [
                            [btn for btn in row if (btn.get("text", "") not in exclude_for_user) and not btn.get("text", "").startswith("📊 Statistika")]
                            for row in kb
                        ]
                        kb = [row for row in kb if row]

                        user_header = [
                            [{"text": "👤 Profil"}, {"text": "🚪 Chiqish"}],
                            [{"text": "🤖 AI Yordamchi"}, {"text": "💬 Savol-javob"}],
                            [{"text": "💰 Balans"}, {"text": "💳 Balansni to'ldirish"}],
                            [{"text": "👥 Do'stlarni taklif qilish"}, {"text": "🎁 Bepul ball"}],
                        ]
                        return user_header + kb

                    exclude_for_guest = ["📢 E'lon yuborish", "📊 Statistika", "📥 Javob berilmaganlar", "⚙️ Menyu sozlamalari", "👤 Profil", "🚪 Chiqish", "🔑 Kirish", *always_exclude]
                    kb = [
                        [btn for btn in row if (btn.get("text", "") not in exclude_for_guest) and not btn.get("text", "").startswith("📊 Statistika")]
                        for row in kb
                    ]
                    kb = [row for row in kb if row]

                    guest_header = [
                        [{"text": "🔑 Kirish"}],
                        [{"text": "🤖 AI Yordamchi"}, {"text": "💬 Savol-javob"}],
                        [{"text": "💰 Balans"}, {"text": "💳 Balansni to'ldirish"}],
                        [{"text": "👥 Do'stlarni taklif qilish"}, {"text": "🎁 Bepul ball"}],
                    ]
                    return guest_header + kb
        except Exception as exc:  # noqa: BLE001
            if not is_quota_error(exc):
                logger.error("Dynamic menu load error: %s", exc)

    rows: list[list[dict]] = []
    if authed:
        if user_role in ("admin", "subadmin"):
            rows.append([{"text": "👤 Profil"}, {"text": "🚪 Chiqish"}])
            rows.append([{"text": "🤖 AI Yordamchi"}, {"text": "💬 Savol-javob"}])
            rows.append([{"text": "📢 E'lon yuborish"}, {"text": f"📊 Statistika ({state.telegram_users_count})"}])
            rows.append([{"text": "📥 Javob berilmaganlar"}, {"text": "⚙️ Menyu sozlamalari"}])
            rows.append([{"text": "ℹ️ Tizim haqida"}])
            rows.append([{"text": "🌐 Rasmiy sayt"}])
            return rows
        rows.append([{"text": "👤 Profil"}, {"text": "🚪 Chiqish"}])
        rows.append([{"text": "🤖 AI Yordamchi"}, {"text": "💬 Savol-javob"}])
        rows.append([{"text": "💰 Balans"}, {"text": "💳 Balansni to'ldirish"}])
    else:
        rows.append([{"text": "🔑 Kirish"}])
        rows.append([{"text": "🤖 AI Yordamchi"}, {"text": "💬 Savol-javob"}])
        rows.append([{"text": "💰 Balans"}, {"text": "💳 Balansni to'ldirish"}])

    rows.append([{"text": "ℹ️ Tizim haqida"}])
    if user_role not in ("admin", "subadmin"):
        rows.append([{"text": "💬 Adminga murojaat"}, {"text": "🌐 Rasmiy sayt"}])
    else:
        rows.append([{"text": "🌐 Rasmiy sayt"}])

    return rows


async def get_ai_assistant_keyboard(user_id: Optional[int] = None) -> list[list[dict]]:
    return [
        [{"text": "🤖 AI Yordamchi"}, {"text": "💬 Savol-javob"}],
        [{"text": "📊 Slayd yaratish"}, {"text": "📄 Kurs ishi yaratish"}],
        [{"text": "🎓 Tezis yaratish"}, {"text": "📑 Maqola yaratish"}],
        [{"text": "📝 Dars ishlanma yaratish"}, {"text": "📋 Test yaratish"}],
        [{"text": "🌐 Tarjimon"}, {"text": "📄 CV yaratish"}],
        [{"text": "⬅️ Asosiy menyu"}],
    ]
