"""
FastAPI backend application.
Python equivalent of server.ts.

Run with:
    uvicorn backend.main:app --host 0.0.0.0 --port 3000
"""
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

load_dotenv()

from . import prompts
from .auth import get_or_create_firestore_user, verify_google_token
from .database import get_db_pool
from .gemini_client import (
    clear_keys_cache,
    generate_content_with_rotation,
    get_gemini_keys_pool,
    sync_gemini_keys_with_firestore,
)
from .kursishi import generate_kurs_ishi_multi_step
from .utils import parse_json_response

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("main")

app = FastAPI(title="AIEDUTIZIM Backend")

MODEL_NAME = "gemini-3.5-flash"

# --- Vaqtinchalik Test Foydalanuvchilari (Local/Railway test uchun) ---
TEST_USERS = {
    "Elyorbek": {"password": "1104aA", "role": "admin", "displayName": "Elyorbek"},
    "shahzoda": {"password": "uy1234", "role": "student", "displayName": "Shahzoda"},
    "u00001": {"password": "84tolx", "role": "student", "displayName": "Talaba 00001"},
    "admin": {"password": "latofat", "role": "admin", "displayName": "Admin"},
    "latofat": {"password": "123456", "role": "teacher", "displayName": "Latofat"},
    "ortiqov": {"password": "123456", "role": "teacher", "displayName": "Ortiqov"},
    "uy_admin": {"password": "uy_password", "role": "teacher", "displayName": "UY"},
    "uy": {"password": "uy1234", "role": "student", "displayName": "Talaba"},
}



# ---------------------------------------------------------------------------
# /api/health
# ---------------------------------------------------------------------------
@app.get("/api/health")
async def health():
    keys = [k for k in os.environ.keys() if "GEMINI" in k or "API" in k]
    return {"status": "ok", "keysFound": keys, "poolSize": len(get_gemini_keys_pool())}


# ---------------------------------------------------------------------------
# /api/db-health
# ---------------------------------------------------------------------------
@app.get("/api/db-health")
async def db_health():
    try:
        pool = await get_db_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow("SELECT NOW() as current_time, version() as version")
        return {
            "status": "ok",
            "databaseTime": row["current_time"].isoformat() if row else None,
            "databaseVersion": row["version"] if row else None,
        }
    except Exception as exc:  # noqa: BLE001
        logger.error("[DB Health] Error: %s", exc)
        raise HTTPException(status_code=500, detail={"status": "fail", "error": str(exc)})


# ---------------------------------------------------------------------------
# /api/auth/google  — verify Firebase Google ID token
# ---------------------------------------------------------------------------
@app.post("/api/auth/google")
async def auth_google(request: Request):
    """
    Frontend sends the Firebase ID token it received after Google Sign-In.
    Backend verifies it, upserts the user in Firestore, and returns user info.

    Request body:  { "idToken": "<firebase-id-token>" }
    Response:      { "uid": ..., "email": ..., "displayName": ...,
                    "photoURL": ..., "role": ..., "isNew": bool }
    """
    try:
        body = await request.json()
        id_token: str | None = body.get("idToken")
        if not id_token:
            raise HTTPException(status_code=400, detail={"error": "idToken maydoni kerak."})

        decoded = verify_google_token(id_token)
        user_data = await get_or_create_firestore_user(decoded)

        # Return safe, serialisable fields (strip Firestore sentinel objects)
        return {
            "uid":         user_data.get("uid"),
            "email":       user_data.get("email"),
            "displayName": user_data.get("displayName"),
            "photoURL":    user_data.get("photoURL"),
            "role":        user_data.get("role", "student"),
            "subscription":user_data.get("subscription", "free"),
            "coinsBalance":user_data.get("coinsBalance", 0),
            "isNew":       user_data.get("isNew", False),
        }
    except Exception as exc:
        logger.error("[Auth Google] Error: %s", exc)

        # --- Fallback: Berilgan matndagi login/parollarni tekshirish (Test rejimi) ---
        try:
            body = await request.json()
            id_token = body.get("idToken")
            # idToken o'rniga login/parol kelgan bo'lishi mumkin (manual test)
            # Yoki kelajakda login/pass endpoint alohida qilinishi kkerak
            # Hozircha /api/auth/google ga faqat Firebase token kutiladi.
            pass
        except: pass

        raise HTTPException(
            status_code=401,
            detail={"error": f"Token tekshirishda xatolik: {exc}"}
        )



@app.post("/api/auth/login")
async def auth_login(request: Request):
    """
    Standard login with username and password.
    Checks Firestore first, then falls back to TEST_USERS for quick testing.
    """
    try:
        body = await request.json()
        login = body.get("login")
        password = body.get("password")
        role_type = body.get("role", "student") # admin, teacher, staff, student

        if not login or not password:
            raise HTTPException(status_code=400, detail={"error": "Login va parol kerak."})

        # 1. Firestore dan qidirish
        user_data = None
        db = None
        try:
            from telegram_bot.firebase_client import get_db, field_filter
            db = get_db()
        except: pass

        if db:
            try:
                query = db.collection("users").where(field_filter("login", "==", login)).limit(1)
                docs = await query.get()
                if docs:
                    d = docs[0].to_dict()
                    if d.get("password") == password:
                        user_data = d
                        user_data["uid"] = docs[0].id
            except Exception as e:
                logger.warning("[Auth Login] Firestore check failed: %s", e)

        # 2. Hardcoded fallback (loyihani test qilish uchun siz bergan loginlar)
        if not user_data and login in TEST_USERS:
            if TEST_USERS[login]["password"] == password:
                user_data = {
                    "uid": f"test_{login}",
                    "login": login,
                    "displayName": TEST_USERS[login]["displayName"],
                    "role": TEST_USERS[login]["role"],
                    "subscription": "premium",
                    "coinsBalance": 1000,
                }
                logger.info("[Auth Login] Logged in via TEST_USERS fallback: %s", login)

        if not user_data:
            raise HTTPException(status_code=401, detail={"error": "Login yoki parol xato."})

        # Foydalanuvchi roli tanlangan bo'limga mos kelishini tekshirish (ixtiyoriy)
        # if user_data.get("role") != role_type and not (user_data.get("role") == "admin"):
        #    ...

        return {
            "uid":         user_data.get("uid"),
            "email":       user_data.get("email", ""),
            "displayName": user_data.get("displayName"),
            "photoURL":    user_data.get("photoURL", ""),
            "role":        user_data.get("role", "student"),
            "subscription":user_data.get("subscription", "free"),
            "coinsBalance":user_data.get("coinsBalance", 0),
            "token":       "mock_token_" + user_data.get("uid") # SPA uchun vaqtinchalik token
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("[Auth Login] Error: %s", exc)
        raise HTTPException(status_code=500, detail={"error": f"Server xatoligi: {str(exc)}"})


@app.post("/api/auth/verify-token")
async def auth_verify_token(request: Request):
    """
    Lightweight endpoint — just checks if a token is valid.
    Useful for protected page guards on the frontend.

    Request body:  { "idToken": "<firebase-id-token>" }
    Response:      { "valid": true, "uid": "..." }
    """
    try:
        body = await request.json()
        id_token: str | None = body.get("idToken")
        if not id_token:
            raise HTTPException(status_code=400, detail={"error": "idToken maydoni kerak."})

        decoded = verify_google_token(id_token)
        return {"valid": True, "uid": decoded["uid"], "email": decoded.get("email")}
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("[Auth Verify] Invalid token: %s", exc)
        raise HTTPException(status_code=401, detail={"valid": False, "error": str(exc)})


# ---------------------------------------------------------------------------
# Payment integration placeholder (Click/Payme)
# ---------------------------------------------------------------------------
@app.post("/api/payment/prepare")
async def payment_prepare(request: Request):
    body = await request.json()
    amount = body.get("amount")
    user_id = body.get("userId")
    provider = body.get("provider")

    logger.info("Preparing %s payment for user %s: %s UZS", provider, user_id, amount)

    return {
        "status": "success",
        "paymentUrl": "https://aiedutizim.vercel.app/profile",
        "message": "To'lov tayyorlandi. Iltimos, profil sahifasida to'lovni yakunlang.",
    }


@app.post("/api/payment/callback/{provider}")
async def payment_callback(provider: str, request: Request):
    body = await request.json()
    logger.info("Received %s payment callback: %s", provider, body)

    # Verify signature, check transaction status, and update user balance in
    # Firestore. This endpoint should be accessible by Click/Payme servers.

    return {"status": "ok"}


# ---------------------------------------------------------------------------
# /api/health-ai
# ---------------------------------------------------------------------------
@app.get("/api/health-ai")
async def health_ai():
    try:
        logger.info("[Health AI] Testing Gemini connectivity...")
        pool = get_gemini_keys_pool()
        if not pool:
            raise HTTPException(status_code=500, detail={"status": "fail", "error": "No API keys found in pool."})

        response = await generate_content_with_rotation(
            model="gemini-3.5-flash",
            contents="Salom, bu test xabari. Iltimos 'OK' deb javob bering.",
        )

        return {
            "status": "ok",
            "keysInPool": len(pool),
            "modelResponse": response.text or "No text property",
        }
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        logger.error("[Health AI] Error: %s", exc)
        raise HTTPException(status_code=500, detail={"status": "fail", "error": str(exc)})


# ---------------------------------------------------------------------------
# /api/debug-gemini
# ---------------------------------------------------------------------------
@app.get("/api/debug-gemini")
async def debug_gemini():
    pool = get_gemini_keys_pool()
    env_vars = [
        k for k in os.environ.keys()
        if "GEMINI" in k or "GOOGLE" in k or "API_KEY" in k or "VITE_" in k
    ]
    masked_keys = [f"{k[:6]}...{k[-4:]}" for k in pool]

    env_type = "Vercel" if os.environ.get("VERCEL") == "1" else ("Render" if os.environ.get("RENDER") == "true" else "Other")

    return {
        "status": "debug",
        "envType": env_type,
        "envVarsFound": env_vars,
        "poolSize": len(pool),
        "maskedKeysInPool": masked_keys,
    }


# ---------------------------------------------------------------------------
# Telegram webhook
# ---------------------------------------------------------------------------
@app.post("/api/telegram-webhook")
async def telegram_webhook(request: Request):
    try:
        from telegram_bot.main import process_webhook_update

        body = await request.json()
        await process_webhook_update(body)
        return JSONResponse(content={"ok": True})
    except Exception as exc:  # noqa: BLE001
        logger.error("Telegram Webhook Error: %s", exc)
        raise HTTPException(status_code=500, detail="error")


# ---------------------------------------------------------------------------
# /api/gemini — main generation endpoint (test/presentation/document/course)
# ---------------------------------------------------------------------------
@app.post("/api/gemini")
async def api_gemini(request: Request):
    body = await request.json()
    action = body.get("action")
    topic = body.get("topic")
    count = body.get("count")
    context = body.get("context")
    doc_type = body.get("docType")
    options = body.get("options") or {}

    logger.info("[API Gemini] Action: %s, Topic: %s", action, topic)

    try:
        await sync_gemini_keys_with_firestore()
        keys_pool = get_gemini_keys_pool()
        if not keys_pool:
            logger.info("[API Gemini] Keys pool is empty. Forcing full reload from environment...")
            clear_keys_cache()
            await sync_gemini_keys_with_firestore()
            keys_pool = get_gemini_keys_pool()

        if not keys_pool:
            direct_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_GENAI_API_KEY")
            if direct_key and len(direct_key) > 5:
                logger.info("[API Gemini] Using direct GEMINI_API_KEY fallback.")
                keys_pool = [direct_key]
            else:
                raise HTTPException(
                    status_code=500,
                    detail={"error": "Gemini API kaliti topilmadi. Iltimos, server sozlamalarini tekshiring."},
                )

        # -----------------------------------------------------------------
        if action == "generateDynamicTest":
            prompt = prompts.build_dynamic_test_prompt(topic, count, context)
            logger.info("[API Gemini] Generating test for topic: %s, count: %s", topic, count)
            try:
                response = await generate_content_with_rotation(
                    model=MODEL_NAME,
                    contents=prompt,
                    config={
                        "maxOutputTokens": 8192,
                        "temperature": 0.1,
                        "topP": 0.95,
                        "responseMimeType": "application/json",
                        "responseSchema": prompts.DYNAMIC_TEST_SCHEMA,
                    },
                )
                if not response or not response.text:
                    raise RuntimeError("AI javob bermadi (Bo'sh matn).")

                json_result = parse_json_response(response.text, [])
                logger.info("[API Gemini] Successfully generated %d questions.", len(json_result) if isinstance(json_result, list) else 0)
                return json_result
            except Exception as err:  # noqa: BLE001
                logger.error("[API Gemini] Test generation failed: %s", err)
                raise HTTPException(status_code=500, detail={"error": f"Test yaratishda xatolik: {err}"})

        # -----------------------------------------------------------------
        elif action == "generatePresentation":
            slide_count = count or 15
            prompt = prompts.build_presentation_prompt(topic, slide_count)

            response = await generate_content_with_rotation(
                model=MODEL_NAME,
                contents=prompt,
                config={
                    "maxOutputTokens": 8192,
                    "temperature": 0.8,
                    "topP": 0.95,
                    "responseMimeType": "application/json",
                    "responseSchema": prompts.PRESENTATION_SCHEMA,
                },
            )
            return parse_json_response(response.text, prompts.PRESENTATION_DEFAULT)

        # -----------------------------------------------------------------
        elif action == "generateDocument":
            if doc_type == "kurs_ishi":
                final_json = await generate_kurs_ishi_multi_step(topic, options)
            else:
                builder = prompts.DOC_TYPE_PROMPT_BUILDERS.get(doc_type)
                prompt = builder(topic, options) if builder else ""

                response = await generate_content_with_rotation(
                    model="gemini-3.5-flash",
                    contents=prompt,
                    config={
                        "maxOutputTokens": 16384,
                        "temperature": 0.9,
                        "topP": 1,
                        "responseMimeType": "application/json",
                        "responseSchema": prompts.GENERIC_DOCUMENT_SCHEMA,
                    },
                )
                final_json = parse_json_response(response.text, {})

            return final_json

        # -----------------------------------------------------------------
        elif action == "generateDynamicCourse":
            prompt = prompts.build_dynamic_course_prompt(topic)

            response = await generate_content_with_rotation(
                model=MODEL_NAME,
                contents=prompt,
                config={
                    "maxOutputTokens": 16384,
                    "temperature": 0.8,
                    "topP": 0.95,
                    "responseMimeType": "application/json",
                    "responseSchema": prompts.DYNAMIC_COURSE_SCHEMA,
                },
            )
            return parse_json_response(response.text, {})

        else:
            raise HTTPException(status_code=400, detail={"error": "Noma'lum amal"})

    except HTTPException:
        raise
    except Exception as error:  # noqa: BLE001
        logger.error("[Backend Gemini API Error]: %s", error)
        raise HTTPException(status_code=500, detail={"error": str(error) or "Xatolik yuz berdi"})


# ---------------------------------------------------------------------------
# /api/raw-gemini
# ---------------------------------------------------------------------------
@app.post("/api/raw-gemini")
async def raw_gemini(request: Request):
    body = await request.json()
    prompt = body.get("prompt")
    model = body.get("model")

    try:
        await sync_gemini_keys_with_firestore()
        keys_pool = get_gemini_keys_pool()
        if not keys_pool:
            raise HTTPException(status_code=500, detail={"error": "Gemini API kalitlari topilmadi."})

        response = await generate_content_with_rotation(model=model or "gemini-3.5-flash", contents=prompt)
        return {"text": response.text}
    except HTTPException:
        raise
    except Exception as error:  # noqa: BLE001
        logger.error("[Backend Raw Gemini API Error]: %s", error)
        raise HTTPException(status_code=500, detail={"error": str(error) or "Barcha kalitlar limiti tugagan bo'lishi mumkin"})


# ---------------------------------------------------------------------------
# /api/chat
# ---------------------------------------------------------------------------
@app.post("/api/chat")
async def api_chat(request: Request):
    body = await request.json()
    prompt = body.get("prompt")
    history = body.get("history")
    user_name = body.get("userName")
    is_admin_mode = bool(body.get("isAdminMode"))
    system_context = body.get("systemContext")
    function_responses = body.get("functionResponses")
    last_function_call = body.get("lastFunctionCall")
    last_model_parts = body.get("lastModelParts")

    try:
        await sync_gemini_keys_with_firestore()
        keys_pool = get_gemini_keys_pool()
        if not keys_pool:
            raise HTTPException(status_code=500, detail={"error": "Gemini API kaliti topilmadi (Serverda sozlanmagan)."})

        system_instruction = prompts.build_chat_system_instruction(user_name, is_admin_mode, system_context)

        req_contents: list[dict] = []
        if history and isinstance(history, list):
            for msg in history:
                if msg.get("role") in ("user", "model"):
                    text_val = ""
                    if isinstance(msg.get("text"), str) and msg["text"].strip():
                        text_val = msg["text"].strip()
                    elif isinstance(msg.get("parts"), list) and msg["parts"]:
                        part0 = msg["parts"][0]
                        if isinstance(part0, str):
                            text_val = part0
                        elif isinstance(part0, dict) and part0.get("text"):
                            text_val = part0["text"]
                    if text_val:
                        req_contents.append({"role": msg["role"], "parts": [{"text": text_val}]})

        if prompt and prompt.strip():
            req_contents.append({"role": "user", "parts": [{"text": prompt.strip()}]})

        if last_model_parts and isinstance(last_model_parts, list):
            req_contents.append({"role": "model", "parts": last_model_parts})
        elif last_function_call:
            req_contents.append({"role": "model", "parts": [{"functionCall": last_function_call}]})

        if function_responses and isinstance(function_responses, list) and len(function_responses) > 0:
            fn_parts = []
            for r in function_responses:
                fn_parts.append({
                    "functionResponse": {
                        "name": r.get("name"),
                        "response": {"result": r.get("response")},
                    }
                })
            req_contents.append({"role": "user", "parts": fn_parts})

        tools = prompts.ADMIN_TOOLS if is_admin_mode else []

        response = await generate_content_with_rotation(
            model="gemini-3.5-flash",
            contents=req_contents,
            config={
                "maxOutputTokens": 4096,
                "temperature": 0.7,
                "systemInstruction": system_instruction,
                "tools": tools if tools else None,
            },
        )

        # Check if model asks for a function call
        if response.function_calls:
            call = response.function_calls[0]
            call_name = getattr(call, "name", None) or call.get("name")
            call_args = getattr(call, "args", None) or call.get("args")
            model_parts = [{"functionCall": {"name": call_name, "args": call_args}}]
            return {
                "isFunctionCall": True,
                "functionCall": {"name": call_name, "args": call_args},
                "modelParts": model_parts,
            }

        reply_text = response.text or ""
        if not reply_text:
            raise RuntimeError("Sun'iy intellektdan bo'sh javob qaytdi. Iltimos, qaytadan urinib ko'ring.")

        return {"reply": reply_text}

    except HTTPException:
        raise
    except Exception as error:  # noqa: BLE001
        err_msg = str(error) or "Noma'lum xato"
        logger.error("[Gemini API Endpoint Error] %s %s", body.get("action", "unknown"), err_msg)

        if "API key not valid" in err_msg or "API_KEY_INVALID" in err_msg:
            err_msg = "API kaliti yaroqsiz. Iltimos, AI Studio sozlamalari orqali to'g'ri Gemini API kalitini o'rnating."
        elif "429" in err_msg or "quota" in err_msg or "RESOURCE_EXHAUSTED" in err_msg:
            err_msg = "Hozirda aqlli yordamchimiz biroz band yoki tanaffusda ☕️. Iltimos, bir necha daqiqadan so'ng qayta so'rab ko'ring. Tez orada u sizga bajonidil yordam beradi!"
        elif "503" in err_msg or "504" in err_msg:
            err_msg = "Tarmoq xatosi yoki server o'ta band (API 503). Qayta urinib ko'ring."

        raise HTTPException(status_code=500, detail={"error": err_msg, "rawError": str(error)})


# ---------------------------------------------------------------------------
# Static file serving (production SPA build) — mirrors the
# `app.use(express.static(distPath))` + catch-all fallback in server.ts
# ---------------------------------------------------------------------------
_DIST_PATH = Path(__file__).resolve().parent.parent / "dist"
if _DIST_PATH.is_dir():
    # Vite-built JS/CSS chunks
    app.mount("/assets", StaticFiles(directory=str(_DIST_PATH / "assets")), name="assets")

    # Root-level static files that ship alongside index.html (manifest.json,
    # sw.js, favicon, etc.) — served directly if present on disk.
    @app.get("/{filename}", include_in_schema=False)
    async def root_static_file(filename: str):
        candidate = _DIST_PATH / filename
        if candidate.is_file():
            return FileResponse(str(candidate))
        # Not a known static file -> fall through to the SPA index (client-side route)
        return FileResponse(str(_DIST_PATH / "index.html"))

    # Catch-all for client-side React Router paths (e.g. /courses/123, /admin/users).
    # Placed last so it never shadows the /api/* routes registered above.
    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        return FileResponse(str(_DIST_PATH / "index.html"))


# ---------------------------------------------------------------------------
# Startup: launch the Telegram bot (long polling) unless USE_WEBHOOK=true
# ---------------------------------------------------------------------------
@app.on_event("startup")
async def on_startup():
    if os.environ.get("USE_WEBHOOK", "false").lower() != "true":
        try:
            from telegram_bot.main import launch_bot_polling
            import asyncio
            asyncio.create_task(launch_bot_polling())
            logger.info("Telegram bot polling task scheduled.")
        except Exception as exc:  # noqa: BLE001
            logger.warning("Could not start Telegram bot: %s", exc)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "3000")), reload=True)
