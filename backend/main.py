"""The backend: a small FastAPI web server.

The browser talks ONLY to these routes; the backend talks to Bluesky,
Mastodon and the database. Tokens stay on the server and are never sent
to the browser.

  GET  /api/status                 who is logged in + how many posts are stored
  POST /api/login/bluesky          log in with handle + app password
  GET  /auth/mastodon/start        start Mastodon OAuth (redirects to Mastodon)
  GET  /auth/mastodon/callback     Mastodon sends the user back here with a code
  POST /api/logout/{platform}
  POST /api/refresh                fetch latest posts from both -> save to DB
  GET  /api/posts                  read the merged feed from the DB (with filters)
  GET  /api/authors                list of authors for the filter
"""
import asyncio
import secrets
from urllib.parse import quote
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import config, db
from .clients import bluesky, mastodon, mock
from .clients.errors import PlatformError, explain


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()            # create the tables on first run
    yield


app = FastAPI(title="Titans Media Integrator", lifespan=lifespan)

# Logged-in sessions, kept in server memory only (gone when the server stops).
SESSIONS: dict[str, dict | None] = {"bluesky": None, "mastodon": None}
MASTODON_APPS: dict[str, dict] = {}      # instance -> client_id/secret (registered once)
OAUTH_STATES: dict[str, str] = {}        # state -> instance (anti-CSRF check)


# ---------- login / logout ----------

class BlueskyLogin(BaseModel):
    handle: str
    app_password: str


@app.get("/api/status")
def status():
    return {
        "mock_mode": config.MOCK_MODE,
        "default_mastodon_instance": config.MASTODON_INSTANCE,
        "accounts": {p: (s["handle"] if s else None) for p, s in SESSIONS.items()},
        "stored_posts": db.count_posts(),
    }


@app.post("/api/login/bluesky")
async def login_bluesky(body: BlueskyLogin):
    if config.MOCK_MODE:
        SESSIONS["bluesky"] = {"handle": body.handle or "demo.bsky.social"}
        return {"ok": True, "handle": SESSIONS["bluesky"]["handle"]}
    if not body.handle or not body.app_password:
        raise HTTPException(400, "Enter your Bluesky handle and an app password.")
    try:
        SESSIONS["bluesky"] = await bluesky.login(body.handle, body.app_password)
    except PlatformError as e:
        raise HTTPException(401, e.message)
    return {"ok": True, "handle": SESSIONS["bluesky"]["handle"]}


def _home_with_error(message: str) -> RedirectResponse:
    return RedirectResponse("/?error=" + quote(message))


@app.get("/auth/mastodon/start")
async def mastodon_start(instance: str = ""):
    instance = mastodon.normalize_instance(instance)
    if config.MOCK_MODE:
        SESSIONS["mastodon"] = {"handle": "demo@" + instance.split("://", 1)[-1]}
        return RedirectResponse("/?login=mastodon")
    try:
        if instance not in MASTODON_APPS:
            MASTODON_APPS[instance] = await mastodon.register_app(instance)
    except PlatformError as e:
        return _home_with_error(e.message)
    state = secrets.token_urlsafe(16)
    OAUTH_STATES[state] = instance
    return RedirectResponse(mastodon.authorize_url(instance, MASTODON_APPS[instance]["client_id"], state))


@app.get("/auth/mastodon/callback")
async def mastodon_callback(code: str = "", state: str = "", error: str = ""):
    if error or not code:
        return _home_with_error("Mastodon login was cancelled.")
    instance = OAUTH_STATES.pop(state, None)
    if not instance:                       # state doesn't match -> not a login we started
        return _home_with_error("Login link expired. Please try again.")
    try:
        SESSIONS["mastodon"] = await mastodon.exchange_code(instance, MASTODON_APPS[instance], code)
    except PlatformError as e:
        return _home_with_error(e.message)
    return RedirectResponse("/?login=mastodon")


@app.post("/api/logout/{platform}")
def logout(platform: str):
    if platform not in SESSIONS:
        raise HTTPException(404, "Unknown platform")
    SESSIONS[platform] = None
    return {"ok": True}


# ---------- refresh: platforms -> database ----------

async def _fetch(platform: str) -> list:
    if config.MOCK_MODE:
        n = mock.next_batch()
        return mock.bluesky_feed(n) if platform == "bluesky" else mock.mastodon_feed(n)
    client = bluesky if platform == "bluesky" else mastodon
    return await client.fetch_timeline(SESSIONS[platform], config.FEED_LIMIT)


@app.post("/api/refresh")
async def refresh():
    """Fetch the LATEST posts from every logged-in platform and save them.

    Both platforms are fetched at the same time (asyncio.gather). If one fails,
    the other still works, and the old posts stay in the database.
    """
    connected = [p for p, s in SESSIONS.items() if s]
    if not connected:
        raise HTTPException(400, "Log in to at least one platform first.")

    results = await asyncio.gather(*(_fetch(p) for p in connected), return_exceptions=True)

    report = {}
    for platform, result in zip(connected, results):
        if isinstance(result, Exception):
            err = explain(platform, result)
            if err.auth_expired:
                SESSIONS[platform] = None
            report[platform] = {"ok": False, "error": err.message}
        else:
            saved = db.save_posts(result)
            report[platform] = {"ok": True, "fetched": len(result), **saved}
    return report


# ---------- reading the merged feed ----------

@app.get("/api/posts")
def posts(
    platform: list[str] = Query(default=[]),
    author: str = "",
    date_from: str = "",
    date_to: str = "",
    limit: int = Query(200, ge=1, le=1000),
):
    return db.get_posts(platform or None, author.strip() or None,
                        date_from or None, date_to or None, limit)


@app.get("/api/authors")
def authors():
    return db.get_authors()


# ---------- the web page ----------
FRONTEND = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
