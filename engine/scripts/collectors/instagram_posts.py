#!/usr/bin/env python3
"""
Recent Instagram posts for the account, from the Graph API, as a small JSON
file other tools can count: engine/output/instagram-posts.json.

Needs META_GRAPH_TOKEN (long-lived user/page token with instagram_basic) and
IG_BUSINESS_ACCOUNT_ID, from ~/.ai_secrets.json or the environment (the
GitHub Actions workflow passes both as secrets). Keeps id, timestamp, media
type and permalink only; no captions, so the file says when, not what.
"""
import json
import os
import sys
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


def fetch(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def main() -> int:
    token = get_key("META_GRAPH_TOKEN")
    ig_id = get_key("IG_BUSINESS_ACCOUNT_ID")
    if not token or not ig_id:
        print("instagram_posts: META_GRAPH_TOKEN and IG_BUSINESS_ACCOUNT_ID are required", file=sys.stderr)
        return 1
    posts = []
    url = f"{GRAPH}/{ig_id}/media?" + urllib.parse.urlencode({"fields": FIELDS, "limit": 100, "access_token": token})
    while url and len(posts) < MAX_POSTS:
        page = fetch(url)
        for m in page.get("data", []):
            posts.append({k: m.get(k) for k in ("id", "timestamp", "media_type", "media_product_type", "permalink")})
        url = page.get("paging", {}).get("next")
    posts.sort(key=lambda p: p.get("timestamp") or "", reverse=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "account": ig_id, "count": len(posts), "posts": posts}, indent=1) + "\n")
    newest = posts[0]["timestamp"] if posts else "none"
    print(f"instagram_posts: {len(posts)} posts, newest {newest} → {OUT.relative_to(OUT.parents[2])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
