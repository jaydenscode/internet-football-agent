"""Decides WHEN to post: 3-5 posts a day at randomized times inside proven engagement windows.

Each day gets a fresh plan (saved in data/schedule.json). The `tick` command runs every
~20-30 minutes (from GitHub Actions or cron); each tick posts at most once, and only when a
planned slot is due. Hard limits: never more than MAX_POSTS_PER_DAY, and at least
MIN_MINUTES_BETWEEN_POSTS between posts.
"""
import json
import random
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from . import brain, config, facebook, graphics, photos, sources

SCHEDULE_FILE = config.DATA_DIR / "schedule.json"
HISTORY_FILE = config.DATA_DIR / "history.json"

# (start, end, what fans are doing) in local time
WINDOWS = [
    ("08:00", "09:45", "Morning scroll: good for a news recap of what happened overnight or a quick debate."),
    ("11:30", "13:30", "Lunch break: debates and this-or-that posts do well."),
    ("15:30", "17:30", "After work/school: hot takes and trending reactions."),
    ("18:45", "20:30", "Prime time: biggest audience; use the strongest post (trending if anything is hot)."),
    ("21:00", "22:45", "Late night: nostalgia, build-your-lineup, all-time debates."),
]
MAX_LATE_HOURS = 3      # a slot missed by more than this is dropped (once the daily minimum is met)
MAX_ATTEMPTS = 3


def _load(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def _save(path: Path, data):
    path.write_text(json.dumps(data, indent=2))


def _hm(day: datetime, hhmm: str) -> datetime:
    h, m = map(int, hhmm.split(":"))
    return day.replace(hour=h, minute=m, second=0, microsecond=0)


def make_plan(now: datetime) -> Dict:
    n = random.randint(config.MIN_POSTS_PER_DAY, config.MAX_POSTS_PER_DAY)
    n = max(1, min(n, len(WINDOWS)))
    chosen = sorted(random.sample(range(len(WINDOWS)), n))
    if n < len(WINDOWS) and 3 not in chosen:          # always hit prime time
        chosen[-1 if chosen[-1] < 3 else 0] = 3
        chosen = sorted(set(chosen))
    slots = []
    for i in chosen:
        start, end, note = WINDOWS[i]
        a, b = _hm(now, start), _hm(now, end)
        t = a + timedelta(minutes=random.randint(0, int((b - a).total_seconds() // 60)))
        slots.append({"time": t.isoformat(), "note": note, "status": "pending", "attempts": 0})
    return {"date": now.date().isoformat(), "target": len(slots), "slots": slots}


def todays_plan(now: datetime) -> Dict:
    plan = _load(SCHEDULE_FILE, {})
    if plan.get("date") != now.date().isoformat():
        plan = make_plan(now)
        _save(SCHEDULE_FILE, plan)
    return plan


def history() -> List[Dict]:
    return _load(HISTORY_FILE, [])


def make_one_post(slot_note: str = "", force: Optional[str] = None) -> Dict:
    """Finds content, writes it, renders the graphic, publishes. Returns the history record."""
    now = datetime.now(config.tz())
    hist = history()
    today = [p for p in hist if p.get("date") == now.date().isoformat() and bool(p.get("dry_run")) == config.DRY_RUN]
    if len(today) >= config.MAX_POSTS_PER_DAY:
        raise RuntimeError(f"Already posted {len(today)} times today (max {config.MAX_POSTS_PER_DAY}).")

    trending = sources.trending_stories()
    print(f"[agent] {len(trending)} trending stories found; asking Claude for a post...")
    post = brain.create_post(trending, hist[-25:], today, slot_note, force)

    image_path = None
    if post["format"] == "graphic":
        queries = post.get("photo_queries") or []
        if post["graphic"].get("template") == "lineup":
            queries = []
        found = [photos.find_photo(q) for q in queries[:2]]
        post["photos_used"] = [{"query": f["query"], "url": f["url"], "page": f["page"]} for f in found if f]
        image_path = config.OUTPUT_DIR / "latest_graphic.png"
        graphics.render(post["graphic"], image_path, found)

    post_id = facebook.publish(post, image_path)
    record = {
        "date": now.date().isoformat(),
        "time": now.strftime("%H:%M"),
        "post_id": post_id,
        "kind": post["kind"],
        "format": post["format"],
        "template": post["graphic"].get("template") if post["format"] == "graphic" else None,
        "topic_key": post["topic_key"],
        "title": post["graphic"].get("title") or post["caption"][:80],
        "caption": post["caption"],
        "why": post.get("why_this_will_engage"),
        "sources": post.get("sources", []),
        "photos": post.get("photos_used", []),
        "dry_run": config.DRY_RUN,
    }
    hist.append(record)
    _save(HISTORY_FILE, hist[-300:])
    print(f"[agent] {'SAVED (dry run)' if config.DRY_RUN else 'POSTED'}: {record['kind']}/{record['format']} "
          f"'{record['title']}' -> {post_id}")
    print("-" * 60 + f"\n{post['caption']}\n" + "-" * 60)
    return record


def tick() -> None:
    now = datetime.now(config.tz())
    plan = todays_plan(now)
    hist = history()
    today = [p for p in hist if p.get("date") == now.date().isoformat() and bool(p.get("dry_run")) == config.DRY_RUN]

    if len(today) >= config.MAX_POSTS_PER_DAY:
        print(f"[tick] daily max reached ({len(today)}).")
        return
    if today:
        last = datetime.fromisoformat(f"{today[-1]['date']}T{today[-1]['time']}").replace(tzinfo=config.tz())
        if now - last < timedelta(minutes=config.MIN_MINUTES_BETWEEN_POSTS):
            print(f"[tick] last post was at {today[-1]['time']}; waiting for spacing.")
            return

    due = [s for s in plan["slots"] if s["status"] == "pending" and datetime.fromisoformat(s["time"]) <= now]
    if not due:
        nxt = next((s["time"][11:16] for s in plan["slots"] if s["status"] == "pending"), None)
        print(f"[tick] nothing due. Posted {len(today)}/{plan['target']} today. Next slot: {nxt or 'none'}")
        return

    slot = due[0]
    late_h = (now - datetime.fromisoformat(slot["time"])).total_seconds() / 3600
    if late_h > MAX_LATE_HOURS and len(today) >= config.MIN_POSTS_PER_DAY:
        slot["status"] = "skipped_late"
        _save(SCHEDULE_FILE, plan)
        print(f"[tick] skipped a slot that was {late_h:.1f}h late (daily minimum already met).")
        return

    slot["attempts"] += 1
    try:
        rec = make_one_post(slot_note=slot["note"])
        slot["status"] = "done"
        slot["post_id"] = rec["post_id"]
    except Exception as e:
        traceback.print_exc()
        slot["last_error"] = str(e)[:500]
        if slot["attempts"] >= MAX_ATTEMPTS:
            slot["status"] = "failed"
        _save(SCHEDULE_FILE, plan)
        raise
    _save(SCHEDULE_FILE, plan)
