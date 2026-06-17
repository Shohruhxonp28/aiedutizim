# AIEDUTIZIM — Backend va Telegram Bot (Python versiyasi)

Bu loyiha asl **AIEDUTIZIM** repozitoriyasining backend (`server.ts`) va
Telegram bot (`telegram.ts`) qismlarining to'liq Python'ga o'tkazilgan
versiyasidir.

> **Eslatma:** Frontend (`src/`, React + Vite) bu portga kiritilmagan —
> u alohida ishlaydigan SPA bo'lib qoladi va shu backend bilan
> `/api/...` so'rovlari orqali ishlashda davom etadi.

## Texnologiyalar mosligi

| TypeScript (asl) | Python (bu loyiha) |
|---|---|
| Express.js | **FastAPI** |
| node-postgres (`pg`) | **asyncpg** |
| `@google/genai` | **google-genai** (`google.genai` SDK) |
| Telegraf (Telegram bot) | **aiogram 3.x** |
| Firebase Admin SDK (Firestore) | **google-cloud-firestore** (`AsyncClient`) |
| pptxgenjs | **python-pptx** |
| docx (server-side Word generation) | **python-docx** |

## Loyiha tuzilishi

```
pybackend/
├── backend/                  # FastAPI backend (server.ts ekvivalenti)
│   ├── main.py                # Barcha /api/* route'lar
│   ├── gemini_client.py       # Gemini API kalitlarini aylantirish (rotation)
│   ├── database.py            # PostgreSQL ulanish pool'i
│   ├── kursishi.py             # Ko'p bosqichli kurs ishi generatori
│   ├── prompts.py              # Barcha AI promptlar va JSON sxemalar
│   └── utils.py
│
├── telegram_bot/              # Telegram bot (telegram.ts ekvivalenti)
│   ├── main.py                  # aiogram Dispatcher, barcha handlerlar
│   ├── config.py                # Sozlamalar, AI narxlari, token
│   ├── state.py                  # PersistentMap — fayl + Firestore holat saqlash
│   ├── firebase_client.py        # Firestore AsyncClient wrapper
│   ├── auth.py                    # getAuthedUser, balans tekshirish
│   ├── keyboards.py                # Reply keyboard generatorlari
│   ├── wizard.py                    # Ko'p bosqichli AI xizmat dialoglari
│   ├── document_generation.py        # .docx fayl generatsiyasi (python-docx)
│   ├── presentation_generation.py     # .pptx fayl generatsiyasi (python-pptx)
│   ├── system_context.py               # Tizim statistikasi (AI uchun)
│   ├── ai_tools.py                      # Admin AI agentining function-call'lari
│   └── utils.py                          # Umumiy yordamchi funksiyalar
│
├── requirements.txt
└── .env.example
```

## O'rnatish

```bash
cd pybackend
pip install -r requirements.txt
cp .env.example .env
# .env faylini to'ldiring: TELEGRAM_BOT_TOKEN, GEMINI_API_KEY, DATABASE_URL,
# va Firestore credential (GOOGLE_APPLICATION_CREDENTIALS yoki
# FIREBASE_SERVICE_ACCOUNT_JSON)
```

## Ishga tushirish

Backend (FastAPI) ham, Telegram bot ham **bitta process** ichida ishlaydi —
FastAPI ishga tushganda (`startup` hodisasi orqali) bot avtomatik ravishda
long-polling rejimida ishga tushadi (agar `USE_WEBHOOK=true` qilib
qo'yilmagan bo'lsa):

```bash
uvicorn backend.main:app --host 0.0.0.0 --port 3000
```

Agar webhook rejimida ishlatmoqchi bo'lsangiz (`USE_WEBHOOK=true`),
Telegramga `https://domeningiz.uz/api/telegram-webhook` manzilini
webhook qilib o'rnating — bu FastAPI route avtomatik ravishda
yangilanishlarni botga yetkazadi.

## Muhim eslatmalar

1. **Gemini model nomlari**: asl loyihada boshqa model nomi ishlatilgan
   bo'lsa, joriy mavjud model nomlariga moslang
   (`gemini_client.py` ichidagi `_MODEL_OPTIONS`).
2. **Firestore**: agar `GOOGLE_APPLICATION_CREDENTIALS` yoki
   `FIREBASE_SERVICE_ACCOUNT_JSON` berilmasa, barcha Firestore-ga bog'liq
   funksiyalar (login, balans, statistikalar, admin function-call'lari)
   `None` qaytaradi va botning shu qismlari sokin tarzda o'chirilgan holatda
   ishlaydi (xato bermaydi, lekin "ulanmagan" deb javob beradi) — bu xuddi
   asl TypeScript kodidagi `if (db) {...}` shartlariga mos keladi.
3. **Rasm generatsiyasi (taqdimotlar uchun)**: rasm generatsiya qilish
   uchun ochiq `pollinations.ai` API'si ishlatildi — agar sizda boshqa
   provayder (masalan, Unsplash, DALL-E) bo'lsa, `presentation_generation.py`
   ichidagi `_get_slide_image_url` va `_download_image` funksiyalarini
   almashtiring.

## Bog'liq fayllar

Bot ishlash vaqtida bir nechta local JSON fayllarni yozadi (PersistentMap
orqali) — bular `.gitignore` qilinishi tavsiya etiladi:
`telegram_local_cache.json`, `telegram_ai_active.json`,
`telegram_ai_service_states.json`, `telegram_wizard_states.json`,
`telegram_custom_menus.json`, `telegram_users_list.json`,
`admin_telegram_ids.json`, `telegram_stats_cache.json`.
