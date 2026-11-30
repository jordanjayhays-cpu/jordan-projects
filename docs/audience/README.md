# PK voice of the audience research

**Status: IN PROGRESS. Do not quote numbers or percentages from this folder yet.**

As of 30 November 2026 this holds **200 genuine audience comments** against a target of 5,000.
Access is solved and the pipeline works. The constraint is throughput, explained below.

## What is here

| Path | Contents |
|---|---|
| `data/manifest.tsv` | Every source collected, with platform, artist, title and URL |
| `data/raw/batch01-youtube.tsv` | 200 verbatim YouTube comments, 10 videos, 5 artists |

Collected 30 November 2026. Columns: artist, song_title, likes, replies, published_approx,
comment_text. Platform and source URL join from `manifest.tsv` on artist plus title.

## Method

Collection runs through **ScrapeCreators**, a permitted commercial provider, reached through the
Alexandria provider catalogue. No access controls were bypassed, no platform was scraped
directly, and no data was fabricated. Reddit's own public JSON endpoints return 403 to this
container and the YouTube Data API needs a key, which is why a provider is used instead.

Reachability was verified on all four platforms the brief asks for:

| Platform | Route | Page size | Collected so far |
|---|---|---|---|
| YouTube | video comments, by video URL, order=top | 20 per call | **200** |
| Reddit | post comments and search, by URL or query | 25 per call | 0 |
| TikTok | video comments and keyword search | 30 per call | 0 |
| Instagram | reel comments and keyword search | 10 per call | 0 |

## Limitations already known, before any analysis

1. **Sample size.** 200 comments, 5 of 9 artists, 1 of 4 platforms. Far too small for any
   percentage claim. Nothing in this folder supports a quantitative finding yet.
2. **`published_approx` is a year, not a date.** The provider derives timestamps from YouTube's
   relative labels, so a comment shown as "5 years ago" lands on today's date minus five years.
   Treat the year as roughly right and the day as meaningless.
3. **Top ordering is a bias, and a known one.** This batch used order=top, which oversamples
   highly liked comments. The brief explicitly asks for ordinary comments too, so later batches
   must include order=newest. Current counts should not be read as representative.
4. **Author identifiers are deliberately not stored.** The provider returns names, channel IDs
   and avatar URLs. None were kept, per the instruction to remove unnecessary identifiers. Each
   comment is therefore not traceable to a person from this dataset.
5. **Lyric quotations are redacted.** Fans frequently quote the song back. Those spans are marked
   `[short lyric quote redacted]` and the commenter's own words are kept. The *fact* that a
   comment is a lyric quotation is itself a finding and is preserved; the lyric text is not
   reproduced. 23 of the 200 rows are affected.
6. **One song is mislabelled by YouTube itself.** The FEAR. source is a third party lyric video,
   not an official upload, because no official audio exists. Noted in the manifest.
7. **Engagement is not causation.** Like counts measure what other viewers endorsed, not why the
   song worked. Every causal claim in the eventual analysis has to come from what commenters
   actually say about themselves, kept separate from my inference.

## The throughput problem, and the fix

Every comment currently has to pass through the model's own output to reach this disk, because
the provider result lands in the conversation rather than in the container. That caps a session
at a few hundred rows.

**The fix is one API key.** With a ScrapeCreators key saved to the environment, a short script in
this container can call the API directly, paginate with continuation tokens, and write all 5,000
rows straight to disk with no relay. That turns a multi hour grind into a single run and makes
the sample easy to extend later. The request was started and interrupted; it needs to be sent
again and approved.

Until then the honest statement is the one at the top of this file: 200 comments, verified,
with provenance, and no conclusions drawn.

## Deliverables still outstanding

1. Raw audience comment CSV, all platforms. **Partial, YouTube only.**
2. Categorized CSV with emotional theme and reason for resonance. **Not started.** Coding will
   be mine and will be labelled as interpretation, not as listener self report.
3. Most frequently expressed emotional needs. Not started.
4. Recurring reasons for resonance. Not started.
5. Artist by artist comparison. Not started.
6. Platform by platform comparison. Not started.
7. Representative reactions. Not started.
8. Twenty evidence informed recommendations for PK. Not started.
9. Making the Republic emotionally relevant to modern listeners. Not started.
10. Limitations and methodology. **This file is the running draft.**
