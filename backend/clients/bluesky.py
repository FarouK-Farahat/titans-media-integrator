"""Bluesky client (AT Protocol, an HTTP + JSON API).

Login:  POST com.atproto.server.createSession  (handle + APP PASSWORD)
        -> gives an accessJwt token we send with every later request.
Feed:   GET  app.bsky.feed.getTimeline          ("Following" feed, LATEST posts)
"""
import httpx

from .. import config
from ..models import Media, Post, to_utc_iso
from .errors import PlatformError, explain

PLATFORM = "bluesky"
SERVICE = "https://bsky.social/xrpc"


async def login(handle: str, app_password: str) -> dict:
    """Exchange handle + app password for a session (tokens). The password is NOT stored."""
    handle = handle.strip().lstrip("@")
    try:
        async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as client:
            r = await client.post(f"{SERVICE}/com.atproto.server.createSession",
                                  json={"identifier": handle, "password": app_password})
            if r.status_code == 401:
                raise PlatformError(PLATFORM, "Wrong handle or app password.")
            r.raise_for_status()
            data = r.json()
    except Exception as exc:
        raise explain(PLATFORM, exc)
    return {
        "handle": data["handle"],
        "did": data["did"],
        "access_jwt": data["accessJwt"],
        "refresh_jwt": data["refreshJwt"],
    }


async def _refresh_session(client: httpx.AsyncClient, session: dict) -> None:
    """Access tokens expire after a while; the refresh token gets a new one."""
    r = await client.post(f"{SERVICE}/com.atproto.server.refreshSession",
                          headers={"Authorization": f"Bearer {session['refresh_jwt']}"})
    if r.status_code >= 400:
        raise PlatformError(PLATFORM, "Session expired. Please log in again.", auth_expired=True)
    data = r.json()
    session["access_jwt"] = data["accessJwt"]
    session["refresh_jwt"] = data["refreshJwt"]


async def fetch_timeline(session: dict, limit: int) -> list[Post]:
    """Download the latest posts from the people the user follows."""
    params = {"limit": min(limit, 100)}
    try:
        async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as client:
            async def get():
                return await client.get(f"{SERVICE}/app.bsky.feed.getTimeline", params=params,
                                        headers={"Authorization": f"Bearer {session['access_jwt']}"})
            r = await get()
            if r.status_code == 400 and "ExpiredToken" in r.text:
                await _refresh_session(client, session)   # renew token, try once more
                r = await get()
            r.raise_for_status()
            feed = r.json().get("feed", [])
    except Exception as exc:
        raise explain(PLATFORM, exc)

    posts = []
    for item in feed:
        try:
            posts.append(_to_post(item["post"]))
        except (KeyError, TypeError):
            continue  # skip one broken/unavailable post instead of failing the whole feed
    return posts


def _to_post(p: dict) -> Post:
    """Translate one Bluesky post JSON into our common Post."""
    author = p.get("author", {})
    record = p.get("record", {})
    handle = author.get("handle", "unknown")
    rkey = p["uri"].rsplit("/", 1)[-1]           # last part of at://did/app.bsky.feed.post/<rkey>
    return Post(
        platform=PLATFORM,
        post_id=p["uri"],
        author_handle=handle,
        author_name=author.get("displayName") or handle,
        author_avatar=author.get("avatar", ""),
        content=record.get("text", ""),
        created_at=to_utc_iso(record.get("createdAt") or p.get("indexedAt", "")),
        url=f"https://bsky.app/profile/{handle}/post/{rkey}",
        likes=p.get("likeCount", 0) or 0,
        reposts=p.get("repostCount", 0) or 0,
        media=_media(p.get("embed")),
    )


def _media(embed: dict | None) -> list[Media]:
    """Bluesky puts photos/videos in an 'embed' object whose $type says what it is."""
    if not embed:
        return []
    kind = embed.get("$type", "")
    if kind == "app.bsky.embed.images#view":
        return [Media("image", i.get("fullsize", ""), i.get("thumb", ""), i.get("alt", ""))
                for i in embed.get("images", []) if i.get("fullsize")]
    if kind == "app.bsky.embed.video#view":
        # 'playlist' is an HLS stream (.m3u8); the web page plays it with hls.js
        return [Media("video", embed.get("playlist", ""), embed.get("thumbnail", ""), embed.get("alt", ""))]
    if kind == "app.bsky.embed.external#view":
        ext = embed.get("external", {})
        return [Media("link", ext.get("uri", ""), ext.get("thumb", ""), ext.get("title", ""))] if ext.get("uri") else []
    if kind == "app.bsky.embed.recordWithMedia#view":
        return _media(embed.get("media"))       # quote-post that also has photos/video
    return []
