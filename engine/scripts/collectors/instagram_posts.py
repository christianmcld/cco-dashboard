#!/usr/bin/env python3
"""
Recent Instagram posts for one username, from the Graph API, as a small JSON
file other tools can count: engine/output/instagram-posts.json.

Needs META_GRAPH_TOKEN (long-lived user/page token with instagram_basic) and
IG_BUSINESS_ACCOUNT_ID, from ~/.ai_secrets.json or the environment (the GitHub
Actions workflow passes both as secrets), and IG_USERNAME, the account to
track. The username is resolved two ways: as one of the Instagram accounts
linked to the token's own Pages (full access), else through the business
account's business_discovery lookup, which reads any Business or Creator
profile's public posts. A personal (non-professional) profile is not readable
by the Graph API at all; the script says so and exits non-zero.

Keeps id, timestamp, media type and permalink only; no captions, so the file
says when, not what.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from lib.secrets import get_key  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]  # engine/
OUT = Path(os.environ.get("CCO_DASH_DIR", str(ROOT.parent))) / "engine" / "output" / "instagram-posts.json"
GRAPH = "https://graph.facebook.com/v21.0"
FIELDS = "id,timestamp,media_type,media_product_type,permalink"
MAX_POSTS = 200
KEEP = ("id", "timestamp", "media_type", "media_product_type", "permalink")


def get(path: str, token: str, **params) -> dict:
    params["access_token"] = token
    url = f"{GRAPH}/{path}?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(body).get("error", {}).get("message", body)
        except json.JSONDecodeError:
            msg = body
        raise RuntimeError(f"HTTP {e.code} on /{path.split('?')[0]}: {msg[:300]}") from None


def linked_accounts(token: str) -> list[dict]:
    """Instagram accounts linked to the Pages this token manages: {id, username}."""
    out = []
    page = get("me/accounts", token, fields="name,instagram_business_account{id,username}", limit=100)
    for p in page.get("data", []):
        ig = p.get("instagram_business_account")
        if ig and ig.get("username"):
            out.append({"id": ig["id"], "username": ig["username"], "page": p.get("name")})
    return out


def own_media(ig_id: str, token: str) -> list[dict]:
    posts, url = [], None
    page = get(f"{ig_id}/media", token, fields=FIELDS, limit=100)
    while True:
        posts.extend({k: m.get(k) for k in KEEP} for m in page.get("data", []))
        url = page.get("paging", {}).get("next")
        if not url or len(posts) >= MAX_POSTS:
            break
        with urllib.request.urlopen(url, timeout=30) as r:
            page = json.loads(r.read().decode("utf-8"))
    return posts


def discovered_media(caller_ig_id: str, username: str, token: str) -> tuple[dict, list[dict]]:
    """Public posts of another Business/Creator account, through business_discovery."""
    data = get(caller_ig_id, token, fields=f"business_discovery.username({username}){{id,username,media_count,media.limit(100){{{FIELDS}}}}}")
    bd = data.get("business_discovery") or {}
    media = (bd.get("media") or {}).get("data", [])
    return bd, [{k: m.get(k) for k in KEEP} for m in media]


def main() -> int:
    token = get_key("META_GRAPH_TOKEN")
    caller = get_key("IG_BUSINESS_ACCOUNT_ID")
    username = (get_key("IG_USERNAME") or "").strip().lstrip("@").lower()
    if not token or not caller or not username:
        print("instagram_posts: META_GRAPH_TOKEN, IG_BUSINESS_ACCOUNT_ID and IG_USERNAME are required", file=sys.stderr)
        return 1

    linked = linked_accounts(token)
    print("instagram_posts: accounts linked to this token: " + (", ".join(f"@{a['username']} ({a['page']})" for a in linked) or "none"))
    mine = next((a for a in linked if a["username"].lower() == username), None)
    try:
        if mine:
            how, account_id, posts = "linked account", mine["id"], own_media(mine["id"], token)
        else:
            bd, posts = discovered_media(caller, username, token)
            how, account_id = "business_discovery", bd.get("id")
            if not account_id:
                raise RuntimeError(f"business_discovery returned no account for @{username}")
    except RuntimeError as e:
        print(f"instagram_posts: could not read @{username}: {e}", file=sys.stderr)
        print("instagram_posts: the Graph API reads Business and Creator profiles only. If @" + username + " is a personal profile, switch it to Creator in Instagram → Settings → Account type and tools (free), then re-run.", file=sys.stderr)
        return 2

    posts.sort(key=lambda p: p.get("timestamp") or "", reverse=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "username": username, "account": account_id, "via": how, "count": len(posts), "posts": posts}, indent=1) + "\n")
    newest = posts[0]["timestamp"] if posts else "none"
    print(f"instagram_posts: @{username} via {how}: {len(posts)} posts, newest {newest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
