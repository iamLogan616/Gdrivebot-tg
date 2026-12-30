"""Lightweight Telegram -> Google Drive bot.

Send/forward a file to the bot and tap "Upload to Drive", or reply to
any file with /mirror. One transfer at a time (small-host friendly):
download from Telegram to disk, resumable-upload to Drive, delete local copy.
"""
import asyncio
import json
import logging
import secrets
import urllib.parse
import urllib.request
import os
import shutil
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pyrogram import Client, filters, idle
from pyrogram.types import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

import config
import drive
import oauth_store
from utils import (
    extract_drive_id,
    human_size,
    human_time,
    parse_mirror_args,
    progress_bar,
    safe_filename,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("tg2drive")

# Pyrogram captures the event loop when Client is created; create and reuse
# one loop so storage does not attach to a different loop at startup.
loop = asyncio.new_event_loop()
asyncio.set_event_loop(loop)

app = Client(
    "tg2drive",
    api_id=config.API_ID or 0,
    api_hash=config.API_HASH or "missing",
    bot_token=config.BOT_TOKEN or "missing",
    in_memory=True,
    workers=4,
)

transfer_lock = asyncio.Semaphore(1)  # one file at a time: protects RAM/disk
tasks = {}  # task_id -> Task


def is_authorized(message):
    user = getattr(message, "from_user", None)
    return bool(user and user.id in config.AUTHORIZED_IDS)


authorized = filters.create(lambda _, __, m: is_authorized(m))


class Task:
    def __init__(self, user_id, name):
        self.id = uuid.uuid4().hex[:10]
        self.user_id = user_id
        self.name = name
        self.phase = "queued"
        self.cancel_event = threading.Event()
        self.asyncio_task = None


def cancel_keyboard(task):
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("❌ Cancel", callback_data=f"cancel:{task.id}")]]
    )


class ProgressReporter:
    """Throttled status-message edits; safe to call from upload thread."""

    def __init__(self, loop, status_message, task, phase_label, name):
        self.loop = loop
        self.status = status_message
        self.task = task
        self.phase_label = phase_label
        self.name = name
        self.started = time.time()
        self.last_edit = 0.0
        self.lock = threading.Lock()

    def reset(self, phase_label):
        with self.lock:
            self.phase_label = phase_label
            self.started = time.time()
            self.last_edit = 0.0

    def update(self, done, total, force=False):
        now = time.time()
        with self.lock:
            if not force and now - self.last_edit < 5:
                return
            self.last_edit = now
            elapsed = max(now - self.started, 0.001)
            percent = (done * 100 / total) if total else 0
            speed = done / elapsed
            eta = ((total - done) / speed) if speed > 0 and total else 0
            text = (
                f"{self.phase_label}\n"
                f"📄 {self.name}\n"
                f"{progress_bar(percent)} {percent:.1f}%\n"
                f"{human_size(done)} / {human_size(total)}\n"
                f"⚡ {human_size(speed)}/s • ⏳ ETA {human_time(eta)}"
            )
        asyncio.run_coroutine_threadsafe(self._edit(text), self.loop)

    async def _edit(self, text):
        try:
            await self.status.edit_text(text, reply_markup=cancel_keyboard(self.task))
        except Exception:
            pass  # MessageNotModified / FloodWait: next update will land


def get_media(message):
    """Return (filename, size) if the message carries a file, else None."""
    for attr in ("document", "video", "audio", "animation", "voice", "video_note"):
        media = getattr(message, attr, None)
        if media:
            name = getattr(media, "file_name", None)
            if not name:
                ext = {"video": "mp4", "audio": "mp3", "animation": "mp4",
                       "voice": "ogg", "video_note": "mp4"}.get(attr, "bin")
                name = f"{attr}_{media.file_unique_id}.{ext}"
            return safe_filename(name), int(getattr(media, "file_size", 0) or 0)
    if message.photo:
        return f"photo_{message.photo.file_unique_id}.jpg", int(
            message.photo.file_size or 0
        )
    return None


HELP_TEXT = (
    "☁️ Telegram → Google Drive\n\n"
    "1. Send or forward any file to me\n"
    "2. Tap ☁️ Upload to Drive\n\n"
    "Or reply to a file with:\n"
    "/mirror — upload to your Drive folder\n"
    "/mirror -n New.Name.mkv — rename, then upload\n"
    "/mirror -id <folder link> — upload to another folder\n\n"
    "/drive_login — log in to Google Drive (one tap Allow)\n"
    "/status — show running transfer\n"
    "/cancel — cancel your transfer"
)


# One-time OAuth state values for /drive_login: state -> expiry time.
_oauth_states = {}


def drive_login_url():
    state = secrets.token_urlsafe(24)
    _oauth_states[state] = time.time() + 600  # 10 minutes
    params = {
        "client_id": config.GOOGLE_CLIENT_ID,
        "redirect_uri": f"{config.BASE_URL}/oauth/callback",
        "response_type": "code",
        "scope": "https://www.googleapis.com/auth/drive",
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)


@app.on_message(filters.command("drive_login") & authorized)
async def drive_login_handler(_, message):
    missing = [
        name for name, value in (
            ("GOOGLE_CLIENT_ID", config.GOOGLE_CLIENT_ID),
            ("GOOGLE_CLIENT_SECRET", config.GOOGLE_CLIENT_SECRET),
            ("BASE_URL", config.BASE_URL),
            ("MONGODB_URI", config.MONGODB_URI),
        ) if not value
    ]
    if missing:
        await message.reply_text(
            "⚠️ Add these variables in Koyeb first, then redeploy:\n"
            + "\n".join(f"• {name}" for name in missing)
        )
        return
    if await asyncio.to_thread(drive.is_logged_in):
        await message.reply_text(
            "✅ Google Drive is already logged in. Send me a file to test.\n"
            "To log in again with another account, tap below anyway.",
            reply_markup=InlineKeyboardMarkup(
                [[InlineKeyboardButton("☁️ Log in to Drive again", url=drive_login_url())]]
            ),
        )
        return
    await message.reply_text(
        "Tap below, choose your Drive Google account, tap Allow.\n"
        "Then come back here and send a small file to test.",
        reply_markup=InlineKeyboardMarkup(
            [[InlineKeyboardButton("☁️ Log in to Google Drive", url=drive_login_url())]]
        ),
    )



@app.on_message(filters.command(["start", "help"]))
async def start_handler(_, message):
    if not is_authorized(message):
        await message.reply_text("🔒 This is a private bot.")
        return
    await message.reply_text(HELP_TEXT)


@app.on_message(
    filters.private
    & authorized
    & (filters.document | filters.video | filters.audio | filters.animation
       | filters.voice | filters.photo)
)
async def file_prompt(_, message):
    media = get_media(message)
    if not media:
        return
    name, size = media
    keyboard = InlineKeyboardMarkup(
        [[InlineKeyboardButton(
            "☁️ Upload to Drive",
            callback_data=f"up:{message.chat.id}:{message.id}",
        )]]
    )
    await message.reply_text(
        f"📄 {name}\n💾 {human_size(size)}",
        reply_markup=keyboard,
        quote=True,
    )


async def start_transfer(client, file_message, user_id, new_name="", drive_id=""):
    media = get_media(file_message)
    if not media:
        await file_message.reply_text("⚠️ Reply to a file message with /mirror.")
        return
    original_name, size = media
    name = new_name or original_name
    if new_name and "." not in new_name and "." in original_name:
        name = new_name + os.path.splitext(original_name)[1]
    name = safe_filename(name, original_name)
    drive_id = extract_drive_id(drive_id) if drive_id else config.GDRIVE_ID

    if not await asyncio.to_thread(drive.is_logged_in):
        await file_message.reply_text(
            "☁️ Google Drive is not logged in yet. Send /drive_login first."
        )
        return

    if config.MAX_FILE_SIZE_GB and size > config.MAX_FILE_SIZE_GB * 1024 ** 3:
        await file_message.reply_text(
            f"⚠️ File is {human_size(size)}. Limit is "
            f"{config.MAX_FILE_SIZE_GB:g} GB (MAX_FILE_SIZE_GB)."
        )
        return

    task = Task(user_id, name)
    queued = transfer_lock.locked()
    status = await file_message.reply_text(
        f"{'⏳ Queued' if queued else '⏳ Starting'}…\n📄 {name}\n💾 {human_size(size)}",
        reply_markup=cancel_keyboard(task),
        quote=True,
    )
    tasks[task.id] = task
    task.asyncio_task = asyncio.create_task(
        run_transfer(client, file_message, status, task, name, size, drive_id)
    )


async def run_transfer(client, file_message, status, task, name, size, drive_id):
    loop = asyncio.get_running_loop()
    reporter = ProgressReporter(loop, status, task, "⬇️ Downloading from Telegram", name)
    work_dir = os.path.join(config.DOWNLOAD_DIR, task.id)
    started = time.time()
    try:
        async with transfer_lock:
            if task.cancel_event.is_set():
                raise asyncio.CancelledError()

            # Fail fast on a bad folder / duplicate before downloading GBs.
            await asyncio.to_thread(drive.check_folder, drive_id)
            if config.STOP_DUPLICATE:
                existing = await asyncio.to_thread(
                    drive.find_duplicate, name, drive_id
                )
                if existing:
                    link = existing.get("webViewLink") or (
                        f"https://drive.google.com/file/d/{existing['id']}/view"
                    )
                    await status.edit_text(
                        f"♻️ Already in Drive (same name), skipped:\n📄 {name}",
                        reply_markup=InlineKeyboardMarkup(
                            [[InlineKeyboardButton("☁️ Open in Drive", url=link)]]
                        ),
                    )
                    return

            os.makedirs(work_dir, exist_ok=True)
            free = shutil.disk_usage(work_dir).free
            if size and free < size + 200 * 1024 * 1024:
                await status.edit_text(
                    f"⚠️ Not enough server disk: file {human_size(size)}, "
                    f"free {human_size(free)}."
                )
                return

            task.phase = "download"
            local_path = os.path.join(work_dir, name)
            downloaded = await client.download_media(
                file_message,
                file_name=local_path,
                progress=lambda done, total: reporter.update(done, total),
            )
            if not downloaded or not os.path.exists(local_path):
                raise RuntimeError("Telegram download failed (no file received).")

            task.phase = "upload"
            reporter.reset("⬆️ Uploading to Google Drive")
            reporter.update(0, os.path.getsize(local_path), force=True)
            result = await asyncio.to_thread(
                drive.upload_file,
                local_path,
                name,
                drive_id,
                progress=lambda done, total: reporter.update(done, total),
                cancel_event=task.cancel_event,
                make_public=config.MAKE_PUBLIC,
            )

            link = result.get("webViewLink", "")
            await status.edit_text(
                f"✅ Uploaded to Google Drive\n"
                f"📄 {name}\n"
                f"💾 {human_size(result.get('size') or size)}\n"
                f"⏱️ Total {human_time(time.time() - started)}",
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("☁️ Open in Drive", url=link)]]
                ) if link else None,
            )
    except (asyncio.CancelledError, drive.UploadCancelled):
        try:
            await status.edit_text(f"❌ Cancelled.\n📄 {name}")
        except Exception:
            pass
    except Exception as exc:
        log.exception("Transfer failed for %s", name)
        try:
            await status.edit_text(f"⚠️ Failed: {exc}\n📄 {name}")
        except Exception:
            pass
    finally:
        tasks.pop(task.id, None)
        shutil.rmtree(work_dir, ignore_errors=True)


@app.on_message(filters.command(["mirror", "m"]) & authorized)
async def mirror_handler(client, message):
    reply = message.reply_to_message
    if not reply or not get_media(reply):
        await message.reply_text(
            "Reply to a file with /mirror\n"
            "Optional: /mirror -n New.Name.mkv -id <folder link>"
        )
        return
    new_name, drive_id = parse_mirror_args(message.text or "")
    await start_transfer(client, reply, message.from_user.id, new_name, drive_id)


@app.on_callback_query(filters.regex(r"^up:(-?\d+):(\d+)$"))
async def upload_button(client, query):
    if not query.from_user or query.from_user.id not in config.AUTHORIZED_IDS:
        await query.answer("🔒 Private bot.", show_alert=True)
        return
    chat_id, message_id = int(query.matches[0].group(1)), int(query.matches[0].group(2))
    file_message = await client.get_messages(chat_id, message_id)
    if not file_message or file_message.empty or not get_media(file_message):
        await query.answer("File message not found anymore.", show_alert=True)
        return
    await query.answer("Starting upload…")
    await start_transfer(client, file_message, query.from_user.id)


def request_cancel(task):
    task.cancel_event.set()
    # During upload the worker thread checks cancel_event between chunks;
    # cancelling the asyncio task then could delete the file mid-upload.
    if task.phase != "upload" and task.asyncio_task:
        task.asyncio_task.cancel()


@app.on_callback_query(filters.regex(r"^cancel:([0-9a-f]+)$"))
async def cancel_button(_, query):
    task = tasks.get(query.matches[0].group(1))
    if not task:
        await query.answer("Already finished.", show_alert=True)
        return
    if query.from_user.id not in config.AUTHORIZED_IDS:
        await query.answer("🔒 Private bot.", show_alert=True)
        return
    request_cancel(task)
    await query.answer("Cancelling…")


@app.on_message(filters.command("cancel") & authorized)
async def cancel_handler(_, message):
    mine = [t for t in tasks.values() if t.user_id == message.from_user.id]
    if not mine:
        await message.reply_text("No running transfer.")
        return
    for task in mine:
        request_cancel(task)
    await message.reply_text("Cancelling…")


@app.on_message(filters.command("status") & authorized)
async def status_handler(_, message):
    if not tasks:
        await message.reply_text("✅ Idle. Send me a file.")
        return
    lines = [f"• {t.phase}: {t.name}" for t in tasks.values()]
    await message.reply_text("⏳ Transfers:\n" + "\n".join(lines))


def start_health_server():
    if not config.PORT:
        return

    class Handler(BaseHTTPRequestHandler):
        def _reply(self, status, text):
            body = text.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/oauth/callback":
                self._oauth_callback(parsed)
                return
            self._reply(200, "tg-to-drive bot running")

        def _oauth_callback(self, parsed):
            query = urllib.parse.parse_qs(parsed.query)
            code = (query.get("code") or [""])[0]
            state = (query.get("state") or [""])[0]
            expiry = _oauth_states.pop(state, 0)
            if not code or not expiry or expiry < time.time():
                self._reply(400, "<h2>Login link expired.</h2>"
                                 "<p>Send /drive_login to the bot again.</p>")
                return
            try:
                data = urllib.parse.urlencode({
                    "code": code,
                    "client_id": config.GOOGLE_CLIENT_ID,
                    "client_secret": config.GOOGLE_CLIENT_SECRET,
                    "redirect_uri": f"{config.BASE_URL}/oauth/callback",
                    "grant_type": "authorization_code",
                }).encode()
                request = urllib.request.Request(
                    "https://oauth2.googleapis.com/token", data=data
                )
                with urllib.request.urlopen(request, timeout=20) as response:
                    tokens = json.loads(response.read().decode())
                refresh_token = tokens.get("refresh_token", "")
                if not refresh_token:
                    raise RuntimeError("Google sent no refresh token")
                oauth_store.save_refresh_token(refresh_token)
                drive.reset_service()
            except Exception:
                log.exception("Drive OAuth callback failed")
                self._reply(500, "<h2>Drive login failed.</h2>"
                                 "<p>Send /drive_login to the bot and try again.</p>")
                return
            self._reply(200, "<h2>✅ Google Drive login saved.</h2>"
                             "<p>Go back to Telegram and send a small file to test.</p>")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("0.0.0.0", config.PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("Health server on port %s", config.PORT)


async def main():
    problems = config.validate()
    if problems:
        for problem in problems:
            log.error("Config: %s", problem)
        sys.exit(1)

    os.makedirs(config.DOWNLOAD_DIR, exist_ok=True)
    start_health_server()
    await app.start()
    me = await app.get_me()
    log.info("Bot started as @%s", me.username)
    try:
        await app.set_bot_commands(
            [
                BotCommand("drive_login", "Log in to Google Drive"),
                BotCommand("mirror", "Reply to a file: upload it to Drive"),
                BotCommand("status", "Show running transfer"),
                BotCommand("cancel", "Cancel your transfer"),
                BotCommand("help", "How to use"),
            ]
        )
    except Exception:
        log.warning("Could not set bot commands", exc_info=True)
    if await asyncio.to_thread(drive.is_logged_in):
        try:
            await asyncio.to_thread(drive.check_folder, config.GDRIVE_ID)
            log.info("Drive folder check OK (%s)", config.GDRIVE_ID)
        except Exception as exc:
            log.warning("Drive folder check failed: %s", exc)
    else:
        log.warning("Drive not logged in yet: owner should send /drive_login")
    await idle()
    await app.stop()


if __name__ == "__main__":
    loop.run_until_complete(main())
