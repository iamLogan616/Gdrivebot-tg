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

### Option 1 — /drive_login (easiest, no token copying)

Deploy first with only `GOOGLE_CLIENT_ID` + `GOOGLE_CLIENT_SECRET` for
Google (plus `BASE_URL` = your public Koyeb URL, e.g.
`https://your-app.koyeb.app`, and `MONGODB_URI`). In Google Cloud, the
OAuth client's **Authorized redirect URI** must be exactly:

```
https://your-app.koyeb.app/oauth/callback
```

Then send `/drive_login` to your bot → tap **Log in to Google Drive** →
choose your Drive account → **Allow**. The bot saves the refresh token
itself in MongoDB (never in chat), so redeploys keep the login.
No OAuth Playground, no copying `GOOGLE_REFRESH_TOKEN`.

Use Google's **Personal mode** (only your own account, no domain, no
Publish app, no 7-day expiry) or an External + Testing client with your
Gmail added as a test user. Enable **Google Drive API** in the project.

Manual alternative: set `GOOGLE_REFRESH_TOKEN` from OAuth Playground
instead of using `/drive_login` (then `BASE_URL`/`MONGODB_URI` are not
needed).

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
| `GOOGLE_CLIENT_ID` + `GOOGLE_CLIENT_SECRET` | ✅ for /drive_login | Personal Drive |
| `BASE_URL` | ✅ for /drive_login | Public Koyeb URL, no trailing slash |
| `MONGODB_URI` | ✅ for /drive_login | Saves Drive login across redeploys |
| `GOOGLE_REFRESH_TOKEN` | – | Manual alternative to /drive_login |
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
| Refresh token stops after ~7 days | Client was made in External + Testing mode — redo Option 1 in Personal mode with a new project |
| "Not enough server disk" | Bigger instance/disk, or smaller file |
| Bot ignores you | Your ID is not `OWNER_ID`/`AUTHORIZED_IDS` |
