"""One-time helper: create a Google Drive refresh token.

Needs credentials.json (OAuth "Desktop app" client) in this folder.
Run on any computer:  python generate_refresh_token.py
Then copy the 3 printed values into your host's environment variables.
Keep them private - anyone with them can access your Drive.
"""
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/drive"]

flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")

print("\nAdd these to your host environment variables (keep private):\n")
print(f"GOOGLE_CLIENT_ID={creds.client_id}")
print(f"GOOGLE_CLIENT_SECRET={creds.client_secret}")
print(f"GOOGLE_REFRESH_TOKEN={creds.refresh_token}")
