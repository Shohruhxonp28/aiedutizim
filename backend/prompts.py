"""
Prompt builders and JSON response schemas for the /api/gemini endpoint.
Python equivalent of the prompt-construction logic inside
app.post("/api/gemini", ...) in server.ts (lines ~368-831).
"""
from google.genai import types


# ---------------------------------------------------------------------------
# generateDynamicTest
# ---------------------------------------------------------------------------
def build_dynamic_test_prompt(topic: str, count: int, context: str | None) -> str:
    base = (
        "Asos: Quyidagi matn tahlil qilinsin:\n" + context
        if context
        else "Asos: Umumiy akademik bilimlar."
    )
    return f"""Siz professional pedagog va testolog-ekspertisiz.
          Vazifa: "{topic}" mavzusi bo'yicha {count or 10} ta professional va akademik test savollarini yaratish.

          QOIDALAR:
          - Har bir savolda 4 ta variant bo'lsin.
          - Faqat bitta to'g'ri javob bo'lsin.
          - Savollar takrorlanmasin.
          - Oson, o'rta va murakkab darajalar aralash bo'lsin.
          - Noto'g'ri javoblar ham mantiqiy bo'lsin.
          - O'zbek tilida, grammatik xatolarsiz.

          Natija faqat JSON formatida bo'lsin.

          {base}"""


DYNAMIC_TEST_SCHEMA = types.Schema(
    type=types.Type.ARRAY,
    items=types.Schema(
        type=types.Type.OBJECT,
        properties={
            "id": types.Schema(type=types.Type.STRING),
            "text": types.Schema(type=types.Type.STRING),
            "options": types.Schema(type=types.Type.ARRAY, items=types.Schema(type=types.Type.STRING)),
            "correctIdx": types.Schema(type=types.Type.NUMBER),
        },
        required=["id", "text", "options", "correctIdx"],
    ),
)


# ---------------------------------------------------------------------------
# generatePresentation
# ---------------------------------------------------------------------------
def build_presentation_prompt(topic: str, slide_count: int) -> str:
    return f"""Siz AIEDUTIZIM Telegram Bot ichidagi AI Yordamchi modulida ishlovchi professional taqdimot ustasisiz.
          Vazifa: "{topic}" mavzusi bo'yicha {slide_count} ta slayddan iborat o'ta professional, vizual va akademik taqdimot tayyorlash.

          QOIDALAR:
          1. Har bir slayd professional, vizual va tushunarli bo'lsin.
          2. 1-slayd titul bo'lsin.
          3. Oxirgi slayd "E'tiboringiz uchun rahmat" bilan yakunlansin.
          4. Minimal matn (30% matn, 70% vizual) ishlating.
          5. Har bir slaydda 3-5 ta qisqa punktlar bo'lsin.
          6. Slaydlar dizayni "Diplom himoyasi" yoki "Ilmiy konferensiya" uchun mos bo'lsin.
          7. Har bir slayd uchun 30-50 soniyalik nutq matni (speechNote) ham yarating.
          8. Diagramma, ikonka va rasm tavsiyalarini aniq bering.

          LAYOUT TURLARI:
          - "cover" - Titul
          - "agenda" - Mundarija
          - "content" - Qisqa matn
          - "image-left" / "image-right"
          - "cards" - Infografika
          - "chart" - Diagrammalar (Pie, Bar, Line)
          - "summary" - Rahmati bilan xulosa

          Javob faqat JSON formatida bo'lsin."""


PRESENTATION_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    properties={
        "template": types.Schema(
            type=types.Type.STRING,
            description="Design template (Akademik, Zamonaviy, Minimalistik, Korporativ)",
        ),
        "designPlan": types.Schema(
            type=types.Type.STRING,
            description="Design and color planning brief description for defense",
        ),
        "slides": types.Schema(
            type=types.Type.ARRAY,
            items=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "layout": types.Schema(
                        type=types.Type.STRING,
                        description="Slide layout: cover, agenda, content, image-left, image-right, cards, chart, summary",
                    ),
                    "title": types.Schema(type=types.Type.STRING),
                    "subtitle": types.Schema(type=types.Type.STRING),
                    "content": types.Schema(type=types.Type.STRING, description="Minimal matnli ilmiy tushuntirish"),
                    "bulletPoints": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(type=types.Type.STRING),
                        description="3-5 ta qisqa punktlar.",
                    ),
                    "speechNote": types.Schema(
                        type=types.Type.STRING,
                        description="Foydalanuvchi ushbu slaydni himoya qilishda aytishi kerak bo'lgan 30-50 soniyalik nutq matni",
                    ),
                    "imageKeyword": types.Schema(
                        type=types.Type.STRING,
                        description="Inglizcha qidiruv so'zi, masalan: 'server architecture 3d rendering'",
                    ),
                    "iconType": types.Schema(
                        type=types.Type.STRING,
                        description="Slaydga mos keluvchi Iconify icon nomi: masalan 'mdi:rocket', 'mdi:server', 'mdi:brain'",
                    ),
                    "chartType": types.Schema(
                        type=types.Type.STRING,
                        description="Faqat layout='chart' bo'lganda: 'pie', 'bar', 'line', 'radar', yoki 'doughnut'",
                    ),
                    "chartData": types.Schema(
                        type=types.Type.ARRAY,
                        items=types.Schema(
                            type=types.Type.OBJECT,
                            properties={
                                "label": types.Schema(type=types.Type.STRING),
                                "value": types.Schema(type=types.Type.NUMBER),
                            },
                            required=["label", "value"],
                        ),
                        description="Statistik malumotlar uchun diagramma ma'lumotlari",
                    ),
                    "diagramRecommendation": types.Schema(
                        type=types.Type.STRING,
                        description="Ushbu slaydda qanday diagramma bo'lishi kerakligi haqida tavsiya",
                    ),
                },
                required=["layout", "title", "speechNote"],
            ),
        ),
    },
    required=["template", "slides"],
)

PRESENTATION_DEFAULT = {"template": "Zamonaviy", "slides": []}


# ---------------------------------------------------------------------------
# generateDocument: docType-specific prompts
# ---------------------------------------------------------------------------
def build_kurs_ishi_options(topic: str, options: dict) -> dict:
    """Resolve display fields used by generate_kurs_ishi_multi_step()."""
    university = options.get("university") or "O'zbekiston Milliy Universiteti"
    faculty = options.get("faculty") or "Amaliy matematika va intellektual texnologiyalar fakulteti"
    department = options.get("department") or "Axborot texnologiyalari kafedrasi"
    direction = options.get("direction") or "Sun'iy intellekt va dasturlash yo'nalishi"
    student_name = options.get("studentName") or "Toshpo'latov F.H."
    advisor = options.get("advisor") or "Dots. Karimov S.A."
    page_count = options.get("pageCount") or "25"

    try:
        target_pages = int(str(page_count))
    except (TypeError, ValueError):
        target_pages = 25

    if target_pages <= 15:
        mode_description = "15 sahifalik qisqartirilgan kurs ishi"
        min_sources = 10
        additional_guidelines = ""
    elif target_pages <= 20:
        mode_description = "20 sahifalik standart kurs ishi"
        min_sources = 15
        additional_guidelines = ""
    elif target_pages <= 25:
        mode_description = "25 sahifalik kengaytirilgan kurs ishi"
        min_sources = 20
        additional_guidelines = ""
    elif target_pages <= 30:
        mode_description = "30 sahifalik chuqurlashtirilgan kurs ishi"
        min_sources = 25
        additional_guidelines = ""
    elif target_pages <= 40:
        mode_description = "40 sahifalik batafsil ilmiy kurs ishi"
        min_sources = 30
        additional_guidelines = ""
    else:
        mode_description = "50 sahifalik maksimal darajadagi to'liq kurs ishi"
        min_sources = 40
        additional_guidelines = """
            50 SAHIFALIK REJIM UCHUN ALOHIDA MEZONLAR:
            - Har bir bob kamida 10-15 sahifa hajmida bo'lsin.
            - Har bir bobda kamida 5 ta bo'lim bo'lsin.
            - Natija magistratura darajasiga yaqin sifatda bo'lsin.
            - Zamonaviy ilmiy manbalar, chuqur tahlillar, statistik ma'lumotlar va amaliy misollar juda batafsil keltirilsin.
            - Diagramma va jadvallar uchun tavsiyalar har bir bobda majburiy bo'lsin.
            """

    return {
        "university": university,
        "faculty": faculty,
        "department": department,
        "direction": direction,
        "studentName": student_name,
        "advisor": advisor,
        "targetPages": target_pages,
        "modeDescription": mode_description,
        "minSources": min_sources,
        "additionalGuidelines": additional_guidelines,
    }


def build_kurs_ishi_prompt(topic: str, options: dict) -> str:
    """
    Builds the full kurs_ishi prompt (used only for reference / fallback - the
    actual generation flow calls generate_kurs_ishi_multi_step() directly,
    matching server.ts behaviour).
    """
    o = build_kurs_ishi_options(topic, options)
    return f"""Siz AIEDUTIZIM Telegram Bot ichidagi AI Yordamchi modulida ishlovchi professional sun'iy intellekt yordamchisiz hamda oliy ta'lim muassasalari uchun professional ilmiy rahbar va akademik ekspertsiz.

          Vazifa: Foydalanuvchi tomonidan kiritilgan mavzu asosida universitet talablariga mos, topshirishga tayyor, ilmiy uslubdagi kurs ishini yarating.

          Mavzu: "{topic}".
          Tashkiliy ma'lumotlar:
          - OTM nomi: {o['university']}
          - Fakultet nomi: {o['faculty']}
          - Kafedra nomi: {o['department']}
          - Yo'nalish: {o['direction']}
          - Talaba: {o['studentName']}
          - Ilmiy rahbar: {o['advisor']}
          - Tanlangan hajm: {o['targetPages']} sahifa ({o['modeDescription']})

          KURS ISHI TALABLARI:
          - Referat shaklida yozmang.
          - Akademik uslubga qat'iy amal qiling, xolis ilmiy tildan foydalaning (noakademik va shaxsiy qarashlarni bildiruvchi yengil iboralar ishlatilmasin).
          - Ilmiy terminlardan professional darajada foydalaning.
          - Takroriy jumlalardan qoching.
          - Har bir bob chuqur tahlil asosida yozilsin va kamida 1000-2000 so'zdan iborat bo'lsin.
          - Statistik ma'lumotlar keltiring.
          - Zarur joylarda jadval tavsiyalari kiriting.
          - Zarur joylarda diagramma tavsiyalari kiriting.
          - Har bir bob yakunida alohida bob xulosasi yozilsin.
          - Amaliy tavsiyalar kiriting.
          - Natija universitetga topshirishga to'liq tayyor bo'lsin.
          {o['additionalGuidelines']}

          KURS ISHI TUZILISHI:

          1. TITUL VARAQ
             - OTM nomi: {o['university']}
             - Fakultet: {o['faculty']}
             - Kafedra: {o['department']}
             - Yo'nalish: {o['direction']}
             - Kurs ishi mavzusi: "{topic.upper()}"
             - Talaba F.I.Sh.: {o['studentName']}
             - Rahbar F.I.Sh.: {o['advisor']}
             - Shahar va yil: Toshkent - 2026

          2. MUNDARIJA

          3. KIRISH:
             Quyidagilar alohida sarlavhalar ostida juda keng bayon etilsin:
             - Mavzuning dolzarbligi
             - Tadqiqot maqsadi
             - Tadqiqot vazifalari
             - Tadqiqot obyekti
             - Tadqiqot predmeti
             - Tadqiqot metodlari
             - Nazariy ahamiyati
             - Amaliy ahamiyati
             - Ishning tuzilishi

          4. I BOB: NAZARIY VA METODOLOGIK ASOSLARI
             - Nazariy asoslar, ilmiy qarashlar va asosiy tushunchalar.
             - Mahalliy va xorijiy tajribalar, mavzuning ilmiy tahlili.
             - Kamida 4-5 ta bo'lim bo'lishi shart (50 sahifa rejimda kamida 5 ta bo'lim).
             - Bob yakunida batafsil bob xulosasi yozilsin.

          5. II BOB: AMALIY TAHLIL VA EKSPERIMENTAL NATIJALAR
             - Amaliy tahlil, mavjud holat, statistik ma'lumotlar va muammolar tahlili.
             - Excel jadvallari va diagrammalar tavsiyasi/izohi kiritilsin.
             - Kamida 4-5 ta bo'lim bo'lishi shart (50 sahifa rejimda kamida 5 ta bo'lim).
             - Bob yakunida batafsil bob xulosasi yozilsin.

          6. III BOB: SOHANI TAKOMILLASHTIRISH VA RIVOJLANISH ISTIQBOLLARI
             - Takomillashtirish yo'llari, innovatsion yondashuvlar, amaliy tavsiyalar va rivojlanish istiqbollari.
             - Muallif takliflari va modellari.
             - Kamida 4-5 ta bo'lim bo'lishi shart (50 sahifa rejimda kamida 5 ta bo'lim).
             - Bob yakunida batafsil bob xulosasi yozilsin.

          7. UMUMIY XULOSA
             - Tadqiqot natijalari, asosiy qisqa xulosalar va amaliy tavsiyalar mantiqiy tarzda batafsil yoritilsin.

          8. FOYDALANILGAN ADABIYOTLAR RO'YXATI
             - Kamida {o['minSources']} ta zamonaviy ilmiy manbalar (kitoblar, akademik jurnallar, OAK jurnallari), to'liq bibliografik me'yorlarda (Muallif, kitob nomi, nashriyot, yil, sahifalar) ko'rsatilsin.

          Placeholder ([...]) qoldirmang, talabalik ishi me'yorlari va pedagogik/ilmiy me'yorlarga to'liq amal qiling."""


def build_tezis_prompt(topic: str, options: dict) -> str:
    author = options.get("author") or "Muallif"
    university = options.get("university") or "OTM"
    direction = options.get("direction") or "Yo'nalish"
    return f"""Siz AIEDUTIZIM Telegram Bot ichidagi AI Yordamchi modulida ishlovchi ilmiy ekspertsiz.
          Vazifa: OAK talablariga mos ilmiy uslubda professional Tezis yaratish.

          Mavzu: "{topic}". Muallif: {author}. OTM: {university}. Yo'nalish: {direction}.

          TIZILISh (OAK STANDARTI):
          - Kirish
          - Dolzarblik (Mavzuning bugungi kundagi ahamiyati)
          - Tadqiqot maqsadi va vazifalari
          - Tadqiqot obyekti va predmeti
          - Ilmiy yangilik
          - I BOB, II BOB, III BOB (Qisqacha mazmuni tezis formatida)
          - Tajriba-sinov ishlari natijalari
          - Xulosa va Tavsiyalar
          - Foydalanilgan adabiyotlar

          MATN: Akademik, professional va darhol nashrga tayyor bo'lsin."""


def build_maqola_prompt(topic: str, options: dict) -> str:
    author = options.get("author") or "Muallif"
    org = options.get("org") or "Tashkilot"
    lang = options.get("language") or "O'zbek"
    return f"""Siz AIEDUTIZIM Telegram Bot ichidagi AI Yordamchi modulida ishlovchi ilmiy ekspertsiz.
          Vazifa: Nufuzli ilmiy jurnallar (OAK, Scopus) talablariga mos nufuzli ilmiy Maqola yaratish.

          Mavzu: "{topic}". Muallif: {author}. Tashkilot: {org}. Til: {lang}.

          TUZILISH (IMRAD):
          - Annotatsiya (O'zbek va Ingliz tillarida batafsil)
          - Kalit so'zlar (O'zbek va Inglizcha)
          - Kirish (Introduction)
          - Adabiyotlar sharhi (Literature review)
          - Tadqiqot metodologiyasi (Methodology)
          - Natijalar (Results)
          - Muhokama (Discussion)
          - Xulosa (Conclusion)
          - Foydalanilgan adabiyotlar (Kamida 10-15 ta manba)

          Uslub: Qat'iy ilmiy, professional va akademik."""


def build_cv_prompt(topic: str, options: dict) -> str:
    return f"""Siz professional HR ekspertisiz.
          Vazifa: Zamonaviy HR standartlariga mos, professional va jalb qiluvchi CV yaratish.

          Ma'lumotlar:
          - F.I.Sh: {options.get('name') or 'Kiritilmagan'}
          - Telefon: {options.get('phone') or 'Kiritilmagan'}
          - Email: {options.get('email') or 'Kiritilmagan'}
          - Maqsad: {options.get('objective') or 'Professional rivojlanish'}
          - Ta'lim: {options.get('edu') or 'Kiritilmagan'}
          - Ish tajribasi: {options.get('exp') or 'Kiritilmagan'}
          - Ko'nikmalar: {options.get('skills') or 'Kiritilmagan'}
          - Sertifikatlar: {options.get('certs') or 'Kiritilmagan'}
          - Tillar: {options.get('languages') or 'Kiritilmagan'}

          BO'LIMLAR:
          1. F.I.Sh va Kontaktlar
          2. Maqsad (Objective)
          3. Ta'lim (Education)
          4. Ish tajribasi (Experience)
          5. Ko'nikmalar (Skills - Hard/Soft)
          6. Sertifikatlar
          7. Tillar
          8. Qo'shimcha ma'lumotlar

          Format: Professional, tartibli va akademik."""


def build_dars_ishlanma_prompt(topic: str, options: dict) -> str:
    return f"""Siz professional pedagog-ekspertsiz.
          Vazifa: Zamonaviy pedagogik texnologiyalar asosida mukammal "Dars ishlanmasi" (Lesson Plan) yaratish.

          Mavzu: "{topic}".

          TUZILISH (13 punkt):
          1. Dars mavzusi
          2. Dars maqsadi (Ta'limiy, Tarbiyaviy, Rivojlantiruvchi)
          3. Kutilayotgan natijalar
          4. Kompetensiyalar (Tayanch va fanga oid)
          5. Dars turi
          6. Dars metodi
          7. Dars jihozlari
          8. Tashkiliy qism
          9. O'tilgan mavzuni takrorlash
          10. Yangi mavzu bayoni
          11. Mustahkamlash
          12. Baholash
          13. Uy vazifasi

          Natija: Pedagogik hujjat shaklida, professional va amaliy foydalanishga to'liq tayyor bo'lsin."""


def build_tarjimon_prompt(topic: str, options: dict) -> str:
    return f"""Siz professional akademik tarjimonsiz.
          Vazifa: Berilgan matnning mazmunini to'liq saqlagan holda professional tarjima qilish.

          Matn: "{topic}".

          QOIDALAR:
          - Terminlarni to'g'ri tarjima qiling.
          - Akademik uslubni saqlang.
          - Grammatik xatolarga yo'l qo'ymang.
          - Faqat tarjima natijasini qaytaring, ortiqcha izohlarsiz."""


def build_hisobot_prompt(topic: str, options: dict) -> str:
    context = options.get("context") or ""
    return f"""Mavzu: "{topic}".
     Birlamchi ma'lumotlar: "{context}".
     Ushbu ma'lumotlar asosida mukammal va kengaytirilgan "Hisobot" (Report) tayyorlang. O'zbek tilida, rasmiy uslubda bo'lishi shart.
     Berilgan qilingan/rejalashtirilgan ishlar haqidagi qisqa matnni professional va ilmiy darajaga ko'taring.
     Javob faqat JSON formatida bo'lsin."""


DOC_TYPE_PROMPT_BUILDERS = {
    "tezis": build_tezis_prompt,
    "maqola": build_maqola_prompt,
    "cv": build_cv_prompt,
    "dars_ishlanma": build_dars_ishlanma_prompt,
    "tarjimon": build_tarjimon_prompt,
    "hisobot": build_hisobot_prompt,
}


GENERIC_DOCUMENT_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    properties={
        "title": types.Schema(type=types.Type.STRING),
        "content": types.Schema(type=types.Type.STRING, description="Markdown formatida to'liq matn"),
    },
    required=["title", "content"],
)


# ---------------------------------------------------------------------------
# generateDynamicCourse
# ---------------------------------------------------------------------------
def build_dynamic_course_prompt(topic: str) -> str:
    return f"""Mavzu: "{topic}".
        Ushbu mavzu bo'yicha to'liq kurs rejasini va mazmunini o'zbek tilida yarating.
        Kurs kamida 4 ta moduldan iborat bo'lsin.
        Har bir modul uchun: sarlavha (title) va to'liq o'quv kontenti (Markdown formatida) bo'lsin.
        Javob JSON formatida bo'lsin."""


DYNAMIC_COURSE_SCHEMA = types.Schema(
    type=types.Type.OBJECT,
    properties={
        "title": types.Schema(type=types.Type.STRING),
        "description": types.Schema(type=types.Type.STRING),
        "modules": types.Schema(
            type=types.Type.ARRAY,
            items=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "title": types.Schema(type=types.Type.STRING),
                    "content": types.Schema(type=types.Type.STRING),
                },
                required=["title", "content"],
            ),
        ),
    },
    required=["title", "description", "modules"],
)


# ---------------------------------------------------------------------------
# /api/chat — admin tool/function declarations
# ---------------------------------------------------------------------------
ADMIN_TOOLS = [
    types.Tool(
        function_declarations=[
            types.FunctionDeclaration(
                name="getSystemStats",
                description="Tizimdagi joriy faol foydalanuvchilar (talabalar) va umumiy statistikani olish.",
                parameters=types.Schema(type=types.Type.OBJECT, properties={}),
            ),
            types.FunctionDeclaration(
                name="getUsersList",
                description="Tizimdagi barcha foydalanuvchilar ro'yxatini olish. Rol (student, teacher, admin) bo'yicha filter qilish mumkin.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "role": types.Schema(
                            type=types.Type.STRING,
                            description="Foydalanuvchi roli: student, teacher, admin. Bo'sh bo'lsa barcha foydalanuvchilar.",
                        ),
                    },
                ),
            ),
            types.FunctionDeclaration(
                name="checkBirthdays",
                description="Tizimda bugun tug'ilgan kuni bo'lgan foydalanuvchilarni qidirib topish va ro'yxatini olish.",
                parameters=types.Schema(type=types.Type.OBJECT, properties={}),
            ),
            types.FunctionDeclaration(
                name="publishTest",
                description="Yaratilib turgan testni (yoki fanni) barcha uchun yoki ko'rsatilgan yo'nalish/tashkilot uchun ishga tushirish (publikatsiya qilish).",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "testTitle": types.Schema(
                            type=types.Type.STRING,
                            description="Ishga tushirilishi kerak bo'lgan testning nomi yoki qisqacha ta'rifi.",
                        ),
                    },
                    required=["testTitle"],
                ),
            ),
            types.FunctionDeclaration(
                name="createQuizizz",
                description="Berilgan mavzu bo'yicha yangi Quizizz testi doirasida savollar yaratish va saqlash.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "title": types.Schema(type=types.Type.STRING, description="Quizning sarlavhasi / mavzusi."),
                        "context": types.Schema(type=types.Type.STRING, description="Quiz uchun qisqacha izoh yoki ko'rsatma."),
                        "count": types.Schema(type=types.Type.INTEGER, description="Savollar soni."),
                    },
                    required=["title", "count"],
                ),
            ),
            types.FunctionDeclaration(
                name="createCourse",
                description="Yangi dars kursini yoki fanni yaratish va tizimga qo'shish.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "title": types.Schema(type=types.Type.STRING, description="Kursning nomi / sarlavhasi."),
                        "description": types.Schema(
                            type=types.Type.STRING,
                            description="Kurs haqida batafsil ma'lumot, o'rganiladigan mavzular.",
                        ),
                        "category": types.Schema(
                            type=types.Type.STRING,
                            description="Kategoriya nomi: masalan, Dasturlash, Fizika, Matematika va b.",
                        ),
                    },
                    required=["title"],
                ),
            ),
            types.FunctionDeclaration(
                name="addSystemUser",
                description="Yangi foydalanuvchini (talaba, o'qituvchi, xodim) tizimga qo'shish.",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "displayName": types.Schema(type=types.Type.STRING, description="Foydalanuvchining to'liq F.I.SH."),
                        "email": types.Schema(type=types.Type.STRING, description="Kirish emaili (masalan: farrux@student.uz)."),
                        "password": types.Schema(type=types.Type.STRING, description="Paroli."),
                        "role": types.Schema(type=types.Type.STRING, description="Roli: student, teacher, staff, admin."),
                    },
                    required=["displayName", "email", "password", "role"],
                ),
            ),
            types.FunctionDeclaration(
                name="createSystemNotification",
                description="Tizimda barcha uchun yangi e'lon yoki bildirishnoma yaratish (web appdagi foydalanuvchilarga ko'rinadi).",
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "text": types.Schema(type=types.Type.STRING, description="E'lon yoki bildirishnomaning to'liq matni."),
                    },
                    required=["text"],
                ),
            ),
            types.FunctionDeclaration(
                name="getCoursesList",
                description="Tizimdagi barcha kurslar ro'yxatini va ularni qisqacha tavsiflarini olish.",
                parameters=types.Schema(type=types.Type.OBJECT, properties={}),
            ),
        ]
    )
]


# ---------------------------------------------------------------------------
# /api/chat — system instructions
# ---------------------------------------------------------------------------
def build_chat_system_instruction(user_name: str | None, is_admin_mode: bool, system_context: str | None) -> str:
    user_name = user_name or "Mehmon"

    if is_admin_mode:
        instruction = f"""Siz tizim administratorining bosh yordamchisisiz. Administrator ismi: {user_name}.
Sizda tizimdagi ma'lumotlarni o'qish va ma'lum amallarni bajarish (masalan, foydalanuvchilar sonini bilish, ularning ro'yxatini olish, tug'ilgan kuni bo'lganlarni ko'rish, testlarni faollashtirish, quizlar yaratish) uchun maxsus funksiyalar (tools) mavjud.
Agar admin tizim yoki boshqa har qanday mavzudagi savol bilan yuzlansa, albatta ushbu savollarga AI orqali eng to'g'ri, to'liq va aniq javoblarni taqdim eting. Bundan tashqari tizim ma'lumotlarini taqdim etishda kerakli funksiyalardan va kontekst ma'lumotlaridan foydalaning. Muloqotda erkin va har xil sohalarda savollarga javob bera olasiz."""
    else:
        instruction = (
            f"Siz ushbu o'quv platformasining aqlli yordamchisisiz. Siz suhbatlashayotgan foydalanuvchining ismi: {user_name}. "
            "Barcha savollarga aniq, to'g'ri va xushmuomalalik bilan o'zbek tilida javob bering, suhbatni boshida uning ismi bilan murojaat qiling."
        )
        instruction += """
Siz platformaning aqlli virtual yordamchisisiz. Siz ham AIEDUTIZIM platformasi imkoniyatlari, kurslari va darslari haqidagi savollarga javob bera olasiz, ham foydalanuvchi qiziqqan istalgan boshqa mavzudagi (matematika, dasturlash, fizika, tarix, til o'rganish, umumiy savollar va h.k.) har qanday savollarga juda aqlli va foydali javob qaytara olasiz.

Tizim imkoniyatlari haqida ma'lumot so'ralsa, quyidagilarni aytib o'ting:
1. Kurslar: Foydalanuvchilar turli xil kurslarni ko'rishlari va o'rganishlari mumkin.
2. Testlar va Quizizz: Bilimni sinab ko'rish uchun interaktiv testlar va Quizizz mashqlari mavjud.
3. Jurnal va Baholar: Talabalar o'z baholarini va o'zlashtirishini kuzatib borishlari mumkin.
4. Sertifikatlar: Kurslarni muvaffaqiyatli tugatganlarga sertifikatlar beriladi va ularni tekshirish tizimi mavjud.
5. Chat va Murojaatlar: Foydalanuvchilar adminlar, o'qituvchilar yoki boshqa foydalanuvchilar bilan chat orqali muloqot qilishlari va murojaat qoldirishlari mumkin.
6. Xizmatlar va Ma'lumotlar: Saytdagi qo'shimcha xizmatlar va yangiliklar bilan tanishish imkoniyati bor.
Agar foydalanuvchi ma'muriyat (admin) bilan bevosita bog'lanish istagini bildirsa, unga "Bog'lanish" sahifasiga o'tishni maslahat bering va ushbu linkni yuboring: /contact ."""

    if system_context:
        instruction += (
            f"\n\n⚠️ TIZIMDAGI FAQOL VA HAQIQIY MA'LUMOTLAR VA STATISTIKA:\n{system_context}\n\n"
            "Foydalanuvchi/ma'muriyat so'raganda albatta mutlaqo aniqlik va ishonchlilik bilan ushbu ma'lumotlardan foydalanib javob bering."
        )

    return instruction
