"""
Multi-step "wizard" conversation flows for AI services.
Python equivalent of handleWizardStep() in telegram.ts.
"""
import re

from . import state
from .document_generation import run_document_generation, run_test_generation, run_translation_generation
from .presentation_generation import run_presentation_generation


def _kb(rows: list[list[str]]) -> dict:
    return {"keyboard": [[{"text": t} for t in row] for row in rows], "resize_keyboard": True}


def _digits_only(text: str, default: str) -> str:
    cleaned = re.sub(r"[^0-9]", "", text)
    return cleaned or default


async def handle_wizard_step(message, bot, wizard: dict, input_text: str) -> None:
    user_id = message.from_user.id
    service = wizard["service"]
    step = wizard["step"]
    data = wizard["data"]
    chat_id = message.chat.id

    async def reply(text: str, keyboard=None):
        kwargs = {"parse_mode": "HTML"}
        if keyboard is not None:
            kwargs["reply_markup"] = keyboard
        await bot.send_message(chat_id, text, **kwargs)

    if service == "📊 Slayd yaratish":
        if step == 1:
            data["topic"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 2, "data": data})
            await reply("📊 <b>Slaydlar sonini kiriting:</b>\n<i>Masalan: 10, 15, 20</i>", _kb([["10", "15", "20"], ["⬅️ Asosiy menyu"]]))
        elif step == 2:
            data["slideCount"] = _digits_only(input_text, "10")
            state.user_wizard_states.set(user_id, {"service": service, "step": 3, "data": data})
            await reply("📊 <b>Dizayn turini tanlang:</b>", _kb([["Zamonaviy", "Minimalistik"], ["Akademik", "Korporativ"], ["⬅️ Asosiy menyu"]]))
        elif step == 3:
            data["designType"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 4, "data": data})
            await reply("📊 <b>Qo'shimcha talablarni kiriting:</b>\n<i>(yoki \"Yo'q\" deb yozing)</i>", _kb([["Yo'q"], ["⬅️ Asosiy menyu"]]))
        elif step == 4:
            data["requirements"] = input_text
            state.user_wizard_states.delete(user_id)
            await run_presentation_generation(message, bot, data)

    elif service == "📄 Kurs ishi yaratish":
        prompts = {
            1: ("topic", "📄 <b>Fan nomini kiriting:</b>"),
            2: ("subject", "📄 <b>OTM (Universitet) nomini kiriting:</b>"),
            3: ("university", "📄 <b>Fakultetni kiriting:</b>"),
            4: ("faculty", "📄 <b>Kafedrani kiriting:</b>"),
            5: ("department", "📄 <b>Yo'nalishni kiriting:</b>"),
            6: ("direction", "📄 <b>Talaba F.I.Sh. kiriting:</b>"),
            7: ("studentName", "📄 <b>Rahbar F.I.Sh. kiriting:</b>"),
            8: ("advisor", "📄 <b>Sahifalar sonini kiriting:</b>"),
        }
        if step in prompts:
            field, _ = prompts[step]
            data[field] = input_text
            next_step = step + 1
            state.user_wizard_states.set(user_id, {"service": service, "step": next_step, "data": data})
            if next_step in prompts:
                await reply(prompts[next_step][1])
            else:
                await reply(
                    "📄 <b>Sahifalar sonini kiriting:</b>",
                    _kb([["15", "20", "25"], ["30", "40", "50"], ["⬅️ Asosiy menyu"]]),
                )
        elif step == 9:
            data["pageCount"] = input_text
            state.user_wizard_states.delete(user_id)
            await run_document_generation(message, bot, "kurs_ishi", data)

    elif service == "🎓 Tezis yaratish":
        if step == 1:
            data["topic"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 2, "data": data})
            await reply("🎓 <b>Muallif F.I.Sh.:</b>")
        elif step == 2:
            data["author"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 3, "data": data})
            await reply("🎓 <b>OTM nomini kiriting:</b>")
        elif step == 3:
            data["university"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 4, "data": data})
            await reply("🎓 <b>Yo'nalishni kiriting:</b>")
        elif step == 4:
            data["direction"] = input_text
            state.user_wizard_states.delete(user_id)
            await run_document_generation(message, bot, "tezis", data)

    elif service == "📑 Maqola yaratish":
        if step == 1:
            data["topic"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 2, "data": data})
            await reply("📑 <b>Muallif F.I.Sh.:</b>")
        elif step == 2:
            data["author"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 3, "data": data})
            await reply("📑 <b>Tashkilot (ish yoki o'qish joyi):</b>")
        elif step == 3:
            data["org"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 4, "data": data})
            await reply("📑 <b>Maqola tili (O'zbek, Ingliz, Rus):</b>", _kb([["O'zbek", "Ingliz", "Rus"], ["⬅️ Asosiy menyu"]]))
        elif step == 4:
            data["language"] = input_text
            state.user_wizard_states.delete(user_id)
            await run_document_generation(message, bot, "maqola", data)

    elif service == "📝 Dars ishlanma yaratish":
        if step == 1:
            data["subject"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 2, "data": data})
            await reply("📝 <b>Mavzu:</b>")
        elif step == 2:
            data["topic"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 3, "data": data})
            await reply("📝 <b>Sinf yoki kurs:</b>")
        elif step == 3:
            data["classGroup"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 4, "data": data})
            await reply("📝 <b>Dars turi (Nazariy, Amaliy, Seminar):</b>", _kb([["Nazariy", "Amaliy"], ["Seminar"], ["⬅️ Asosiy menyu"]]))
        elif step == 4:
            data["lessonType"] = input_text
            state.user_wizard_states.delete(user_id)
            await run_document_generation(message, bot, "dars_ishlanma", data)

    elif service == "📋 Test yaratish":
        if step == 1:
            data["subject"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 2, "data": data})
            await reply("📋 <b>Mavzu:</b>")
        elif step == 2:
            data["topic"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 3, "data": data})
            await reply("📋 <b>Savollar soni:</b>", _kb([["5", "10", "20"], ["⬅️ Asosiy menyu"]]))
        elif step == 3:
            data["questionCount"] = _digits_only(input_text, "10")
            state.user_wizard_states.set(user_id, {"service": service, "step": 4, "data": data})
            await reply("📋 <b>Variantlar soni (masalan: 4):</b>", _kb([["2", "4"], ["⬅️ Asosiy menyu"]]))
        elif step == 4:
            data["optionsCount"] = _digits_only(input_text, "4")
            state.user_wizard_states.delete(user_id)
            await run_test_generation(message, bot, data)

    elif service == "🌐 Tarjimon":
        if step == 1:
            data["direction"] = input_text
            state.user_wizard_states.set(user_id, {"service": service, "step": 2, "data": data})
            await reply("🌐 <b>Tarjima qilinadigan matnni yuboring:</b>")
        elif step == 2:
            data["text"] = input_text
            state.user_wizard_states.delete(user_id)
            await run_translation_generation(message, bot, data)

    elif service == "📄 CV yaratish":
        prompts = {
            1: "📄 <b>Tug'ilgan sana (masalan: 01.01.1990):</b>",
            2: "📄 <b>Telefon raqami:</b>",
            3: "📄 <b>Email manzili:</b>",
            4: "📄 <b>Yashash manzili:</b>",
            5: "📄 <b>Ta'lim (Qayerda o'qigan):</b>",
            6: "📄 <b>Ish tajribasi:</b>",
            7: "📄 <b>Ko'nikmalar:</b>",
            8: "📄 <b>Tillar:</b>",
        }
        fields = {1: "name", 2: "birthDate", 3: "phone", 4: "email", 5: "address", 6: "edu", 7: "exp", 8: "skills"}
        if step in fields:
            data[fields[step]] = input_text
            next_step = step + 1
            state.user_wizard_states.set(user_id, {"service": service, "step": next_step, "data": data})
            if next_step in prompts:
                await reply(prompts[next_step])
        elif step == 9:
            data["languages"] = input_text
            state.user_wizard_states.delete(user_id)
            await run_document_generation(message, bot, "cv", data)
