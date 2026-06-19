"""
Firebase Admin SDK initialization and Google ID Token verification.

Usage:
    from .auth import verify_google_token, get_or_create_user

The frontend should:
  1. Sign in with Google via Firebase JS SDK  -> get idToken
  2. POST /api/auth/google  { "idToken": "..." }
  3. Backend verifies the token and returns user info (+ optional JWT / session)
"""
import json
import logging
import os
from typing import Optional

import firebase_admin
from firebase_admin import auth as firebase_auth
from firebase_admin import credentials, firestore

logger = logging.getLogger("auth")

_firebase_app: Optional[firebase_admin.App] = None


def _init_firebase() -> firebase_admin.App:
    """Lazily initialise the Firebase Admin SDK (called once)."""
    global _firebase_app
    if _firebase_app is not None:
        return _firebase_app

    # -----------------------------------------------------------------------
    # Priority 1 – full service-account JSON string stored in env var
    # -----------------------------------------------------------------------
    json_str = os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON")
    if json_str:
        try:
            service_account_info = json.loads(json_str)
            cred = credentials.Certificate(service_account_info)
            _firebase_app = firebase_admin.initialize_app(cred)
            logger.info("[Auth] Firebase initialised from FIREBASE_SERVICE_ACCOUNT_JSON env var.")
            return _firebase_app
        except Exception as exc:
            logger.warning("[Auth] Failed to parse FIREBASE_SERVICE_ACCOUNT_JSON: %s", exc)

    # -----------------------------------------------------------------------
    # Priority 2 – path to service-account JSON file
    # -----------------------------------------------------------------------
    creds_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if creds_path and os.path.isfile(creds_path):
        cred = credentials.Certificate(creds_path)
        _firebase_app = firebase_admin.initialize_app(cred)
        logger.info("[Auth] Firebase initialised from GOOGLE_APPLICATION_CREDENTIALS: %s", creds_path)
        return _firebase_app

    # -----------------------------------------------------------------------
    # Priority 3 – application default credentials (Cloud Run / GCE etc.)
    # -----------------------------------------------------------------------
    project_id = os.environ.get("FIREBASE_PROJECT_ID")
    cred = credentials.ApplicationDefault()
    _firebase_app = firebase_admin.initialize_app(
        cred,
        {"projectId": project_id} if project_id else {},
    )
    logger.info("[Auth] Firebase initialised with ApplicationDefault credentials.")
    return _firebase_app


def get_firebase_app() -> firebase_admin.App:
    """Return (and lazily create) the singleton Firebase app."""
    return _init_firebase()


# ---------------------------------------------------------------------------
# Token verification
# ---------------------------------------------------------------------------

def verify_google_token(id_token: str) -> dict:
    """
    Verify a Firebase/Google ID token.

    Returns the decoded token payload dict on success.
    Raises firebase_admin.auth.InvalidIdTokenError (or subclasses) on failure.
    """
    app = get_firebase_app()
    decoded = firebase_auth.verify_id_token(id_token, app=app)
    return decoded


# ---------------------------------------------------------------------------
# User helpers (Firestore)
# ---------------------------------------------------------------------------

async def get_or_create_firestore_user(decoded_token: dict) -> dict:
    """
    Read / create a user document in Firestore based on the verified token.

    Returns a plain dict with the user's stored data.
    """
    app = get_firebase_app()
    db = firestore.client(app=app)

    uid: str = decoded_token["uid"]
    email: str = decoded_token.get("email", "")
    name: str = decoded_token.get("name", email.split("@")[0] if email else uid)
    photo: str = decoded_token.get("picture", "")

    user_ref = db.collection("users").document(uid)
    user_doc = user_ref.get()

    if user_doc.exists:
        existing = user_doc.to_dict() or {}
        # Freshen the profile fields that may have changed
        updated_fields = {
            "lastLoginAt": firestore.SERVER_TIMESTAMP,
            "email": email,
            "displayName": name,
            "photoURL": photo,
        }
        user_ref.update(updated_fields)
        return {**existing, **updated_fields, "uid": uid, "isNew": False}
    else:
        new_user = {
            "uid": uid,
            "email": email,
            "displayName": name,
            "photoURL": photo,
            "createdAt": firestore.SERVER_TIMESTAMP,
            "lastLoginAt": firestore.SERVER_TIMESTAMP,
            "role": "student",          # default role
            "subscription": "free",     # default plan
            "coinsBalance": 0,
        }
        user_ref.set(new_user)
        logger.info("[Auth] New user created in Firestore: uid=%s email=%s", uid, email)
        return {**new_user, "isNew": True}
