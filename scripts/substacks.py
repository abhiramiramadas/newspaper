"""Essays from the Substacks in sources.json ("substacks"), for the
"From the Substacks" page of The Daily Abby.

Unlike the news, these are not rewritten: each essay keeps the writer's own
headline and subtitle, with a short excerpt and a link to read it on their site.
"""
import calendar
import datetime
import html
import json
import random
import re
import time
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime

import feedparser
import requests

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 DailyAbby/1.0"
HEADERS = {"User-Agent": UA, "Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.8"}


def _clean(text):
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text or "", flags=re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def _cut(text, words):
    parts = text.split()
    return text if len(parts) <= words else " ".join(parts[:words]).rstrip(",;:—-") + "…"


def _when(e):
    for key in ("published_parsed", "updated_parsed"):
        if e.get(key):
            return datetime.datetime.fromtimestamp(calendar.timegm(e[key]), datetime.timezone.utc)
    for key in ("published", "updated"):
        if e.get(key):
            try:
                return parsedate_to_datetime(e[key])
            except (TypeError, ValueError):
                try:
                    return datetime.datetime.fromisoformat(str(e[key]).replace("Z", "+00:00"))
                except ValueError:
                    pass
    return None


def _image(e):
    for enc in e.get("enclosures", []):
        if str(enc.get("type", "")).startswith("image") and enc.get("href"):
            return enc["href"]
    for m in list(e.get("media_content", [])) + list(e.get("media_thumbnail", [])):
        if m.get("url"):
            return m["url"]
    return None


def _feed(url):
    """Substack throttles busy IP ranges (CI runners) with 403/429: back off, retry."""
    err = None
    for wait in (0, 8, 20):
        time.sleep(wait)
        try:
            r = requests.get(url, headers=HEADERS, timeout=20)
            if r.status_code in (403, 429, 503):
                err = f"HTTP {r.status_code}"
                continue
            r.raise_for_status()
            return feedparser.parse(r.content), None
        except requests.RequestException as e:
            err = type(e).__name__
    return None, err


def _archive(feed_url):
    """Fallback: Substack's public archive API when the RSS feed refuses us."""
    base = feed_url.rsplit("/feed", 1)[0]
    r = requests.get(f"{base}/api/v1/archive?sort=new&limit=12", headers={**HEADERS, "Accept": "application/json"}, timeout=20)
    r.raise_for_status()
    return [feedparser.FeedParserDict({
        "title": p.get("title"), "link": p.get("canonical_url"),
        "summary": p.get("subtitle") or p.get("description") or "", "published": p.get("post_date"),
        "author": ", ".join(b.get("name", "") for b in p.get("publishedBylines") or []),
        "media_content": [{"url": p["cover_image"]}] if p.get("cover_image") else [],
        "_words": p.get("wordcount") or 0, "_paid": p.get("audience") == "only_paid",
    }) for p in r.json()]


def _posts(src):
    feed, err = _feed(src["feed"])
    entries = feed.entries if feed is not None else []
    if not entries:
        try:
            entries = _archive(src["feed"])
        except Exception:  # noqa: BLE001 - one broken newsletter must not stop the paper
            return src, [], err or "failed"
    out = []
    for e in entries[:15]:
        title, link = _clean(e.get("title")), e.get("link")
        if not title or not link:
            continue
        body = e.get("content", [{}])[0].get("value", "") if e.get("content") else ""
        words = e.get("_words") or (len(_clean(body).split()) if body else 0)
        sub = _clean(e.get("summary") or e.get("description") or "")
        if sub.startswith(title):
            sub = sub[len(title):].strip(" -—:")
        out.append({
            "title": title, "url": link.split("?")[0], "publication": src["name"],
            "author": _clean(e.get("author")) or src["author"], "section": src.get("section", ""),
            "published": _when(e), "subtitle": _cut(sub or _clean(body), 40), "image": _image(e),
            "minutes": max(1, round(words / 230)) if words else None,
            "paid": bool(e.get("_paid")) or (bool(re.search(r"(paid subscribers|subscribe to read)", body, re.I)) and words < 400),
        })
    return src, out, None


def pick_essays(sources, prefs, seen_path, today):
    """Return (essays, stats). Updates the seen file so an essay runs only once."""
    cfg = prefs.get("substacks", {})
    subs = sources.get("substacks", [])
    if not subs:
        return [], {"read": 0, "total": 0}
    with ThreadPoolExecutor(max_workers=3) as pool:  # gentle: Substack throttles bursts
        results = list(pool.map(_posts, subs))
    now = datetime.datetime.now(datetime.timezone.utc)
    seen = json.loads(seen_path.read_text()) if seen_path.exists() else {}
    keep_after = (today - datetime.timedelta(days=cfg.get("dont_repeat_for_days", 21))).isoformat()
    seen = {u: d for u, d in seen.items() if d >= keep_after}
    fresh_after = now - datetime.timedelta(days=cfg.get("new_within_days", 3))
    interests = cfg.get("interests", {})

    def score(p):
        text = f"{p['title']} {p['subtitle']}".lower()
        s = sum(w for k, w in interests.items() if re.search(rf"\b{re.escape(k)}\b", text))
        s += max(0, 48 - (now - p["published"]).total_seconds() / 3600) / 12
        s += (1 if p["image"] else 0) + (1.5 if (p["minutes"] or 0) >= 5 else 0) - (4 if p["paid"] else 0)
        return s

    pool_all = [p for _, posts, _ in results for p in posts]
    fresh = sorted((p for p in pool_all if p["published"] and p["published"] >= fresh_after and p["url"] not in seen),
                   key=score, reverse=True)
    picks, used = [], set()
    for p in fresh:
        if p["publication"] in used:
            continue
        picks.append(p)
        used.add(p["publication"])
        if len(picks) >= cfg.get("max_essays", 6):
            break
    if not picks:  # quiet few days: one older piece rather than an empty page
        older = [p for p in pool_all if p["url"] not in seen and not p["paid"]]
        if older:
            picks = [random.Random(today.isoformat()).choice(older)]
    for p in picks:
        seen[p["url"]] = today.isoformat()
        p["date_label"] = p["published"].strftime("%d %b") if p["published"] else ""
        p.pop("published", None)
    seen_path.write_text(json.dumps(seen, indent=0, sort_keys=True))
    read = sum(1 for _, posts, err in results if posts and not err)
    failed = [s["name"] for s, posts, err in results if not posts]
    if failed:
        print("Substacks that failed:", ", ".join(failed))
    return picks, {"read": read, "total": len(subs)}
