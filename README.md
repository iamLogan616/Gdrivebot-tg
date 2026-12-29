# TG → Drive Bot (lightweight)

A small private Telegram bot that does **one job**: upload Telegram files to
your Google Drive. No torrents, no yt-dlp, no ffmpeg — so it runs on a small
host (Koyeb free/small instance, any Docker host, or a tiny VPS).

**Use:** send/forward a file to the bot → tap **☁️ Upload to Drive**.
Or reply to a file with `/mirror`, `/mirror -n New.Name.mkv`,
`/mirror -id <folder link>`. Progress, speed, ETA, cancel button and a
Drive link when done. One transfer at a time; local copy is deleted after.

> The file downloads to the server disk first, then uploads to Drive.
> Server free disk must be bigger than your biggest file.

## 1. Telegram setup

1. **@BotFather** → `/newbot` → copy the bot token → `BOT_TOKEN`
2. **my.telegram.org** → API development tools → `API_ID` + `API_HASH`
3. Your numeric Telegram user ID (ask @userinfobot) → `OWNER_ID`

Only `OWNER_ID` (plus optional `AUTHORIZED_IDS`) can use the bot.

## 2. Google Drive setup

Create/open the Drive folder uploads should go to. From its link
`https://drive.google.com/drive/folders/<THIS_PART>` copy the ID → `GDRIVE_ID`
(or use `root` for My Drive root).

Then pick **one** login method:

### Option 1 — Personal Drive refresh token (recommended)

1. [Google Cloud Console](https://console.cloud.google.com/) → new project
2. **APIs & Services → Library** → enable **Google Drive API**
3. **OAuth consent screen** → External → fill app name/email → add your own
   Google account as a test user → then **Publish app** (important: in
   "Testing" mode refresh tokens expire after 7 days)
4. **Credentials → Create credentials → OAuth client ID**
   - Phone-only route: type **Web application**, add redirect URI
     `https://developers.google.com/oauthplayground`
   - PC route: type **Desktop app**, download `credentials.json`
5. Get the refresh token:
   - Phone: open [OAuth Playground](https://developers.google.com/oauthplayground),
     tap the gear ⚙️ → tick **Use your own OAuth credentials** → paste Client
     ID + Secret → in the scope box enter
     `https://www.googleapis.com/auth/drive` → **Authorize APIs** → sign in
     with your Drive account → **Exchange authorization code for tokens** →
     copy the **Refresh token**
   - PC: put `credentials.json` in this folder and run
     `python generate_refresh_token.py`
6. Set env vars `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
   `GOOGLE_REFRESH_TOKEN`

### Option 2 — token.pickle (AZML/WZML style)

If you already have a `token.pickle`, base64-encode it and set
`TOKEN_PICKLE_B64`, or place the file next to `bot.py`.

### Option 3 — Service account (Shared Drive only)

Create a service account + JSON key in Google Cloud, base64-encode the JSON
into `SERVICE_ACCOUNT_JSON_B64`, and set `GDRIVE_ID` to a **Shared Drive**
the service account is a member of. Service accounts cannot upload to a
personal My Drive (no storage quota).

⚠️ Never paste tokens/keys in chat or commit them to GitHub. Host
environment variables only. Use a **private** GitHub repo.

## 3. Deploy on Koyeb (phone-friendly)

1. Upload these files to a **private** GitHub repo
2. Koyeb → Create Service → GitHub → your repo
3. Builder: **Dockerfile** (included). Exposed port: **8080**
4. Add environment variables from `.env.example` with your real values
5. Deploy, then send `/start` to your bot and test with a small file first

Any Docker host works the same: `docker build -t tg2drive .` then run with
the env vars and port 8080. Without Docker: `pip install -r requirements.txt`
then `python bot.py` (set env vars first).

## Environment variables

| Variable | Required | Meaning |
|---|---|---|
| `BOT_TOKEN` | ✅ | From @BotFather |
| `API_ID` / `API_HASH` | ✅ | From my.telegram.org (`TELEGRAM_API`/`TELEGRAM_HASH` also accepted) |
| `OWNER_ID` | ✅ | Your Telegram user ID |
| `AUTHORIZED_IDS` | – | Extra allowed user/chat IDs |
| `GDRIVE_ID` | – | Folder/Shared Drive ID or `root` (default) |
| `GOOGLE_CLIENT_ID` + `GOOGLE_CLIENT_SECRET` + `GOOGLE_REFRESH_TOKEN` | one login option | Personal Drive |
| `TOKEN_PICKLE_B64` | one login option | Base64 token.pickle |
| `SERVICE_ACCOUNT_JSON_B64` | one login option | Shared Drive |
| `MAX_FILE_SIZE_GB` | – | Reject bigger files (0 = no limit) |
| `STOP_DUPLICATE` | – | `True` = skip if same name already in folder |
| `MAKE_PUBLIC` | – | `True` = anyone-with-link can view uploads |
| `PORT` | – | Health-check port (default 8080) |
| `DOWNLOAD_DIR` | – | Temp download folder (default `downloads`) |

## Limits to know

- **Server disk** must hold the full file during transfer. Free small
  instances have little disk — test small, then try your real file size.
- **Personal Drive** free space is 15 GB total. Drive upload quota is
  about 750 GB/day per account.
- **Telegram bot downloads** are normally up to 2 GB per file.
- Uploads are resumable with retry on Drive 5xx/rate-limit errors.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Bot exits, log says config missing | Add the named env var, redeploy |
| "Drive folder ID is not accessible" | Wrong `GDRIVE_ID`, or that Drive account can't open the folder |
| Upload fails HTTP 403 (service account) | You used a personal folder; service accounts need a Shared Drive |
| Refresh token stops after ~7 days | OAuth consent screen still in Testing — publish the app, redo step 2 |
| "Not enough server disk" | Bigger instance/disk, or smaller file |
| Bot ignores you | Your ID is not `OWNER_ID`/`AUTHORIZED_IDS` |
