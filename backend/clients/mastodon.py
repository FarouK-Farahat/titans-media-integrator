"""Mastodon client (REST API + real OAuth 2.0 login, as in Lecture 8).

OAuth steps:
 1. register_app()   POST /api/v1/apps         -> client_id + client_secret
 2. authorize_url()  send the user to /oauth/authorize; they log in ON MASTODON
 3. exchange_code()  POST /oauth/token          -> access_token
 Our app never sees the user's Mastodon password.

Feed: GET /api/v1/timelines/home  ("Home" feed, LATEST posts)
"""
from urllib.parse import urlencode

import httpx

from .. import config
from ..models import Media, Post, html_to_text, to_utc_iso
from .errors import PlatformError, explain

PLATFORM = "mastodon"
SCOPES = "read"                     # we only read; we never post for the user
REDIRECT_URI = f"{config.APP_URL}/auth/mastodon/callback"


def normalize_instance(instance: str) -> str:
    instance = (instance or config.MASTODON_INSTANCE).strip().rstrip("/")
    if not instance.startswith("http"):
        instance = "https://" + instance
    return instance


async def register_app(instance: str) -> dict:
    try:
        async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as client:
            r = await client.post(f"{instance}/api/v1/apps", data={
                "client_name": "Titans Media Integrator",
                "redirect_uris": REDIRECT_URI,
                "scopes": SCOPES,
            })
            r.raise_for_status()
            data = r.json()
    except Exception as exc:
        raise explain(PLATFORM, exc)
    return {"client_id": data["client_id"], "client_secret": data["client_secret"]}


def authorize_url(instance: str, client_id: str, state: str) -> str:
    query = urlencode({
        "client_id": client_id,
        "scope": SCOPES,
        "redirect_uri": REDIRECT_URI,
        "response_type": "code",
        "state": state,               # random value, checked on return (stops CSRF)
    })
    return f"{instance}/oauth/authorize?{query}"


async def exchange_code(instance: str, app: dict, code: str) -> dict:
    """Swap the one-time code for an access token, then ask who the user is."""
    try:
        async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as client:
            r = await client.post(f"{instance}/oauth/token", data={
                "grant_type": "authorization_code",
                "code": code,
                "client_id": app["client_id"],
                "client_secret": app["client_secret"],
                "redirect_uri": REDIRECT_URI,
                "scope": SCOPES,
            })
            r.raise_for_status()
            token = r.json()["access_token"]
            me = await client.get(f"{instance}/api/v1/accounts/verify_credentials",
                                  headers={"Authorization": f"Bearer {token}"})
            me.raise_for_status()
            acct = me.json()
    except Exception as exc:
        raise explain(PLATFORM, exc)
    domain = instance.split("://", 1)[-1]
    return {"instance": instance, "access_token": token, "handle": f"{acct['acct']}@{domain}"}


async def fetch_timeline(session: dict, limit: int) -> list[Post]:
    """Download the latest posts from the people the user follows."""
    try:
        async with httpx.AsyncClient(timeout=config.HTTP_TIMEOUT) as client:
            r = await client.get(f"{session['instance']}/api/v1/timelines/home",
                                 params={"limit": min(limit, 40)},
                                 headers={"Authorization": f"Bearer {session['access_token']}"})
            r.raise_for_status()
            statuses = r.json()
    except Exception as exc:
        raise explain(PLATFORM, exc)

    posts = []
    for s in statuses:
        try:
            posts.append(_to_post(s, session["instance"]))
        except (KeyError, TypeError):
            continue  # skip one unavailable post, keep the rest
    return posts


def _to_post(status: dict, instance: str) -> Post:
    """Translate one Mastodon status JSON into our common Post."""
    s = status.get("reblog") or status       # a boost: show the ORIGINAL post
    acct = s["account"]
    handle = acct["acct"] if "@" in acct["acct"] else f"{acct['acct']}@{instance.split('://', 1)[-1]}"
    text = html_to_text(s.get("content", ""))
    if s.get("spoiler_text"):
        text = f"[CW: {s['spoiler_text']}]\n{text}"
    return Post(
        platform=PLATFORM,
        post_id=s.get("uri") or s["id"],     # 'uri' is the same on every server
        author_handle=handle,
        author_name=acct.get("display_name") or acct["acct"],
        author_avatar=acct.get("avatar", ""),
        content=text,
        created_at=to_utc_iso(s.get("created_at", "")),
        url=s.get("url") or s.get("uri", ""),
        likes=s.get("favourites_count", 0) or 0,
        reposts=s.get("reblogs_count", 0) or 0,
        media=_media(s.get("media_attachments", []), s.get("card")),
    )


def _media(attachments: list, card: dict | None) -> list[Media]:
    kinds = {"image": "image", "video": "video", "gifv": "gif", "audio": "video"}
    out = [Media(kinds.get(a.get("type"), "image"), a.get("url") or a.get("remote_url") or "",
                 a.get("preview_url") or "", a.get("description") or "")
           for a in attachments if a.get("type") in kinds and (a.get("url") or a.get("remote_url"))]
    if not out and card and card.get("url"):          # link preview card
        out.append(Media("link", card["url"], card.get("image") or "", card.get("title") or ""))
    return out
