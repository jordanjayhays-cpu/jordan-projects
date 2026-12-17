# PK voice of the audience research

**Complete, 30 November 2026.** 7,948 genuine public audience comments collected and
analysed. All ten deliverables are below.

**Read `10-methodology-and-limitations.md` before quoting any number.** It states the
measured label precision (about 72%), the one platform that is missing, the reason Reddit
is excluded from every percentage, and a correction to a claim I made earlier in this
project that the data did not support.

## Deliverables

| # | File | What it is |
|---|---|---|
| 1 | `data/comments.csv` | Raw dataset, 7,948 rows |
| 2 | `data/comments_categorized.csv` | Same rows with content type, theme, reason, characteristic and flags |
| 3 | `03-emotional-needs.md` | Most frequently expressed emotional needs |
| 4 | `04-reasons-for-resonance.md` | Recurring reasons, and the engagement result |
| 5 | `05-artist-comparison.md` | The nine artists compared |
| 6 | `06-platform-comparison.md` | YouTube, Reddit, TikTok compared |
| 7 | `07-representative-reactions.md` | Representative quotes, positive, negative and neutral |
| 8 | `08-recommendations.md` | Twenty recommendations, each labelled by strength of basis |
| 9 | `09-republic-applications.md` | Connecting the findings to the Plato research |
| 10 | `10-methodology-and-limitations.md` | Method, privacy handling, limitations, a correction |

Also: `data/summary.json` holds every computed figure, and `data/sources.csv` lists all 126
sources with URLs.

## Corpus

| Platform | Comments | Sources | Median length | Used for |
|---|---|---|---|---|
| YouTube | 4,498 | 45 videos, 9 artists | 56 chars | **All percentages** |
| Reddit | 2,554 | 36 queries | 753 chars | Qualitative only |
| TikTok | 896 | 45 videos | 27 chars | General only, no attribution |
| Instagram | 0 | — | — | Declared gap |

Counting denominator: **3,127** YouTube comments that are substantive and on topic.

## The five findings that matter

1. **Engagement runs opposite to depth.** Craft praise earns a 1,000 like median,
   "this is my life" earns 242, "this got me through it" earns 45, against 635 overall.
   Other viewers reward shared judgments, not strangers' pain. Optimising for likes
   optimises away from the listeners who keep a song.
2. **The audience does not explain itself.** 81.3% give no reason; 94.9% name no lyrical
   or musical feature. Any plan needing listeners to articulate the effect is planning
   against the data.
3. **Grief is the largest expressed need**, 5.4%, ahead of craft admiration and mental
   health. These artists are a place to put a death. REPUBLIC currently has no such place.
4. **Storytelling is named twice as often as wordplay** by the audiences of Wayne and
   Eminem, which argues against the bible's weighting.
5. **The platform decides whether you get a reason.** Reddit's median comment is thirteen
   times TikTok's. These are three behaviours, not three samples of one population.

## Reproducing this

```
export SC_KEY=...                                  # never commit it
python3 pipeline/audience_harvest.py               # youtube | reddit | tiktok | all
python3 pipeline/audience_publish.py               # sanitised public dataset
python3 pipeline/audience_categorize.py            # labels and summary.json
python3 pipeline/audience_categorize.py --sample 150   # for hand validation
```

Author names, handles and channel IDs are never stored. Rows that reproduce the song rather
than the commenter's own words have their text withheld, with the classification retained.
