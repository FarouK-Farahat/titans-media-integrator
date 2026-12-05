"""The ONE common shape every post is converted into.

Bluesky and Mastodon return very different JSON. Each client file translates
its platform's JSON into a Post, so the database and the web page only ever
deal with this single format.
"""
import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class Media:
    type: str               # "image", "video", "gif" or "link"
    url: str                # the full image / video / link address
    preview_url: str = ""   # a small thumbnail, if the platform gives one
    alt: str = ""           # alt text / description


@dataclass
class Post:
    platform: str           # "bluesky" or "mastodon"
    post_id: str            # the platform's own unique ID for the post
    author_handle: str      # e.g. "nasa.gov" or "user@mastodon.social"
    author_name: str
    author_avatar: str
    content: str            # plain text
    created_at: str         # ISO-8601 in UTC, e.g. "2026-12-04T18:30:00+00:00"
    url: str                # link to the post on the original site
    likes: int = 0
    reposts: int = 0
    media: list[Media] = field(default_factory=list)


def to_utc_iso(value: str) -> str:
    """Turn any platform timestamp into one sortable UTC format.

    Platforms send things like "2026-12-04T18:30:00.123456789Z". Python 3.10
    cannot parse "Z" or more than 6 decimal digits, so we tidy the string first.
    """
    if not value:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    s = value.strip().replace("Z", "+00:00")
    s = re.sub(r"\.(\d{6})\d+", r".\1", s)                       # max 6 decimals
    s = re.sub(r"\.(\d{1,5})(?=[+-])", lambda m: "." + m.group(1).ljust(6, "0"), s)
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return datetime.now(timezone.utc).isoformat(timespec="seconds")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def html_to_text(raw: str) -> str:
    """Mastodon sends post text as HTML. Keep line breaks, drop the tags."""
    if not raw:
        return ""
    s = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    s = re.sub(r"</p\s*>", "\n\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()
