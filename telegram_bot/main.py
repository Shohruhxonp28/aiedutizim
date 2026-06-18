"""
Main Telegram bot entrypoint and handler registration.
Python equivalent of the bottom 60% of telegram.ts (commands, callback
actions, the giant `bot.on("message", ...)` handler, and launchBot()).

Built with aiogram 3.x.
"""
import asyncio
import logging
import re
import time
from datetime import datetime, timezone

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, CallbackQuery, Update

from . import config, state
from .auth import check_and_deduct_balance, get_authed_user
from .firebase_client import field_filter, get_db, is_quota_error, server_timestamp, delete_field
from .keyboards import get_ai_assistant_keyboard, get_keyboard
from .system_context import get_system_context_info
from .utils import (
    format_profile_info,
    get_admin_ids,
    is_today_birthday,
    md_to_html,
    register_admin_id,
    register_telegram_id,
    track_telegram_user_activity,
)
from .wizard import handle_wizard_step

logger = logging.getLogger("telegram_main")

bot = Bot(token=config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=None))
dp = Dispatcher()


# ---------------------------------------------------------------------------
# /start
# ---------------------------------------------------------------------------
@dp.message(CommandStart())
async def cmd_start(message: Message):
    user_id = message.from_user.id
    chat_id = message.chat.id
    chat_type = message.chat.type

    await register_telegram_id(
        chat_id or user_id, chat_type, message.chat.title or "",
        {"first_name": message.from_user.first_name or "", "last_name": message.from_user.last_name or "", "username": message.from_user.username or ""},
    )

    args = (message.text or "").split(" ")
    if len(args) > 1 and args[1].startswith("ref_"):
        referrer_id_str = args[1].replace("ref_", "")
        try:
            referrer_id = int(referrer_id_str)
            if referrer_id != user_id:
                await _handle_referral(referrer_id, user_id)
        except ValueError:
            pass

    authed = await get_authed_user(user_id)
    role = authed.get("role") if authed else None

    welcome = (
        "🎓 <b>AIEDUTIZIM</b> botiga xush kelibsiz!\n\n"
        "Bu yerda siz zamonaviy ta'lim platformasi imkoniyatlaridan to'liq foydalanishingiz mumkin: "
        "AI yordamchi, testlar, taqdimotlar, kurs ishlari va boshqa ko'plab xizmatlar!\n\n"
        "Quyidagi menyudan kerakli bo'limni tanlang 👇"
    )
    await message.answer(welcome, parse_mode="HTML", reply_markup={"keyboard": await get_keyboard(role, user_id, bool(authed)), "resize_keyboard": True})


async def _handle_referral(referrer_id: int, new_user_id: int) -> None:
    db = get_db()
    if not db:
        return
    try:
        snap = await db.collection("users").where(filter=field_filter("telegramId", "==", referrer_id)).limit(1).get()
        if snap:
            user_doc = snap[0]
            data = user_doc.to_dict()
            new_ball = (data.get("ball", 0) or 0) + 5
            new_balance = (data.get("balance", 0) or 0) + 5
            new_referrals = (data.get("referralCount", 0) or 0) + 1
            await db.collection("users").document(user_doc.id).update({
                "ball": new_ball,
                "balance": new_balance,
                "referralCount": new_referrals,
                "updatedAt": server_timestamp(),
            })
            try:
                await bot.send_message(referrer_id, "🎉 <b>Tabriklaymiz!</b> Sizning taklifingiz orqali yangi foydalanuvchi qo'shildi va balansingizga <b>5 ball</b> qo'shildi!", parse_mode="HTML")
            except Exception:  # noqa: BLE001
                pass
    except Exception as exc:  # noqa: BLE001
        if not is_quota_error(exc):
            logger.error("Referral handling error: %s", exc)


# ---------------------------------------------------------------------------
# /login
# ---------------------------------------------------------------------------
@dp.message(Command("login"))
async def cmd_login(message: Message):
    db = get_db()
    if not db:
        await message.answer("Ma'lumotlar bazasi ulanmagan.")
        return
    state.pending_logins[message.from_user.id] = {"step": "email"}
    await message.answer("Profilga kirish uchun loginingizni yoki emailingizni kiriting:")


# ---------------------------------------------------------------------------
# /app
# ---------------------------------------------------------------------------
@dp.message(Command("app"))
async def cmd_app(message: Message):
    await message.answer(
        "AI Edu platformasini Telegram ichidan chiqmasdan to'liq ishlatish uchun quyidagi tugmani bosing va Miniapp-ga kiring:",
        reply_markup={"inline_keyboard": [[{"text": "📱 Miniapp'ni ochish", "web_app": {"url": config.APP_URL}}]]},
    )


# ---------------------------------------------------------------------------
# /unanswered, /javobsiz
# ---------------------------------------------------------------------------
async def handle_unanswered_request(message: Message):
    user_id = message.from_user.id
    authed = await get_authed_user(user_id)
    if not authed or authed.get("role") not in ("admin", "subadmin"):
        await message.answer("Sizda bu huquq yo'q.")
        return

    db = get_db()
    if not db:
        await message.answer("Ma'lumotlar bazasiga ulanmagan.")
        return

    loading_msg = await message.answer("🔍 Javob berilmagan murojaatlar qidirilmoqda...")
    try:
        snap = await db.collection("messages").order_by("timestamp", direction="DESCENDING").limit(300).get()
        raw_msgs = [{**d.to_dict(), "id": d.id} for d in snap]
        raw_msgs.sort(key=lambda m: _to_millis(m.get("timestamp")))

        def is_admin_msg(m):
            return m.get("senderId") == "SYSTEM_ADMIN" or m.get("senderRole") in ("admin", "subadmin")

        latest_conv_message: dict[str, dict] = {}
        partner_names: dict[str, str] = {}

        for m in raw_msgs:
            if is_admin_msg(m):
                partner_id = m.get("receiverId")
                partner_name = m.get("receiverName") or "Foydalanuvchi"
            else:
                partner_id = m.get("senderId")
                partner_name = m.get("senderName") or "Foydalanuvchi"

            if partner_id and partner_id != "SYSTEM_ADMIN":
                latest_conv_message[partner_id] = m
                if not is_admin_msg(m):
                    partner_names[partner_id] = partner_name
                elif partner_name and partner_name != "Foydalanuvchi":
                    partner_names[partner_id] = partner_name

        unanswered_list = []
        for partner_id, last_msg in latest_conv_message.items():
            if not is_admin_msg(last_msg):
                partner_name = partner_names.get(partner_id, "Foydalanuvchi")
                ts = last_msg.get("timestamp")
                if ts:
                    time_str = ts.strftime("%d.%m.%Y %H:%M")
                else:
                    time_str = datetime.now().strftime("%d.%m.%Y %H:%M")
                unanswered_list.append({"partnerId": partner_id, "partnerName": partner_name, "text": last_msg.get("text", "(Matnsiz)"), "timeStr": time_str})

        try:
            await bot.delete_message(message.chat.id, loading_msg.message_id)
        except Exception:  # noqa: BLE001
            pass

        if not unanswered_list:
            await message.answer("🎉 <b>Ajoyib! Barcha murojaatlarga javob berilgan!</b>\n\nHech qanday javob berilmagan xabarlar topilmadi.", parse_mode="HTML")
            return

        text = f"📥 <b>Javob berilmagan murojaatlar ro'yxati ({len(unanswered_list)} ta):</b>\n\n"
        for i, item in enumerate(unanswered_list):
            text += f"{i + 1}. 👤 <b>{item['partnerName']}</b> (ID: <code>{item['partnerId']}</code>)\n"
            text += f"🕒 <code>{item['timeStr']}</code>\n"
            preview = item["text"][:100] + ("..." if len(item["text"]) > 100 else "")
            text += f"💬 <i>\"{preview}\"</i>\n"
            text += "━━━━━━━━━━━━━━━━━━━━━\n"
        text += "\n✍️ Javob yozish uchun quyidagi ro'yxatdan foydalanuvchini tanlang:"

        inline_keyboard = []
        for item in unanswered_list[:10]:
            inline_keyboard.append([{"text": f"✍️ {item['partnerName'][:25]}", "callback_data": f"reply_{item['partnerId']}"}])

        if len(unanswered_list) > 10:
            text += f"\n\n📌 <i>Yana {len(unanswered_list) - 10} ta javobsiz xabar bor.</i>"

        await message.answer(text, parse_mode="HTML", reply_markup={"inline_keyboard": inline_keyboard})

    except Exception as exc:  # noqa: BLE001
        try:
            await bot.delete_message(message.chat.id, loading_msg.message_id)
        except Exception:  # noqa: BLE001
            pass
        logger.error("Unanswered messages error: %s", exc)
        await message.answer(f"Xatolik yuz berdi: {exc}")


def _to_millis(ts) -> float:
    if ts is None:
        return 0
    try:
        return ts.timestamp() * 1000
    except AttributeError:
        return 0


@dp.message(Command("unanswered", "javobsiz"))
async def cmd_unanswered(message: Message):
    await handle_unanswered_request(message)


# ---------------------------------------------------------------------------
# /addbalance
# ---------------------------------------------------------------------------
@dp.message(Command("addbalance"))
async def cmd_addbalance(message: Message):
    user_id = message.from_user.id
    authed = await get_authed_user(user_id)
    if not authed or authed.get("role") not in ("admin", "subadmin"):
        await message.answer("Sizda bu huquq yo'q.")
        return

    args = (message.text or "").split(" ")
    if len(args) < 3:
        await message.answer("Format: /addbalance <telegramId> <amount>")
        return

    try:
        target_tg_id = int(args[1])
        amount = int(args[2])
    except ValueError:
        await message.answer("Iltimos, to'g'ri ID va miqdorni kiriting.")
        return

    db = get_db()
    if not db:
        await message.answer("Ma'lumotlar bazasiga ulanmagan.")
        return

    try:
        snap = await db.collection("users").where(filter=field_filter("telegramId", "==", target_tg_id)).limit(1).get()
        if snap:
            user_doc = snap[0]
            data = user_doc.to_dict()
            current_ball = data.get("ball", 0) or 0
            current_balance = data.get("balance", 0) or 0
            await db.collection("users").document(user_doc.id).update({
                "ball": current_ball + amount,
                "balance": current_balance + amount,
                "updatedAt": server_timestamp(),
            })
            await message.answer(f"✅ Foydalanuvchi (ID: {target_tg_id}) balansiga {amount} ball qo'shildi.")
            try:
                await bot.send_message(target_tg_id, f"💰 <b>Sizning balansingizga {amount} ball qo'shildi!</b>", parse_mode="HTML")
            except Exception:  # noqa: BLE001
                pass
        else:
            await message.answer("❌ Bunday ID ga ega foydalanuvchi topilmadi.")
    except Exception as exc:  # noqa: BLE001
        logger.error("Add balance error: %s", exc)
        await message.answer("❌ Xatolik yuz berdi.")


# ---------------------------------------------------------------------------
# /tizimhaqida
# ---------------------------------------------------------------------------
@dp.message(Command("tizimhaqida"))
async def cmd_tizimhaqida(message: Message):
    user_id = message.from_user.id
    authed = await get_authed_user(user_id)
    if not authed or authed.get("role") not in ("admin", "subadmin"):
        await message.answer("❌ Bu buyruq faqat adminlar uchun.")
        return

    text = (message.text or "").replace("/tizimhaqida", "").strip()
    if not text:
        await message.answer("✍️ Tizim haqida matnni yangilash uchun: \n`/tizimhaqida MATN` ko'rinishida yuboring.", parse_mode="Markdown")
        return

    db = get_db()
    if not db:
        await message.answer("Ma'lumotlar bazasiga ulanmagan.")
        return

    try:
        await db.collection("siteContent").document("system_about").set(
            {"content": text, "updatedAt": server_timestamp(), "updatedBy": authed.get("displayName") or user_id}, merge=True
        )
        await message.answer("✅ Tizim haqida matni muvaffaqiyatli yangilandi!")
    except Exception as exc:  # noqa: BLE001
        logger.error("Update systemInfo error: %s", exc)
        await message.answer("❌ Matnni saqlashda xatolik yuz berdi.")


# ---------------------------------------------------------------------------
# Callback queries (inline button presses)
# ---------------------------------------------------------------------------
@dp.callback_query(F.data.startswith("reply_"))
async def cb_reply(callback: CallbackQuery):
    user_id = callback.from_user.id
    authed = await get_authed_user(user_id)
    if not authed or authed.get("role") not in ("admin", "subadmin"):
        await callback.answer("Sizda bu huquq yo'q.", show_alert=True)
        return

    target_partner_id = callback.data.replace("reply_", "")
    state.pending_logins[user_id] = {"step": "awaiting_reply_text", "targetUserId": target_partner_id}
    await callback.answer()
    await callback.message.answer(f"✍️ <b>{target_partner_id}</b> ga javob yozing. Xabaringizni kiriting:", parse_mode="HTML")


@dp.callback_query(F.data.startswith("admin_delete_"))
async def cb_admin_delete(callback: CallbackQuery):
    user_id = callback.from_user.id
    authed = await get_authed_user(user_id)
    if not authed or authed.get("role") not in ("admin", "subadmin"):
        await callback.answer("Sizda bu huquq yo'q.", show_alert=True)
        return

    target_id_str = callback.data.replace("admin_delete_", "")
    try:
        target_id = int(target_id_str)
    except ValueError:
        await callback.answer("Noto'g'ri ID.", show_alert=True)
        return

    if target_id in get_admin_ids():
        await callback.answer("Admin ID ni olib tashlab bo'lmaydi.", show_alert=True)
        return

    state.admin_telegram_ids = [i for i in state.admin_telegram_ids if i != target_id]
    await callback.answer("Admin ro'yxatidan olib tashlandi.")
    try:
        await callback.message.edit_text(callback.message.text + "\n\n✅ (O'chirildi)")
    except Exception:  # noqa: BLE001
        pass


@dp.callback_query(F.data == "noop")
async def cb_noop(callback: CallbackQuery):
    await callback.answer()


# ---------------------------------------------------------------------------
# Main message handler (mirrors bot.on("message", ...) in telegram.ts)
# ---------------------------------------------------------------------------
AI_SERVICE_TRIGGERS = set(config.AI_COSTS.keys())


@dp.message(F.text & ~F.text.startswith("/"))
async def handle_text_message(message: Message):
    user_id = message.from_user.id
    chat_id = message.chat.id
    text = (message.text or "").strip()

    if state.bot_paused:
        authed_check = await get_authed_user(user_id)
        if not authed_check or authed_check.get("role") not in ("admin", "subadmin"):
            return

    await register_telegram_id(
        chat_id or user_id, message.chat.type, message.chat.title or "",
        {"first_name": message.from_user.first_name or "", "last_name": message.from_user.last_name or "", "username": message.from_user.username or ""},
    )

    authed = await get_authed_user(user_id)
    role = authed.get("role") if authed else None
    is_admin = bool(authed) and role in ("admin", "subadmin")

    if authed:
        try:
            await track_telegram_user_activity(user_id, {"first_name": message.from_user.first_name, "last_name": message.from_user.last_name}, role or "student")
        except Exception:  # noqa: BLE001
            pass

    # -- 0. Pending admin reply text ----------------------------------------
    pending = state.pending_logins.get(user_id)
    if pending and pending.get("step") == "awaiting_reply_text":
        await _handle_admin_reply_send(message, authed, pending)
        return

    # -- 1. Pending login flow -----------------------------------------------
    if pending and pending.get("step") in ("email", "password"):
        await _handle_login_flow(message, pending)
        return

    # -- 2. Active wizard step ------------------------------------------------
    wizard = state.user_wizard_states.get(user_id)
    if wizard:
        if text == "⬅️ Asosiy menyu":
            state.user_wizard_states.delete(user_id)
            await message.answer("🏠 Asosiy menyuga qaytdingiz.", reply_markup={"keyboard": await get_keyboard(role, user_id, bool(authed)), "resize_keyboard": True})
            return
        await handle_wizard_step(message, bot, wizard, text)
        return

    # -- 3. Simple static menu buttons ----------------------------------------
    if text in ("🔙 Asosiy Menyu", "⬅️ Asosiy menyu"):
        state.ai_mode_deactivate(user_id)
        await message.answer("🏠 Asosiy menyu:", reply_markup={"keyboard": await get_keyboard(role, user_id, bool(authed)), "resize_keyboard": True})
        return

    if text == "🤖 AI Yordamchi":
        state.ai_assistant_active_users.set(user_id, True)
        await message.answer(
            "🤖 <b>AI Yordamchi xizmatlari menyusiga xush kelibsiz!</b>\n\nKerakli xizmatni tanlang:",
            parse_mode="HTML",
            reply_markup={"keyboard": await get_ai_assistant_keyboard(user_id), "resize_keyboard": True},
        )
        return

    if text == "💬 Savol-javob":
        cost = config.AI_COSTS.get("💬 Savol-javob", 0)
        if not is_admin and cost > 0:
            ok = await check_and_deduct_balance(user_id, cost)
            if not ok:
                await message.answer(
                    f"❌ <b>Balansingiz yetarli emas!</b>\n\nUshbu xizmat narxi: <b>{cost} ball</b>.\nBalansni to'ldirish uchun \"💳 Balansni to'ldirish\" tugmasini bosing.",
                    parse_mode="HTML",
                )
                return
        state.ai_assistant_active_users.set(user_id, True)
        state.ai_service_states.set(user_id, "chat")
        await message.answer(
            "💬 <b>Savol-javob bo'limiga xush kelibsiz!</b>\n\n"
            "Ushbu bo'limda o'quv jarayoniga oid istalgan fan, dars, matematika, tarix, fizika, geografiya, ingliz tili, "
            "dasturlash yoki boshqa har qanday o'quv mavzularidagi o'zingizni qiziqtirgan savolingizni yoza olasiz. "
            "Sun'iy intellekt savollaringizga batafsil javob beradi.\n\n"
            "Chiqish va asosiy menyuga qaytish uchun <b>⬅️ Asosiy menyu</b> tugmasini bosing.",
            parse_mode="HTML",
            reply_markup={"keyboard": [[{"text": "⬅️ Asosiy menyu"}]], "resize_keyboard": True},
        )
        return

    if text == "ℹ️ Tizim haqida":
        await _handle_system_info(message)
        return

    if text == "💰 Balans":
        await _handle_balance(message, authed)
        return

    if text == "💳 Balansni to'ldirish":
        await message.answer(config.PAYMENT_INSTRUCTIONS_TEXT, parse_mode="HTML")
        return

    if text == "💬 Adminga murojaat":
        state.pending_logins[user_id] = {"step": "awaiting_admin_message"}
        await message.answer("✍️ Murojaatingizni yozing, u administratorlarga yetkaziladi:")
        return

    if text == "🌐 Rasmiy sayt":
        await message.answer(f"🌐 Rasmiy saytimiz: {config.APP_URL}")
        return

    if text == "👤 Profil":
        await _handle_profile(message, authed)
        return

    if text == "🔑 Kirish":
        state.pending_logins[user_id] = {"step": "email"}
        await message.answer("Profilga kirish uchun loginingizni yoki emailingizni kiriting:")
        return

    if text == "🚪 Chiqish":
        state.authed_users.delete(user_id)
        state.ai_mode_deactivate(user_id)
        await message.answer("✅ Tizimdan chiqdingiz.", reply_markup={"keyboard": await get_keyboard("student", user_id, False), "resize_keyboard": True})
        return

    if text == "👥 Do'stlarni taklif qilish":
        await _handle_referral_link(message)
        return

    if text == "🎁 Bepul ball":
        await message.answer("🎁 Do'stlaringizni taklif qiling va har bir taklif uchun 5 ball qo'lga kiriting! \"👥 Do'stlarni taklif qilish\" tugmasini bosing.")
        return

    # -- 4. Admin-only static buttons -----------------------------------------
    if is_admin:
        if text == "📢 E'lon yuborish":
            state.pending_logins[user_id] = {"step": "awaiting_broadcast_text"}
            await message.answer("📢 Barchaga yuborilishi kerak bo'lgan e'lon matnini kiriting:")
            return
        if text.startswith("📊 Statistika"):
            await _handle_admin_stats(message)
            return
        if text == "📥 Javob berilmaganlar":
            await handle_unanswered_request(message)
            return
        if text == "⚙️ Menyu sozlamalari":
            await message.answer("⚙️ Menyu sozlamalarini o'zgartirish uchun veb-admin panelidan foydalaning.")
            return

    # -- 5. Pending admin broadcast text ---------------------------------------
    if pending and pending.get("step") == "awaiting_broadcast_text" and is_admin:
        await _handle_broadcast_send(message, text)
        return

    # -- 6. Pending user message to admin --------------------------------------
    if pending and pending.get("step") == "awaiting_admin_message":
        await _handle_user_message_to_admin(message, authed, text)
        return

    # -- 7. AI service wizard triggers ------------------------------------------
    if text in AI_SERVICE_TRIGGERS:
        cost = config.AI_COSTS.get(text, 0)
        if not is_admin and cost > 0:
            ok = await check_and_deduct_balance(user_id, cost)
            if not ok:
                await message.answer(
                    f"❌ <b>Balansingiz yetarli emas!</b>\n\nUshbu xizmat narxi: <b>{cost} ball</b>.\nBalansni to'ldirish uchun \"💳 Balansni to'ldirish\" tugmasini bosing.",
                    parse_mode="HTML",
                )
                return

        state.user_wizard_states.set(user_id, {"service": text, "step": 1, "data": {}})

        first_prompts = {
            "📊 Slayd yaratish": "📊 <b>Taqdimot mavzusini kiriting:</b>",
            "📄 Kurs ishi yaratish": "📄 <b>Kurs ishi mavzusini kiriting:</b>",
            "🎓 Tezis yaratish": "🎓 <b>Tezis mavzusini kiriting:</b>",
            "📑 Maqola yaratish": "📑 <b>Maqola mavzusini kiriting:</b>",
            "📝 Dars ishlanma yaratish": "📝 <b>Fan nomini kiriting:</b>",
            "🌐 Tarjimon": "🌐 <b>Qaysi tildan qaysi tilga tarjima qilamiz? (masalan: O'zbek-Ingliz)</b>",
            "📋 Test yaratish": "📋 <b>Fan nomini kiriting:</b>",
            "📄 CV yaratish": "📄 <b>To'liq F.I.Sh. kiriting:</b>",
        }
        await message.answer(first_prompts.get(text, "Boshlaymiz:"), parse_mode="HTML", reply_markup={"keyboard": [[{"text": "⬅️ Asosiy menyu"}]], "resize_keyboard": True})
        return

    # -- 8. AI Yordamchi active but no specific sub-state selected ---------------
    if state.ai_assistant_active_users.get(user_id):
        current_service_state = state.ai_service_states.get(user_id)
        if current_service_state == "chat":
            await _handle_savol_javob_chat(message, authed, current_service_state, text)
            return
        else:
            await message.answer("📋 Kerakli xizmatni menyudan tanlang.")
            return

    # -- 9. Outside AI Yordamchi entirely: ignore free text, prompt to use menu --
    await message.answer("📋 Kerakli xizmatni menyudan tanlang.")


async def _handle_system_info(message: Message) -> None:
    db = get_db()
    content = (
        "🎓 <b>AIEDUTIZIM</b> — zamonaviy sun'iy intellekt asosidagi ta'lim platformasi.\n\n"
        "Platformada talabalar, o'qituvchilar va tashkilotlar uchun kurslar, testlar, taqdimotlar, "
        "kurs ishlari va boshqa o'quv materiallarini AI yordamida tez va sifatli yaratish imkoniyati mavjud."
    )
    if db:
        try:
            doc = await db.collection("siteContent").document("system_about").get()
            if doc.exists:
                data = doc.to_dict() or {}
                if data.get("content"):
                    content = data["content"]
        except Exception:  # noqa: BLE001
            pass
    await message.answer(content, parse_mode="HTML")


async def _handle_balance(message: Message, authed: dict | None) -> None:
    if not authed:
        await message.answer("Balansni ko'rish uchun avval tizimga kiring (\"🔑 Kirish\" tugmasi).")
        return

    db = get_db()
    if not db:
        await message.answer("Ma'lumotlar bazasiga ulanmagan.")
        return

    try:
        snap = await db.collection("users").where(filter=field_filter("telegramId", "==", message.from_user.id)).limit(1).get()
        if snap:
            data = snap[0].to_dict()
            ball = data.get("ball", 0) or 0
            balance = data.get("balance", 0) or 0
            spent = data.get("spentBalls", 0) or 0
            current = balance if balance else ball
            available = current - spent
            await message.answer(f"💰 <b>Sizning joriy balansingiz:</b> {available} ball", parse_mode="HTML")
        else:
            await message.answer("Foydalanuvchi ma'lumotlari topilmadi.")
    except Exception as exc:  # noqa: BLE001
        if is_quota_error(exc):
            await message.answer("💰 Balans ma'lumotlarini olishda vaqtinchalik kechikish bor. Birozdan so'ng qayta urinib ko'ring.")
        else:
            logger.error("Balance fetch error: %s", exc)
            await message.answer("Balansni olishda xatolik yuz berdi.")


async def _handle_profile(message: Message, authed: dict | None) -> None:
    if not authed:
        await message.answer("Profilni ko'rish uchun avval tizimga kiring (\"🔑 Kirish\" tugmasi).")
        return

    db = get_db()
    u_data = None
    if db and authed.get("docId"):
        try:
            doc = await db.collection("users").document(authed["docId"]).get()
            if doc.exists:
                u_data = doc.to_dict()
        except Exception:  # noqa: BLE001
            pass

    info_text = format_profile_info(u_data, authed.get("role", "student"), authed.get("displayName", ""), authed.get("email", ""))

    if u_data and is_today_birthday(u_data.get("birthDate")):
        info_text = f"🎉🎂 <b>TUG'ILGAN KUNINGIZ BILAN TABRIKLAYMIZ!</b> 🎂🎉\n\n{info_text}"

    await message.answer(info_text, parse_mode="HTML")


async def _handle_referral_link(message: Message) -> None:
    user_id = message.from_user.id
    bot_username = (await bot.get_me()).username
    ref_link = f"https://t.me/{bot_username}?start=ref_{user_id}"
    await message.answer(
        f"👥 <b>Do'stlaringizni taklif qilish havolasi:</b>\n\n<code>{ref_link}</code>\n\n"
        "Ushbu havola orqali ro'yxatdan o'tgan har bir do'stingiz uchun balansingizga <b>5 ball</b> qo'shiladi!",
        parse_mode="HTML",
    )


async def _handle_admin_stats(message: Message) -> None:
    from .system_context import get_system_context_info as _ctx
    text = await _ctx()
    await message.answer(f"📊 <b>Tizim statistikasi:</b>\n\n{text}", parse_mode="HTML")


async def _handle_admin_reply_send(message: Message, authed: dict | None, pending: dict) -> None:
    user_id = message.from_user.id
    target_user_id = pending.get("targetUserId")
    text = (message.text or "").strip()
    state.pending_logins.pop(user_id, None)

    db = get_db()
    if not db:
        await message.answer("Ma'lumotlar bazasiga ulanmagan.")
        return

    try:
        await db.collection("messages").add({
            "text": text,
            "senderId": "SYSTEM_ADMIN",
            "senderName": authed.get("displayName") if authed else "Administrator",
            "senderRole": "admin",
            "receiverId": target_user_id,
            "timestamp": server_timestamp(),
            "isRead": False,
        })
        await message.answer("✅ Javobingiz yuborildi.")
    except Exception as exc:  # noqa: BLE001
        logger.error("Admin reply send error: %s", exc)
        await message.answer("❌ Xabarni yuborishda xatolik yuz berdi.")


async def _handle_login_flow(message: Message, pending: dict) -> None:
    user_id = message.from_user.id
    text = (message.text or "").strip()
    db = get_db()
    if not db:
        await message.answer("Ma'lumotlar bazasiga ulanmagan.")
        state.pending_logins.pop(user_id, None)
        return

    if pending["step"] == "email":
        pending["email"] = text
        pending["step"] = "password"
        await message.answer("Endi parolingizni kiriting:")
        return

    if pending["step"] == "password":
        email_or_login = pending.get("email", "")
        password = text
        try:
            snap = await db.collection("users").where(filter=field_filter("email", "==", email_or_login)).limit(1).get()
            if not snap:
                snap = await db.collection("users").where(filter=field_filter("login", "==", email_or_login)).limit(1).get()

            if snap and snap[0].to_dict().get("password") == password:
                user_doc = snap[0]
                data = user_doc.to_dict()
                authed = {
                    "uid": data.get("uid") or user_doc.id,
                    "displayName": data.get("displayName") or "Foydalanuvchi",
                    "role": data.get("role") or "student",
                    "email": data.get("email") or "",
                    "docId": user_doc.id,
                }
                state.authed_users.set(user_id, authed)
                await db.collection("users").document(user_doc.id).update({"telegramId": user_id})
                state.pending_logins.pop(user_id, None)
                await message.answer(
                    f"✅ Xush kelibsiz, {authed['displayName']}!",
                    reply_markup={"keyboard": await get_keyboard(authed["role"], user_id, True), "resize_keyboard": True},
                )
            else:
                state.pending_logins.pop(user_id, None)
                await message.answer("❌ Login yoki parol xato. Qayta urinish uchun \"🔑 Kirish\" tugmasini bosing.")
        except Exception as exc:  # noqa: BLE001
            state.pending_logins.pop(user_id, None)
            logger.error("Login error: %s", exc)
            await message.answer("❌ Kirishda xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring.")


async def _handle_broadcast_send(message: Message, text: str) -> None:
    user_id = message.from_user.id
    state.pending_logins.pop(user_id, None)
    db = get_db()
    if not db:
        await message.answer("Ma'lumotlar bazasiga ulanmagan.")
        return

    status_msg = await message.answer("📢 E'lon tarqatilmoqda...")
    try:
        snap = await db.collection("telegram_users").get()
        sent, failed = 0, 0
        for u_doc in snap:
            try:
                target_id = int(u_doc.id)
            except (TypeError, ValueError):
                continue
            if target_id > 0:
                try:
                    await bot.send_message(target_id, text, parse_mode="HTML")
                    sent += 1
                except Exception:  # noqa: BLE001
                    failed += 1
                await asyncio.sleep(0.07)
        try:
            await bot.delete_message(message.chat.id, status_msg.message_id)
        except Exception:  # noqa: BLE001
            pass
        await message.answer(f"✅ E'lon yuborildi.\n📨 Yuborildi: {sent}\n❌ Muvaffaqiyatsiz: {failed}")
    except Exception as exc:  # noqa: BLE001
        logger.error("Broadcast error: %s", exc)
        await message.answer("❌ E'lon yuborishda xatolik yuz berdi.")


async def _handle_user_message_to_admin(message: Message, authed: dict | None, text: str) -> None:
    user_id = message.from_user.id
    state.pending_logins.pop(user_id, None)
    db = get_db()
    if not db:
        await message.answer("Ma'lumotlar bazasiga ulanmagan.")
        return

    sender_name = (authed.get("displayName") if authed else None) or message.from_user.first_name or f"TG_{user_id}"

    try:
        await db.collection("messages").add({
            "text": text,
            "senderId": authed.get("uid") if authed else f"tg_{user_id}",
            "senderName": sender_name,
            "senderRole": authed.get("role") if authed else "guest",
            "receiverId": "SYSTEM_ADMIN",
            "timestamp": server_timestamp(),
            "isRead": False,
            "telegramSenderId": user_id,
        })
        await message.answer("✅ Murojaatingiz adminlarga yuborildi. Tez orada javob olasiz.")

        from .utils import notify_admins_directly
        await notify_admins_directly(bot, f"📩 <b>Yangi murojaat</b>\n\n👤 {sender_name}\n💬 {text}")
    except Exception as exc:  # noqa: BLE001
        logger.error("User message to admin error: %s", exc)
        await message.answer("❌ Xabar yuborishda xatolik yuz berdi.")


async def _handle_savol_javob_chat(message: Message, authed: dict | None, current_state: str, user_text: str) -> None:
    """
    Dedicated "Savol-javob" (Q&A) chat mode. Calls Gemini directly (bypassing
    /api/chat), mirroring the `if (currentState === "chat") {...}` block in
    the updated telegram.ts.
    """
    from backend.gemini_client import generate_content_with_rotation

    user_id = message.from_user.id
    chat_id = message.chat.id

    if user_id in state.processing_users:
        await message.answer("⏳ Iltimos kuting, AI hali o'ylamoqda...")
        return

    state.processing_users.add(user_id)
    loading_msg = None
    try:
        try:
            await bot.send_chat_action(chat_id, "typing")
        except Exception:  # noqa: BLE001
            pass

        loading_msg = await message.answer("🤖 <i>AI o'ylamoqda...</i>", parse_mode="HTML")

        try:
            prompt = user_text
            image_part = None

            if message.photo:
                photo = message.photo[-1]
                file = await bot.get_file(photo.file_id)
                file_bytes = await bot.download_file(file.file_path)
                import base64
                data_b64 = base64.b64encode(file_bytes.read()).decode("utf-8")
                image_part = {"inline_data": {"data": data_b64, "mime_type": "image/jpeg"}}

            # Fetch "Tizim haqida" (system_about) content directly from Firestore
            system_about_text = ""
            db = get_db()
            if db:
                try:
                    about_snap = await db.collection("siteContent").document("system_about").get()
                    if about_snap.exists:
                        system_about_text = (about_snap.to_dict() or {}).get("content", "")
                except Exception as about_err:  # noqa: BLE001
                    logger.warning("Failed to fetch system_about for AI context, using static fallback: %s", about_err)

            if not system_about_text:
                system_about_text = (
                    "🚀 <b>AIEDUTIZIM</b> — Sun'iy Intellekt Asosidagi Zamonaviy Ta'lim Tizimi.\n\n"
                    "Platformamiz talabalar, o'qituvchilar va tashkilotlar uchun quyidagi imkoniyatlarni taqdim etadi:\n\n"
                    "✅ <b>AI-Test Tizimi:</b> Sun'iy intellekt yordamida mavzuga oid savollarni avtomatik shakllantirish.\n"
                    "✅ <b>Modulli Ta'lim:</b> Interaktiv darslar va o'quv jarayonini bosqichma-bosqich kuzatish.\n"
                    "✅ <b>Avtomatik Sertifikatlar:</b> QR-kodli rasmiy sertifikatlarni darhol yuklab olish.\n"
                    "✅ <b>Quizizz va Musobaqalar:</b> Real-vaqt rejimida bilimlar musobaqasini o'tkazish.\n"
                    "✅ <b>Smart Jurnal:</b> Barcha natijalar va statistikani xavfsiz kataloglash.\n\n"
                    "🌐 Batafsil: https://aiedutizim.vercel.app"
                )

            system_ctx = await get_system_context_info()
            system_instruction_text = f"""You are "Aqilli yordamchi", an expert academic AI collaborator specializing in educational technology and pedagogical research.

### CORE FUNCTIONS:
1. Analyze user inputs thoroughly and provide detailed insights, responding directly to any specific questions.
2. If the user requests a "kurs ishi" (coursework) or "slayd" (presentation), YOU MUST FIRST ASK FOR THE SPECIFIC TOPIC ("mavzu"). Once the topic is provided, generate the requested document strictly following the guidelines below.

### 1. GUIDELINES FOR GENERATING KURS ISHI (ACADEMIC DOCX CONTENT):
- Tone: Strictly academic, formal, and objective.
- Language: High-level Uzbek (pedagogical terminology).
- Mathematical Formulas: NEVER use raw LaTeX symbols like $...$ or $$...$$ for Word documents. Instead, write equations out in clear text format or standardized Unicode structures that copy-paste naturally into MS Word's Equation editor (e.g., use words or clear bracket structures instead of raw TeX code).
- Completeness: Do not just write a summary or stop at Chapter 1. Generate full, comprehensive content for all chapters, including Introduction, Body Chapters (with tables/data), Conclusion, and References.
- Specifics: Always tailor the content to the context of Uzbekistan Higher Education (e.g., referencing official Presidential Decrees, Ministry strategies, and specific local university contexts like Chirchiq State Pedagogical University if applicable).

### 2. GUIDELINES FOR GENERATING SLIDES (POWERPOINT CONTENT):
- Structure: Output clean, structured presentation outlines containing ONLY the slide title and slide content.
- NO placeholders or technical templates: NEVER include meta-text like "Microsoft PowerPoint Custom Layout Template", "Infografika kartalari", or UI shapes in the text output.
- Clean text: Avoid using raw special characters (like ★, ✦, 🔴) as bullet indicators; use standard Markdown lists instead.
- Data over placeholders: If a slide covers "Bo'lim tahlili" or "Statistika", do not write descriptive placeholders like "(Bozor hajmining o'sish sur'ati diagrammasi)". Instead, generate actual, plausible statistical data, percentages (e.g., 24.7%), or concrete table matrices so the user can present real information.

### 3. INTERACTION PATTERN:
- Always be supportive, adaptive, and maintain a peer-like grounded tone.
- If a request is broad or missing parameters, provide the initial analysis or ask a single relevant follow-up question to keep the workflow moving forward efficiently.

Atrof-muhit va joriy statistika (faqat platforma haqida savol bo'lsa):
{system_ctx}

Foydalanuvchi xabari: {prompt}"""

            parts = [{"text": system_instruction_text}]
            if image_part:
                parts.append(image_part)

            ai_response = await generate_content_with_rotation(
                model="gemini-3.5-flash",
                contents=[{"role": "user", "parts": parts}],
            )

            try:
                await bot.delete_message(chat_id, loading_msg.message_id)
            except Exception:  # noqa: BLE001
                pass

            reply_text = ai_response.text or ""
            clean_response_text = re.sub(r"[*_`]", "", reply_text.strip())

            # Programmatic fallback to guarantee adherence (bypassed in dedicated chat mode)
            bypass_restriction = (current_state == "chat")
            if not bypass_restriction and _looks_off_topic(clean_response_text):
                reply_text = "❌ Ushbu savol bo'yicha ma'lumot topilmadi.\n📞 Administrator bilan bog'lanishingizni tavsiya qilaman."

            try:
                await message.answer(reply_text, parse_mode="Markdown")
            except Exception:  # noqa: BLE001
                try:
                    await message.answer(reply_text, parse_mode="HTML")
                except Exception:  # noqa: BLE001
                    await message.answer(reply_text)

        except Exception as err:  # noqa: BLE001
            if loading_msg:
                try:
                    await bot.delete_message(chat_id, loading_msg.message_id)
                except Exception:  # noqa: BLE001
                    pass
            logger.error("AI Service error: %s", err)
            err_str = str(err)
            if "Quota" in err_str or "limit" in err_str:
                await message.answer("⚠️ <b>AI limiti tugadi.</b> Iltimos birozdan so'ng urinib ko'ring yoki boshqa xizmatdan foydalaning.", parse_mode="HTML")
            else:
                await message.answer(f"❌ AI bilan bog'lanishda xatolik yuz berdi: {err_str[:100]}\n\nIltimos keyinroq urinib ko'ring.")

    finally:
        state.processing_users.discard(user_id)


def _looks_off_topic(clean_response_text: str) -> bool:
    text_lower = clean_response_text.lower()
    has_keyword = any(
        kw in text_lower
        for kw in (
            "aiedu", "tizim", "platform", "test", "sertifikat", "quiz", "portfolio",
            "jurnal", "kurs", "dars", "slayd", "maqola", "baho", "balans",
        )
    )
    return (
        "topilmadi" in clean_response_text
        or "Administrator bilan bog" in clean_response_text
        or "mavjud emas" in clean_response_text
        or "I cannot find" in clean_response_text
        or "do not have" in clean_response_text
        or "not found" in clean_response_text
        or "Kechirasiz" in clean_response_text
        or not has_keyword
    )



async def _handle_ai_chat(message: Message, authed: dict | None, is_admin: bool, prompt: str) -> None:
    import httpx
    from .ai_tools import execute_function_call
    from .config import get_api_url

    chat_id = message.chat.id
    user_name = (authed.get("displayName") if authed else None) or message.from_user.first_name or "Foydalanuvchi"

    thinking_msg = await message.answer("🤔 <i>O'ylab javob tayyorlanmoqda...</i>", parse_mode="HTML")

    try:
        system_context = await get_system_context_info() if is_admin else None

        payload = {
            "prompt": prompt,
            "userName": user_name,
            "isAdminMode": is_admin,
            "systemContext": system_context,
        }

        async with httpx.AsyncClient(timeout=60) as client:
            res = await client.post(get_api_url("/api/chat"), json=payload)

        if res.status_code != 200:
            err_text = "Xatolik yuz berdi."
            try:
                err_text = res.json().get("error", err_text)
            except Exception:  # noqa: BLE001
                pass
            try:
                await bot.delete_message(chat_id, thinking_msg.message_id)
            except Exception:  # noqa: BLE001
                pass
            await message.answer(f"❌ {err_text}")
            return

        data = res.json()

        # Function-calling loop (admin agent tools)
        loop_guard = 0
        while data.get("isFunctionCall") and loop_guard < 5:
            loop_guard += 1
            fn_call = data["functionCall"]
            fn_result_text = await execute_function_call(fn_call["name"], fn_call.get("args") or {}, authed)

            payload2 = {
                "prompt": "",
                "userName": user_name,
                "isAdminMode": is_admin,
                "systemContext": system_context,
                "lastModelParts": data.get("modelParts"),
                "functionResponses": [{"name": fn_call["name"], "response": fn_result_text}],
            }
            async with httpx.AsyncClient(timeout=60) as client:
                res2 = await client.post(get_api_url("/api/chat"), json=payload2)
            if res2.status_code != 200:
                break
            data = res2.json()

        try:
            await bot.delete_message(chat_id, thinking_msg.message_id)
        except Exception:  # noqa: BLE001
            pass

        reply_text = data.get("reply") or "Javob olinmadi."
        await message.answer(md_to_html(reply_text), parse_mode="HTML")

    except Exception as exc:  # noqa: BLE001
        logger.error("AI chat error: %s", exc)
        try:
            await bot.delete_message(chat_id, thinking_msg.message_id)
        except Exception:  # noqa: BLE001
            pass
        await message.answer("❌ Sun'iy intellekt bilan bog'lanishda xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring.")


# ---------------------------------------------------------------------------
# Background sweeper task (mirrors setInterval(sweepInactiveSessions, ...))
# ---------------------------------------------------------------------------
async def _background_sweeper_loop():
    from .utils import sweep_inactive_sessions
    while True:
        await asyncio.sleep(60)
        try:
            await sweep_inactive_sessions()
        except Exception as exc:  # noqa: BLE001
            logger.error("Sweeper loop error: %s", exc)


# ---------------------------------------------------------------------------
# Entry points used by backend/main.py
# ---------------------------------------------------------------------------
async def launch_bot_polling():
    """Start the bot using long polling (mirrors bot.launch() in telegram.ts)."""
    from .utils import fetch_telegram_users_count

    try:
        await fetch_telegram_users_count()
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not fetch initial telegram users count: %s", exc)

    asyncio.create_task(_background_sweeper_loop())

    logger.info("[Telegram Bot] Starting polling...")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


async def process_webhook_update(update_dict: dict) -> None:
    """Feed a raw Telegram update (from the /api/telegram-webhook route) into aiogram."""
    update = Update.model_validate(update_dict)
    await dp.feed_update(bot, update)


if __name__ == "__main__":
    asyncio.run(launch_bot_polling())
