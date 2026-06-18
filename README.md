# AIEDUTIZIM — to'liq Python versiyasi (Backend + Telegram Bot + Frontend)

Bu repozitoriya **AIEDUTIZIM** ta'lim platformasining to'liq ishlaydigan
versiyasi: asl loyihaning backend (`server.ts`) va Telegram bot
(`telegram.ts`) qismlari **to'liq Python'ga o'tkazilgan**, frontend
(React + Vite) esa GitHub'dagi asl holida build qilinib shu loyihaga
qo'shilgan. Natijada — bitta buyruq bilan ishga tushadigan, frontend +
backend + Telegram bot barchasi birgalikda ishlaydigan tayyor tizim.

## Mazmuni

1. [Texnologiyalar mosligi](#texnologiyalar-mosligi)
2. [Loyiha tuzilishi](#loyiha-tuzilishi)
3. [O'rnatish](#ornatish)
4. [Muhit o'zgaruvchilari (.env)](#muhit-ozgaruvchilari-env)
5. [Ishga tushirish](#ishga-tushirish)
6. [Frontendni qayta build qilish](#frontendni-qayta-build-qilish)
7. [Asosiy imkoniyatlar](#asosiy-imkoniyatlar)
8. [Muhim eslatmalar va cheklovlar](#muhim-eslatmalar-va-cheklovlar)
9. [Nosozliklarni bartaraf etish](#nosozliklarni-bartaraf-etish)

---

## Texnologiyalar mosligi

| Soha | TypeScript (asl loyiha) | Python (bu loyiha) |
|---|---|---|
| Web-server | Express.js | **FastAPI** |
| PostgreSQL | node-postgres (`pg`) | **asyncpg** |
| Gemini AI | `@google/genai` | **google-genai** (`google.genai` SDK) |
| Telegram bot | Telegraf | **aiogram 3.x** |
| Ma'lumotlar bazasi (Firestore) | Firebase Admin SDK | **google-cloud-firestore** (`AsyncClient`) |
| Taqdimot (.pptx) | pptxgenjs | **python-pptx** |
| Hujjat (.docx) | `docx` (npm) | **python-docx** |
| Frontend | React 19 + Vite + Tailwind | **o'zgarishsiz** — asl React kodi build qilinib qo'shilgan |

Frontend qayta yozilmagan — chunki React'ning hooks/state/komponent
arxitekturasi Python'da ekvivalenti yo'q; uni "Python'ga o'tkazish" aslida
butun UI'ni noldan boshqa freymvork asosida qurish bo'lardi. Shu sababli
eng to'g'ri va amaliy yondashuv: backend va botni to'liq Python'ga
o'tkazib, frontendni o'zgartirmasdan shu backend bilan ishlaydigan qilib
ulash bo'ldi.

## Loyiha tuzilishi

```
pybackend/
├── backend/                        # FastAPI backend (server.ts ekvivalenti)
│   ├── main.py                       # Barcha /api/* route'lar + statik fayl xizmati
│   ├── gemini_client.py              # Gemini API kalitlarini aylantirish (key rotation)
│   ├── database.py                   # PostgreSQL ulanish pool'i (asyncpg)
│   ├── kursishi.py                   # Ko'p bosqichli "Kurs ishi" generatori (parallel)
│   ├── prompts.py                    # Barcha AI promptlar va JSON javob sxemalari
│   └── utils.py                      # JSON parse qilish (bracket-extraction + repair)
│
├── telegram_bot/                   # Telegram bot (telegram.ts ekvivalenti)
│   ├── main.py                       # aiogram Dispatcher, barcha buyruq/xabar handlerlari
│   ├── config.py                     # Sozlamalar, AI xizmat narxlari, bot tokeni
│   ├── state.py                      # PersistentMap — fayl + Firestore holat saqlash
│   ├── firebase_client.py            # Firestore AsyncClient wrapper
│   ├── auth.py                       # getAuthedUser, balansni tekshirish/yechish
│   ├── keyboards.py                  # Reply keyboard generatorlari (rol bo'yicha)
│   ├── wizard.py                     # Ko'p bosqichli AI xizmat dialog oqimlari
│   ├── document_generation.py        # .docx fayl generatsiyasi (GOST formatlash)
│   ├── presentation_generation.py    # .pptx fayl generatsiyasi (shablonlar, grafiklar)
│   ├── system_context.py             # Tizim statistikasi (AI promptlari uchun)
│   ├── ai_tools.py                   # Admin AI agentining function-call vositalari
│   └── utils.py                      # Profil formatlash, sessiya kuzatish va h.k.
│
├── dist/                            # GitHub'dagi React frontend'ning build natijasi
│   ├── index.html
│   ├── manifest.json
│   ├── sw.js
│   └── assets/                       # Vite tomonidan generatsiya qilingan JS/CSS chunk'lar
│
├── requirements.txt
├── .env.example
└── README.md                        # — shu fayl
```

## O'rnatish

Talab qilinadigan: **Python 3.11+**.

```bash
cd pybackend
pip install -r requirements.txt
cp .env.example .env
```

So'ngra `.env` faylini o'zingizning ma'lumotlaringiz bilan to'ldiring
(quyidagi bo'limga qarang).

## Muhit o'zgaruvchilari (.env)

### Telegram

| O'zgaruvchi | Tavsif |
|---|---|
| `TELEGRAM_BOT_TOKEN` | @BotFather orqali olingan bot tokeni (majburiy) |
| `USE_WEBHOOK` | `false` (standart) — bot long-polling rejimida ishlaydi. `true` qilsangiz, webhook rejimiga o'tadi (pastga qarang) |
| `APP_URL` | Frontend/Miniapp manzili (standart: `https://aiedutizim.vercel.app`) |

### Gemini AI

| O'zgaruvchi | Tavsif |
|---|---|
| `GEMINI_API_KEY` | Bitta Gemini API kaliti |
| `GEMINI_API_KEYS` | Bir nechta kalit, vergul bilan ajratilgan (`key1,key2,key3`) — kalitlar limiti tugaganda avtomatik almashtiriladi |
| `GOOGLE_GENAI_API_KEY` | Muqobil nom (xohlasangiz shu nomdan foydalanishingiz mumkin) |

Tizim barcha `*GEMINI_API_KEY*` va `*GOOGLE_GENAI_API_KEY*` ko'rinishidagi
o'zgaruvchilarni avtomatik yig'ib, bittasi ishlamay qolsa keyingisiga
o'tadi (kalit-aylantirish / key rotation).

### PostgreSQL

```env
DATABASE_URL=postgresql://user:password@host:5432/dbname
```

yoki alohida-alohida:

```env
PGHOST=localhost
PGPORT=5432
PGUSER=postgres
PGPASSWORD=postgres
PGDATABASE=aiedutizim
```

### Firebase / Firestore

Quyidagilardan **bittasini** bering:

```env
GOOGLE_APPLICATION_CREDENTIALS=/path/to/service-account.json
```

yoki

```env
FIREBASE_SERVICE_ACCOUNT_JSON={"type": "service_account", ...}
```

Qo'shimcha (ixtiyoriy, asosan frontend/diagnostika uchun):

```env
FIREBASE_PROJECT_ID=...
FIREBASE_API_KEY=...
```

> Agar Firestore credential berilmasa, bot baribir ishga tushadi — faqat
> login, balans, statistikalar va admin buyruqlari kabi Firestore'ga
> bog'liq funksiyalar "ma'lumotlar bazasiga ulanmagan" deb javob beradi.
> Bu xato emas — asl TypeScript kodidagi `if (db) {...}` himoyasiga mos
> ataylab qilingan xulq-atvor.

### Server

```env
PORT=3000
```

## Ishga tushirish

Backend (FastAPI), Telegram bot va frontend — barchasi **bitta process**
ichida, bitta buyruq bilan ishga tushadi:

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 3000
```

Server ishga tushgandan so'ng:

- **Frontend**: `http://localhost:3000` — to'liq AIEDUTIZIM veb-ilovasi ochiladi
- **API**: `http://localhost:3000/api/...` — Gemini AI, to'lov va boshqa endpoint'lar
- **Telegram bot**: avtomatik ravishda long-polling rejimida ishga tushadi (agar `USE_WEBHOOK=true` qilinmagan bo'lsa) va Telegram'da darhol javob beradi

### Webhook rejimi (production uchun tavsiya etiladi)

Agar serveringiz doimiy ishlaydigan ochiq domenga ega bo'lsa (masalan,
`https://siz-domen.uz`), long-polling o'rniga webhook ishlatish samaraliroq:

```env
USE_WEBHOOK=true
```

So'ngra Telegram'ga webhook manzilini bir marta o'rnatib qo'ying:

```bash
curl "https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://siz-domen.uz/api/telegram-webhook"
```

Shundan keyin barcha Telegram yangilanishlari `/api/telegram-webhook`
orqali to'g'ridan-to'g'ri FastAPI'ga keladi.

### Docker bilan (ixtiyoriy)

Agar Docker ishlatmoqchi bo'lsangiz, oddiy misol:

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "3000"]
```

```bash
docker build -t aiedutizim .
docker run -p 3000:3000 --env-file .env aiedutizim
```

## Frontendni qayta build qilish

`dist/` papkasi — GitHub'dagi React loyihasining tayyor build natijasi.
Agar kelajakda frontend manba kodini (React, `src/`) yangilasangiz, uni
qayta build qilib shu papkaga almashtirishingiz kerak:

```bash
# 1. Asl frontend repozitoriyasini oling (yoki GitHub'dan yangi zip yuklab oling)
git clone https://github.com/shohdonar-droid/AIEDUTIZIM.git
cd AIEDUTIZIM

# 2. Bog'liqliklarni o'rnating va build qiling
npm install
npx vite build

# 3. Natijani Python loyihaga ko'chiring
rm -rf /path/to/pybackend/dist/*
cp -r dist/* /path/to/pybackend/dist/
```

Frontend nisbiy yo'llardan foydalanadi (`fetch('/api/gemini')`,
`fetch('/api/chat')` va h.k.), shuning uchun u va Python backend bitta
domenda ishlaganda hech qanday CORS sozlamasi kerak emas — build
qilingandan keyin shunchaki nusxalab qo'yish kifoya.

## Asosiy imkoniyatlar

Quyidagilarning barchasi Python tomonida to'liq ishlaydi:

**Backend (`/api/*`):**
- `generateDynamicTest` — mavzu bo'yicha test savollarini AI orqali generatsiya qilish
- `generatePresentation` — taqdimot strukturasini (slaydlar, speech-note'lar) generatsiya qilish
- `generateDocument` — kurs ishi, tezis, maqola, CV, dars ishlanma, tarjima, hisobot generatsiyasi
- `generateDynamicCourse` — modul asosidagi o'quv kursi generatsiyasi
- `/api/chat` — tizim statistikasi va function-calling vositalari bilan admin AI agenti
- Kalitlarni avtomatik aylantirish (bir Gemini kaliti limiti tugasa, keyingisiga o'tadi)
- JSON javoblarni mustahkam qayta ishlash (bracket-extraction, kesilgan massivlarni tuzatish)

**Telegram bot:**
- To'liq autentifikatsiya (login/parol), profil, balans tizimi
- AI Yordamchi: Slayd, Kurs ishi, Tezis, Maqola, Dars ishlanma, Test, Tarjimon, CV — har biri ko'p bosqichli dialog (wizard) orqali
- **💬 Savol-javob** — alohida erkin-suhbat rejimi (istalgan o'quv mavzusida AI bilan to'g'ridan-to'g'ri muloqot)
- Haqiqiy `.docx` (GOST formatlashgan: sahifa raqami, to'g'ri margin, sarlavha varag'i) va `.pptx` fayllar yaratish
- Admin paneli: statistika, e'lon yuborish, javobsiz murojaatlar, foydalanuvchi boshqaruvi
- Referal tizimi, tug'ilgan kun tabriklari, balans va to'lov integratsiyasi

**Frontend:**
- To'liq AIEDUTIZIM veb-ilovasi (talaba/o'qituvchi/admin dashboard'lari, testlar, sertifikatlar, kurs ishi konstruktori va h.k.) — o'zgarishsiz, GitHub'dagi original holatda

## Muhim eslatmalar va cheklovlar

1. **Gemini model nomlari** — joriy versiyada `gemini-3.5-flash`,
   `gemini-3.1-flash-lite`, `gemini-3.1-pro-preview` ishlatiladi
   (`backend/gemini_client.py` ichidagi `_MODEL_OPTIONS`). Agar Google
   tomonidan model nomlari o'zgartirilsa, shu joyni yangilang.
2. **Firestore shartli ishlash** — agar Firestore ulanmagan bo'lsa, login,
   balans, statistika va admin function-call vositalari ishlamaydi, lekin
   bot yiqilmaydi — shunchaki tegishli xabarlarni qaytaradi.
3. **Taqdimot rasm provayderi** — slaydlar uchun rasm olishda ochiq
   `pollinations.ai` API'si ishlatiladi. Agar boshqa provayder (Unsplash,
   DALL·E va h.k.) kerak bo'lsa, `telegram_bot/presentation_generation.py`
   ichidagi `_get_slide_image_url` va `_download_image` funksiyalarini
   o'zgartiring.
4. **Lokal holat fayllari** — bot ishlash vaqtida bir nechta JSON fayllar
   yozadi (`PersistentMap` orqali): `telegram_local_cache.json`,
   `telegram_ai_active.json`, `telegram_ai_service_states.json`,
   `telegram_wizard_states.json`, `telegram_custom_menus.json`,
   `telegram_users_list.json`, `admin_telegram_ids.json`,
   `telegram_stats_cache.json`. Bularni `.gitignore` ga qo'shish tavsiya
   etiladi — production'da ko'p nusxali (replica) serverlar ishlatsangiz,
   bu fayllar o'rniga to'liq Firestore-ga tayanish yaxshiroq.
5. **To'lov integratsiyasi (Click/Payme)** — `/api/payment/prepare` va
   `/api/payment/callback/{provider}` skeletlari mavjud, ammo imzo
   tekshirish (signature verification) va haqiqiy provayder integratsiyasi
   joylashtirilmagan — buni production uchun albatta to'ldiring.

## Nosozliklarni bartaraf etish

**"Gemini API kaliti topilmadi" xatosi** — `.env` faylida
`GEMINI_API_KEY` yoki `GEMINI_API_KEYS` to'g'ri o'rnatilganini tekshiring.
`GET /api/debug-gemini` orqali tizim qaysi muhit o'zgaruvchilarini
ko'rganini tekshirib ko'rishingiz mumkin.

**Bot Telegram'da javob bermayapti** — `TELEGRAM_BOT_TOKEN` to'g'riligini
va `USE_WEBHOOK=false` bo'lsa internet ulanishi orqali Telegram serverlariga
chiqish borligini tekshiring. Server konsolida
`[Telegram Bot] Starting polling...` xabari ko'rinishi kerak.

**Frontend ochilmayapti / oq ekran** — `dist/` papkasi to'liq joylashganini
(`index.html`, `assets/`, `manifest.json`) tekshiring. Brauzer konsolida
404 xatolari bo'lsa, frontendni qaytadan build qilib almashtiring (yuqoridagi
bo'limga qarang).

**Ma'lumotlar bazasi xatosi** — `GET /api/db-health` orqali PostgreSQL
ulanishini tekshirishingiz mumkin.
