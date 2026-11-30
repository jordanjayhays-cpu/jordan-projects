#!/usr/bin/env python3
"""
Categorise the audience corpus.

IMPORTANT, and it belongs in any write-up that uses this file: the labels below are
produced by transparent keyword and pattern rules written by me. They are NOT listener
self-reports and they are NOT a validated instrument. Every rule is visible in this
file so any label can be audited or overruled. Rows that match nothing are labelled
"unclassified" rather than forced into a bucket, and the unclassified rate is reported
so the reader can judge coverage.

Usage:
    python3 pipeline/audience_categorize.py
    python3 pipeline/audience_categorize.py --sample 150 > sample_for_validation.txt

Reads  docs/audience/data/comments.csv
Writes docs/audience/data/comments_categorized.csv
       docs/audience/data/summary.json
"""

import csv
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs/audience/data/comments.csv"
DST = ROOT / "docs/audience/data/comments_categorized.csv"
SUMMARY = ROOT / "docs/audience/data/summary.json"

WITHHELD = "[comment is predominantly a lyric quotation; text withheld, flag retained]"


def rx(*parts):
    return re.compile("|".join(parts), re.I)


# --------------------------------------------------------------- emotional themes
# Ordered. First match wins, so the more specific patterns come first.
THEMES = [
    ("grief or loss", rx(r"\bpassed away\b", r"\bRIP\b", r"\brip\b(?!\w)", r"\bfuneral\b",
                         r"\bdied\b", r"\bdeath of\b", r"\blost (my|his|her|a) (mom|mum|dad|father|mother|brother|sister|son|daughter|friend|wife|husband|grandma|grandpa|cousin|uncle|aunt)\b",
                         r"\bin memory of\b", r"\bmiss (him|her|them|you) so\b", r"\bsuicide\b",
                         r"\btook (his|her|their) own life\b", r"\bcancer\b", r"\bhospice\b")),
    ("mental health", rx(r"\bdepress", r"\banxiet", r"\banxious\b", r"\bmental health\b",
                         r"\btherapy\b", r"\btherapist\b", r"\bsuicidal\b", r"\bkill myself\b",
                         r"\bself harm\b", r"\brock bottom\b", r"\bbreakdown\b",
                         r"\bmeds\b", r"\bbipolar\b", r"\bPTSD\b", r"\bschizo")),
    ("addiction or recovery", rx(r"\bsober\b", r"\bsobriety\b", r"\brelapse", r"\baddict",
                                 r"\bclean for\b", r"\brehab\b", r"\boverdose\b",
                                 r"\bdrinking problem\b", r"\bquit drinking\b")),
    ("loneliness or feeling unseen", rx(r"\bnobody (gets|understands|cares)\b", r"\balone\b",
                                        r"\blonely\b", r"\bloneliness\b", r"\bno (one|body) to talk\b",
                                        r"\bmisunderstood\b", r"\bfeel invisible\b",
                                        r"\bisolat")),
    ("love or heartbreak", rx(r"\bbreakup\b", r"\bbroke up\b", r"\bmy ex\b", r"\bheartbreak",
                              r"\bheartbroken\b", r"\bdivorce", r"\bcheated on me\b",
                              r"\bunrequited\b", r"\bshe left me\b", r"\bhe left me\b",
                              r"\bin love with\b", r"\bmissing (her|him)\b")),
    ("family or parenthood", rx(r"\bmy (son|daughter|kid|kids|child|children)\b", r"\bmy dad\b",
                                r"\bmy mom\b", r"\bmy mum\b", r"\bmy father\b", r"\bmy mother\b",
                                r"\bcustody\b", r"\bbecame a (dad|mom|father|mother)\b",
                                r"\bas a (father|mother|parent)\b", r"\bpregnan")),
    ("struggle and perseverance", rx(r"\bkeep (going|pushing)\b", r"\bdon'?t give up\b",
                                     r"\bgot me through\b", r"\bgetting through\b",
                                     r"\bstill here\b", r"\bsurviv", r"\bmade it out\b",
                                     r"\bhang in there\b", r"\bstay strong\b", r"\bI beat\b",
                                     r"\bfighting\b", r"\bstruggl")),
    ("nostalgia and the passage of time", rx(r"\byears? (ago|later)\b", r"\bback in \d{4}\b",
                                             r"\btakes me back\b", r"\bchildhood\b",
                                             r"\bwhen I was (a kid|young|\d+)\b",
                                             r"\bmemories\b", r"\bold days\b", r"\bgrew up\b",
                                             r"\bI know this song.*I understand\b",
                                             r"\btime machine\b", r"\bnostalg")),
    ("gratitude", rx(r"\bthank (you|god|him)\b", r"\bthankful\b", r"\bgrateful\b",
                     r"\bsaved my life\b", r"\bsaved me\b", r"\bblessed\b")),
    ("identity and self worth", rx(r"\bwho I am\b", r"\bself worth\b", r"\bself esteem\b",
                                   r"\bself-esteem\b", r"\bhate myself\b", r"\blove yourself\b",
                                   r"\bfound myself\b", r"\bmy own worst enemy\b",
                                   r"\bI felt seen\b")),
    ("money, work or status", rx(r"\bbroke\b", r"\bpoor\b", r"\bbills\b", r"\brent\b",
                                 r"\bmy job\b", r"\bfired\b", r"\bsuccessful\b",
                                 r"\bmaking it\b", r"\bfinancial\b")),
    ("admiration of craft", rx(r"\bmasterpiece\b", r"\bgenius\b", r"\bunderrated\b",
                               r"\bgoat\b", r"\bbest (song|rapper|album|verse)\b",
                               r"\blegend\b", r"\btimeless\b", r"\bbars\b", r"\bflow\b",
                               r"\bbeat\b", r"\bproduction\b", r"\bvoice\b")),
    ("humour or meme", rx(r"\bonions\b", r"\blmao\b", r"\blmfao\b", r"\bbruh\b",
                          r"\bhold my\b", r"\bmom'?s spaghetti\b", r"\bnot gonna lie\b",
                          r"^\s*ha(ha)+", r"\bcaption\b", r"\bPOV\b")),
    ("criticism or dislike", rx(r"\boverrated\b", r"\bmid\b(?!night)", r"\btrash\b",
                                r"\bworst\b", r"\bcan'?t stand\b", r"\bhate this\b",
                                r"\bfell off\b", r"\bdon'?t get the hype\b", r"\bboring\b")),
]

# --------------------------------------------------------- reasons for resonance
REASONS = [
    ("describes my own situation", rx(r"\bthis is me\b", r"\bthat'?s me\b", r"\bmy life\b",
                                      r"\brelate\b", r"\brelatable\b", r"\bexactly how I\b",
                                      r"\bsame (here|boat|situation)\b", r"\bI'?ve lived\b",
                                      r"\bfelt that\b", r"\bhits home\b", r"\bspeaks to me\b",
                                      r"\btoo real\b", r"\bliterally me\b")),
    ("feels like being understood", rx(r"\bunderstands me\b", r"\bgets me\b", r"\bfeel seen\b",
                                       r"\bfeel heard\b", r"\bknew exactly\b", r"\bput (it|words)\b.*\bI (couldn'?t|can'?t)\b",
                                       r"\bsaid what I\b", r"\bnot alone\b", r"\bsomeone else\b.*\bfeels\b")),
    ("meaning changed on re-listen", rx(r"\bI understand (it|this|now)\b",
                                        r"\bI know this song.*understand\b",
                                        r"\bdidn'?t (get|understand) (it|this)\b.*\bnow\b",
                                        r"\bhits different(ly)? (now|when)\b",
                                        r"\bnever noticed\b", r"\bjust realized\b",
                                        r"\bnow that I'?m\b", r"\bdeeper meaning\b",
                                        r"\bgets better every\b")),
    ("got me through something", rx(r"\bgot me through\b", r"\bhelped me\b", r"\bsaved my life\b",
                                    r"\bsaved me\b", r"\bcarried me\b", r"\bcoped?\b",
                                    r"\bgot through\b", r"\bpulled me out\b",
                                    r"\bkept me (going|alive)\b")),
    ("emotional release", rx(r"\bmade me cry\b", r"\bcrying\b", r"\btears\b", r"\bsob",
                             r"\bchills\b", r"\bgoosebumps\b", r"\bgave me shivers\b",
                             r"\bgets me every time\b", r"\bcan'?t listen without\b")),
    ("admiration of craft", rx(r"\bwordplay\b", r"\bdouble (meaning|entendre)\b", r"\brhyme",
                               r"\bstorytelling\b", r"\blyricis", r"\bpoetry\b", r"\bpoem\b",
                               r"\bwriting\b", r"\bmetaphor\b", r"\bbars\b", r"\bflow\b",
                               r"\bproduction\b", r"\bmasterpiece\b", r"\bgenius\b")),
    ("respect for vulnerability", rx(r"\bvulnerab", r"\bhonest\b", r"\braw\b", r"\bbrave\b",
                                     r"\bopened up\b", r"\bpour(ing|ed) his heart\b",
                                     r"\bno (filter|mask)\b", r"\bbeing real\b", r"\btoo real\b")),
    ("marks a life event", rx(r"\bmy wedding\b", r"\bgot married\b", r"\bgraduat",
                              r"\bfuneral\b", r"\bbirth(day)?\b", r"\bfirst (child|baby)\b",
                              r"\bmy deployment\b", r"\bprison\b", r"\bgot out\b",
                              r"\bnew job\b", r"\bbeat cancer\b")),
    ("community and time-stamping", rx(r"\banyone (here|in|listening)\b", r"\bwho'?s (here|listening)\b",
                                       r"\bstill (here|listening|bumping)\b",
                                       r"^\s*\d{4}\s*\??\s*$", r"\b20[12]\d anyone\b",
                                       r"\bdon'?t let this (song|masterpiece) die\b",
                                       r"\bnext generation", r"\bwho else\b")),
    ("practical use or advice", rx(r"\badvice\b", r"\blesson\b", r"\btaught me\b",
                                   r"\bremind(er|s)? (me|myself)\b", r"\bmantra\b",
                                   r"\bI tell myself\b", r"\bperspective\b", r"\bmotivat")),
    ("recommending to others", rx(r"\bsent this to\b", r"\bshowed (this|it) to\b",
                                  r"\bshared? (this|it) with\b", r"\bmy (friend|brother|sister|mom|dad) (loves|needs)\b",
                                  r"\byou (should|need to) (listen|hear)\b", r"\bput (them|him|her) on\b")),
]

# --------------------------------------------- lyrical or musical characteristic named
CHARACTERISTIC = [
    ("storytelling", rx(r"\bstorytelling\b", r"\bstory\b", r"\bnarrative\b",
                        r"\blike a (movie|film|book)\b", r"\bthree verses\b", r"\bcharacter\b")),
    ("wordplay and rhyme", rx(r"\bwordplay\b", r"\bdouble (meaning|entendre)\b",
                              r"\brhyme", r"\binternal rhyme\b", r"\bpun\b",
                              r"\bbars\b", r"\bflow\b", r"\bscheme", r"\bmetaphor\b",
                              r"\bsimile\b", r"\bpunchline")),
    ("honesty and vulnerability", rx(r"\bvulnerab", r"\bhonest\b", r"\braw\b",
                                     r"\breal\b", r"\bno autotune\b", r"\bfrom the heart\b")),
    ("layers found on re-listen", rx(r"\bdeeper meaning\b", r"\blayers?\b", r"\bhidden\b",
                                     r"\bsymbol", r"\bnever noticed\b", r"\bevery listen\b",
                                     r"\bforeshadow", r"\breference")),
    ("simplicity", rx(r"\bsimple\b", r"\bso simple\b", r"\bplain\b", r"\beasy to\b",
                      r"\bstraightforward\b", r"\bno big words\b")),
    ("delivery and voice", rx(r"\bdelivery\b", r"\bhis voice\b", r"\bher voice\b",
                              r"\bthe way he (says|sings|raps)\b", r"\bemotion in\b",
                              r"\bcracks\b", r"\bscream")),
    ("production and sound", rx(r"\bbeat\b", r"\bproduction\b", r"\binstrument",
                                r"\bmelody\b", r"\bpiano\b", r"\bstrings\b", r"\bbass\b",
                                r"\bsample\b", r"\bmix\b")),
]

AWARENESS = rx(r"\bmade me (realize|realise|think|see|understand)\b", r"\bopened my eyes\b",
               r"\bchanged (my|the way) (mind|view|perspective|outlook|life|me)\b",
               r"\bnever thought (of|about)\b", r"\bI see (it|things) differently\b",
               r"\bI understand (it|this|now)\b", r"\btaught me\b",
               r"\bdidn'?t (realize|realise)\b", r"\bnow I (know|get|see)\b",
               r"\bmade me question\b", r"\bperspective\b")

REPEAT = rx(r"\bon repeat\b", r"\blisten(ed|ing)? to this (every|all)\b", r"\bevery day\b",
            r"\bevery (morning|night|year)\b", r"\bcome back\b", r"\bcoming back\b",
            r"\bstill listen", r"\bnever gets old\b", r"\b\d+ times\b", r"\bonce a (day|week|month)\b",
            r"\bagain and again\b", r"\bcan'?t stop (playing|listening)\b")

SHARING = rx(r"\bsent (this|it) to\b", r"\bshowed (this|it) to\b", r"\bshared? (this|it)\b",
             r"\bput (them|him|her|everyone) on\b", r"\byou (should|need to) (listen|hear)\b",
             r"\bplayed (this|it) for\b", r"\btell (everyone|your)\b", r"\brecommend")

TIMESTAMP_ONLY = re.compile(
    r"^\s*(?:(?:who'?s|whos|who is|anyone|any ?1|anybody)\s*(?:still)?\s*"
    r"(?:here|listening|watching|in|at)?[^a-z0-9]{0,4}(?:in\s*)?)?"
    r"(?:20[12]\d|'\d\d|\d{1,2}/\d{1,2}/?\d{0,4}|[a-z]+ 20[12]\d)"
    r"[\s\W]*(?:anyone|any ?1|anybody|gang|crew|club|\?+|!+|here)?[\s\W]*$", re.I)

NEG = rx(r"\boverrated\b", r"\btrash\b", r"\bworst\b", r"\bhate this\b", r"\bcan'?t stand\b",
         r"\bfell off\b", r"\bboring\b", r"\bcringe\b", r"\bmid\b(?!night)",
         r"\bdon'?t get the hype\b", r"\bwaste of\b", r"\bunlisten")
POS = rx(r"\blove (this|it|him|her)\b", r"\bbest\b", r"\bmasterpiece\b", r"\bgoat\b",
         r"\bbeautiful\b", r"\bperfect\b", r"\bamazing\b", r"\bincredible\b", r"\bfire\b",
         r"\bgenius\b", r"\bthank\b", r"\blegend\b", r"\bgoosebumps\b", r"\bgoated\b")


def first_match(text, table, default="unclassified"):
    for label, pat in table:
        if pat.search(text):
            return label
    return default


def all_matches(text, table):
    return [label for label, pat in table if pat.search(text)]


def classify(text):
    t = text or ""
    if t == WITHHELD:
        return dict(emotional_theme="lyric quotation", reason_for_resonance="lyric quotation",
                    characteristic_named="not stated", awareness_evidence=0,
                    repeat_listen=0, sharing_evidence=0, timestamp_only=0, sentiment="neutral")
    stamp = 1 if TIMESTAMP_ONLY.match(t) else 0
    neg, pos = bool(NEG.search(t)), bool(POS.search(t))
    return dict(
        emotional_theme=("community and time-stamping" if stamp
                         else first_match(t, THEMES)),
        reason_for_resonance=("community and time-stamping" if stamp
                              else first_match(t, REASONS)),
        characteristic_named=first_match(t, CHARACTERISTIC, "not stated"),
        awareness_evidence=1 if AWARENESS.search(t) else 0,
        repeat_listen=1 if REPEAT.search(t) else 0,
        sharing_evidence=1 if SHARING.search(t) else 0,
        timestamp_only=stamp,
        sentiment=("mixed" if neg and pos else "negative" if neg
                   else "positive" if pos else "neutral"),
    )


def main():
    rows = list(csv.DictReader(SRC.open(encoding="utf-8", newline="")))
    out_fields = list(rows[0].keys()) + ["emotional_theme", "reason_for_resonance",
                                         "characteristic_named", "awareness_evidence",
                                         "repeat_listen", "sharing_evidence",
                                         "timestamp_only", "sentiment"]
    for r in rows:
        r.update(classify(r["comment_text"]))

    if "--sample" in sys.argv:
        n = int(sys.argv[sys.argv.index("--sample") + 1])
        random.seed(20261130)
        for r in random.sample(rows, n):
            print(f"--- {r['platform']} | {r['artist']} | theme={r['emotional_theme']} | "
                  f"reason={r['reason_for_resonance']} | aware={r['awareness_evidence']} | "
                  f"repeat={r['repeat_listen']} | stamp={r['timestamp_only']}")
            print(r["comment_text"][:420])
        return

    with DST.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, out_fields)
        w.writeheader()
        w.writerows(rows)

    def pct(n):
        return round(100.0 * n / len(rows), 1)

    summary = {
        "n_comments": len(rows),
        "collected": sorted({r["collection_date"] for r in rows}),
        "by_platform": dict(Counter(r["platform"] for r in rows)),
        "n_sources": len({r["source_url"] for r in rows}),
        "sample_order": dict(Counter(r["sample_order"].split(":")[0] for r in rows)),
        "lyric_quote_withheld": sum(1 for r in rows if r["comment_text"] == WITHHELD),
        "emotional_theme": dict(Counter(r["emotional_theme"] for r in rows).most_common()),
        "reason_for_resonance": dict(Counter(r["reason_for_resonance"] for r in rows).most_common()),
        "characteristic_named": dict(Counter(r["characteristic_named"] for r in rows).most_common()),
        "sentiment": dict(Counter(r["sentiment"] for r in rows).most_common()),
        "flags_pct": {
            "awareness_evidence": pct(sum(int(r["awareness_evidence"]) for r in rows)),
            "repeat_listen": pct(sum(int(r["repeat_listen"]) for r in rows)),
            "sharing_evidence": pct(sum(int(r["sharing_evidence"]) for r in rows)),
            "timestamp_only": pct(sum(int(r["timestamp_only"]) for r in rows)),
        },
        "unclassified_pct": {
            "emotional_theme": pct(sum(1 for r in rows if r["emotional_theme"] == "unclassified")),
            "reason_for_resonance": pct(sum(1 for r in rows if r["reason_for_resonance"] == "unclassified")),
            "characteristic_named": pct(sum(1 for r in rows if r["characteristic_named"] == "not stated")),
        },
    }
    by_art = defaultdict(lambda: defaultdict(int))
    for r in rows:
        if r["platform"] != "YouTube":
            continue
        a = r["artist"]
        by_art[a]["n"] += 1
        for k in ("awareness_evidence", "repeat_listen", "sharing_evidence", "timestamp_only"):
            by_art[a][k] += int(r[k])
        by_art[a]["median_len"] = 0
    for a, d in by_art.items():
        lens = sorted(len(r["comment_text"]) for r in rows
                      if r["platform"] == "YouTube" and r["artist"] == a)
        d["median_len"] = lens[len(lens) // 2]
    summary["youtube_by_artist"] = {a: dict(d) for a, d in sorted(by_art.items())}
    SUMMARY.write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: summary[k] for k in
                      ("n_comments", "by_platform", "n_sources", "flags_pct",
                       "unclassified_pct")}, indent=2))


if __name__ == "__main__":
    main()
