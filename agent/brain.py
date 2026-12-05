"""Uses Claude to decide what to post and write it.

Claude gets: today's trending stories (from sources.py), what we've posted recently,
the time/day, and the page's voice guide. It can run a few web searches to confirm facts
or see how fans are reacting, then must call `submit_post` with the finished post.
"""
import json
from datetime import datetime
from typing import Dict, List, Optional

import anthropic

from . import config

SUBMIT_POST_TOOL = {
    "name": "submit_post",
    "description": "Submit the finished Facebook post. Call this exactly once, when the post is ready.",
    "strict": True,
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["kind", "topic_key", "why_this_will_engage", "sources", "format", "caption", "graphic", "photo_queries"],
        "properties": {
            "kind": {"type": "string", "enum": ["trending", "evergreen"],
                     "description": "trending = about a current story; evergreen = debate/nostalgia/lineup prompt."},
            "topic_key": {"type": "string",
                          "description": "Short lowercase slug for the topic, used to avoid repeats (e.g. 'hurts-medical-review', 'qb-manning-vs-montana')."},
            "why_this_will_engage": {"type": "string", "description": "One sentence: why fans will comment on this."},
            "sources": {"type": "array", "items": {"type": "string"},
                        "description": "URLs that back up any facts in the post. Empty for pure opinion/evergreen posts."},
            "format": {"type": "string", "enum": ["graphic", "text"],
                       "description": "graphic = image post with caption; text = text-only status post."},
            "caption": {"type": "string", "description": "The Facebook post text, following the voice guide."},
            "photo_queries": {"type": "array", "items": {"type": "string"},
                              "description": ("Image searches for the photos on the graphic. this_or_that: exactly two, "
                                              "option A then option B (e.g. 'Tim Tebow Florida Gators', 'Vince Young Texas Longhorns'). "
                                              "headline/stat/hot_take: one, for the main player, coach or moment, with the team/era "
                                              "that fits the post (e.g. 'Jalen Hurts Eagles'). lineup or text posts: []. "
                                              "Every other graphic needs one: when the post is not about one person, "
                                              "search for the team, stadium or moment (e.g. 'Ohio State Buckeyes football game').")},
            "graphic": {
                "type": "object",
                "additionalProperties": False,
                "description": "Graphic content. Fill it even for text posts (it is ignored). Use \"\" / [] for fields the template doesn't use.",
                "required": ["template", "kicker", "title", "subtitle", "option_a", "option_b", "items",
                             "stat_value", "stat_label", "cta"],
                "properties": {
                    "template": {"type": "string", "enum": ["headline", "this_or_that", "hot_take", "lineup", "stat"]},
                    "kicker": {"type": "string", "description": "Tiny label in the top pill, 1-3 words (BREAKING, REPORT, WHO YOU TAKING?, HOT TAKE, BUILD YOUR LINEUP, BY THE NUMBERS)."},
                    "title": {"type": "string", "description": "Main text. headline: <=80 chars. hot_take: the take, <=60 chars. this_or_that/lineup: the prompt, <=50 chars. stat: one context sentence."},
                    "subtitle": {"type": "string", "description": "headline/hot_take only: one supporting sentence, <=120 chars."},
                    "option_a": {"type": "string", "description": "this_or_that only, <=24 chars."},
                    "option_b": {"type": "string", "description": "this_or_that only, <=24 chars."},
                    "items": {"type": "array", "items": {"type": "string"},
                              "description": "lineup only: 3-8 slots. 'QB' for a blank slot, or 'QB: Name' for a filled one."},
                    "stat_value": {"type": "string", "description": "stat only: the number, e.g. '23' or '4,200'."},
                    "stat_label": {"type": "string", "description": "stat only: what the number is, <=40 chars."},
                    "cta": {"type": "string", "description": "Short call to comment shown in the red bar, <=32 chars (e.g. 'Comment A or B', 'Agree or disagree?')."},
                },
            },
        },
    },
}

SYSTEM_PROMPT = """You run the Facebook page "{page_name}", a page about NFL and college football. \
You post as the page itself, in the page's voice, and your job is to make posts that get fans \
commenting, reacting and sharing, because engagement drives the page's reach and revenue.

For each request you make exactly one post:

1. Look at the trending stories. Decide whether one of them is genuinely viral or semi-viral \
(many outlets covering it, fans reacting, a debate people care about) and fits our page.
   - If yes, make a TRENDING post about it. Use web search to confirm the key facts and see the \
angle fans are reacting to. Every fact in the post must be supported by what you found.
   - If nothing is hot enough, or the good stories were already covered in recent posts, make an \
EVERGREEN post: a this-or-that QB/player/coach debate from any era, build-your-perfect-lineup, \
a hot take, a nostalgia moment, a "rank these" prompt. Tie it loosely to the calendar when \
possible (e.g. rivalry week, playoffs, draft season, the matchups this week). Do not state \
uncertain stats in evergreen posts; opinions and well-known history are fine.
2. Avoid topics already in the recent-posts list, and vary the template/format from what was \
posted earlier today.
3. Pick the format: about 3 of every 4 posts should be graphics; text-only posts work best for \
quick polls, "finish this sentence", and short list questions.
4. For graphics, choose photo_queries. Every graphic except a lineup must have a relevant photo: \
it makes the post far more eye-catching. Search for the main player or coach, named with the team \
and era that match the post (a college debate gets college photos). If the post is not about one \
person, search for the team, stadium or moment instead.
5. Call submit_post with the result. Graphic text must be short and punchy; the caption carries the rest.

Before submitting, check the post against the page's voice guide below, especially the "Never" list.

<voice_guide>
{voice}
</voice_guide>"""


def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic(max_retries=4)


def _user_message(trending: List[Dict], recent_posts: List[Dict], todays_posts: List[Dict],
                  slot_note: str, force: Optional[str]) -> str:
    now = datetime.now(config.tz())
    recent = [{k: p.get(k) for k in ("date", "kind", "format", "template", "topic_key", "title")} for p in recent_posts]
    parts = [
        f"Current time: {now.strftime('%A, %B %d, %Y, %I:%M %p')} ({config.TIMEZONE}).",
        f"This is post #{len(todays_posts) + 1} today. {slot_note}",
        "",
        "Trending stories right now (buzz_score = how many outlets + how fresh; higher is hotter):",
        json.dumps(trending, indent=1) if trending else "(no feeds returned stories this run)",
        "",
        "Posts already made today:",
        json.dumps([{k: p.get(k) for k in ("time", "kind", "format", "template", "topic_key")} for p in todays_posts]) or "none",
        "",
        "Recent posts (don't repeat these topics):",
        json.dumps(recent) if recent else "none yet",
    ]
    if force == "evergreen":
        parts.append("\nFor this post, make an EVERGREEN post regardless of the news.")
    elif force == "trending":
        parts.append("\nFor this post, make a TRENDING post about the hottest suitable story.")
    return "\n".join(parts)


def create_post(trending: List[Dict], recent_posts: List[Dict], todays_posts: List[Dict],
                slot_note: str = "", force: Optional[str] = None) -> Dict:
    voice = (config.ROOT / "voice.md").read_text()
    system = SYSTEM_PROMPT.format(page_name=config.PAGE_NAME, voice=voice)
    tools = [
        {"type": "web_search_20260209", "name": "web_search", "max_uses": config.MAX_WEB_SEARCHES},
        SUBMIT_POST_TOOL,
    ]
    messages = [{"role": "user", "content": _user_message(trending, recent_posts, todays_posts, slot_note, force)}]
    client = _client()

    for _ in range(6):
        resp = client.beta.messages.create(
            model=config.MODEL,
            max_tokens=16000,
            system=system,
            tools=tools,
            messages=messages,
            output_config={"effort": config.EFFORT},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",  # if the model declines, the API retries on a fallback model
        )
        if resp.stop_reason == "refusal":
            raise RuntimeError(f"Claude declined this request: {resp.stop_details}")

        for block in resp.content:
            if block.type == "tool_use" and block.name == "submit_post":
                post = dict(block.input)
                post["_usage"] = {"input": resp.usage.input_tokens, "output": resp.usage.output_tokens}
                return _clean(post)

        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason == "pause_turn":
            continue  # long web search turn; let it keep going
        messages.append({"role": "user", "content": "Now call submit_post with the finished post."})

    raise RuntimeError("Claude never submitted a post.")


def _clean(post: Dict) -> Dict:
    g = post.get("graphic") or {}
    t = g.get("template")
    if t == "this_or_that" and not (g.get("option_a") and g.get("option_b")):
        g["template"] = "headline"
    if t == "lineup" and not g.get("items"):
        g["items"] = ["QB", "RB", "WR", "TE"]
    if t == "stat" and not g.get("stat_value"):
        g["template"] = "headline"
    post["graphic"] = g
    post["caption"] = post.get("caption", "").strip()
    return post
