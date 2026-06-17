"""
Multi-step "Kurs ishi" (coursework) generation + validation.
Python equivalent of validateKursIshi() and generateKursIshiMultiStep()
from server.ts (lines ~12-236).
"""
import logging
import re
from typing import Optional

from .gemini_client import generate_content_with_rotation

logger = logging.getLogger("kursishi")


# ---------------------------------------------------------------------------
# Placeholder replacement map: regex -> replacement key
# ---------------------------------------------------------------------------
def validate_kurs_ishi(
    content: str,
    university: Optional[str] = None,
    faculty: Optional[str] = None,
    student_name: Optional[str] = None,
    advisor: Optional[str] = None,
    topic: Optional[str] = None,
) -> dict:
    text = content or ""

    university_val = university or "O'zbekiston Milliy Universiteti"
    faculty_val = faculty or "Amaliy matematika va intellektual texnologiyalar fakulteti"
    student_val = student_name or "Toshpo'latov F.H."
    advisor_val = advisor or "Dots. Karimov S.A."
    topic_val = topic or "Zamonaviy sun'iy intellekt tizimlari"
    shahar_val = "Toshkent"

    # Replace common placeholders
    replacements = [
        (r"\[Oliy ta'lim muassasasi nomi\]", university_val),
        (r"\[OTM nomi\]", university_val),
        (r"\[OTM\]", university_val),
        (r"\[Fakultet nomi\]", faculty_val),
        (r"\[Fakultet\]", faculty_val),
        (r"\[Kafedra nomi\]", "Axborot texnologiyalari kafedrasi"),
        (r"\[Kafedra\]", "Axborot texnologiyalari kafedrasi"),
        (r"\[Talaba F\.I\.Sh\.\]", student_val),
        (r"\[Talaba\]", student_val),
        (r"\[Ilmiy rahbar F\.I\.Sh\., ilmiy darajasi\]", advisor_val),
        (r"\[Ilmiy rahbar F\.I\.Sh\.\]", advisor_val),
        (r"\[Ilmiy rahbar\]", advisor_val),
        (r"\[Shahar\]", shahar_val),
        (r"\[Mavzu\]", topic_val),
        (r"\[Yil\]", "2026"),
        (r"\[Ism Sharif\]", student_val),
        (r"\[F\.I\.Sh\.\]", student_val),
        (r"\[Kafedra mudiri F\.I\.Sh\.\]", "Prof. Alimov A.B."),
    ]
    for pattern, repl in replacements:
        text = re.sub(pattern, repl, text, flags=re.IGNORECASE)

    # General unresolved bracket placeholder regex, e.g. [Nomi], but not [1] style refs
    bracket_placeholder_regex = re.compile(r"\[([^\]\d]{3,50})\]", re.IGNORECASE)

    def _bracket_repl(match: re.Match) -> str:
        p1 = match.group(1)
        p1_lower = p1.lower()
        if "otm" in p1_lower or "universitet" in p1_lower or "institut" in p1_lower or "muassasa" in p1_lower:
            return university_val
        if "fakultet" in p1_lower:
            return faculty_val
        if "talaba" in p1_lower or "talabasi" in p1_lower or "bajaruvchi" in p1_lower or "f.i.sh" in p1_lower:
            return student_val
        if "rahbar" in p1_lower or "maslahatchi" in p1_lower or "advisor" in p1_lower:
            return advisor_val
        if "shahar" in p1_lower or "manzil" in p1_lower:
            return shahar_val
        if "mavzu" in p1_lower:
            return topic_val
        if "yil" in p1_lower or "sana" in p1_lower:
            return "2026"
        return match.group(0)

    text = bracket_placeholder_regex.sub(_bracket_repl, text)

    # Ensure scientific style on certain colloquial expressions if any sneaked in
    style_replacements = [
        (r"Menimcha ", "Tadqiqotlar shuni ko'rsatadiki, "),
        (r"Mening fikrimcha ", "Tahlillar natijasida aniqlandiki, "),
        (r"buning uchun ", "mazkur maqsadga erishish uchun "),
        (r"Bu juda qiziqarli mavzu", "Mazkur ilmiy mavzu bugungi kunda dolzarb hisoblanadi"),
        (r"Ushbu mavzu juda qiziqarli", "Mazkur mavzuning dolzarbligi shundaki"),
        (r"Bu yaxshi usul", "Mazkur yondashuvning samaradorligi yuqori"),
    ]
    for pattern, repl in style_replacements:
        text = re.sub(pattern, repl, text, flags=re.IGNORECASE)

    # Structural checks
    has_mundarija = re.search(r"mundarija|reja|content|index", text, re.IGNORECASE) is not None
    has_kirish = re.search(r"kirish|introduction", text, re.IGNORECASE) is not None
    has_xulosa = re.search(r"xulosa|conclusion", text, re.IGNORECASE) is not None
    has_adabiyotlar = re.search(r"adabiyotlar|adabiyot|bibliography|references|manbalar", text, re.IGNORECASE) is not None
    has_boblari = re.search(r"bob|chapter|1-bob|i bob|i-bob|ii-bob|1\.", text, re.IGNORECASE) is not None

    is_valid = True
    reason = ""

    if not has_mundarija:
        is_valid = False
        reason += "Mundarija bo'limi aniqlanmadi (reja yo'q). "
    if not has_kirish:
        is_valid = False
        reason += "Kirish bo'limi aniqlanmadi (dolzarbligi, maqsadi, obyekti, predmeti kerak). "
    if not has_xulosa:
        is_valid = False
        reason += "Xulosa bo'limi aniqlanmadi. "
    if not has_adabiyotlar:
        is_valid = False
        reason += "Foydalanilgan adabiyotlar ro'yxati topilmadi (kamida 10-20 ta GOST manbalari). "
    if not has_boblari:
        is_valid = False
        reason += "Asosiy boblar tuzilishi (Boblar va paragraflar) aniqlanmadi. "

    return {"isValid": is_valid, "reason": reason, "cleanContent": text}


async def generate_kurs_ishi_multi_step(topic: str, options: Optional[dict] = None) -> dict:
    options = options or {}
    uni = options.get("university") or "O'zbekiston Milliy Universiteti"
    fac = options.get("faculty") or "Amaliy matematika va intellektual texnologiyalar fakulteti"
    student = options.get("studentName") or "Toshpo'latov F.H."
    adv = options.get("advisor") or "Dots. Karimov S.A."

    logger.info("[Kurs Ishi MultiStep] Starting for: %s", topic)

    async def call_ai(prompt: str, max_tokens: int = 16384) -> str:
        res = await generate_content_with_rotation(
            model="gemini-1.5-flash",
            contents=prompt,
            config={"maxOutputTokens": max_tokens, "temperature": 0.8, "topP": 0.95},
        )
        return res.text

    # Step 1: Plan
    plan_prompt = f"""Siz akademik ekspertsiz. "{topic}" mavzusida 50 sahifalik kurs ishi uchun mukammal va juda batafsil mundarija (reja) yarating.
    Muallif: {student}. OTM: {uni}.
    Reja o'zbek tilida, quyidagi qismlardan iborat bo'lishi shart:
    - Mundarija (Table of Contents)
    - Kirish (Introduction)
    - I BOB: NAZARIY VA METODOLOGIK ASOSLARI (Kamida 5 ta ichki bo'lim)
    - II BOB: AMALIY TAHLIL VA EKSPERIMENTAL NATIJALAR (Kamida 5 ta ichki bo'lim)
    - III BOB: TAKOMILLASHTIRISH YO'LLARI VA RIVOJLANISH ISTIQBOLLARI (Kamida 5 ta ichki bo'lim)
    - Xulosa (Conclusion)
    - Foydalanilgan adabiyotlar (Bibliography)

    Faqat mundarijani Markdown formatida qaytaring, boshqa gap qo'shmang."""
    plan_text = await call_ai(plan_prompt, 4096)

    # Step 2: Introduction
    intro_prompt = f"""Mavzu: "{topic}".
OTM: {uni}. Fakultet: {fac}. Muallif: {student}.

Mundarija: {plan_text}

Ushbu kurs ishi uchun professional, akademik uslubdagi o'zbek tilida "KIRISH" (Introduction) qismini yarating.
    Unda mavzuning dolzarbligi, tadqiqot maqsadi, vazifalari, obyekti, predmeti, metodlari, ilmiy yangiligi va amaliy ahamiyati juda keng (bir necha sahifa) bayon etilsin.
    Markdown formatida qaytaring."""
    intro_text = await call_ai(intro_prompt)

    # Step 3: Chapter 1
    ch1_prompt = f"""Mavzu: "{topic}".
Reja: {plan_text}

"I BOB: NAZARIY VA METODOLOGIK ASOSLARI" qismini o'zbek tilida juda batafsil yarating.
    Nazariy asoslar, ilmiy qarashlar va asosiy tushunchalarni yoritib bering. Har bir ichki bo'limni (1.1, 1.2 va h.k.) 3-4 sahifadan bayon qiling.
    Jami bob kamida 15-18 sahifa bo'lishini maqsad qiling. Ilmiy manbalarga tayanib yozing.
    Markdown formatida qaytaring."""
    ch1_text = await call_ai(ch1_prompt)

    # Step 4: Chapter 2
    ch2_prompt = f"""Mavzu: "{topic}".
Reja: {plan_text}

"II BOB: AMALIY TAHLIL VA EKSPERIMENTAL NATIJALAR" qismini o'zbek tilida juda batafsil yarating.
    Amaliy tahlil, mavjud holat, statistik ma'lumotlar va muammolar tahlilini yoritib bering.
    Har bir ichki bo'limni (2.1, 2.2 va h.k.) 3-4 sahifadan bayon qiling.
    Jami bob kamida 15-18 sahifa bo'lishini maqsad qiling. Diagrammalar va jadvallar uchun tavsiyalar qo'shing.
    Markdown formatida qaytaring."""
    ch2_text = await call_ai(ch2_prompt)

    # Step 5: Chapter 3
    ch3_prompt = f"""Mavzu: "{topic}".
Reja: {plan_text}

"III BOB: TAKOMILLASHTIRISH YO'LLARI VA RIVOJLANISH ISTIQBOLLARI" qismini o'zbek tilida juda batafsil yarating.
    Takomillashtirish yo'llari, innovatsion yondashuvlar, amaliy tavsiyalar va muallif takliflarini yoritib bering.
    Har bir ichki bo'limni (3.1, 3.2 va h.k.) 3-4 sahifadan bayon qiling.
    Markdown formatida qaytaring."""
    ch3_text = await call_ai(ch3_prompt)

    # Step 6: Conclusion
    conclusion_prompt = f"""Mavzu: "{topic}".

Barcha qismlar yakuni sifatida o'zbek tilida professional "XULOSA" (Conclusion) qismini yarating.
    Tadqiqot natijalari, asosiy qisqa xulosalar va amaliy tavsiyalar mantiqiy tarzda juda batafsil yoritilsin.
    Markdown formatida qaytaring."""
    conclusion_text = await call_ai(conclusion_prompt)

    # Step 7: Bibliography
    bib_prompt = f"""Mavzu: "{topic}".

Ushbu kurs ishi mavzusi bo'yicha o'zbek, rus va ingliz tillarida kamida 50 ta zamonaviy ilmiy manbalar (kitoblar, maqolalar, huquqiy hujjatlar) ro'yxatini yarating.
    "FOYDALANILGAN ADABIYOTLAR RO'YXATI" sarlavhasi ostida bibliografik me'yorlarda bo'lsin.
    Markdown formatida qaytaring."""
    bib_text = await call_ai(bib_prompt)

    # Step 8: Combine
    full_content = f"""
# MUNDARIJA
{plan_text}

---

# KIRISH
{intro_text}

---

{ch1_text}

---

{ch2_text}

---

{ch3_text}

---

# XULOSA
{conclusion_text}

---

# FOYDALANILGAN ADABIYOTLAR RO'YXATI
{bib_text}
    """

    # Validate and clean
    validation = validate_kurs_ishi(full_content, uni, fac, student, adv, topic)
    full_content = validation["cleanContent"]

    return {"title": topic, "content": full_content}
