"""Save the Google refresh token in MongoDB after /drive_login.

The token never goes through chat and is never printed. MongoDB keeps it
across Koyeb redeploys, so the owner taps Allow only once.
"""
import time

import config

_client = None


def _collection():
    global _client
    if not config.MONGODB_URI:
        raise RuntimeError("MONGODB_URI is missing")
    if _client is None:
        from pymongo import MongoClient

        _client = MongoClient(
            config.MONGODB_URI, serverSelectionTimeoutMS=10000
        )
    return _client.get_default_database(
        "tg_to_drive"
    )["google_oauth"]


def save_refresh_token(refresh_token):
    _collection().update_one(
        {"_id": "owner"},
        {"$set": {"refresh_token": refresh_token,
                  "updated_at": int(time.time())}},
        upsert=True,
    )


def load_refresh_token():
    if not config.MONGODB_URI:
        return ""
    try:
        doc = _collection().find_one({"_id": "owner"})
    except Exception:
        return ""
    return (doc or {}).get("refresh_token", "") or ""
