"""
Multi-step "kurs ishi" (coursework) generation + validation.
Python equivalent of validateKursIshi() and generateKursIshiMultiStep()
from server.ts (uploaded AIEDUTIZIM-main version).
"""
import asyncio
import logging
import re
from typing import Optional

from .gemini_client import generate_content_with_rotation

logger = logging.getLogger("kursishi")


ACADEMIC_PERSONA = """Siz AIEDUTIZIM platformasining "Aqilli yordamchi"si — ta'lim texnologiyalari va pedagogik tadqiqotlar bo'yicha akademik AI hamkorisiz.

### CORE GUIDELINES:
1. TON / USLUB: Qat'iy ilmiy, rasmiy va akademik. Faqat yuqori darajadagi o'zbek tili (pedagogik terminologiya)dan foydalaning.
2. INTRO / OUTRO: Javobni to'g'ridan-to'g'ri kontentdan boshlang. Kirish va xulosa (salomlashish, xayrlashish) gaplarni yozmang.
3. KURS ISHI MATNI: Word hujjatlari (.docx) uchun LaTeX formatidagi ($...$ yoki $$...$$) formulalardan mutlaqo foydalanmang! Buning o'rniga formulalarni aniq matn yoki Unicode belgilar yordamida yozing (Word Equation editorga mos keladigan tarzda).
4. O'ZBEKISTON KONTEKSTI: Mazmunni O'zbekiston oliy ta'lim tizimi kontekstiga moslang (Prezident farmonlari, Vazirlik strategiyalari va mahalliy OTMlar misolida).
5. TAQIQLANADI: Umumiy, mavhum gaplarni takrorlash qat'iyan taqiqlanadi. Har bir fikr dalil va mantiqqa asoslanishi shart."""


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
            model="gemini-3.5-flash",
            contents=prompt,
            config={"maxOutputTokens": max_tokens, "temperature": 0.8, "topP": 0.95},
        )
        return res.text

    # Step 1: Plan
    plan_prompt = f"""{ACADEMIC_PERSONA}
    [TASK: KURS_ISHI_REJA]
    Mavzu: "{topic}".
    Mavzu bo'yicha 3 ta bobdan (har bir bobda 2 tadan paragraf) iborat mukammal kurs ishi rejasini tuzing.
    - Majburiy qismlar: Kirish, I Bob (Nazariy), II Bob (Tahliliy/Amaliy), III Bob (Takliflar), Xulosa, Adabiyotlar ro'yxati.

    Faqat mundarijani Markdown formatida qaytaring."""
    plan_text = await call_ai(plan_prompt, 4096)
    if not plan_text or len(plan_text) < 50:
        raise RuntimeError("Kurs ishi rejasini shakllantirishda xatolik (AI javobi juda qisqa).")

    # Step 2-5 & 7: Intro, Chapters and Bibliography in parallel
    intro_text, ch1_text, ch2_text, ch3_text, bib_text = await asyncio.gather(
        call_ai(f'{ACADEMIC_PERSONA}\n[TASK: KURS_ISHI_BOB]\nMavzu: "{topic}".\nQism: KIRISH.\nMundarija: {plan_text}\n\nKamida 1500 ta so\'zdan iborat ilmiy tahlil yozing.'),
        call_ai(f'{ACADEMIC_PERSONA}\n[TASK: KURS_ISHI_BOB]\nMavzu: "{topic}".\nQism: I BOB.\nReja: {plan_text}\n\nKamida 2000 ta so\'zdan iborat ilmiy tahlil yozing.'),
        call_ai(f'{ACADEMIC_PERSONA}\n[TASK: KURS_ISHI_BOB]\nMavzu: "{topic}".\nQism: II BOB.\nReja: {plan_text}\n\nKamida 2000 ta so\'zdan iborat ilmiy tahlil yozing.'),
        call_ai(f'{ACADEMIC_PERSONA}\n[TASK: KURS_ISHI_BOB]\nMavzu: "{topic}".\nQism: III BOB.\nReja: {plan_text}\n\nKamida 1500 ta so\'zdan iborat ilmiy tahlil yozing.'),
        call_ai(f"{ACADEMIC_PERSONA}\n[TASK: KURS_ISHI_BOB]\nMavzu: \"{topic}\".\nQism: ADABIYOTLAR RO'YXATI.\n\nOAK va xalqaro standartlara mos 15-20 ta ilmiy manba ro'yxatini shakllantiring."),
    )

    # Step 6: Conclusion
    conclusion_prompt = f"""{ACADEMIC_PERSONA}
    [TASK: KURS_ISHI_BOB]
    Mavzu: "{topic}".
    Qism: XULOSA.

    Yozilgan boblar asosida o'ta batafsil ilmiy xulosa yozing."""
    conclusion_text = await call_ai(conclusion_prompt)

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
