"""
Configuration and constants for the AIEDUTIZIM Telegram bot.
Python equivalent of the top-of-file setup in telegram.ts.
"""
import os
import re
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

APP_URL = (os.environ.get("APP_URL") or "https://aiedutizim.vercel.app").rstrip("/")


def get_api_url(sub_path: str) -> str:
    """Internal API base URL (the FastAPI backend running alongside the bot)."""
    return f"http://127.0.0.1:3000{sub_path}"


def _sanitize_bot_token(raw: str) -> str:
    match = re.search(r"\d+:[A-Za-z0-9_-]+", raw)
    if match:
        return match.group(0)
    return raw.strip()


_RAW_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN") or "8602426313:AAEnX9khyPLZYFWrvvVRJqP5PRANqbD7i-I"
BOT_TOKEN = _sanitize_bot_token(_RAW_BOT_TOKEN)

# ---------------------------------------------------------------------------
# Local JSON state files (mirrors process.cwd()/*.json files in telegram.ts)
# ---------------------------------------------------------------------------
ADMIN_IDS_PATH = BASE_DIR / "admin_telegram_ids.json"
TG_USERS_LIST_PATH = BASE_DIR / "telegram_users_list.json"
TELEGRAM_LOCAL_CACHE_PATH = BASE_DIR / "telegram_local_cache.json"
TELEGRAM_AI_ACTIVE_PATH = BASE_DIR / "telegram_ai_active.json"
TELEGRAM_AI_SERVICE_STATES_PATH = BASE_DIR / "telegram_ai_service_states.json"
TELEGRAM_CUSTOM_MENUS_PATH = BASE_DIR / "telegram_custom_menus.json"
TELEGRAM_WIZARD_STATES_PATH = BASE_DIR / "telegram_wizard_states.json"
TELEGRAM_STATS_CACHE_PATH = BASE_DIR / "telegram_stats_cache.json"

# ---------------------------------------------------------------------------
# Hardcoded fallback admin (mirrors getAdminIds() hardcodedAdmins)
# ---------------------------------------------------------------------------
HARDCODED_ADMINS = [1834968503, 6689142246]

# ---------------------------------------------------------------------------
# AI service "costs" in balance points (AI_COSTS in telegram.ts)
# ---------------------------------------------------------------------------
AI_COSTS = {
    "📊 Slayd yaratish": 5,
    "📄 Kurs ishi yaratish": 10,
    "🎓 Tezis yaratish": 7,
    "📑 Maqola yaratish": 5,
    "📝 Dars ishlanma yaratish": 5,
    "🌐 Tarjimon": 2,
    "📋 Test yaratish": 3,
    "📄 CV yaratish": 5,
    "💬 Savol-javob": 1,
}

PAYMENT_INSTRUCTIONS_TEXT = (
    "💳 <b>Balansni to'ldirish yo'riqnomasi:</b>\n\n"
    "1. Saytga kiring: https://aiedutizim.vercel.uz\n"
    '2. "To\'ldirish" bo\'limini tanlang.\n'
    "3. Click yoki Payme orqali to'lovni amalga oshiring.\n\n"
    "Yoki quyidagi karta raqamiga o'tkazma qiling va adminga skrinshot yuboring:\n"
    "💳 <code>5614 6812 9015 3646</code>\n"
    "Ibodullayeva SH"
)

MENU_BUTTONS = [
    "ℹ️ Tizim haqida", "💰 Balans", "💳 Balansni to'ldirish",
    "💬 Adminga murojaat", "🌐 Rasmiy sayt",
    "🔙 Asosiy Menyu", "⬅️ Asosiy menyu", "🚪 Chiqish", "👤 Profil", "🔑 Kirish",
    "🤖 AI Yordamchi", "💬 Savol-javob",
]
