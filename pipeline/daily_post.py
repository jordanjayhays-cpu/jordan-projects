#!/usr/bin/env python3
"""
Philosophical King daily video pipeline.

Each run: pick the next track from pipeline/queue.json, fetch its official
30s iTunes preview + cover art, transcribe lyrics (dual-language, no VAD),
render the locked 1080x1920 lyric-teaser template, upload to Postiz, and
schedule a post on EVERY connected Postiz channel for the day after the
last scheduled post. State is committed back to this branch.

Env:  POSTIZ_KEY (required)
Deps: ffmpeg, pip install faster-whisper  (installed automatically if missing)
"""
import json, os, re, ssl, subprocess, sys, itertools, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mcp_parse
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PIPE = os.path.join(ROOT, "pipeline")
ASSETS = os.path.join(ROOT, "music-assets")
KEY = os.environ.get("POSTIZ_KEY") or sys.exit("POSTIZ_KEY not set")
CA = "/root/.ccr/ca-bundle.crt"
CTX = ssl.create_default_context(cafile=CA) if os.path.exists(CA) else ssl.create_default_context()
POST_HOUR = "08:00:00"  # UTC

def sh(*cmd, **kw):
    return subprocess.check_output(cmd, **kw)

def ensure_deps():
    if subprocess.call(["which", "ffmpeg"], stdout=subprocess.DEVNULL) != 0:
        subprocess.call(["sudo", "apt-get", "update", "-qq"])
        subprocess.check_call(["sudo", "apt-get", "install", "-y", "-qq", "ffmpeg"])
    if subprocess.call(["which", "ffmpeg"], stdout=subprocess.DEVNULL) != 0:
        raise RuntimeError("ffmpeg unavailable after install attempt")
    try:
        import faster_whisper  # noqa
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "faster-whisper"])
    try:
        # A broken system Pillow imports fine and only fails later, inside the C
        # extension, so exercise the imaging core rather than trusting the import.
        # Seen 2026-12-15 after a container rebuild: the package was present and
        # pip listed it, but every render died on
        #   ImportError: cannot import name '_imaging' from 'PIL'
        from PIL import Image  # noqa
        Image.new("RGB", (4, 4))
    except Exception:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                               "--force-reinstall", "pillow"])
    # Track titles carry CJK, Devanagari and Arabic, and kinetic_render.py draws
    # them from these exact files. Without them the render dies on the first
    # non-Latin title and the feed goes dark with no error anyone sees. That is
    # what happened from 2 to 15 December 2026: the container rebuilt, every Noto
    # font went with it, and the next track up was "Ikigai Flow 生きがい".
    missing_fonts = []
    if not os.path.exists("/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"):
        missing_fonts.append("fonts-noto-color-emoji")
    if not os.path.exists("/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc"):
        missing_fonts.append("fonts-noto-cjk")
    if not os.path.exists("/usr/share/fonts/truetype/noto/NotoSerifDevanagari-Regular.ttf"):
        missing_fonts.append("fonts-noto-core")  # also carries NotoNaskhArabic
    if not os.path.exists("/usr/share/fonts/truetype/noto/NotoSerifHebrew-Regular.ttf"):
        missing_fonts.append("fonts-noto-core")
    # Right-to-left text needs these two, and a missing one fails silently:
    # kinetic_render catches the ImportError and draws the glyphs in the wrong
    # order rather than crashing the daily run. Both were absent after a
    # container rebuild and nobody noticed until a Hebrew title came up.
    try:
        import bidi.algorithm  # noqa
        import arabic_reshaper  # noqa
    except Exception:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                               "python-bidi", "arabic-reshaper"])
    if missing_fonts:
        subprocess.call(["sudo", "apt-get", "update", "-qq"])
        subprocess.call(["sudo", "apt-get", "install", "-y", "-qq",
                         *sorted(set(missing_fonts))])

def http_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), context=CTX, timeout=30) as r:
        return json.load(r)

def fetch(url, out):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), context=CTX, timeout=60) as r, open(out, "wb") as f:
        f.write(r.read())

def mcp(name, args):
    """One Postiz MCP tool call. Retries and error text live in mcp_parse."""
    return mcp_parse.call(name, args, KEY, CA)

# HARD RULE (Jordan, Aug 2026): one link, everywhere, every track. The per-track
# DistroKid URLs this used to build (distrokid.com/hyperfollow/philosophicalking/<slug>)
# do not resolve, and song.link is not to be used either. This is replaced only when
# PK has its own website.
TRACK_LINK = "https://hyperfollow.com/PhilosophicalKing"

# The catalogue, for the series line. queue.json + state["posted"] should sum to this.
CATALOGUE = 251

def pick_hook(lines, title):
    """
    The caption's first line — the only thing most people read.

    The old rule (first 3-8 word segment, truncated to 7 words) produced
    fragments, because Whisper segments on breath, not on clauses: "decide or
    does", "and strife. Purpose is carved". Score for completeness instead and
    never truncate — a short whole line beats a long broken one.
    """
    texts = [l["text"].strip() for l in lines[:26] if l["text"].strip()]
    best, best_score = None, -99
    # Whisper segments on breath, so a whole clause usually spans two or three of
    # them ("Each step was a death," + "each truth was reborn"). Score joined
    # windows, not single segments, or every candidate is half a sentence.
    for i in range(len(texts)):
        for span in (1, 2, 3):
            if i + span > len(texts):
                break
            t = " ".join(texts[i:i + span]).strip()
            w = t.lower().split()
            n = len(w)
            if not (4 <= n <= 12):
                continue
            low = t.lower()
            if any(h in low for h in HALLUCINATED):
                continue
            score = 0
            if t[0].isupper():        score += 3   # not picked up mid-clause
            if t[-1] in ".!?":        score += 4   # a finished thought
            if t.endswith(","):       score -= 5   # runs into the next line
            if w[0] in OPENERS_BAD:   score -= 4   # a continuation, not an opening
            # The real fragment tell. These transcripts are mostly unpunctuated, so
            # "ends with a full stop" rarely fires; "ends on a word that cannot end
            # a sentence" catches what it misses -- "From earth's first spark to".
            if w[-1].strip(".,!?") in DANGLING:
                score -= 6
            # Vocables. Kenosis is mostly "yeah, yeah, yeah" and "oh, oh, oh",
            # and the scoring above happily picked "Have me wanting more Till it
            # broke, yeah, yeah, yeah" — every structural test passed because
            # nothing here knew those words carry no meaning. Penalise in
            # proportion, so a line with one "oh" survives and a line that is
            # half filler cannot win.
            fill = sum(1 for x in w if x.strip(".,!?") in FILLER)
            score -= int(8 * fill / n)
            if fill / n > 0.4:        score -= 6

            nxt = texts[i + span] if i + span < len(texts) else ""
            if nxt[:1].isupper():     score += 2   # next line starts fresh, so this one closed
            if not nxt:               score += 1
            if 6 <= n <= 10:          score += 1   # reads in one glance
            if score > best_score:
                best, best_score = t, score
    if best is None:
        best = texts[0] if texts else title
    return best.strip(" ,")


# words a sentence cannot end on
DANGLING = set("""a an the and but or nor yet so of to in on at for with from by as
is are was were be been being am do does did has have had will would can could
shall should may might must that this these those which who whom whose what when
where while if than then like into onto over under through up down out about not
no my your his her its their our it he she they we you i""".split())

OPENERS_BAD = set("""and but or the a an of to it that which yet is was as""".split())

# Sung filler. Structurally these look like ordinary words — they capitalise,
# they end clauses, they sit at sensible lengths — so every other test passes
# and a chorus of them can outscore the actual line.
FILLER = set("""oh ooh ohh yeah yea yah ya uh huh hey ay aye na la da mm mmm
hmm ah aah woah whoa oo ooo eh""".split())

# Whisper hallucinations. Over quiet or purely musical passages the model emits
# phrases from its training data — subtitle boilerplate, mostly. They score
# beautifully: capitalised, punctuated, the right length. "Row Row Your Boat"
# already carries "Thank you for watching!" in its transcript. A hook is the
# first thing anyone reads, so any candidate containing one is discarded
# outright rather than merely penalised.
HALLUCINATED = ("thank you for watching", "thanks for watching", "subscribe",
                "like and subscribe", "see you next time", "see you in the next",
                "subtitles by", "amara.org", "transcription by", "closed captions",
                "www.", "http")


def latest_published_youtube():
    """(title, url, slug) of the most recent published YouTube post, or None."""
    from datetime import datetime, timedelta, timezone
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=4)
    # Over MCP: Postiz's public REST API began answering 401 to this key on
    # 2026-11-22 while MCP kept accepting it. This helper is currently unused,
    # but a REST call left here would 401 for whoever wires it up next.
    posts = mcp("postsListTool",
                {"startDate": start.strftime("%Y-%m-%dT%H:%M:%S"),
                 "endDate": end.strftime("%Y-%m-%dT%H:%M:%S")})["output"]["posts"]
    yts = [p for p in posts
           if (p.get("platform")
               or p.get("integration", {}).get("providerIdentifier")) == "youtube"
           and p.get("state") == "PUBLISHED" and p.get("releaseURL")]
    if not yts:
        return None
    p = max(yts, key=lambda x: x.get("publishDate", ""))
    raw_title = (json.loads(p["settings"]).get("title", "") if isinstance(p.get("settings"), str)
                 else (p.get("settings") or {}).get("title", ""))
    t = raw_title.split(" — Philosophical King")[0].strip() or "Philosophical King"
    s = re.sub(r"\s+", "-", re.sub(r"[^\w\s-]", "", t.lower()).strip())
    return t, p["releaseURL"], s


# Names and terms the catalogue keeps using, kept for the hotwords experiment.
# Passing this as initial_prompt is what dropped the first eighteen seconds of
# the transcript, so it is NOT wired into transcribe() — see the note there
# before trying again.
GLOSSARY = (
    "A philosophy rap track. Terms and names that may appear: Aristotle, Plato, "
    "Socrates, Nietzsche, Kierkegaard, Camus, Sartre, Heidegger, Voltaire, "
    "Descartes, Kant, Hume, Spinoza, Epicurus, Marcus Aurelius, Seneca, "
    "Schopenhauer, Foucault, Byung-Chul Han, Simone de Beauvoir, Hannah Arendt, "
    "eudaimonia, hedonism, stoicism, kenosis, nihilism, existentialism, "
    "phenomenology, epistemology, ontology, dialectic, the Dunning-Kruger "
    "effect, the allegory of the cave, amor fati, memento mori, tabula rasa, "
    "categorical imperative, the banality of evil, bayanihan, kapwa, "
    "natsukashii, dolce far niente, wabi-sabi, ikigai, in flux, self-made, "
    "auto-exploitation, neoliberal, consciousness, virtue, flourishing."
)


def degenerate(segs):
    """True when a pass has collapsed into a repetition loop.

    Whisper does this on some audio, and temperature=0 makes it reproducible
    rather than occasionally escaping, so it has to be detected instead.

    Threshold measured across all 102 transcripts in music-assets, not guessed:
    the lowest ratio a real transcript reaches is 0.364 (maya-illusion, which
    repeats its refrain throughout), the median is 0.740, and the n-b-a loop
    scores 0.118. 0.25 sits in the gap with margin on both sides.
    """
    words = [w["w"].lower().strip(".,!?-") for s in segs for w in s]
    words = [w for w in words if w]
    if len(words) < 8:          # too short to judge; the caller handles empties
        return False
    return len(set(words)) / len(words) < 0.25


def coverage(segs, dur=30.0):
    """How far into the clip the transcript actually reaches, 0 to 1.

    Teasers are always 30s, so a transcript that stops at 2.5s has not found
    a short song, it has given up.
    """
    if not segs:
        return 0.0
    return max(w["e"] for s in segs for w in s) / dur


def transcribe(wav, title=""):
    from faster_whisper import WhisperModel
    # Stays on "small". "medium" reads the names better but transcribes less of
    # the song, and the glossary below made that far worse: measured on Pleasure
    # vs Purpose, small/unprompted returns 83 words across the full 0.0-29.9s,
    # medium/unprompted 57 words, and medium primed with the glossary only 43
    # words covering 18.3-29.9s — the first eighteen seconds silently dropped.
    # Lyrics that are missing are worse on screen than lyrics that are wrong.
    model = WhisperModel("small", device="cpu", compute_type="int8")
    def run(lang, prompt=None, m=None):
        # temperature=0 is NOT optional. faster-whisper defaults to a
        # temperature fallback ladder (0.0 .. 1.0) and, on audio it cannot
        # decode confidently, climbs it and SAMPLES — so the same wav, the same
        # model and the same arguments return different lyrics on every run, and
        # sometimes none at all. On 2026-11-18 that shipped
        # the-limits-of-self-knowledge with an empty transcript: one blank line,
        # no lyrics on screen, and the hook fell back to the title so the caption
        # read "<title>: <title>". Re-running by hand gave 7 English segments,
        # then 0, then Cyrillic, from one unchanged file. Pinned to 0 this is
        # plain greedy decoding and is reproducible; verified identical across
        # three consecutive runs. The cost is that genuinely hard audio now
        # returns less instead of inventing something, which is the trade this
        # pipeline already makes everywhere else.
        segments, _ = (m or model).transcribe(wav, word_timestamps=True,
                                              vad_filter=False, language=lang,
                                              initial_prompt=prompt, temperature=0)
        segs = []
        for seg in segments:
            ws = [{"w": w.word.strip(), "s": round(w.start, 2), "e": round(w.end, 2)} for w in (seg.words or [])]
            if ws: segs.append(ws)
        return segs
    en = run("en")
    tl = run("tl")
    # A pass that has collapsed into a repetition loop must never win the
    # density comparison below. On n-b-a the tl pass returned
    # "Pag -ag -ag -ag ..." (17 words, 2 distinct) while the en pass returned
    # 79 words of clean English - and the test PREFERRED the loop, because
    # "Pag" is in the marker set and 1/17 clears 0.02. That scheduled
    # 2026-11-26 with eighteen seconds of "-ag-ag-ag" on screen.
    en_bad, tl_bad = degenerate(en), degenerate(tl)
    if tl_bad != en_bad:
        return en if tl_bad else tl
    if en_bad and tl_bad:
        # Loud, like the empty-transcript guard: nothing usable came back and
        # the day needs a hand transcript before it publishes.
        print("WARNING: both transcription passes collapsed into a repetition "
              "loop. The video will carry nonsense lyrics. Write the transcript "
              "by hand and re-render this day.")
        return en if sum(len(x) for x in en) >= sum(len(x) for x in tl) else tl
    # Pick by Tagalog DENSITY, not by word count.
    #
    # The old rule required the tl pass to find 1.2x more words than the en pass.
    # That fails on exactly the songs it exists for: when a chorus is genuinely
    # SUNG in Tagalog, the English model does not produce fewer words, it produces
    # fluent English of similar length - it translates. On Bayanihan (91% Filipino
    # audience, PK's single biggest earner) that put "Together, in every corner of
    # our land" on screen where the track sings "Sama-sama sa bawat hakbang".
    # Confirmed by locating the iTunes preview at 45.0s in the full song: the same
    # seconds of audio, two different answers.
    #
    # Density is the honest test. A song actually sung in English, transcribed
    # under language="tl", does not come back peppered with Tagalog function words.
    words = [w["w"].lower().strip(".,!?") for s in tl for w in s]
    markers = {"ng", "mga", "ang", "sa", "ay", "na", "kung", "pag", "walang",
               "bawat", "ating", "kayo", "tayo", "namin", "natin", "iwanan"}
    hits = sum(1 for w in words if w in markers)
    density = hits / max(1, len(words))
    # Threshold measured, not guessed. Across real previews the separation is
    # total: English-only tracks score EXACTLY 0.000 (The Cave, Burnout Society,
    # Memento Mori) because the tl pass simply returns English; Filipino tracks
    # score 0.036 (Kapwa) to 0.246 (Bayanihan). 0.02 sits in the empty middle.
    # An earlier 0.04 was too tight and would have anglicised Kapwa, which the
    # old rule happened to get right - a fix that regresses a working case.
    chosen = tl if density >= 0.02 else en

    # The small model sometimes stops a few seconds in and reports success.
    # On what-if it returned 13 words covering 2.56s of a 30s clip - and the
    # FULL temperature ladder returned exactly those same thirteen words, so
    # this is the model's ceiling, not a sampling problem. medium read the
    # whole clip: 48 words out to 29.0s.
    #
    # medium is NOT better in general. Measured on Pleasure vs Purpose it
    # transcribes LESS (57 words against 83), which is why small stays the
    # default. So it is consulted only once small has plainly given up, and
    # its answer is kept only if it reaches materially further.
    #
    # Threshold measured across all 104 transcripts, not guessed: the lowest
    # coverage a real track reaches is 0.579 (an instrumental outro), the
    # median is 1.029, and what-if scored 0.125. 0.45 sits in the gap.
    if coverage(chosen) < 0.45:
        print(f"small model covered only {coverage(chosen):.0%} of the clip; "
              f"retrying with medium")
        big = WhisperModel("medium", device="cpu", compute_type="int8")
        alt = run("en", m=big)
        if not degenerate(alt) and coverage(alt) > coverage(chosen) + 0.2:
            print(f"medium reached {coverage(alt):.0%} - using it")
            return alt
        print("medium did no better; keeping the small model's transcript")
    return chosen

def split_seg(ws, maxw=5):
    if len(ws) <= maxw: return [ws]
    n = (len(ws) + maxw - 1) // maxw
    best = None
    for combo in itertools.combinations(range(1, len(ws)), n - 1):
        prev, pieces, ok = 0, [], True
        for c in combo:
            if c - prev > maxw: ok = False; break
            pieces.append((prev, c)); prev = c
        if not ok or len(ws) - prev > maxw: continue
        pieces.append((prev, len(ws)))
        score = sum(ws[c]["s"] - ws[c - 1]["e"] for c in combo)
        if best is None or score > best[0]: best = (score, pieces)
    return [ws[a:b] for a, b in best[1]]

def render(fn, wav, art, lines):
    dur = float(sh("ffprobe", "-v", "quiet", "-show_entries", "format=duration", "-of", "csv=p=0", wav).strip())
    txtdir = f"/tmp/{fn}-txt"
    os.makedirs(txtdir, exist_ok=True)
    f = [f"color=c=black:s=1080x1920:d={dur:.2f}[bg]",
         "[1:v]scale=1000:1000:force_original_aspect_ratio=decrease,"
         "pad=1080:1080:(ow-iw)/2:(oh-ih)/2:color=black@0,"
         f"zoompan=z=1.0:x='40*sin(2*PI*on/1500)':y='40*cos(2*PI*on/1900)':d={int(dur*30)}:s=1080x1080:fps=30[art]",
         "[bg][art]overlay=0:250[base]",
         "[0:a]showwaves=s=900x120:mode=cline:colors=0xb09a4a[wave]",
         "[base][wave]overlay=90:1380[wv]",
         "[wv]drawtext=text='PHILOSOPHICAL KING':font=serif:fontsize=42:fontcolor=0xc8e0d8"
         ":x=(w-text_w)/2:y=110:shadowcolor=black:shadowx=2:shadowy=2[wm]"]
    chain = "[wm]"
    for i, ln in enumerate(lines):
        tf = f"{txtdir}/{i}.txt"
        open(tf, "w").write(ln["text"])
        o = f"[l{i}]" if i < len(lines) - 1 else "[out]"
        f.append(f"{chain}drawtext=textfile={tf}:font=serif:fontsize=52:fontcolor=0xc8e0d8"
                 f":x=(w-text_w)/2:y=1560:shadowcolor=black:shadowx=3:shadowy=3"
                 f":enable='between(t,{ln['s']},{ln['e']})'{o}")
        chain = o
    out = os.path.join(ASSETS, f"{fn}-teaser.mp4")
    subprocess.check_call(["ffmpeg", "-v", "error", "-y", "-i", wav, "-loop", "1", "-i", art,
                           "-filter_complex", ";".join(f), "-map", "[out]", "-map", "0:a",
                           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                           "-c:a", "aac", "-b:a", "192k", "-shortest", "-t", f"{dur:.2f}", out])
    return out

def platform_settings(platform, title, media_url=None):
    t = f"{title} — Philosophical King (Official Lyric Teaser)"
    if platform == "youtube":
        return [{"key": "title", "value": t[:100]}, {"key": "type", "value": "public"},
                {"key": "selfDeclaredMadeForKids", "value": "no"},
                {"key": "tags", "value": [{"value": x, "label": x} for x in
                                          [title.lower(), "philosophy", "philosophical king"]]}]
    if platform == "tiktok":
        return [{"key": "title", "value": f"{title} | Philosophical King"[:90]},
                {"key": "content_posting_method", "value": "DIRECT_POST"},
                {"key": "privacy_level", "value": "PUBLIC_TO_EVERYONE"},
                {"key": "comment", "value": True}, {"key": "duet", "value": True},
                {"key": "stitch", "value": True}, {"key": "video_made_with_ai", "value": True},
                {"key": "autoAddMusic", "value": "no"},
                {"key": "brand_content_toggle", "value": False},
                {"key": "brand_organic_toggle", "value": False}]
    if platform in ("instagram", "instagram-standalone"):
        return [{"key": "post_type", "value": "post"}]
    if platform == "facebook":
        return [{"key": "post_type", "value": "post"}]
    if platform == "reddit":
        # requires pipeline/reddit.json: {"subreddit": "/r/...", "flair": {"id":..., "name":...}?}
        cfg_path = os.path.join(PIPE, "reddit.json")
        if not os.path.exists(cfg_path):
            return None  # skip reddit until configured
        cfg = json.load(open(cfg_path))
        # HARD RULE: every Reddit post is a link post to a LIVE YouTube video
        # (renders as playable video on Reddit). No link -> no Reddit post.
        if not media_url:
            return None
        value = {"subreddit": cfg["subreddit"], "title": title[:290], "type": "link",
                 "url": media_url, "is_flair_required": bool(cfg.get("flair"))}
        if cfg.get("flair"):
            value["flair"] = cfg["flair"]
        return [{"key": "subreddit", "value": [{"value": value}]}]
    return []  # others: defaults

def main():
    ensure_deps()
    queue = json.load(open(os.path.join(PIPE, "queue.json")))
    state = json.load(open(os.path.join(PIPE, "state.json")))
    if not queue:
        print("QUEUE EMPTY — nothing to schedule"); return

    track = queue[0]
    title, slug_, upc = track["title"], track["slug"], track.get("upc")
    print(f"Next track: {title}")

    # UPC is the usual key, from the royalty CSVs. Tracks released after that
    # baseline have no UPC on file, so they carry an iTunes collectionId instead
    # — found by searching the store for an exact artist + title match. Same
    # lookup endpoint, different key.
    key = f"upc={upc}" if upc else f"id={track['collectionId']}"
    d = http_json(f"https://itunes.apple.com/lookup?{key}&entity=song")
    songs = [x for x in d.get("results", []) if x.get("kind") == "song"]
    if not songs:
        print(f"SKIP {title}: no iTunes song for {key}")
        queue.pop(0)
        state.setdefault("skipped", []).append(title)
        json.dump(queue, open(os.path.join(PIPE, "queue.json"), "w"), indent=1)
        json.dump(state, open(os.path.join(PIPE, "state.json"), "w"), indent=1)
        return main()  # try the next one
    song = songs[0]

    wav, art = f"/tmp/{slug_}.wav", f"/tmp/{slug_}-art.jpg"
    fetch(song["previewUrl"], f"/tmp/{slug_}.m4a")
    fetch(song["artworkUrl100"].replace("100x100", "3000x3000"), art)
    subprocess.check_call(["ffmpeg", "-v", "error", "-y", "-i", f"/tmp/{slug_}.m4a", wav])
    import shutil as _sh
    _sh.copy(art, os.path.join(ASSETS, f"{slug_}-art.jpg"))  # pushed with the video; Reddit uses it

    segs = transcribe(wav, title)
    lines = []
    for ws in segs:
        for grp in split_seg(ws):
            lines.append({"text": " ".join(x["w"] for x in grp), "s": grp[0]["s"], "e": grp[-1]["e"]})
    if not lines:
        # Loud, because this was silent once and shipped a lyric-less video with
        # a "<title>: <title>" caption to four channels. An empty transcript is
        # not a normal outcome; it means Whisper found nothing it would commit
        # to, and the day needs a hand-written transcript before it publishes.
        print(f"WARNING: empty transcript for {slug_} — the video will carry NO "
              f"lyrics and pick_hook will fall back to the title. Write "
              f"music-assets/{slug_}-lyrics.json by hand and re-render this day.")
        lines = [{"text": "", "s": 0, "e": 0.1}]
    # bridge small gaps only — during real instrumental breaks the screen goes clean
    for a, b in zip(lines, lines[1:]):
        gap = b["s"] - a["e"]
        if 0 < gap <= 1.0:
            a["e"] = b["s"]
        elif gap > 1.0:
            a["e"] += 1.0
    lines[-1]["e"] += 1.0

    # Whisper splits a hyphenated compound across its word timestamps and leaves
    # the space in: "self -made", "Auto -exploitation", "Dunning -Kruger". It is
    # not a mishearing, it is a join artefact, so it is fixed for every track
    # rather than listed per track. The pattern is deliberately narrow — a space
    # on ONE side of the hyphen only — so a real dash between words survives.
    for ln in lines:
        ln["text"] = re.sub(r"(\w) -(\w)", r"\1-\2", ln["text"])

    # Whisper mangles proper nouns and homophones, and the transcript IS the
    # lyric layer of the video, so an error here is an error the audience reads.
    # Anything already known wrong for this track is corrected before render.
    import fix_lyrics
    if fix_lyrics.apply(slug_, lines):
        print(f"applied hand corrections to {slug_}")
    json.dump(lines, open(os.path.join(ASSETS, f"{slug_}-lyrics.json"), "w"), indent=1)

    # kinetic template (current standard) — hook = first strong short line
    hook_line = pick_hook(lines, title)
    video = os.path.join(ASSETS, f"{slug_}-teaser.mp4")
    track_link = TRACK_LINK
    subprocess.check_call([sys.executable, os.path.join(PIPE, "kinetic_render.py"),
                           slug_, title, hook_line, track_link,
                           art, wav, os.path.join(ASSETS, f"{slug_}-lyrics.json"), video])
    print("rendered (kinetic)", video)

    # push video so Postiz can fetch it from the public raw URL
    subprocess.check_call(["git", "-C", ROOT, "add", "music-assets"])
    subprocess.call(["git", "-C", ROOT, "-c", "user.name=Claude",
                     "-c", "user.email=noreply@anthropic.com",
                     "commit", "-q", "-m", f"pipeline: add {title} teaser"])
    subprocess.check_call(["git", "-C", ROOT, "push", "origin",
                           "claude/philosophical-king-poster-raq2ke"])

    # Next date = day after the last scheduled post, but never in the past.
    #
    # The run stopped completing on 2026-08-28 and nobody noticed until the
    # fourteen-day backlog drained on 09-12. By then last_scheduled_date was
    # four days behind, so a naive +1 would have scheduled into a day that had
    # already gone: Postiz either fires it immediately or rejects it, and either
    # way the catch-up never walks forward. Clamping to tomorrow means a run
    # after any outage resumes cleanly and each further run adds another day.
    nxt = max(date.fromisoformat(state["last_scheduled_date"]) + timedelta(days=1),
              date.today() + timedelta(days=1)).isoformat()
    link = track_link
    hook = hook_line
    # Series frame: people follow projects, not posts. The number tells a first-time
    # viewer there are dozens behind this one and hundreds coming, which turns the
    # catalogue depth from a liability into the pitch. Written "Track N" rather than
    # "#N" on purpose — a leading "#N" renders as a hashtag on Instagram and TikTok.
    # No "Track N of 251": the catalogue grows whenever another song is written,
    # so any fixed denominator is wrong the moment it ships. The sentence saying
    # what the project IS survives; only the counting goes.
    #
    # The song's name leads the FIRST line, and that placement is the whole
    # point. Facebook truncates a caption at the first line break — a live post
    # showed only "Let your story be told 👑... more" — so anything on line two
    # is invisible unless someone taps. Facebook and Instagram have no title
    # field either, so this is the only place the name can appear on the two
    # platforms that actually produce views.
    # The second line used to be the same sentence on every post ever made.
    # The track's own one-line idea goes here instead: it is the only part of
    # the caption that says what the song is ABOUT, and 94.9% of listeners in
    # the audience study named no feature of a song unprompted, so nobody is
    # going to go looking for it. Falls back to the old line where no
    # description exists yet. Written 2026-12-16; this copy previously went
    # only to Reddit, which no longer posts.
    descs = json.load(open(os.path.join(PIPE, "descriptions.json"))) \
        if os.path.exists(os.path.join(PIPE, "descriptions.json")) else {}
    blurb = descs.get(slug_) or "Turning every idea in philosophy into a song."
    content = (f"<p>{title}: {hook} 👑</p>"
               f"<p>{blurb}</p>"
               f"<p>Full track everywhere: {link}</p>"
               f"<p>#Philosophy #PhilosophicalKing</p>")

    integrations = mcp("integrationList", {})["output"]
    up = mcp("uploadFromUrlTool",
             {"url": f"https://raw.githubusercontent.com/jordanjayhays-cpu/jordan-projects/"
                     f"claude/philosophical-king-poster-raq2ke/music-assets/{slug_}-teaser.mp4"})
    social = []
    for integ in integrations:
        if integ["platform"] == "reddit":
            # Reddit belongs to reddit_daily.py, not to this script.
            #
            # Both used to post to Reddit, three hours apart, sharing one dedupe
            # list (state.reddit_posted). That only held together while the list
            # never gave a slug back: this script ran at 06:10, found the slug
            # reddit_daily.py had recorded the previous morning, and skipped.
            # Once reddit_daily.py started releasing slugs whose post failed to
            # publish, the skip stopped firing and 2026-09-29 got two Reddit
            # submissions nine minutes apart. Two posts in one morning from a
            # small account is what Reddit rate-limited on 09-14, and the two
            # days after that were rejected outright.
            #
            # One poster, one dedupe list, one post a day. reddit_daily.py has
            # the retry, the reconciliation and the tracing; this script has
            # none of it and does not need to.
            print("skipping reddit: reddit_daily.py owns that channel")
            continue
        else:
            body, attach = content, [up["path"]]
            settings = platform_settings(integ["platform"], title)
        if settings is None:
            print(f"skipping {integ['platform']} ({integ['name']}): not configured")
            continue
        STAGGER = {"youtube": "08:00:00", "facebook": "08:03:00",
                   "instagram-standalone": "08:07:00", "instagram": "08:07:00", "tiktok": "08:14:00"}
        slot = STAGGER.get(integ["platform"], POST_HOUR)
        social.append({"integrationId": integ["id"], "isPremium": False, "date": f"{nxt}T{slot}",
                       "shortLink": False, "type": "schedule",
                       "postsAndComments": [{"content": body, "attachments": attach}],
                       "settings": settings})
    res = mcp("integrationSchedulePostTool", {"socialPost": social})

    # Postiz can accept the call and create fewer posts than were asked for.
    # The old line printed the CREATED count beside the REQUESTED list, so a
    # channel that silently failed to schedule read as success unless somebody
    # noticed the number and the list disagreeing. On 2026-09-13 that was
    # Reddit: five requested, four created, no error anywhere.
    made = res.get("output") or []
    # Reddit is deliberately not in this count: reddit_daily.py posts it, so a
    # run that never asked for it is not a run that came up short.
    video = [i for i in integrations if i["platform"] != "reddit"]
    wanted = [i["platform"] for i in video]
    print(f"scheduled {title} on {nxt} across {len(made)} of {len(wanted)} "
          f"channel(s):", wanted)
    if len(made) != len(wanted):
        made_ids = {m.get("integration") for m in made if isinstance(m, dict)}
        missing = [i["platform"] for i in video
                   if made_ids and i["id"] not in made_ids] or ["unknown"]
        print(f"WARNING: {len(wanted) - len(made)} channel(s) did NOT schedule "
              f"({', '.join(missing)}). The day is live but short. Postiz can "
              f"accept the call and create fewer posts than asked for, silently.")

    queue.pop(0)
    state["posted"].append(title)
    state.setdefault("schedule", {})[nxt] = slug_
    state["last_scheduled_date"] = nxt
    json.dump(queue, open(os.path.join(PIPE, "queue.json"), "w"), indent=1)
    json.dump(state, open(os.path.join(PIPE, "state.json"), "w"), indent=1)
    subprocess.check_call(["git", "-C", ROOT, "add", "pipeline"])
    subprocess.call(["git", "-C", ROOT, "-c", "user.name=Claude",
                     "-c", "user.email=noreply@anthropic.com",
                     "commit", "-q", "-m", f"pipeline: scheduled {title} for {nxt}"])
    subprocess.check_call(["git", "-C", ROOT, "push", "origin",
                           "claude/philosophical-king-poster-raq2ke"])

if __name__ == "__main__":
    main()
