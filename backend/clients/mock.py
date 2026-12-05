"""Fake data for MOCK_MODE=1 (developing the UI without accounts or internet).

The fake posts are written in each platform's REAL JSON format and pushed
through the real translation functions, so mock mode also tests that code.
Each refresh adds one new post per platform, so you can watch the
"new" vs "updated" counts and confirm there are no duplicates.
"""
import random
from datetime import datetime, timedelta, timezone

from ..models import Post
from . import bluesky, mastodon

_refreshes = 0


def _ts(minutes_ago: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")


def _img(seed: str, w=800, h=500) -> str:
    return f"https://picsum.photos/seed/{seed}/{w}/{h}"


BSKY_AUTHORS = [
    ("nasa.gov", "NASA"), ("aljazeera.bsky.social", "Al Jazeera"), ("guc-iet.bsky.social", "GUC IET Club"),
]
MASTO_AUTHORS = [
    ("Gargron", "Eugen Rochko"), ("photography", "Photo Daily"), ("netsec", "NetSec News"),
]


def bluesky_feed(n: int) -> list[Post]:
    items = []
    for i in range(n):
        handle, name = BSKY_AUTHORS[i % len(BSKY_AUTHORS)]
        post = {
            "uri": f"at://did:plc:mock{i}/app.bsky.feed.post/3mock{i:04d}",
            "author": {"handle": handle, "displayName": name, "avatar": _img(f"av-{handle}", 96, 96)},
            "record": {"text": f"Sample Bluesky post #{i} from {name}.", "createdAt": _ts(i * 47 + 3)},
            "likeCount": random.randint(0, 500), "repostCount": random.randint(0, 80),
        }
        if i % 3 == 0:
            post["embed"] = {"$type": "app.bsky.embed.images#view", "images": [
                {"fullsize": _img(f"b{i}a"), "thumb": _img(f"b{i}a", 300, 190), "alt": "sample photo"},
                {"fullsize": _img(f"b{i}b"), "thumb": _img(f"b{i}b", 300, 190), "alt": "sample photo 2"}]}
        elif i % 3 == 1:
            post["embed"] = {"$type": "app.bsky.embed.video#view",
                             "playlist": "https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8",
                             "thumbnail": _img(f"bv{i}"), "alt": "sample video"}
        items.append(bluesky._to_post(post))
    return items


def mastodon_feed(n: int) -> list[Post]:
    out = []
    for i in range(n):
        acct, name = MASTO_AUTHORS[i % len(MASTO_AUTHORS)]
        status = {
            "id": str(1000 + i), "uri": f"https://mastodon.social/users/{acct}/statuses/{1000 + i}",
            "url": f"https://mastodon.social/@{acct}/{1000 + i}",
            "created_at": _ts(i * 53 + 10),
            "content": f"<p>Sample Mastodon post #{i} from {name}.</p><p>Second paragraph &amp; an entity.</p>",
            "favourites_count": random.randint(0, 300), "reblogs_count": random.randint(0, 50),
            "account": {"acct": acct, "display_name": name, "avatar": _img(f"av-{acct}", 96, 96)},
            "media_attachments": [],
        }
        if i % 2 == 0:
            status["media_attachments"] = [{"type": "image", "url": _img(f"m{i}"),
                                            "preview_url": _img(f"m{i}", 300, 190), "description": "sample"}]
        elif i % 5 == 1:
            status["media_attachments"] = [{"type": "video",
                                            "url": "https://interactive-examples.mdn.mozilla.net/media/cc0-videos/flower.mp4",
                                            "preview_url": _img(f"mv{i}"), "description": "sample video"}]
        out.append(mastodon._to_post(status, "https://mastodon.social"))
    return out


def next_batch() -> int:
    """Each refresh returns one more post than last time."""
    global _refreshes
    _refreshes += 1
    return 8 + _refreshes
