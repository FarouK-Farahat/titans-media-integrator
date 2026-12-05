"""Settings for the app, read from the .env file (never hard-coded in the source).

Copy .env.example to .env and edit it. The .env file is listed in .gitignore,
so secrets never end up on GitHub.
"""
import os

from dotenv import load_dotenv

load_dotenv()  # reads .env in the project folder into environment variables

# Where the SQLite database file lives
DB_PATH = os.getenv("DB_PATH", "titans.db")

# The address the app runs on. Mastodon sends the user back here after login.
APP_URL = os.getenv("APP_URL", "http://localhost:8000").rstrip("/")

# Default Mastodon server shown on the login form
MASTODON_INSTANCE = os.getenv("MASTODON_INSTANCE", "https://mastodon.social").rstrip("/")

# How many posts to ask each platform for on every refresh (Mastodon max is 40)
FEED_LIMIT = int(os.getenv("FEED_LIMIT", "30"))

# Seconds to wait for a platform before giving up (error handling)
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "15"))

# MOCK_MODE=1 uses fake sample posts instead of the real APIs.
# Only for building the UI without accounts or internet. Turn it OFF for the demo.
MOCK_MODE = os.getenv("MOCK_MODE", "0") == "1"
