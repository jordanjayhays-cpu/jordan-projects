#!/usr/bin/env python3
"""
PK voice-of-the-audience harvester.

Collects genuine public audience comments about emotionally resonant, introspective
music, via the ScrapeCreators API (a permitted commercial provider). No access
controls are bypassed and no rows are fabricated.

Reads the API key from the SC_KEY environment variable. NEVER hard-code it here:
this repository is public.

    export SC_KEY=...            # never commit this
    python3 pipeline/audience_harvest.py

Outputs (appended, resumable):
    docs/audience/data/raw/comments.csv     one row per comment
    docs/audience/data/raw/sources.csv      one row per source fetched
    docs/audience/data/raw/_state.json      resume state

Privacy: author names, handles, channel IDs and avatars are returned by the API and
are deliberately NOT stored, per the instruction to strip unnecessary identifiers.

Lyric quotations: fans often quote the song back. Rows where the comment looks like a
quotation are flagged `likely_lyric_quote=1`. Those rows must be excluded from any
published quote list; they stay in the corpus because the fact of quoting is itself a
finding.
"""

import csv
import json
import os
import re
import sys
import time
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path

import urllib.request

API = "https://api.scrapecreators.com"
KEY = os.environ.get("SC_KEY", "").strip()
if not KEY:
    sys.exit("SC_KEY not set. export SC_KEY=... (never commit it)")

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "audience" / "data" / "raw"
OUT.mkdir(parents=True, exist_ok=True)
COMMENTS = OUT / "comments.csv"
SOURCES = OUT / "sources.csv"
STATE = OUT / "_state.json"

TODAY = datetime.now(timezone.utc).date().isoformat()

# ----------------------------------------------------------------------------- targets

SONGS = {
    "Kid Cudi": ["Pursuit Of Happiness", "Soundtrack 2 My Life", "Mr. Rager",
                 "Up Up And Away", "Solo Dolo"],
    "Russ": ["Losin Control", "3:15 Breathe", "Nobody Knows",
             "Do It Myself", "Missin You Crazy"],
    "Kendrick Lamar": ["u To Pimp A Butterfly", "FEAR. DAMN", "Alright",
                       "Sing About Me I'm Dying Of Thirst", "Mortal Man"],
    "Eminem": ["Mockingbird", "Stan ft Dido", "Not Afraid",
               "Lose Yourself", "When I'm Gone"],
    "Lil Wayne": ["How To Love", "Mirror ft Bruno Mars", "Tie My Hands",
                  "Shoot Me Down", "Dontgetit"],
    "J. Cole": ["Love Yourz", "Apparently", "4 Your Eyez Only",
                "Lost Ones", "Friends ft Ty Dolla Sign"],
    "Mac Miller": ["Self Care", "2009", "Good News",
                   "Come Back To Earth", "Perfect Circle"],
    "Stromae": ["Formidable", "Papaoutai", "L'enfer",
                "Alors on danse", "Carmen"],
    "NF": ["Let You Down", "Mansion", "How Could You Leave Us",
           "The Search", "Time"],
}

SUBREDDITS = ["hiphopheads", "KidCudi", "russ", "KendrickLamar", "Eminem",
              "lilwayne", "Jcole", "MacMiller", "NFrealmusic", "Music",
              "philosophy", "Stoicism"]

REDDIT_QUERIES = [
    "lyrics that changed my life",
    "song that got me through the worst time",
    "life changing song",
    "lyrics that hit different as you get older",
    "song that made me cry",
    "most meaningful lyrics",
    "music helped my depression",
    "song that changed my perspective",
    "philosophical rap lyrics",
    "rapper who understands me",
]

TIKTOK_QUERIES = [
    "lyrics that hit different",
    "deep rap lyrics",
    "song that changed my life",
    "lyrics that made me cry",
    "philosophical rap",
    "rap lyrics about life",
    "song that describes my life",
    "lyrics i felt that",
]

# ------------------------------------------------------------------------------ helpers

QUOTE_RE = re.compile(r'[\"“”‘’]')


def likely_lyric_quote(text: str) -> int:
    """Heuristic: the comment is mostly a quotation rather than the commenter's words."""
    t = text.strip()
    if len(t) > 420:
        return 0
    quoted = QUOTE_RE.findall(t)
    if len(quoted) >= 2:
        # how much of the comment sits inside the outermost quote marks
        first = QUOTE_RE.search(t)
        last = None
        for m in QUOTE_RE.finditer(t):
            last = m
        if first and last and last.start() > first.end():
            span = last.start() - first.end()
            if span / max(len(t), 1) > 0.55:
                return 1
    return 0


def get(path: str, params: dict, tries: int = 4):
    url = f"{API}/{path}?" + urllib.parse.urlencode(params, safe=":/?=&@")
    for attempt in range(tries):
        req = urllib.request.Request(url, headers={"x-api-key": KEY,
                                                   "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < tries - 1:
                time.sleep(3 * (attempt + 1))
                continue
            print(f"  HTTP {e.code} {path} {params.get('url') or params.get('query') or ''}",
                  flush=True)
            return None
        except Exception as e:
            if attempt < tries - 1:
                time.sleep(3 * (attempt + 1))
                continue
            print(f"  ERR {type(e).__name__} {path}", flush=True)
            return None
    return None


state = json.loads(STATE.read_text()) if STATE.exists() else {"done": [], "n": 0}
done = set(state["done"])

CFIELDS = ["platform", "artist", "content_title", "comment_text", "engagement_count",
           "reply_count", "is_reply", "published_approx", "source_url",
           "collection_date", "sample_order", "likely_lyric_quote"]
SFIELDS = ["platform", "artist", "content_title", "source_url", "collection_date", "note"]

new_comments, new_sources = (not COMMENTS.exists()), (not SOURCES.exists())
cf = COMMENTS.open("a", newline="", encoding="utf-8")
sf = SOURCES.open("a", newline="", encoding="utf-8")
cw, sw = csv.DictWriter(cf, CFIELDS), csv.DictWriter(sf, SFIELDS)
if new_comments:
    cw.writeheader()
if new_sources:
    sw.writeheader()

TOTAL = 0


def clean(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


def emit(row):
    global TOTAL
    if not row["comment_text"]:
        return
    cw.writerow(row)
    TOTAL += 1


def save(tag):
    done.add(tag)
    state["done"] = sorted(done)
    state["n"] = TOTAL
    STATE.write_text(json.dumps(state))
    cf.flush()
    sf.flush()


# ----------------------------------------------------------------------------- youtube

def yt_pick(videos, artist):
    """Prefer the artist's own channel, else the most-viewed result."""
    if not videos:
        return None
    a = artist.lower().replace(".", "").replace(" ", "")
    for v in videos:
        ch = (v.get("channel") or {}).get("title", "").lower().replace(" ", "")
        if a and a in ch:
            return v
    return max(videos, key=lambda v: v.get("viewCountInt") or 0)


def harvest_youtube(pages_top=3, pages_new=2):
    for artist, songs in SONGS.items():
        for song in songs:
            tag = f"yt|{artist}|{song}"
            if tag in done:
                continue
            d = get("v1/youtube/search", {"query": f"{artist} {song}", "type": "videos"})
            v = yt_pick((d or {}).get("videos"), artist)
            if not v:
                print(f"  no video: {artist} / {song}", flush=True)
                save(tag)
                continue
            url, title = v["url"], clean(v.get("title")) or song
            ch = (v.get("channel") or {}).get("title", "")
            official = artist.lower().replace(".", "").replace(" ", "") in \
                ch.lower().replace(" ", "")
            sw.writerow({"platform": "YouTube", "artist": artist, "content_title": title,
                         "source_url": url, "collection_date": TODAY,
                         "note": f"channel={ch}; official={official}"})
            got = 0
            for order, npages in (("top", pages_top), ("newest", pages_new)):
                tok = None
                for _ in range(npages):
                    p = {"url": url, "order": order}
                    if tok:
                        p["continuationToken"] = tok
                    r = get("v1/youtube/video/comments", p)
                    if not r:
                        break
                    for c in r.get("comments") or []:
                        txt = clean(c.get("content"))
                        eng = c.get("engagement") or {}
                        emit({"platform": "YouTube", "artist": artist,
                              "content_title": title, "comment_text": txt,
                              "engagement_count": eng.get("likes") or 0,
                              "reply_count": eng.get("replies") or 0,
                              "is_reply": 1 if (c.get("replyLevel") or 0) > 0 else 0,
                              "published_approx": (c.get("publishedTime") or "")[:4],
                              "source_url": url, "collection_date": TODAY,
                              "sample_order": order,
                              "likely_lyric_quote": likely_lyric_quote(txt)})
                        got += 1
                    tok = r.get("continuationToken")
                    if not tok:
                        break
                    time.sleep(0.3)
            print(f"  YT {artist} / {title[:46]:46s} +{got} (total {TOTAL})", flush=True)
            save(tag)


# ------------------------------------------------------------------------------ reddit

def reddit_posts():
    seen, out = set(), []
    for q in REDDIT_QUERIES:
        d = get("v1/reddit/search", {"query": q, "sort": "relevance",
                                     "filter": "posts", "timeframe": "all",
                                     "trim": "true"})
        for p in (d or {}).get("posts") or []:
            u = p.get("url") or ""
            if u and u not in seen and (p.get("num_comments") or 0) >= 15:
                seen.add(u)
                out.append((p.get("subreddit") or "", clean(p.get("title")), u))
        time.sleep(0.3)
    # Artist communities are on-topic by definition. The general and philosophy
    # communities are not, so they get a keyword gate. NOTE: a subreddit post's
    # `url` field is the LINK TARGET (an image, an article), not the thread. The
    # thread permalink has to be built from the post id, or comment fetches return
    # nothing. That bug cost the first run every brief-named community.
    TOPICAL = ("lyric", "song", "music", "album", "listen", "artist", "rap",
               "hip hop", "hip-hop", "verse", "chorus", "track", "melody")
    for sub in SUBREDDITS:
        for tf in ("year", "all"):
            d = get("v1/reddit/subreddit", {"subreddit": sub, "sort": "top",
                                            "timeframe": tf, "trim": "true"})
            for p in (d or {}).get("posts") or []:
                pid = p.get("id") or ""
                t = clean(p.get("title"))
                if not pid or (p.get("num_comments") or 0) < 15:
                    continue
                link = f"https://www.reddit.com/r/{sub}/comments/{pid}/"
                if link in seen:
                    continue
                if sub in ("Music", "philosophy", "Stoicism", "hiphopheads",
                           "AskReddit", "LetsTalkMusic"):
                    if not any(k in t.lower() for k in TOPICAL):
                        continue
                seen.add(link)
                out.append((sub, t, link))
            time.sleep(0.3)
    return out


PRIORITY_SUBS = {s.lower() for s in SUBREDDITS}


def harvest_reddit(limit_posts=150):
    posts = reddit_posts()
    # The communities the brief named explicitly go first. Without this the
    # search-derived general music subs consume the whole budget.
    # Round-robin one thread per community at a time. Sorting by "is it a named
    # community" is not enough: r/Music alone has enough threads to consume the
    # whole budget and starve every other community the brief asked for.
    from collections import defaultdict, deque
    buckets = defaultdict(deque)
    for t in posts:
        buckets[t[0]].append(t)
    named = [s for s in SUBREDDITS if s in buckets]
    rest = [s for s in buckets if s not in set(SUBREDDITS)]
    order, interleaved = named + rest, []
    while any(buckets[s] for s in order):
        for s in order:
            if buckets[s]:
                interleaved.append(buckets[s].popleft())
    posts = interleaved
    print(f"  reddit: {len(posts)} threads across {len(buckets)} communities; "
          f"{len(named)} of them named in the brief", flush=True)
    for sub, title, url in posts[:limit_posts]:
        tag = f"rd|{url}"
        if tag in done:
            continue
        sw.writerow({"platform": "Reddit", "artist": f"r/{sub}",
                     "content_title": title, "source_url": url,
                     "collection_date": TODAY, "note": "thread"})
        got, cursor = 0, None
        for _ in range(3):
            p = {"url": url, "trim": "true"}
            if cursor:
                p["cursor"] = cursor
            r = get("v1/reddit/post/comments", p)
            if not r:
                break
            for c in r.get("comments") or []:
                txt = clean(c.get("body"))
                if txt in ("[deleted]", "[removed]", ""):
                    continue
                emit({"platform": "Reddit", "artist": f"r/{sub}",
                      "content_title": title, "comment_text": txt,
                      "engagement_count": c.get("score") or 0, "reply_count": 0,
                      "is_reply": 1 if (c.get("parent_id") or "").startswith("t1_") else 0,
                      "published_approx": (c.get("created_at_iso") or "")[:4],
                      "source_url": url, "collection_date": TODAY,
                      "sample_order": "thread",
                      "likely_lyric_quote": likely_lyric_quote(txt)})
                got += 1
            cursor = (r.get("more") or {}).get("cursor") if isinstance(r.get("more"), dict) \
                else r.get("cursor")
            if not cursor:
                break
            time.sleep(0.3)
        print(f"  RD r/{sub:18s} +{got} (total {TOTAL})", flush=True)
        save(tag)


# ------------------------------------------------------------------------------ tiktok

def harvest_tiktok(per_query=6):
    for q in TIKTOK_QUERIES:
        tag = f"tt|{q}"
        if tag in done:
            continue
        d = get("v1/tiktok/search/keyword", {"query": q, "trim": "true"})
        items = (d or {}).get("search_item_list") or []
        got = 0
        for it in items[:per_query]:
            a = it.get("aweme_info") or it
            author = (a.get("author") or {}).get("unique_id") or ""
            vid = a.get("aweme_id") or ""
            if not author or not vid:
                continue
            url = f"https://www.tiktok.com/@{author}/video/{vid}"
            desc = clean(a.get("desc"))[:160]
            sw.writerow({"platform": "TikTok", "artist": "unattributed",
                         "content_title": desc, "source_url": url,
                         "collection_date": TODAY, "note": f"query={q}"})
            r = get("v1/tiktok/video/comments", {"url": url, "trim": "true"})
            for c in (r or {}).get("comments") or []:
                txt = clean(c.get("text"))
                emit({"platform": "TikTok", "artist": "unattributed",
                      "content_title": desc, "comment_text": txt,
                      "engagement_count": c.get("digg_count") or 0,
                      "reply_count": c.get("reply_comment_total") or 0,
                      "is_reply": 0, "published_approx": "",
                      "source_url": url, "collection_date": TODAY,
                      "sample_order": f"search:{q}",
                      "likely_lyric_quote": likely_lyric_quote(txt)})
                got += 1
            time.sleep(0.3)
        print(f"  TT {q[:34]:34s} +{got} (total {TOTAL})", flush=True)
        save(tag)


# -------------------------------------------------------------------------------- main

if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    t0 = time.time()
    try:
        if which in ("all", "youtube"):
            print("== YouTube ==", flush=True)
            harvest_youtube()
        if which in ("all", "reddit"):
            print("== Reddit ==", flush=True)
            harvest_reddit()
        if which in ("all", "tiktok"):
            print("== TikTok ==", flush=True)
            harvest_tiktok()
    finally:
        cf.close()
        sf.close()
        print(f"\nnew rows this run: {TOTAL}  elapsed {time.time() - t0:.0f}s", flush=True)
