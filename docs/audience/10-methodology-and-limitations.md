# DELIVERABLE 10 — Methodology and limitations

---

## What was collected

| Platform | Comments | Sources | Route |
|---|---|---|---|
| YouTube | 4,498 | 45 videos, 9 artists, 5 songs each | Video comments, both top and newest ordered |
| Reddit | 2,554 | 36 search queries | Comment level search |
| TikTok | 896 | 45 videos | Keyword search, then video comments |
| Instagram | 0 | — | No working endpoint found |
| **Total** | **7,948** | **126** | Collected 30 November 2026 |

Access was through **ScrapeCreators**, a permitted commercial provider. No access control
was bypassed, no platform was scraped directly, and no row was fabricated. Reddit's own
public JSON returns 403 to this container and the YouTube Data API requires a key, which is
why a provider was used.

Code: `pipeline/audience_harvest.py`, `audience_publish.py`, `audience_categorize.py`.
Every classification rule is a visible regex, so any label can be audited or overruled.

---

## Privacy and rights handling

**Author identifiers are not stored.** The provider returns names, handles, channel IDs and
avatars; none were kept. No commenter is identifiable from this dataset.

**Reproductions of the song are withheld.** 1,295 rows reproduce lyrics rather than the
commenter's own words. Their classification and length are kept; the text is replaced with a
marker. The first version of this rule only caught quotation marks and missed unquoted
reproductions; the classifier now detects those too.

**The unredacted working copy is gitignored** and the API key lives outside the repository.

---

## Limitations, worst first

### 1. The corpus measures the already favourable
Negative sentiment is 0.4%. Comments were collected on songs' own pages and in artists' own
communities, where people who dislike a track do not go. **Nothing here measures approval,
rejection or reach.** This is the most serious limitation in the study.

### 2. Label precision is about 72%, and that is after two rounds of fixing
Hand validation of 100 random rows, then 55 more:

| Layer | Measured accuracy |
|---|---|
| Content type (substantive, quotation, low information, time stamp) | about 90% |
| Emotional theme, YouTube only | about 72% |
| Emotional theme, all platforms | about 53% |
| Reason for resonance, before fixes | about 35% |

The difference between 72% and 53% is corpus relevance, not the rules. Errors found and
fixed: "cancer" as an insult read as bereavement, "struggling" in a joke read as
perseverance, and worst, "every time" treated as evidence that a meaning had changed when it
is usually plain emotional release. Residual errors remain, including a comment about a
friend killed by gun violence labelled heartbreak rather than grief, and a disclosure of
abuse bucketed as family.

**Treat the ordering of findings as reliable and the values as approximate.**

### 3. Reddit is excluded from every percentage
Comment level search matches a phrase, not a topic. Hand validation found 13 of 55 rows
plainly off target, including a Lana Del Rey ratings table, a Wonder Woman comics analysis
and drug dosing advice. Requiring an explicit artist mention cut Reddit's usable share to
11.9%, too few to count. It is retained as qualitative material only, with source URLs.

### 4. Instagram is missing
Your brief named four platforms and this covers three. Four candidate endpoint paths
returned 404. The data is reachable by a slower route that was working earlier in the
session, so this is a gap I can close, not a dead end.

### 5. TikTok cannot be attributed
Keyword search returns videos, not songs, so those 896 rows carry a caption rather than a
title. Excluded from the artist comparison and from all claims about specific songs.

### 6. Published dates are only accurate to the year
The provider derives timestamps from YouTube's relative labels, so "5 years ago" becomes
today minus five years. The year is roughly right; the day is meaningless.

### 7. Nine artists is not a genre
All nine were chosen as introspective reference points. Nothing here generalises to music at
large, and the comparison has no control group of non introspective artists.

### 8. 500 comments per artist is a small slice
Several of these videos have millions of comments. Five songs per artist, chosen by me for
introspective content, is a purposive sample, not a random one.

### 9. Engagement is not causation
Like counts measure what other viewers endorsed. Deliverable 4 shows they run *opposite* to
depth of response, which is the clearest possible demonstration of why they should not be
read as a measure of impact.

### 10. Labels are mine, not listener self reports
Where a listener states something explicitly, such as "now I understand", that is their
report. Every category name, boundary and ranking is my interpretation.

---

## A correction to something I told you earlier in this project

Earlier I said the most common comment type across all nine artists was people marking time
against the song, and I cited a comment with 340,000 likes as evidence.

**That was wrong**, and it was wrong in a way worth recording because it is the same mistake
twice in this project. The measurements:

- Presence marking is **4.8%** of the corpus, not the most common type. On YouTube it ranges
  from 1.6% for Kendrick to 16.6% for Russ.
- The "I knew this song then, I understand it now" form specifically is **1.1%** of top
  ordered YouTube comments and **1%** of the hundred most liked.
- Its median like count is 811 against 631 for everything else. Marginally higher, not
  disproportionate.
- Presence marking as a whole earns a **150** like median, well *below* the 635 overall.

I generalised a trend from one outlier I happened to have read. Earlier in this project I
reported script failures as facts about the catalogue; this is the same error pointed the
other way, reading one vivid data point as a pattern. The claim should have been the narrow
true one: a single comment of that form was the highest liked in the batch I had read.

---

## What would make this study materially better

1. **Instagram**, via the slower route, to cover the fourth platform.
2. **A control group**: five artists chosen for the absence of introspection, to show which
   findings are about these artists rather than about YouTube comments generally.
3. **Order balanced sampling on every platform**, so top ordering never dominates.
4. **A second coder.** All labels here are mine, so the measured precision is my own
   judgment of my own rules, which is the weakest form of validation.
5. **PK's own catalogue.** Recommendation 20, and the highest value next step by a distance.
