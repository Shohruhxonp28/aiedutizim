"""
Document generation "runners" — calls the backend /api/gemini endpoint and
converts the response into real .docx files using python-docx.

Python equivalent of runDocumentGeneration() and runTestGeneration()
in telegram.ts.
"""
import io
import logging
import re
from typing import Any

import httpx
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt, RGBColor

from .config import get_api_url
from .keyboards import get_ai_assistant_keyboard

logger = logging.getLogger("doc_generation")


def _set_run(run, *, bold=False, italic=False, size=13, font="Times New Roman", color: str | None = None):
    run.font.name = font
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    return run


async def run_document_generation(message, bot, doc_type: str, data: dict) -> None:
    chat_id = message.chat.id
    loading_msg = await bot.send_message(chat_id, "⏳ <b>Hujjat tayyorlanmoqda...</b>\n\nIltimos kuting, bu biroz vaqt olishi mumkin.", parse_mode="HTML")

    try:
        topic_str = data.get("topic", "")
        if doc_type == "kurs_ishi":
            topic_str = (
                f"Mavzu: {data.get('topic', '')}. Fan: {data.get('subject', '')}. "
                f"OTM: {data.get('university', '')}. Fakultet: {data.get('faculty', '')}. "
                f"Kafedra: {data.get('department', '')}. Yo'nalish: {data.get('direction', '')}. "
                f"Talaba: {data.get('studentName', '')}. Rahbar: {data.get('advisor', '')}. "
                f"Sahifalar: {data.get('pageCount', '')}"
            )
        elif doc_type == "tezis":
            topic_str = f"Mavzu: {data.get('topic', '')}. Muallif: {data.get('author', '')}. OTM: {data.get('university', '')}. Yo'nalish: {data.get('direction', '')}."
        elif doc_type == "maqola":
            topic_str = f"Mavzu: {data.get('topic', '')}. Muallif: {data.get('author', '')}. Tashkilot: {data.get('org', '')}. Til: {data.get('language', '')}"
        elif doc_type == "dars_ishlanma":
            topic_str = f"Mavzu: {data.get('topic', '')}. Fan: {data.get('subject', '')}. Sinf/Kurs: {data.get('classGroup', '')}. Turi: {data.get('lessonType', '')}"
        elif doc_type == "test":
            topic_str = f"Mavzu: {data.get('topic', '')}. Fan: {data.get('subject', '')}. Soni: {data.get('questionCount', '')}. Variant: {data.get('optionsCount', '')}"
        elif doc_type == "cv":
            topic_str = f"F.I.Sh: {data.get('name', '')}."

        async with httpx.AsyncClient(timeout=180) as client:
            res = await client.post(
                get_api_url("/api/gemini"),
                json={"action": "generateDocument", "topic": topic_str, "docType": doc_type, "options": data},
            )

        try:
            await bot.delete_message(chat_id, loading_msg.message_id)
        except Exception:  # noqa: BLE001
            pass

        if res.status_code != 200:
            await bot.send_message(chat_id, "❌ Xatolik: Serverdan ma'lumot olish muvaffaqiyatsiz bo'ldi.")
            return

        resp_data = res.json()
        title = resp_data.get("title") or data.get("topic", "")
        content = resp_data.get("content", "")

        if doc_type == "kurs_ishi":
            replacements = {
                r"\[Oliy ta'lim muassasasi nomi\]": data.get("university", ""),
                r"\[OTM\]": data.get("university", ""),
                r"\[Fakultet nomi\]": data.get("faculty", ""),
                r"\[Fakultet\]": data.get("faculty", ""),
                r"\[Kafedra nomi\]": data.get("department", ""),
                r"\[Kafedra\]": data.get("department", ""),
                r"\[Talaba F\.I\.Sh\.\]": data.get("studentName", ""),
                r"\[Talaba\]": data.get("studentName", ""),
                r"\[Ilmiy rahbar F\.I\.Sh\., ilmiy darajasi\]": data.get("advisor", ""),
                r"\[Ilmiy rahbar\]": data.get("advisor", ""),
            }
            for pattern, repl in replacements.items():
                content = re.sub(pattern, repl, content)

        docx_bytes = _build_docx(doc_type, title, content, data)

        filename_base = re.sub(r"[^a-zA-Z0-9]", "_", (data.get("topic") or data.get("name") or "hujjat"))[:30]
        filename = f"{filename_base}_hujjat.docx"

        from aiogram.types import BufferedInputFile

        await bot.send_document(
            chat_id,
            BufferedInputFile(docx_bytes, filename=filename),
            caption=f"✅ Sarlavha: {title}\n\nHaqiqiy Microsoft Word formatidagi fayl muvaffaqiyatli tayyorlandi!",
        )

        await bot.send_message(
            chat_id,
            "🤖 <b>Kerakli xizmatni menyudan tanlang:</b>",
            parse_mode="HTML",
            reply_markup={"keyboard": await get_ai_assistant_keyboard(message.from_user.id), "resize_keyboard": True},
        )

    except Exception as err:  # noqa: BLE001
        logger.error("Document generation error: %s", err)
        await bot.send_message(chat_id, f"❌ Hujjat yaratishda xato yuz berdi: {err}")


def _build_docx(doc_type: str, title: str, content: str, data: dict) -> bytes:
    from docx.enum.section import WD_SECTION
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement

    doc = Document()

    section = doc.sections[0]
    # GOST-style margins: top/bottom 1440 twips (1in / 2.54cm), left ~3cm, right ~1.5cm
    section.top_margin = Pt(72)
    section.bottom_margin = Pt(72)
    section.left_margin = Pt(85.05)   # ~3cm (1701 twips)
    section.right_margin = Pt(42.5)   # ~1.5cm (850 twips)

    if doc_type == "kurs_ishi":
        # Distinct title page (no header/footer continuity from page 1)
        section.different_first_page_header_footer = True

        footer = section.footer
        footer_p = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
        footer_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = footer_p.add_run()
        run.font.name = "Times New Roman"
        run.font.size = Pt(12)
        fld_char1 = OxmlElement("w:fldChar")
        fld_char1.set(qn("w:fldCharType"), "begin")
        instr_text = OxmlElement("w:instrText")
        instr_text.set(qn("xml:space"), "preserve")
        instr_text.text = "PAGE"
        fld_char2 = OxmlElement("w:fldChar")
        fld_char2.set(qn("w:fldCharType"), "end")
        run._r.append(fld_char1)
        run._r.append(instr_text)
        run._r.append(fld_char2)

        # No page number on the cover/title page
        first_page_footer = section.first_page_footer
        if first_page_footer.paragraphs:
            for p in list(first_page_footer.paragraphs):
                p._p.getparent().remove(p._p)
        first_page_footer.add_paragraph()

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_run(p.add_run((data.get("university") or "").upper()), bold=True, size=14)

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_run(p.add_run(f"{(data.get('faculty') or '').upper()}\n{(data.get('department') or '').upper()}"), bold=True, size=12)

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_run(p.add_run("KURS ISHI"), bold=True, size=24, color="1E3A8A")

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        topic_upper = (data.get("topic") or "").upper()
        _set_run(p.add_run(f'MAVZU: "{topic_upper}"'), bold=True, size=14)

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_run(p.add_run(f"Fan: {data.get('subject', '')}"), italic=True, size=12)

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        _set_run(p.add_run(f"Bajardi: {data.get('studentName', '')}\n"), bold=True, size=13)
        _set_run(p.add_run(f"Yo'nalish: {data.get('direction', '')}\n"), size=12)
        _set_run(p.add_run(f"Ilmiy rahbar: {data.get('advisor', '')}"), bold=True, size=13)

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_run(p.add_run("TOSHKENT - 2026"), bold=True, size=12)

        doc.add_page_break()

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_run(title_p.add_run(title), bold=True, size=16 if doc_type == "kurs_ishi" else 18)

    bold_pattern = re.compile(r"\*\*(.*?)\*\*")

    for raw_line in content.split("\n"):
        line = raw_line.strip()
        if not line:
            doc.add_paragraph()
            continue

        if line.startswith("# "):
            p = doc.add_paragraph()
            _set_run(p.add_run(line[2:].replace("**", "")), bold=True, size=15, color="1E3A8A")
        elif line.startswith("## "):
            p = doc.add_paragraph()
            _set_run(p.add_run(line[3:].replace("**", "")), bold=True, size=13, color="2563EB")
        elif line.startswith("### "):
            p = doc.add_paragraph()
            _set_run(p.add_run(line[4:].replace("**", "")), bold=True, size=12, color="4F46E5")
        elif line.startswith("- ") or line.startswith("* "):
            p = doc.add_paragraph(style="List Bullet")
            _set_run(p.add_run(line[2:].replace("**", "")), size=13)
        else:
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            last_idx = 0
            had_match = False
            for m in bold_pattern.finditer(line):
                had_match = True
                if m.start() > last_idx:
                    _set_run(p.add_run(line[last_idx:m.start()]), size=13)
                _set_run(p.add_run(m.group(1)), bold=True, size=13)
                last_idx = m.end()
            if last_idx < len(line) or not had_match:
                _set_run(p.add_run(line[last_idx:]), size=13)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


async def run_test_generation(message, bot, data: dict) -> None:
    chat_id = message.chat.id
    loading_msg = await bot.send_message(chat_id, "⏳ <b>Testlar shakllantirilmoqda...</b>\n\nIltimos kuting.", parse_mode="HTML")

    try:
        topic_str = f"Fan: {data.get('subject', '')}. Mavzu: {data.get('topic', '')}. Soni: {data.get('questionCount', '')}"
        async with httpx.AsyncClient(timeout=120) as client:
            res = await client.post(
                get_api_url("/api/gemini"),
                json={
                    "action": "generateDynamicTest",
                    "topic": topic_str,
                    "count": int(data.get("questionCount") or 10),
                    "options": {"optionsCount": int(data.get("optionsCount") or 4)},
                },
            )

        try:
            await bot.delete_message(chat_id, loading_msg.message_id)
        except Exception:  # noqa: BLE001
            pass

        if res.status_code != 200:
            await bot.send_message(chat_id, "❌ Test savollarini shakllantirishda xato yuz berdi.")
            return

        resp_data = res.json()

        doc = Document()
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        subj_upper = (data.get("subject") or "").upper()
        _set_run(p.add_run(f"{subj_upper} FANI BO'YICHA TESTLAR"), bold=True, size=16)

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _set_run(p.add_run(f'Mavzu: "{data.get("topic", "")}"'), italic=True, size=12)

        for i, t in enumerate(resp_data):
            p = doc.add_paragraph()
            _set_run(p.add_run(f"{i + 1}. {t.get('text', '')}"), bold=True, size=13)

            options = t.get("options") or []
            for j, option in enumerate(options):
                prefix = f"{chr(65 + j)}) "
                is_correct = j == t.get("correctIdx")
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Pt(36)
                _set_run(p.add_run(prefix), bold=True, size=13)
                _set_run(p.add_run(option), size=13)
                if is_correct:
                    _set_run(p.add_run("  [To'g'ri javob ✅]"), bold=True, size=13, color="15803D")

        buf = io.BytesIO()
        doc.save(buf)
        docx_bytes = buf.getvalue()

        filename_base = re.sub(r"[^a-zA-Z0-9]", "_", (data.get("topic") or ""))[:30]
        filename = f"{filename_base}_testlar.docx"

        from aiogram.types import BufferedInputFile

        await bot.send_document(
            chat_id,
            BufferedInputFile(docx_bytes, filename=filename),
            caption=f"📋 \"{data.get('topic', '')}\" mavzusi bo'yicha testlar muvaffaqiyatli shakllantirildi!",
        )

        await bot.send_message(
            chat_id,
            "🤖 <b>Kerakli xizmatni menyudan tanlang:</b>",
            parse_mode="HTML",
            reply_markup={"keyboard": await get_ai_assistant_keyboard(message.from_user.id), "resize_keyboard": True},
        )

    except Exception as err:  # noqa: BLE001
        logger.error("Test word generation err: %s", err)
        await bot.send_message(chat_id, f"❌ Test Word faylini yaratishda xato yuz berdi: {err}")


async def run_translation_generation(message, bot, data: dict) -> None:
    chat_id = message.chat.id
    loading_msg = await bot.send_message(chat_id, "⏳ <b>Tarjima qilinmoqda...</b>", parse_mode="HTML")

    try:
        direction = data.get("direction") or "O'zbek-Ingliz"
        topic_text = f"[Direction: {direction}]. Text to translate: {data.get('text', '')}"
        async with httpx.AsyncClient(timeout=90) as client:
            res = await client.post(
                get_api_url("/api/gemini"),
                json={
                    "action": "generateDocument",
                    "topic": topic_text,
                    "docType": "tarjimon",
                },
            )

        try:
            await bot.delete_message(chat_id, loading_msg.message_id)
        except Exception:  # noqa: BLE001
            pass

        if res.status_code == 200:
            resp_data = res.json()
            content = resp_data.get("content") or "Tarjima bo'sh qaytdi."
            await bot.send_message(chat_id, f"🌐 <b>Tarjima xulosasi:</b>\n\n{content}", parse_mode="HTML")
            await bot.send_message(
                chat_id,
                "🤖 <b>Kerakli xizmatni menyudan tanlang:</b>",
                parse_mode="HTML",
                reply_markup={"keyboard": await get_ai_assistant_keyboard(message.from_user.id), "resize_keyboard": True},
            )
        else:
            await bot.send_message(chat_id, "❌ Tarjima qilishda xatolik yuz berdi.")

    except Exception as err:  # noqa: BLE001
        logger.error("Translation err: %s", err)
        await bot.send_message(chat_id, f"❌ Tarjima qilishda xato yuz berdi: {err}")
