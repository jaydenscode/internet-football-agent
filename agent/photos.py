"""Finds photos for post graphics with a general web image search (Bing Images).

Flow: search -> skip watermarked stock sites and junk -> download the top candidates ->
Claude looks at them and picks the cleanest, best-matching photo (or none).
"""
import base64
import hashlib
import html
import io
import json
import os
import re
from typing import Dict, List, Optional

import anthropic
import requests
from PIL import Image

from . import config

BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
CACHE = config.OUTPUT_DIR / "photo_cache"
CACHE.mkdir(parents=True, exist_ok=True)

# Sites whose images are watermarked or are product listings rather than photos.
SKIP_DOMAINS = re.compile(
    r"gettyimages|shutterstock|alamy|istockphoto|dreamstime|depositphotos|123rf|"
    r"ebayimg|ebay\.|amazon\.|walmart|etsy|fanatics|redbubble|tcdb|psacard|beckett", re.I)
SKIP_TITLES = re.compile(r"\b(card|rookie card|autograph|jersey for sale|poster|wallpaper|logo|meme|cartoon|drawing)\b", re.I)


def search_images(query: str, limit: int = 30) -> List[Dict]:
    r = requests.get(
        "https://www.bing.com/images/search",
        params={"q": query, "qft": "+filterui:imagesize-large+filterui:photo-photo", "form": "IRFLTR", "first": 1},
        headers={"User-Agent": BROWSER_UA, "Accept-Language": "en-US,en;q=0.9"},
        timeout=20,
    )
    r.raise_for_status()
    results = []
    for raw in re.findall(r'class="iusc"[^>]*?m="([^"]+)"', r.text)[:limit]:
        try:
            d = json.loads(html.unescape(raw))
        except ValueError:
            continue
        url, title = d.get("murl", ""), d.get("t", "")
        if not url or SKIP_DOMAINS.search(url) or SKIP_DOMAINS.search(d.get("purl", "")) or SKIP_TITLES.search(title):
            continue
        results.append({"url": url, "title": title, "page": d.get("purl", "")})
    return results


def _download(url: str) -> Optional[Image.Image]:
    try:
        r = requests.get(url, headers={"User-Agent": BROWSER_UA}, timeout=12)
        r.raise_for_status()
        img = Image.open(io.BytesIO(r.content)).convert("RGB")
    except Exception:
        return None
    w, h = img.size
    if min(w, h) < 450 or w / h > 2.2 or h / w > 2.2:
        return None
    return img


def _thumb_b64(img: Image.Image) -> str:
    t = img.copy()
    t.thumbnail((512, 512))
    buf = io.BytesIO()
    t.save(buf, "JPEG", quality=80)
    return base64.standard_b64encode(buf.getvalue()).decode()


def _pick_best(query: str, candidates: List[Dict]):
    """Asks Claude which candidate makes the best graphic photo. Returns (index or -1, focus_x, focus_y)."""
    content = [{"type": "text", "text": (
        f'These are image search results for "{query}". One will be the photo on a football Facebook '
        "graphic. Pick the best one. It must be a real photograph that shows the subject of the search "
        "(not a trading card, drawing, collage, screenshot or graphic) and must not have a watermark. "
        "Among those, prefer: the subject large and in focus, an action, sideline or game photo in the "
        "uniform/team that fits the search, and little or no overlaid text (small text near an edge is fine "
        "because the image gets cropped). A good real news photo of the subject is much better than nothing, "
        "so only answer -1 when none of the images actually shows the subject or every one is unusable. "
        "Also give the position of the main subject's head/upper body in that image as fractions of "
        "width and height (0-1), so the graphic can be cropped around them. "
        'Answer with JSON only: {"pick": <number>, "x": <0-1>, "y": <0-1>} or {"pick": -1} if none are usable.')}]
    for i, c in enumerate(candidates):
        content.append({"type": "text", "text": f"Image {i} - search title: {c['title'][:120]}"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": _thumb_b64(c["img"])}})
    resp = anthropic.Anthropic(max_retries=3).messages.create(
        model=config.MODEL, max_tokens=2000, output_config={"effort": "low"},
        messages=[{"role": "user", "content": content}],
    )
    text = "".join(b.text for b in resp.content if b.type == "text")
    m = re.search(r"\{[^{}]*\}", text, re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except ValueError:
        d = {}
    if "pick" not in d:
        print(f"[photos] picker gave no usable answer: {text[:200]!r}")
    pick = int(d.get("pick", -1))
    fx = min(1.0, max(0.0, float(d.get("x", 0.5))))
    fy = min(1.0, max(0.0, float(d.get("y", 0.35))))
    return (pick if -1 <= pick < len(candidates) else -1), fx, fy


def find_photo(query: str, batch: int = 6, batches: int = 3) -> Optional[Dict]:
    """Returns {"path", "url", "page", "title", "query", "fx", "fy"} or None (fx/fy = subject position).

    Looks at up to `batches` groups of `batch` downloaded results, asking Claude to pick from each
    group in turn. If the specific search (e.g. 'Kyler Murray Minnesota Vikings 2026') finds nothing
    usable, retries with just the name ('Kyler Murray'), since brand-new team photos are often scarce."""
    if not query.strip():
        return None
    found = _find_photo(query, batch, batches)
    words = query.split()
    if found is None and len(words) > 2:
        name = " ".join(words[:2])
        print(f"[photos] retrying with just {name!r}")
        found = _find_photo(name, batch, batches)
    return found


def _find_photo(query: str, batch: int, batches: int) -> Optional[Dict]:
    try:
        results = search_images(query, limit=60)
    except Exception as e:
        print(f"[photos] search failed for {query!r}: {e}")
        return None
    print(f"[photos] {query!r}: {len(results)} results")
    tried = 0
    pending = iter(results)
    for _ in range(batches):
        candidates = []
        for res in pending:
            img = _download(res["url"])
            if img is not None:
                candidates.append({**res, "img": img})
            if len(candidates) >= batch:
                break
        if not candidates:
            break
        tried += len(candidates)
        if os.getenv("PHOTO_DEBUG"):
            dbg = config.OUTPUT_DIR / "photo_debug"
            dbg.mkdir(parents=True, exist_ok=True)
            for c in candidates:
                name = hashlib.md5(c["url"].encode()).hexdigest()[:10]
                c["img"].copy().resize((400, int(400 * c["img"].height / c["img"].width))).save(dbg / f"{name}.jpg")
                print(f"[photos] candidate {name} {c['img'].size} {c['url'][:100]}")
        try:
            pick, fx, fy = _pick_best(query, candidates)
        except Exception as e:
            print(f"[photos] picker failed ({e}); using first result")
            pick, fx, fy = 0, 0.5, 0.35
        if pick >= 0:
            best = candidates[pick]
            path = CACHE / (hashlib.md5(best["url"].encode()).hexdigest() + ".jpg")
            best["img"].save(path, "JPEG", quality=92)
            print(f"[photos] {query!r} -> {best['url'][:90]}")
            return {"path": str(path), "url": best["url"], "page": best["page"], "title": best["title"],
                    "query": query, "fx": fx, "fy": fy}
    print(f"[photos] no good photo for {query!r} after looking at {tried} images")
    return None


if __name__ == "__main__":
    import sys
    for q in sys.argv[1:] or ["Tim Tebow Florida Gators", "Vince Young Texas Longhorns"]:
        print(q, "->", find_photo(q))
