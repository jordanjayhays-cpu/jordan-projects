#!/usr/bin/env python3
"""Build the publishable audience dataset from the harvester's working copy.

The working copy at docs/audience/data/raw/comments.csv holds comment text exactly as
returned. This repository is public, so the published copy withholds the text of rows
flagged `likely_lyric_quote`, which are comments that are predominantly a quotation of
the song rather than the commenter's own words. Every other field, including the flag
itself, is preserved, so those rows still count in the analysis.

Also drops any incomplete trailing row, so it is safe to run while a harvest is mid-flight.
"""
import csv, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "docs/audience/data/raw/comments.csv"
DST = ROOT / "docs/audience/data/comments.csv"
WITHHELD = "[comment is predominantly a lyric quotation; text withheld, flag retained]"

rows, fields = [], None
with SRC.open(encoding="utf-8", newline="") as f:
    r = csv.DictReader(f)
    fields = r.fieldnames
    for row in r:
        if any(v is None for v in row.values()):   # truncated final line
            continue
        if row.get("likely_lyric_quote") == "1":
            row["comment_text"] = WITHHELD
        rows.append(row)

with DST.open("w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fields)
    w.writeheader()
    w.writerows(rows)

withheld = sum(1 for x in rows if x["comment_text"] == WITHHELD)
print(f"published {len(rows)} rows -> {DST.relative_to(ROOT)} ({withheld} text withheld)")
