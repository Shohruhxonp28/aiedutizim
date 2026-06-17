"""
Presentation generation runner.
Python equivalent of runPresentationGeneration() in telegram.ts, using
python-pptx instead of pptxgenjs.
"""
import logging
import random
import re
import urllib.parse
from io import BytesIO

import httpx
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from .config import get_api_url
from .keyboards import get_ai_assistant_keyboard

logger = logging.getLogger("presentation_generation")

STYLES_MAP = {
    "Zamonaviy": {
        "bg": "F8FAFC", "coverBg": "0F172A", "titleColor": "FFFFFF", "contentTitleColor": "0F172A",
        "contentSub": "2563EB", "contentBody": "1E293B", "primaryAccent": "2563EB", "secondaryAccent": "7C3AED",
        "accentLight": "EFF6FF", "bannerFill": "0F172A",
    },
    "Akademik": {
        "bg": "FAF8F5", "coverBg": "1E40AF", "titleColor": "FFFFFF", "contentTitleColor": "1E3A8A",
        "contentSub": "10B981", "contentBody": "1F2937", "primaryAccent": "1E40AF", "secondaryAccent": "F59E0B",
        "accentLight": "EFF6FF", "bannerFill": "1E40AF",
    },
    "Minimalistik": {
        "bg": "FFFFFF", "coverBg": "171717", "titleColor": "FFFFFF", "contentTitleColor": "000000",
        "contentSub": "2563EB", "contentBody": "262626", "primaryAccent": "000000", "secondaryAccent": "7C3AED",
        "accentLight": "F5F5F5", "bannerFill": "171717",
    },
    "Korporativ": {
        "bg": "F1F5F9", "coverBg": "0B0F19", "titleColor": "FFFFFF", "contentTitleColor": "0B0F19",
        "contentSub": "EF4444", "contentBody": "334155", "primaryAccent": "2563EB", "secondaryAccent": "10B981",
        "accentLight": "E2E8F0", "bannerFill": "0B0F19",
    },
}


def _hex_to_rgb(hex_color: str):
    from pptx.dml.color import RGBColor
    return RGBColor.from_string(hex_color)


def _add_rect(slide, x, y, w, h, fill_hex):
    from pptx.enum.shapes import MSO_SHAPE
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    shape.fill.solid()
    shape.fill.fore_color.rgb = _hex_to_rgb(fill_hex)
    shape.line.fill.background()
    return shape


def _add_text(slide, x, y, w, h, text, *, size=14, bold=False, italic=False, color="000000", align=PP_ALIGN.LEFT, valign=None):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    if valign is not None:
        tf.vertical_anchor = valign
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = text
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = _hex_to_rgb(color)
    return box


def _get_slide_image_url(point: dict, topic: str) -> str:
    query = point.get("imageKeyword") or point.get("title") or topic or "presentation"
    seed = random.randint(0, 999)
    return f"https://image.pollinations.ai/prompt/{urllib.parse.quote(query)}?width=800&height=600&nologo=true&seed={seed}"


async def _download_image(url: str):
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.get(url)
            if r.status_code == 200:
                return r.content
    except Exception:  # noqa: BLE001
        pass
    return None


async def run_presentation_generation(message, bot, data: dict) -> None:
    chat_id = message.chat.id
    loading_msg = await bot.send_message(chat_id, "⏳ <b>Taqdimot tayyorlanmoqda...</b>\n\nIltimos kuting, bu biroz vaqt olishi mumkin.", parse_mode="HTML")

    try:
        topic_str = (
            f"Mavzu: {data.get('topic')}. Slaydlar soni: {data.get('slideCount')}. "
            f"Dizayn turi: {data.get('designType')}. Qo'shimcha talablar: {data.get('requirements')}"
        )
        async with httpx.AsyncClient(timeout=180) as client:
            res = await client.post(
                get_api_url("/api/gemini"),
                json={"action": "generatePresentation", "topic": topic_str, "count": int(data.get("slideCount") or 15)},
            )

        try:
            await bot.delete_message(chat_id, loading_msg.message_id)
        except Exception:  # noqa: BLE001
            pass

        if res.status_code != 200:
            err_msg = "Noma'lum xato"
            try:
                err_msg = res.json().get("error", err_msg)
            except Exception:  # noqa: BLE001
                pass
            await bot.send_message(
                chat_id,
                f"❌ Taqdimot ma'lumotlarini yuklashda xato yuz berdi:\n\n💬 Sabab: {err_msg}\n\n"
                "Iltimos, keyinroq qayta urinib ko'ring yoki Slaydlar sonini biroz kamaytirib tekshiring.",
            )
            return

        resp_data = res.json()
        template_name = resp_data.get("template") or data.get("designType") or "Zamonaviy"
        design_plan_text = resp_data.get("designPlan") or "Professional Design Template"
        slides_list = resp_data.get("slides") if isinstance(resp_data.get("slides"), list) else (resp_data if isinstance(resp_data, list) else [])

        style = STYLES_MAP.get(template_name, STYLES_MAP["Zamonaviy"])

        prs = Presentation()
        prs.slide_width = Inches(10)
        prs.slide_height = Inches(5.625)
        blank_layout = prs.slide_layouts[6]

        topic = data.get("topic", "")

        for idx, s in enumerate(slides_list):
            layout = s.get("layout") or ("cover" if idx == 0 else "content")
            slide = prs.slides.add_slide(blank_layout)

            if layout == "cover":
                _add_rect(slide, 0, 0, 10, 5.625, style["coverBg"])
                _add_rect(slide, 0, 0, 0.4, 5.625, style["primaryAccent"])
                _add_text(slide, 1.0, 1.5, 8.0, 1.5, s.get("title") or topic, size=32, bold=True, color=style["titleColor"])
                _add_text(slide, 1.0, 3.1, 8.0, 0.6, s.get("subtitle") or "Premium designed presentation", size=18, color=style["contentSub"])
                _add_text(slide, 1.0, 4.1, 8.0, 0.8, s.get("content") or "", size=11, color="94A3B8")

            elif layout in ("agenda", "summary"):
                _add_rect(slide, 0, 0, 10, 1.0, style["bannerFill"])
                _add_text(slide, 0.8, 0.1, 8.4, 0.8, s.get("title") or "Mundarija", size=22, bold=True, color="FFFFFF")

                bullets = s.get("bulletPoints") or []
                if bullets:
                    for i, bp in enumerate(bullets):
                        x_off = 0.8 if i % 2 == 0 else 5.2
                        y_off = 1.3 + (i // 2) * 1.3
                        if y_off + 1.1 <= 5.625:
                            _add_rect(slide, x_off, y_off, 4.0, 1.1, "FFFFFF")
                            _add_rect(slide, x_off, y_off, 0.1, 1.1, style["primaryAccent"])
                            _add_text(slide, x_off + 0.8, y_off + 0.1, 3.0, 0.9, bp, size=12, bold=True, color=style["contentBody"])
                elif layout == "summary":
                    _add_rect(slide, 1.5, 1.4, 7.0, 3.4, "FFFFFF")
                    _add_text(slide, 2.0, 1.7, 6.0, 0.5, "🏆 XULOSA VA TAQDIMOT YAKUNI", size=18, bold=True, color=style["contentTitleColor"], align=PP_ALIGN.CENTER)
                    _add_text(slide, 2.0, 2.4, 6.0, 1.2, s.get("content") or "Mavzu yuzasidan barcha zarur xulosalar to'liq shakllantirildi.", size=14, color=style["contentBody"], align=PP_ALIGN.CENTER)
                    _add_text(slide, 2.0, 3.8, 6.0, 0.6, "E'tiboringiz uchun rahmat!", size=18, bold=True, color=style["contentSub"], align=PP_ALIGN.CENTER)
                else:
                    _add_text(slide, 0.8, 1.5, 8.4, 3.0, s.get("content") or "", size=14, color=style["contentBody"])

            elif layout in ("image-left", "image-right"):
                _add_rect(slide, 0, 0, 10, 1.0, style["bannerFill"])
                _add_text(slide, 0.8, 0.1, 8.4, 0.8, s.get("title") or "Taqdimot", size=22, bold=True, color="FFFFFF")

                img_x = 0.8 if layout == "image-left" else 5.2
                text_x = 5.1 if layout == "image-left" else 0.8

                _add_rect(slide, img_x - 0.05, 1.35, 4.0, 3.6, style["accentLight"])
                img_url = _get_slide_image_url(s, topic)
                img_bytes = await _download_image(img_url)
                if img_bytes:
                    try:
                        slide.shapes.add_picture(BytesIO(img_bytes), Inches(img_x), Inches(1.3), Inches(4.0), Inches(3.6))
                    except Exception:  # noqa: BLE001
                        pass

                cur_y = 1.3
                if s.get("subtitle"):
                    _add_text(slide, text_x, cur_y, 4.1, 0.5, s["subtitle"], size=15, bold=True, color=style["contentSub"])
                    cur_y += 0.6
                if s.get("content"):
                    _add_text(slide, text_x, cur_y, 4.1, 1.3, s["content"], size=11, color=style["contentBody"])
                    cur_y += 1.4
                bullets = s.get("bulletPoints") or []
                if bullets:
                    bullet_txt = "\n".join(f"✦  {bp}" for bp in bullets)
                    _add_text(slide, text_x, cur_y, 4.1, 1.8, bullet_txt, size=10, color=style["contentBody"])

            elif layout == "cards" and s.get("bulletPoints"):
                _add_rect(slide, 0, 0, 10, 1.0, style["bannerFill"])
                _add_text(slide, 0.8, 0.1, 8.4, 0.8, s.get("title") or "Taqdimot", size=22, bold=True, color="FFFFFF")
                _add_text(slide, 0.8, 1.1, 8.4, 0.4, s.get("subtitle") or s.get("content") or "Infografika kartalari", size=12, italic=True, color=style["contentSub"])

                points = s["bulletPoints"][:4]
                count = len(points)
                c_width = 8.4 / count - 0.2 if count else 8.4
                for i, bp in enumerate(points):
                    start_x = 0.8 + i * c_width + i * 0.2
                    _add_rect(slide, start_x, 1.6, c_width, 3.4, "FFFFFF")
                    _add_rect(slide, start_x, 1.6, c_width, 0.15, style["primaryAccent"] if i % 2 == 0 else style["secondaryAccent"])
                    _add_text(slide, start_x + 0.1, 1.9, c_width - 0.2, 0.4, "★", size=16, color=style["primaryAccent"], align=PP_ALIGN.CENTER)
                    _add_text(slide, start_x + 0.1, 2.4, c_width - 0.2, 2.4, bp, size=11, color=style["contentBody"], align=PP_ALIGN.CENTER)

            elif layout == "chart" and s.get("chartData"):
                _add_rect(slide, 0, 0, 10, 1.0, style["bannerFill"])
                _add_text(slide, 0.8, 0.1, 8.4, 0.8, s.get("title") or "Tahliliy Diagramma", size=22, bold=True, color="FFFFFF")

                chart_data = CategoryChartData()
                chart_data.categories = [str(d.get("label", "A")) for d in s["chartData"]]
                chart_data.add_series("Ma'lumot", [float(d.get("value", 0)) for d in s["chartData"]])

                chart_type_map = {"pie": XL_CHART_TYPE.PIE, "line": XL_CHART_TYPE.LINE, "doughnut": XL_CHART_TYPE.DOUGHNUT, "radar": XL_CHART_TYPE.RADAR}
                chart_xl_type = chart_type_map.get(s.get("chartType", "bar"), XL_CHART_TYPE.COLUMN_CLUSTERED)
                slide.shapes.add_chart(chart_xl_type, Inches(0.5), Inches(1.3), Inches(5.0), Inches(3.6), chart_data)

                _add_rect(slide, 5.8, 1.3, 3.8, 3.6, "FFFFFF")
                if s.get("subtitle"):
                    _add_text(slide, 6.0, 1.5, 3.4, 0.5, s["subtitle"], size=14, bold=True, color=style["contentTitleColor"])
                if s.get("content"):
                    _add_text(slide, 6.0, 2.1, 3.4, 1.5, s["content"], size=11, color=style["contentBody"])
                bullets = s.get("bulletPoints") or []
                if bullets:
                    bullet_txt = "\n".join(f"✦  {bp}" for bp in bullets)
                    _add_text(slide, 6.0, 3.0, 3.4, 1.8, bullet_txt, size=10, color=style["contentBody"])

            else:
                _add_rect(slide, 0, 0, 10, 1.0, style["bannerFill"])
                _add_text(slide, 0.8, 0.1, 8.4, 0.8, s.get("title") or "Taqdimot", size=22, bold=True, color="FFFFFF")

                if s.get("chartData"):
                    chart_data = CategoryChartData()
                    chart_data.categories = [str(d.get("label", "A")) for d in s["chartData"]]
                    chart_data.add_series("Ma'lumot", [float(d.get("value", 0)) for d in s["chartData"]])
                    slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.8), Inches(1.3), Inches(4.4), Inches(3.6), chart_data)
                    _add_rect(slide, 5.4, 1.3, 3.8, 3.6, "FFFFFF")
                    _add_text(slide, 5.6, 1.5, 3.4, 3.2, s.get("content") or "Tahliliy ma'lumotlar diagrammasi", size=11, color=style["contentBody"])
                else:
                    _add_rect(slide, 5.25, 1.4, 3.9, 3.6, style["accentLight"])
                    img_url = _get_slide_image_url(s, topic)
                    img_bytes = await _download_image(img_url)
                    if img_bytes:
                        try:
                            slide.shapes.add_picture(BytesIO(img_bytes), Inches(5.2), Inches(1.3), Inches(4.0), Inches(3.6))
                        except Exception:  # noqa: BLE001
                            pass

                    cur_y = 1.3
                    if s.get("subtitle"):
                        _add_text(slide, 0.8, cur_y, 4.1, 0.4, s["subtitle"], size=15, bold=True, color=style["contentSub"])
                        cur_y += 0.5
                    if s.get("content"):
                        _add_text(slide, 0.8, cur_y, 4.1, 1.3, s["content"], size=11, color=style["contentBody"])
                        cur_y += 1.4
                    bullets = s.get("bulletPoints") or []
                    if bullets:
                        bullet_txt = "\n".join(f"✦  {bp}" for bp in bullets)
                        _add_text(slide, 0.8, cur_y, 4.1, 1.8, bullet_txt, size=10, color=style["contentBody"])

        buf = BytesIO()
        prs.save(buf)
        pptx_bytes = buf.getvalue()

        filename_base = re.sub(r"[^a-zA-Z0-9]", "_", (topic or "")[:30])
        filename = f"{filename_base}_taqdimot.pptx"

        from aiogram.types import BufferedInputFile

        await bot.send_document(
            chat_id,
            BufferedInputFile(pptx_bytes, filename=filename),
            caption=f"📊 \"{topic}\" mavzusida premium {template_name} taqdimoti tayyor!\n🎨 Dizayn uslubi: {design_plan_text}",
        )

        await bot.send_message(
            chat_id,
            "🤖 <b>Kerakli xizmatni menyudan tanlang:</b>",
            parse_mode="HTML",
            reply_markup={"keyboard": await get_ai_assistant_keyboard(message.from_user.id), "resize_keyboard": True},
        )

    except Exception as err:  # noqa: BLE001
        logger.error("Presentation generation err: %s", err)
        await bot.send_message(chat_id, f"❌ Taqdimot PPTX faylini yaratishda xato yuz berdi: {err}")
