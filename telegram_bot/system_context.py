"""
System statistics context builder (for AI prompts).
Python equivalent of getSystemContextInfo() in telegram.ts.
"""
import json
import logging
import time

from . import config, state
from .firebase_client import count_query, field_filter, get_db, is_quota_error

logger = logging.getLogger("system_context")

_stats_cache = {"data": "", "timestamp": 0.0}


async def get_system_context_info() -> str:
    now = time.time() * 1000
    if _stats_cache["data"] and (now - _stats_cache["timestamp"] < 1000 * 60 * 10):
        return _stats_cache["data"]

    students_count = teachers_count = staff_count = admins_count = tg_users_count = 0
    courses_list_text = "Hozircha kurslar kiritilmagan."

    db = get_db()
    if db:
        try:
            students_count = await count_query(db.collection("users").where(filter=field_filter("role", "==", "student")))
            teachers_count = await count_query(db.collection("users").where(filter=field_filter("role", "==", "teacher")))
            staff_count = await count_query(db.collection("users").where(filter=field_filter("role", "==", "staff")))
            admins_count = await count_query(db.collection("users").where(filter=field_filter("role", "==", "admin")))
            tg_users_count = await count_query(db.collection("telegram_users"))

            if admins_count == 0:
                admins_count = 1

            courses_snap = await db.collection("courses").limit(10).get()
            if courses_snap:
                lines = []
                for d in courses_snap:
                    c = d.to_dict()
                    lines.append(f"- {c.get('title')} ({c.get('category', 'Dasturlash')})")
                courses_list_text = "\n".join(lines)
        except Exception as exc:  # noqa: BLE001
            logger.info("[ContextStats] Error or quota limit in context fetch: %s", exc)
            if config.TELEGRAM_STATS_CACHE_PATH.exists():
                try:
                    cached = json.loads(config.TELEGRAM_STATS_CACHE_PATH.read_text(encoding="utf-8"))
                    admins_count = cached.get("adminsCount", 1)
                    teachers_count = cached.get("teachersCount", 0)
                    staff_count = cached.get("staffCount", 0)
                    students_count = cached.get("studentsCount", 0)
                    tg_users_count = cached.get("tgUsersCount", 0)
                except Exception:  # noqa: BLE001
                    pass

    total_users = admins_count + teachers_count + staff_count + students_count
    result = f"""Tizimning joriy haqiqiy statistikasi va ma'lumotlari:
- Jami ro'yxatdan o'tgan foydalanuvchilar: {total_users} ta
- Tizimdagi adminlar (Adminlar): {admins_count} ta (Bosh admin: Elyorbek)
- Tizimdagi tashkilotlar / o'quv markazlari (Teachers/Organizations): {teachers_count} ta
- Tizimdagi o'qituvchilar va xodimlar (Staff): {staff_count} ta
- Tizimdagi talabalar / o'quvchilar (Students): {students_count} ta
- Telegram botimizdan faol foydalanayotgan a'zolar (start yuborganlar): {tg_users_count} ta

Platformadagi joriy fanlar / dars kurslari ro'yxati:
{courses_list_text}"""

    _stats_cache["data"] = result
    _stats_cache["timestamp"] = now

    try:
        config.TELEGRAM_STATS_CACHE_PATH.write_text(
            json.dumps({
                "adminsCount": admins_count,
                "teachersCount": teachers_count,
                "staffCount": staff_count,
                "studentsCount": students_count,
                "tgUsersCount": tg_users_count,
            }),
            encoding="utf-8",
        )
    except Exception:  # noqa: BLE001
        pass

    return result
