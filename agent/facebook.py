"""Publishes to the Facebook Page through the Graph API (or saves locally in dry-run mode)."""
import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

import requests

from . import config

GRAPH = f"https://graph.facebook.com/{config.FB_API_VERSION}"


class FacebookError(RuntimeError):
    pass


def _check(resp: requests.Response) -> Dict:
    try:
        data = resp.json()
    except ValueError:
        raise FacebookError(f"HTTP {resp.status_code}: {resp.text[:300]}")
    if resp.status_code >= 400 or "error" in data:
        err = data.get("error", {})
        raise FacebookError(f"{err.get('type', 'Error')} ({err.get('code')}): {err.get('message', data)}")
    return data


def verify() -> Dict:
    """Confirms the token works and belongs to the configured Page."""
    if not (config.FB_PAGE_ID and config.FB_PAGE_TOKEN):
        raise FacebookError("FB_PAGE_ID and FB_PAGE_ACCESS_TOKEN must both be set.")
    r = requests.get(f"{GRAPH}/{config.FB_PAGE_ID}", params={
        "fields": "id,name,followers_count", "access_token": config.FB_PAGE_TOKEN}, timeout=30)
    return _check(r)


def publish(post: Dict, image_path: Optional[Path]) -> str:
    """Returns the Facebook post id (or a local folder path in dry-run mode)."""
    if config.DRY_RUN:
        return _save_locally(post, image_path)

    if not (config.FB_PAGE_ID and config.FB_PAGE_TOKEN):
        raise FacebookError("DRY_RUN is off but FB_PAGE_ID / FB_PAGE_ACCESS_TOKEN are missing.")

    if image_path:
        with open(image_path, "rb") as f:
            r = requests.post(
                f"{GRAPH}/{config.FB_PAGE_ID}/photos",
                data={"caption": post["caption"], "published": "true", "access_token": config.FB_PAGE_TOKEN},
                files={"source": (image_path.name, f, "image/png")},
                timeout=120,
            )
        data = _check(r)
        return data.get("post_id") or data["id"]

    r = requests.post(
        f"{GRAPH}/{config.FB_PAGE_ID}/feed",
        data={"message": post["caption"], "access_token": config.FB_PAGE_TOKEN},
        timeout=60,
    )
    return _check(r)["id"]


def _save_locally(post: Dict, image_path: Optional[Path]) -> str:
    folder = config.OUTPUT_DIR / datetime.now(config.tz()).strftime("%Y-%m-%d_%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "caption.txt").write_text(post["caption"] + "\n")
    (folder / "post.json").write_text(json.dumps(post, indent=2))
    if image_path:
        shutil.copy(image_path, folder / "graphic.png")
    return f"dry-run:{folder}"


def setup_from_user_token() -> Dict:
    """Swaps FB_USER_TOKEN (long-lived user token) in .env for a permanent Page token + Page id."""
    import os
    env_path = config.ROOT / ".env"
    user_token = os.getenv("FB_USER_TOKEN", "").strip()
    if not user_token:
        raise FacebookError("Put the long-lived user token on the FB_USER_TOKEN= line in .env first.")
    r = requests.get(f"{GRAPH}/me/accounts", params={
        "fields": "id,name,access_token,tasks", "limit": 100, "access_token": user_token}, timeout=30)
    pages = _check(r).get("data", [])
    if not pages:
        raise FacebookError("This token can't see any Pages. Re-generate it and select your Page in the pop-up.")
    want = (os.getenv("FB_PAGE_SELECT") or config.PAGE_NAME).lower()
    page = next((p for p in pages if p["name"].lower() == want), None) or (pages[0] if len(pages) == 1 else None)
    if page is None:
        names = ", ".join(p["name"] for p in pages)
        raise FacebookError(f"Several Pages found ({names}). Set PAGE_NAME in .env to the right one and rerun.")
    lines = [l for l in env_path.read_text().splitlines()
             if not l.startswith(("FB_PAGE_ID=", "FB_PAGE_ACCESS_TOKEN=", "FB_USER_TOKEN="))]
    lines += [f"FB_PAGE_ID={page['id']}", f"FB_PAGE_ACCESS_TOKEN={page['access_token']}"]
    env_path.write_text("\n".join(lines) + "\n")
    env_path.chmod(0o600)
    return {"name": page["name"], "id": page["id"], "can_post": "CREATE_CONTENT" in page.get("tasks", [])}
