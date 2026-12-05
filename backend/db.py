"""Everything that touches the SQLite database.

Two tables:
  posts  - one row per post (platform + post_id is UNIQUE -> no duplicates)
  media  - one row per photo/video, linked to its post with post_ref
"""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from . import config
from .models import Post

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    platform      TEXT    NOT NULL,
    post_id       TEXT    NOT NULL,
    author_handle TEXT    NOT NULL,
    author_name   TEXT,
    author_avatar TEXT,
    content       TEXT,
    created_at    TEXT    NOT NULL,      -- UTC ISO-8601, sorts correctly as text
    url           TEXT,
    likes         INTEGER DEFAULT 0,
    reposts       INTEGER DEFAULT 0,
    fetched_at    TEXT    NOT NULL,      -- when we last saw it
    UNIQUE (platform, post_id)           -- the anti-duplicate rule
);

CREATE TABLE IF NOT EXISTS media (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    post_ref    INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    type        TEXT    NOT NULL,        -- image / video / gif / link
    url         TEXT    NOT NULL,
    preview_url TEXT,
    alt         TEXT,
    UNIQUE (post_ref, url)
);

CREATE INDEX IF NOT EXISTS idx_posts_created ON posts (created_at DESC);
"""


@contextmanager
def connect():
    """Open the database, commit if all went well, always close it."""
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row          # rows behave like dicts
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


def save_posts(posts: list[Post]) -> dict:
    """INSERT new posts, UPDATE ones we already have (like counts change).

    Returns how many were new and how many were updated, so the refresh
    button can show "5 new, 25 already saved".
    """
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    new = updated = 0
    with connect() as conn:
        for p in posts:
            row = conn.execute(
                "SELECT id FROM posts WHERE platform = ? AND post_id = ?",
                (p.platform, p.post_id),
            ).fetchone()

            if row:  # already saved -> just refresh the numbers/text
                post_ref = row["id"]
                conn.execute(
                    """UPDATE posts SET content = ?, likes = ?, reposts = ?,
                           author_name = ?, author_avatar = ?, fetched_at = ?
                       WHERE id = ?""",
                    (p.content, p.likes, p.reposts, p.author_name,
                     p.author_avatar, now, post_ref),
                )
                updated += 1
            else:    # brand new post
                cur = conn.execute(
                    """INSERT INTO posts (platform, post_id, author_handle, author_name,
                           author_avatar, content, created_at, url, likes, reposts, fetched_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (p.platform, p.post_id, p.author_handle, p.author_name,
                     p.author_avatar, p.content, p.created_at, p.url,
                     p.likes, p.reposts, now),
                )
                post_ref = cur.lastrowid
                new += 1

            for m in p.media:  # OR IGNORE + UNIQUE(post_ref, url) -> no duplicate media
                conn.execute(
                    """INSERT OR IGNORE INTO media (post_ref, type, url, preview_url, alt)
                       VALUES (?, ?, ?, ?, ?)""",
                    (post_ref, m.type, m.url, m.preview_url, m.alt),
                )
    return {"new": new, "updated": updated}


def get_posts(platforms=None, author=None, date_from=None, date_to=None, limit=200) -> list[dict]:
    """Read the merged feed, newest first, with optional filters.

    All values go in as ? parameters, never glued into the SQL string,
    which protects against SQL injection.
    """
    where, params = [], []
    if platforms:
        where.append("platform IN (%s)" % ",".join("?" * len(platforms)))
        params += platforms
    if author:
        where.append("(author_handle LIKE ? OR author_name LIKE ?)")
        params += [f"%{author}%", f"%{author}%"]
    if date_from:                       # "2026-12-01" -> from the start of that day
        where.append("created_at >= ?")
        params.append(date_from)
    if date_to:                         # "2026-12-04" -> up to the end of that day
        where.append("created_at < date(?, '+1 day')")
        params.append(date_to)

    sql = "SELECT * FROM posts"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC LIMIT ?"
    params.append(limit)

    with connect() as conn:
        posts = [dict(r) for r in conn.execute(sql, params)]
        if posts:
            ids = [p["id"] for p in posts]
            rows = conn.execute(
                "SELECT * FROM media WHERE post_ref IN (%s) ORDER BY id" % ",".join("?" * len(ids)),
                ids,
            ).fetchall()
            by_post: dict[int, list] = {}
            for m in rows:
                by_post.setdefault(m["post_ref"], []).append(
                    {"type": m["type"], "url": m["url"],
                     "preview_url": m["preview_url"], "alt": m["alt"]})
            for p in posts:
                p["media"] = by_post.get(p["id"], [])
    return posts


def get_authors() -> list[dict]:
    """Every author we have stored, for the author filter drop-down."""
    with connect() as conn:
        rows = conn.execute(
            """SELECT platform, author_handle, MAX(author_name) AS author_name, COUNT(*) AS posts
               FROM posts GROUP BY platform, author_handle
               ORDER BY LOWER(COALESCE(author_name, author_handle))"""
        ).fetchall()
    return [dict(r) for r in rows]


def count_posts() -> dict:
    with connect() as conn:
        rows = conn.execute("SELECT platform, COUNT(*) AS n FROM posts GROUP BY platform").fetchall()
    return {r["platform"]: r["n"] for r in rows}
