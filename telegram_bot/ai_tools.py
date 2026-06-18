"""
Executors for the admin AI agent's function calls.
Python equivalent of the fnName === "..." branches inside the AI chat
function-calling loop in telegram.ts (lines ~4988-5174).
"""
import json
import logging
import random
from datetime import datetime, timezone

from .config import TELEGRAM_STATS_CACHE_PATH
from .firebase_client import count_query, field_filter, get_db, is_quota_error, server_timestamp
from backend.gemini_client import generate_content_with_rotation

logger = logging.getLogger("ai_tools")


async def execute_function_call(fn_name: str, fn_args: dict, authed: dict | None) -> str:
    db = get_db()
    if not db:
        return "Ma'lumotlar bazasiga ulanmagan."

    try:
        if fn_name == "getSystemStats":
            return await _get_system_stats(db)
        elif fn_name == "getUsersList":
            return await _get_users_list(db, fn_args)
        elif fn_name == "checkBirthdays":
            return await _check_birthdays(db)
        elif fn_name == "publishTest":
            return await _publish_test(db, fn_args)
        elif fn_name == "createQuizizz":
            return await _create_quizizz(db, fn_args, authed)
        elif fn_name == "createCourse":
            return await _create_course(db, fn_args, authed)
        elif fn_name == "addSystemUser":
            return await _add_system_user(db, fn_args)
        elif fn_name == "createSystemNotification":
            return await _create_system_notification(db, fn_args)
        elif fn_name == "getCoursesList":
            return await _get_courses_list(db)
        else:
            return "Noma'lum funksiya chaqirildi."
    except Exception as exc:  # noqa: BLE001
        return f"Funksiya bajarilishida xatolik: {exc}"


async def _get_system_stats(db) -> str:
    students_count = teachers_count = staff_count = admins_count = tg_users_count = 0
    try:
        students_count = await count_query(db.collection("users").where(filter=field_filter("role", "==", "student")))
        teachers_count = await count_query(db.collection("users").where(filter=field_filter("role", "==", "teacher")))
        staff_count = await count_query(db.collection("users").where(filter=field_filter("role", "==", "staff")))
        admins_count = await count_query(db.collection("users").where(filter=field_filter("role", "==", "admin")))
        tg_users_count = await count_query(db.collection("telegram_users"))
    except Exception:  # noqa: BLE001
        if TELEGRAM_STATS_CACHE_PATH.exists():
            try:
                cached = json.loads(TELEGRAM_STATS_CACHE_PATH.read_text(encoding="utf-8"))
                admins_count = cached.get("adminsCount", 0)
                teachers_count = cached.get("teachersCount", 0)
                staff_count = cached.get("staffCount", 0)
                students_count = cached.get("studentsCount", 0)
                tg_users_count = cached.get("tgUsersCount", 0)
            except Exception:  # noqa: BLE001
                pass

    total_users = admins_count + teachers_count + staff_count + students_count
    return (
        "Tizim foydalanuvchilari statistikasi (Bazada):\n"
        f"- Adminlar: {admins_count} ta\n"
        f"- Tashkilotlar: {teachers_count} ta\n"
        f"- Xodimlar: {staff_count} ta\n"
        f"- Talabalar: {students_count} ta\n"
        f"- Jami foydalanuvchilar: {total_users} ta\n\n"
        f"- Telegram bot faol foydalanuvchilari (start bosganlar): {tg_users_count} ta."
    )


async def _get_users_list(db, fn_args: dict) -> str:
    q = db.collection("users")
    if fn_args.get("role"):
        q = q.where(filter=field_filter("role", "==", fn_args["role"]))
    snap = await q.get()
    names = []
    for d in snap:
        dt = d.to_dict()
        names.append(f"{dt.get('displayName')} ({dt.get('role')})")
    list_text = ", ".join(names)
    return f"Topilgan foydalanuvchilar ro'yxati: {list_text or 'Topilmadi'}"


async def _check_birthdays(db) -> str:
    today_str = datetime.now(timezone.utc).strftime("%m-%d")
    snap = await db.collection("users").limit(500).get()
    matches = []
    for d in snap:
        dt = d.to_dict()
        bd = dt.get("birthDate")
        if bd and bd.endswith(today_str):
            matches.append(dt.get("displayName"))
    if matches:
        return "Bugun tug'ilgan kuni bo'lganlar: " + ", ".join(matches)
    return "Bugun tug'ilgan kuni bo'lgan foydalanuvchilar topilmadi."


async def _publish_test(db, fn_args: dict) -> str:
    t = (fn_args.get("testTitle") or "").lower()
    snap = await db.collection("tests").get()
    target = None
    for d in snap:
        dd = d.to_dict()
        title = (dd.get("title") or "").lower()
        course_name = (dd.get("courseName") or "").lower()
        if t in title or t in course_name:
            target = d
            break
    if target:
        await db.collection("tests").document(target.id).update({"isPublished": True})
        return f"\"{target.to_dict().get('title')}\" nomli test muvaffaqiyatli publish qilindi!"
    return f"\"{fn_args.get('testTitle')}\" mavzusidagi test topilmadi."


async def _create_quizizz(db, fn_args: dict, authed) -> str:
    pin = str(random.randint(100000, 999999))
    questions = []

    try:
        if fn_args.get("context"):
            p_text = f"Matn: {fn_args['context']}. Mavzu: {fn_args['title']}. 5 ta JSON test yarat."
        else:
            p_text = f"Mavzu: {fn_args['title']}. 5 ta JSON test yarat."

        gen_res = await generate_content_with_rotation(
            model="gemini-3.5-flash",
            contents=[{"role": "user", "parts": [{"text": p_text}]}],
            config={
                "systemInstruction": (
                    'Faqat JSON formatda array qaytar:\n'
                    '[{ "question": "savol", "options": ["A","B","C","D"], "correctAnswer": "To\'g\'ri javob matni" }]. '
                    "Boshqa text qo'shma."
                ),
                "temperature": 0.7,
            },
        )
        txt = (gen_res.text or "[]").replace("```json", "").replace("```", "").strip()
        questions = json.loads(txt)
    except Exception:  # noqa: BLE001
        questions = []

    await db.collection("quiz_history").add({
        "teacherId": authed["uid"] if authed else "ADMIN",
        "pin": pin,
        "title": fn_args.get("title"),
        "context": fn_args.get("context", ""),
        "questions": questions,
        "createdAt": server_timestamp(),
        "updatedAt": server_timestamp(),
    })
    return f"\"{fn_args.get('title')}\" mavzusida PIN: {pin} va {len(questions)} ta savol bo'lgan quiz yaratildi."


async def _create_course(db, fn_args: dict, authed) -> str:
    doc_ref = await db.collection("courses").add({
        "title": fn_args.get("title"),
        "description": fn_args.get("description") or "Ushbu fan bo'yicha darslar va materiallar turkumi.",
        "category": fn_args.get("category") or "Dasturlash",
        "createdAt": server_timestamp(),
        "creatorId": authed["uid"] if authed else "ADMIN",
        "lessons": [],
        "quizzes": [],
    })
    return f"\"{fn_args.get('title')}\" nomli yangi kurs/fan muvaffaqiyatli yaratildi. Hujjat ID: {doc_ref[1].id}"


async def _add_system_user(db, fn_args: dict) -> str:
    gen_uid = "ai_" + str(random.randint(100000, 999999))
    await db.collection("users").document(gen_uid).set({
        "uid": gen_uid,
        "displayName": fn_args.get("displayName"),
        "email": fn_args.get("email"),
        "password": fn_args.get("password"),
        "role": fn_args.get("role") or "student",
        "createdAt": server_timestamp(),
    })
    role_upper = (fn_args.get("role") or "student").upper()
    return (
        "Yangi foydalanuvchi muvaffaqiyatli qo'shildi!\n"
        f"👤 Ismi: {fn_args.get('displayName')}\n"
        f"📧 Emaili: {fn_args.get('email')}\n"
        f"🔑 Paroli: {fn_args.get('password')}\n"
        f"🛡 Roli: {role_upper}"
    )


async def _create_system_notification(db, fn_args: dict) -> str:
    snap = await db.collection("users").get()
    sent_count = 0
    for d in snap:
        await db.collection("messages").add({
            "text": fn_args.get("text"),
            "senderId": "SYSTEM_ADMIN",
            "senderName": "Tizim ma'muriyati",
            "receiverId": d.id,
            "createdAt": server_timestamp(),
            "isRead": False,
        })
        sent_count += 1

    await db.collection("admin_notifications").add({
        "text": f"Tizimda e'lon tarqatildi: \"{fn_args.get('text')}\" ({sent_count} ta foydalanuvchiga)",
        "timestamp": server_timestamp(),
    })
    return f"Barcha {sent_count} ta foydalanuvchiga \"{fn_args.get('text')}\" mavzusidagi e'lon muvaffaqiyatli yuborildi."


async def _get_courses_list(db) -> str:
    snap = await db.collection("courses").get()
    lines = []
    for d in snap:
        c = d.to_dict()
        lines.append(f"- **{c.get('title')}** ({c.get('category', 'Boshqa')}): {c.get('description', 'Tavsif yoq')}")
    list_text = "\n".join(lines)
    return f"Platformadagi darslar/kurslar ro'yxati:\n{list_text or 'Hozircha fanlar kiritilmagan.'}"
