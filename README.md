# Titans Media Integrator

**NETW903 Network and Services · Winter 2026 · Project 1: A (Social) Media Integrator**

Team Titans: Loay Essam (58-5075) · Ali Rashwan (58-7234) · Farouk Farahat (58-7880) · Nour Tarek (58-1265) · Lulwa Dwedar (58-8691)

One web app that logs in to **Bluesky** and **Mastodon**, pulls the latest posts from both, saves them in a database and shows them as **one merged feed sorted by date/time**. Each post is marked by platform colour and badge, and the feed can be filtered by platform, author and date.

---

## 1. Why Bluesky and Mastodon?

The TA's guidelines allow any two platforms. We chose these two because:

| | Bluesky | Mastodon |
|---|---|---|
| API style | AT Protocol: HTTP + JSON (REST-like "XRPC") | Classic REST + JSON |
| Login | Handle + **app password** → session token (JWT) | **OAuth 2.0** (the flow from Lecture 8) |
| Cost / approval | Free, no developer approval | Free, no developer approval |
| Media | Photos, HLS video, link cards | Photos, MP4 video, GIF, link cards |

Meta and X need developer-app review, and X's free tier cannot read timelines. That would block a working demo.

**Refresh choice:** we fetch the **latest** posts, in reverse-chronological order, from the accounts the user follows:
- Bluesky: `app.bsky.feed.getTimeline`
- Mastodon: `GET /api/v1/timelines/home`

We do not fetch "most popular" posts.

---

## 2. How it works (architecture)

```
 Browser (frontend/)            Our server (backend/)                  Platforms
 ───────────────────            ─────────────────────                  ─────────
 index.html + app.js  ──HTTP──▶  FastAPI  main.py
   Refresh button     POST /api/refresh ─┬─▶ clients/bluesky.py  ──HTTPS──▶ bsky.social
                                         └─▶ clients/mastodon.py ──HTTPS──▶ mastodon.social
                                              │ both return the SAME Post shape (models.py)
                                              ▼
                                         db.py ──▶ SQLite file titans.db
   draw cards  ◀── JSON ── GET /api/posts ◀── SELECT … ORDER BY created_at DESC
```

1. The **browser only talks to our backend**, never to Bluesky or Mastodon directly. Tokens stay on the server.
2. On **Refresh**, the backend asks **both platforms at the same time** (`asyncio.gather`).
3. Each client turns its platform's JSON into one common **`Post`** object (`models.py`). This is the "integrator" part: two different payload shapes become one format.
4. `db.py` **saves** the posts. A new post is INSERTed; a post we already have is UPDATEd (likes and reposts change). There are **no duplicates**.
5. The page then calls `GET /api/posts`. The backend **reads from the database**, applies the filters and returns the posts newest first. The page draws them.

Because the feed is always read from the database, the app still shows saved posts if the internet drops or one platform is down.

---

## 3. Project structure

```
backend/
  main.py              API routes: login, logout, refresh, posts, authors, serves the web page
  config.py            reads settings from .env (no secrets in code)
  models.py            the common Post/Media shape + timestamp and HTML helpers
  db.py                SQLite tables, save_posts() (no duplicates), get_posts() (filters)
  clients/
    bluesky.py         login (createSession), token refresh, getTimeline, JSON → Post
    mastodon.py        OAuth (register app → authorize → token), home timeline, JSON → Post
    errors.py          turns timeouts / 401 / 429 / 5xx / no internet into friendly messages
    mock.py            fake sample posts for MOCK_MODE (UI work without accounts)
frontend/
  index.html           page layout + post card template
  style.css            Bluesky = blue, Mastodon = purple
  app.js               calls the API, draws posts, photos and videos, filters, error banners
requirements.txt  .env.example  .gitignore
```

---

## 4. The database

| Table | Columns | Purpose |
|---|---|---|
| `posts` | id, **platform, post_id**, author_handle, author_name, author_avatar, content, created_at, url, likes, reposts, fetched_at | one row per post. **`UNIQUE(platform, post_id)`** blocks duplicates |
| `media` | id, post_ref → posts.id, type, url, preview_url, alt | one row per photo or video. **`UNIQUE(post_ref, url)`** |

**When does data go in or out?**
- **Insert:** on Refresh, for posts not seen before.
- **Update:** on Refresh, for posts already stored (new likes, edited text).
- **Read:** every time the page loads or a filter changes (`GET /api/posts`).

**No duplicates:**
- `save_posts()` first checks `SELECT id … WHERE platform=? AND post_id=?`.
- The UNIQUE constraint is a second safety net.
- Media uses `INSERT OR IGNORE`.

**Safety:** every SQL value is passed as a `?` parameter, which prevents SQL injection.

`created_at` is stored as UTC ISO text (`2026-12-04T18:30:00+00:00`). That format sorts correctly as text, so `ORDER BY created_at DESC` merges both platforms by time.

---

## 5. Error handling

| Problem | What happens |
|---|---|
| No internet / platform unreachable | Red banner: "Can't reach the server…". Saved posts still show. |
| One platform fails | The other platform still refreshes. Each platform gets its own result message. |
| Timeout | Gives up after `HTTP_TIMEOUT` seconds with a clear message, so the page never hangs. |
| Expired login (401) | Bluesky refreshes its token automatically. If that fails, the user is logged out and asked to log in again. |
| Rate limit (429) | "Too many requests, wait a minute." |
| A broken or deleted post in the feed | That one post is skipped; the rest are saved. |
| Image or video won't load | Replaced with a grey "Image/Video unavailable" box. |
| Our own server is off | "Can't reach the app server. Is it running?" |
| Browser goes offline | The page notices (`offline` event) and says so. |

---

## 6. Security (optional TA point, done)

- **No keys or tokens in the code.** Settings live in `.env`, which `.gitignore` keeps off GitHub.
- **Bluesky:** we use an **app password**, never the main password. It is used once to log in and is **not stored**. Only the session token is kept, in server memory.
- **Mastodon:** **OAuth 2.0**, so the user types their password on Mastodon's own site and we only receive a token.
  - The scope is `read` only, so the app can't post.
  - A random **`state`** value is checked on return, which stops CSRF.
- Tokens never reach the browser. Post text is inserted with `textContent`, so HTML in posts can't inject scripts (XSS).

---

## 7. Run it

Needs Python 3.10 or newer.

**Windows, easiest:** double-click `start.bat`. It creates the virtual environment, installs the packages, starts the server and opens the page. Keep its window open; close it to stop the app.

**Manual (any OS):**

```bash
python -m venv .venv
# Windows:  .venv\Scripts\activate        macOS/Linux:  source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env        # macOS/Linux: cp .env.example .env
uvicorn backend.main:app --reload
```

Open **http://localhost:8000**.

**Accounts you need:**
- **Bluesky:** create an account at bsky.app and follow a few accounts. Then go to *Settings → Privacy and security → App passwords → Add App Password* and use that password in our app.
- **Mastodon:** create an account (for example on mastodon.social) and follow a few accounts. In our app, type the server and click *Log in with Mastodon*.

**No accounts yet?** Set `MOCK_MODE=1` in `.env` to see the app working with fake posts. **Set it back to 0 for the demo.**

---

## 8. Submission checklist (due 9 Dec 2026)

- [ ] Source code (this repo / zip)
- [ ] Report or presentation:
  - [ ] Features
  - [ ] Platforms, engines and IDEs used (Python 3, FastAPI, Uvicorn, httpx, SQLite, HTML/CSS/JS, hls.js, VS Code)
  - [ ] A description of each feature
  - [ ] The "latest posts" choice
- [ ] Demo screen recording:
  1. Log in to both platforms
  2. Refresh
  3. Show the merged feed with photos and video
  4. Use the filters
  5. Refresh again: only "new" posts are added, and the others are counted as "already saved"
  6. Turn off Wi-Fi and refresh: the error message appears and saved posts still show
- [ ] Submit at https://forms.gle/geBaFCDu2eCorrui6
