"""Google Drive upload: OAuth refresh-token, token.pickle, or service account.

Uploads are resumable and chunked (16 MB), so RAM stays low even for
multi-GB files. This module is synchronous; bot.py runs it in a thread.
"""
import base64
import json
import logging
import mimetypes
import os
import pickle
import threading
import time

import config
import oauth_store

log = logging.getLogger("tg2drive.drive")
SCOPES = ["https://www.googleapis.com/auth/drive"]
CHUNK_SIZE = 16 * 1024 * 1024


class UploadCancelled(Exception):
    pass


class DriveError(Exception):
    pass


def _credentials():
    # Option 1: OAuth refresh token (personal Drive). Token comes from
    # GOOGLE_REFRESH_TOKEN env, or from MongoDB after /drive_login.
    refresh_token = config.GOOGLE_REFRESH_TOKEN or oauth_store.load_refresh_token()
    if config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET and refresh_token:
        from google.oauth2.credentials import Credentials

        return Credentials(
            token=None,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=config.GOOGLE_CLIENT_ID,
            client_secret=config.GOOGLE_CLIENT_SECRET,
            scopes=SCOPES,
        )

    # Option 2: token.pickle (base64 env var or file), AZML/WZML style.
    creds = None
    if config.TOKEN_PICKLE_B64:
        creds = pickle.loads(base64.b64decode(config.TOKEN_PICKLE_B64))
    elif os.path.exists("token.pickle"):
        with open("token.pickle", "rb") as fh:
            creds = pickle.load(fh)
    if creds is not None:
        if not creds.valid and creds.expired and creds.refresh_token:
            from google.auth.transport.requests import Request

            creds.refresh(Request())
        return creds

    # Option 3: service account (must upload into a Shared Drive).
    from google.oauth2 import service_account

    if config.SERVICE_ACCOUNT_JSON_B64:
        info = json.loads(base64.b64decode(config.SERVICE_ACCOUNT_JSON_B64))
        return service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
    if os.path.exists(config.SERVICE_ACCOUNT_FILE):
        return service_account.Credentials.from_service_account_file(
            config.SERVICE_ACCOUNT_FILE, scopes=SCOPES
        )

    raise DriveError(
        "Google Drive is not logged in yet. Send /drive_login to the bot "
        "and tap Allow, or set GOOGLE_REFRESH_TOKEN."
    )


def is_logged_in():
    if config.GOOGLE_REFRESH_TOKEN or oauth_store.load_refresh_token():
        return True
    return bool(
        config.TOKEN_PICKLE_B64
        or os.path.exists("token.pickle")
        or config.SERVICE_ACCOUNT_JSON_B64
        or os.path.exists(config.SERVICE_ACCOUNT_FILE)
    )


def reset_service():
    """Drop the cached Drive service after a fresh /drive_login."""
    global _service
    with _service_lock:
        _service = None


_service = None
_service_lock = threading.Lock()


def get_service():
    global _service
    with _service_lock:
        if _service is None:
            from googleapiclient.discovery import build

            _service = build("drive", "v3", credentials=_credentials(),
                             cache_discovery=False)
        return _service


def check_folder(drive_id):
    """Raise DriveError with a clear message if the folder is not usable."""
    if not drive_id or drive_id == "root":
        return
    from googleapiclient.errors import HttpError

    try:
        get_service().files().get(
            fileId=drive_id, fields="id,name,mimeType", supportsAllDrives=True
        ).execute()
    except HttpError as exc:
        raise DriveError(
            f"Drive folder ID is not accessible ({exc.resp.status}). "
            "Check GDRIVE_ID and that this Drive account can open that folder."
        ) from exc


def find_duplicate(name, drive_id):
    """Return an existing file dict with the same name in the folder, or None."""
    safe = name.replace("\\", "\\\\").replace("'", "\\'")
    query = f"name = '{safe}' and trashed = false"
    if drive_id and drive_id != "root":
        query += f" and '{drive_id}' in parents"
    result = get_service().files().list(
        q=query,
        fields="files(id,name,size,webViewLink)",
        supportsAllDrives=True,
        includeItemsFromAllDrives=True,
        pageSize=1,
    ).execute()
    files = result.get("files", [])
    return files[0] if files else None


def upload_file(path, name, drive_id, progress=None, cancel_event=None,
                make_public=False):
    """
    Resumable-upload `path` to Drive folder `drive_id`.
    progress(done_bytes, total_bytes) is called from this thread.
    Returns the created file dict {id, name, size, webViewLink}.
    """
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    total = os.path.getsize(path)
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    metadata = {"name": name}
    if drive_id and drive_id != "root":
        metadata["parents"] = [drive_id]

    media = MediaFileUpload(path, mimetype=mime, resumable=True,
                            chunksize=CHUNK_SIZE)
    request = get_service().files().create(
        body=metadata,
        media_body=media,
        fields="id,name,size,webViewLink",
        supportsAllDrives=True,
    )

    response = None
    retries = 0
    while response is None:
        if cancel_event is not None and cancel_event.is_set():
            raise UploadCancelled()
        try:
            status, response = request.next_chunk()
            retries = 0
        except HttpError as exc:
            status_code = exc.resp.status if exc.resp else 0
            retryable = status_code in (403, 429, 500, 502, 503, 504)
            if not retryable or retries >= 5:
                raise DriveError(f"Drive upload failed: HTTP {status_code}") from exc
            retries += 1
            wait = min(60, 2 ** retries)
            log.warning("Drive upload HTTP %s, retry %s in %ss",
                        status_code, retries, wait)
            for _ in range(wait):
                if cancel_event is not None and cancel_event.is_set():
                    raise UploadCancelled()
                time.sleep(1)
            continue
        if status is not None and progress is not None:
            progress(status.resumable_progress, total)

    if progress is not None:
        progress(total, total)

    if make_public and response.get("id"):
        try:
            get_service().permissions().create(
                fileId=response["id"],
                body={"type": "anyone", "role": "reader"},
                supportsAllDrives=True,
            ).execute()
        except Exception:
            log.exception("Could not make uploaded file public")

    if not response.get("webViewLink") and response.get("id"):
        response["webViewLink"] = (
            f"https://drive.google.com/file/d/{response['id']}/view"
        )
    return response
