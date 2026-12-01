#!/usr/bin/env python3
"""
Categorise the PK audience corpus.

READ THIS BEFORE QUOTING ANY NUMBER FROM THE OUTPUT.

The labels here are produced by keyword and pattern rules written by me. They are
not listener self-reports and not a validated instrument. Every rule is a visible
regex in this file, so any label can be audited or overruled.

Design decisions that matter for how the numbers should be read:

1.  Comments are first sorted into FOUR mutually exclusive content types, because
    a flat classification over the whole corpus is misleading. 42% of comments are
    under 45 characters and many carry no information about resonance at all.
        time_stamp        marking presence or a year ("2026 anyone", "still here")
        low_information   pure reaction, too short to interpret ("the goat", emoji)
        quotation         reproduces the song rather than the commenter's own words
        substantive       everything else
2.  Themes, reasons and characteristics are coded ONLY on `substantive` rows, and
    every percentage in the summary states which denominator it uses.
3.  Rows that match nothing stay "unclassified". They are not forced into a bucket,
    and the unclassified rate is reported so coverage can be judged.

Usage:
    python3 pipeline/audience_categorize.py
    python3 pipeline/audience_categorize.py --sample 150   # for hand validation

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
WORKING = ROOT / "docs/audience/data/raw/comments.csv"   # unredacted, gitignored
SRC = ROOT / "docs/audience/data/comments.csv"            # published, sanitised
DST = ROOT / "docs/audience/data/comments_categorized.csv"
SUMMARY = ROOT / "docs/audience/data/summary.json"
WITHHELD_MARK = "[comment "   # any withheld row starts with this


def rx(*p):
    return re.compile("|".join(p), re.I)


# ----------------------------------------------------------- tier 1: content type

YEAR = r"(?:20(?:0[89]|1\d|2\d|30))"
TIME_STAMP = rx(
    rf"^\W*{YEAR}\W*$",
    rf"\b(?:anyone|any ?1|anybody|who'?s|whos|who is|still)\b[^.?!]{{0,28}}\b{YEAR}\b",
    rf"\b{YEAR}\b[^.?!]{{0,22}}\b(?:anyone|any ?1|anybody|gang|crew|club|here|still|we)\b",
    r"\bwho'?s? (?:still )?(?:here|listening|watching|with me)\b",
    r"\b(?:anyone|anybody) (?:still )?(?:here|listening|watching)\b",
    r"\bstill (?:here|listening|bumping|going strong)\b",
    r"\bbefore (?:a|1) ?(?:billion|million|b\b|m\b)",
    r"\bdon'?t let this (?:song|masterpiece|classic) die\b",
    r"\bnext generation",
    rf"^\W*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.? ?\d{{0,2}},? ?{YEAR}\W*$",
    rf"^\W*\d{{1,2}}[./]\d{{1,2}}[./]\d{{2,4}}\W*$",
)

LOW_INFO = rx(
    r"^\W*(?:the )?(?:goat|goated|fire|facts|real|classic|legend|king|queen|w|dub|bars|hard|banger|vibes?|mood|same|this|yes|yep|no cap|cap|based|peak|cinema|masterpiece)\W*$",
    r"^\W*(?:rip|r\.i\.p\.?)\W*$",
    r"^\W*(?:lol|lmao|lmfao|haha+|bruh|damn|woah|wow|yo|ayo|sheesh|omg|bro)\W*$",
    r"^\W*(?:first|second|early|here)\W*$",
    r"^\W*again\W*$",
    r"^\W*\d+:\d+\W*$",
)

# Unquoted reproduction of the song. Long, and with no sign the commenter is
# talking about their own life or making an argument.
SELF_REF = rx(r"\bi (?:was|am|'?m|felt|feel|remember|lost|know|knew|think|thought|used|had|have|got|came|listen|cried|love|hate|need)\b",
              r"\bmy (?:mom|mum|dad|father|mother|brother|sister|son|daughter|wife|husband|friend|life|dog|ex|grandma|grandpa|family|childhood|depression|anxiety|job)\b",
              r"\bme\b.{0,20}\b(?:cry|cried|feel|felt|through)\b",
              r"\bthis (?:song|track|album)\b.{0,40}\b(?:me|my)\b")
ARGUES = rx(r"\bbecause\b", r"\bwhich (?:is|means)\b", r"\bthe (?:point|meaning|reason|way) (?:is|he|she|that)\b",
            r"\bhe'?s (?:saying|talking|describing)\b", r"\bit'?s about\b", r"\brepresent",
            r"\bsymbol", r"\bmetaphor\b", r"\binterpret", r"\banalys", r"\bverse\b",
            r"\bproduction\b", r"\bunderrated\b", r"\bmasterpiece\b")


def is_quotation(text):
    t = text.strip()
    if t.startswith(WITHHELD_MARK):
        return True
    if len(t) < 60:
        return False
    # heavily quoted
    q = len(re.findall(r'["“”]', t))
    if q >= 2:
        first = re.search(r'["“”]', t)
        last = list(re.finditer(r'["“”]', t))[-1]
        if last.start() > first.end() and (last.start() - first.end()) / len(t) > 0.5:
            return True
    # long, no self-reference, no argument: most likely a lyric dump
    if len(t) > 150 and not SELF_REF.search(t) and not ARGUES.search(t):
        return True
    return False


def strip_decor(t):
    """Remove emoji, punctuation and whitespace, to measure real content."""
    return re.sub(r"[^\w]", "", re.sub(r"[\U00010000-\U0010ffff☀-➿]", "", t))


def content_type(text):
    t = (text or "").strip()
    if not t:
        return "low_information"
    if TIME_STAMP.search(t) and len(t) <= 90:
        return "time_stamp"
    if is_quotation(t):
        return "quotation"
    if LOW_INFO.search(t) or len(strip_decor(t)) <= 14:
        return "low_information"
    return "substantive"


# ------------------------------------------------- tier 2: coded on substantive only

THEMES = [
    ("grief or loss", rx(r"\bpassed away\b", r"\bfuneral\b", r"\bdied\b", r"\bdeath\b",
                         r"\bsuicide\b", r"\bkilled (?:himself|herself|themselves)\b",
                         r"\blost (?:my|his|her|a|our) \w+", r"\bin memory\b",
                         r"\bmiss (?:him|her|them|you)\b", r"\b(?:beat|had|has|died of|lost \w+ to|fighting) cancer\b", r"\bhospice\b",
                         r"\bRIP\b", r"\banniversary of\b", r"\bgrie(?:f|ving)\b")),
    ("mental health", rx(r"\bdepress", r"\banxiet", r"\banxious\b", r"\bmental\b",
                         r"\btherap", r"\bsuicidal\b", r"\bself.?harm\b", r"\brock bottom\b",
                         r"\bbreakdown\b", r"\bmeds\b", r"\bbipolar\b", r"\bptsd\b",
                         r"\bpanic attack\b", r"\bnumb\b", r"\bdark place\b")),
    ("addiction or recovery", rx(r"\bsober\b", r"\bsobriety\b", r"\brelapse", r"\baddict",
                                 r"\brehab\b", r"\boverdose\b", r"\bclean (?:for|since)\b",
                                 r"\bquit (?:drinking|drugs)\b", r"\balcoholi", r"\bclean (?:from|off)\b")),
    ("loneliness or feeling unseen", rx(r"\balone\b", r"\blonel", r"\bmisunderstood\b",
                                        r"\bnobody (?:gets|understands|cares|knows)\b",
                                        r"\bno ?(?:one|body) to talk\b", r"\binvisible\b",
                                        r"\bisolat", r"\boutcast\b", r"\bdon'?t fit in\b")),
    ("love or heartbreak", rx(r"\bbreak.?up\b", r"\bbroke up\b", r"\bmy ex\b", r"\bheartbreak",
                              r"\bheartbroken\b", r"\bdivorc", r"\bcheated\b",
                              r"\bshe left\b", r"\bhe left\b", r"\bunrequited\b",
                              r"\bmissing (?:her|him)\b", r"\bfell in love\b")),
    ("family or parenthood", rx(r"\bmy (?:son|daughter|kid|kids|child|children|dad|mom|mum|father|mother|parents)\b",
                                r"\bcustody\b", r"\bas a (?:father|mother|parent|dad|mom)\b",
                                r"\bpregnan", r"\bmy (?:grandma|grandpa|grandmother|grandfather)\b",
                                r"\bbecame a (?:dad|mom|father|mother)\b")),
    ("struggle and perseverance", rx(r"\bkeep (?:going|pushing|fighting)\b", r"\bdon'?t give up\b",
                                     r"\bgot me through\b", r"\bgetting through\b",
                                     r"\bsurviv", r"\bmade it out\b", r"\bstay strong\b",
                                     r"\bhang in there\b", r"\b(?:i|we|my)\b[^.?!]{0,30}\bstruggl", r"\bhard times?\b",
                                     r"\bbeat (?:cancer|it|this)\b", r"\bpull(?:ed|ing) through\b")),
    ("time and the self that changed", rx(r"\byears? (?:ago|later|on)\b", r"\bback (?:in|then)\b",
                                          r"\btakes me back\b", r"\bchildhood\b",
                                          r"\bwhen I was\b", r"\bmemories\b", r"\bgrew up\b",
                                          r"\bgrowing up\b", r"\bnostalg", r"\bI was \d+\b",
                                          r"\bnow I'?m \d+\b", r"\bolder\b")),
    ("gratitude", rx(r"\bthank (?:you|god|him|her)\b", r"\bthankful\b", r"\bgrateful\b",
                     r"\bsaved my life\b", r"\bsaved me\b", r"\bblessed\b", r"\bappreciate\b")),
    ("identity and self worth", rx(r"\bwho I am\b", r"\bself.?worth\b", r"\bself.?esteem\b",
                                   r"\bhate myself\b", r"\blove yourself\b", r"\bfound myself\b",
                                   r"\bmy own worst enemy\b", r"\bfelt seen\b",
                                   r"\bI'?m not good enough\b", r"\bconfidence\b")),
    ("money, work or status", rx(r"\bbroke\b", r"\bpoor\b", r"\bbills\b", r"\brent\b",
                                 r"\bmy job\b", r"\bfired\b", r"\bmaking it\b",
                                 r"\bfinancial\b", r"\bhomeless\b", r"\bsuccess")),
    ("politics, society or justice", rx(r"\bracis", r"\bpolice\b", r"\bgovernment\b",
                                        r"\bsystem\b", r"\bprison\b", r"\bwar\b",
                                        r"\binjustice\b", r"\bsociety\b", r"\bclass\b",
                                        r"\bpoliti", r"\bcorrupt")),
    ("admiration of craft", rx(r"\bmasterpiece\b", r"\bgenius\b", r"\bunderrated\b",
                               r"\bgoat\b", r"\bbest (?:song|rapper|album|verse|artist)\b",
                               r"\blegend\b", r"\btimeless\b", r"\bbars\b", r"\bflow\b",
                               r"\blyricis", r"\bpoet", r"\btalent")),
    ("humour", rx(r"\bonions\b", r"\blmao\b", r"\blmfao\b", r"\bhold my\b", r"\bspaghetti\b",
                  r"\bI'?m dead\b", r"\bcrying laughing\b", r"\bjoke\b", r"\bfunny\b")),
    ("criticism or dislike", rx(r"\boverrated\b", r"\btrash\b", r"\bworst\b", r"\bhate this\b",
                                r"\bcan'?t stand\b", r"\bfell off\b", r"\bboring\b",
                                r"\bcringe\b", r"\bdon'?t get the hype\b", r"\bmeh\b")),
]

REASONS = [
    ("it describes my own situation", rx(r"\bthis is me\b", r"\bthat'?s me\b", r"\bmy life\b",
                                         r"\brelat(?:e|able|ed)\b", r"\bexactly (?:how|what) I\b",
                                         r"\bsame (?:here|boat|situation)\b", r"\bI'?ve lived\b",
                                         r"\bfelt that\b", r"\bhits home\b", r"\bspeaks to me\b",
                                         r"\btoo real\b", r"\bliterally me\b", r"\bdescribes? (?:my|me)\b",
                                         r"\bI am (?:this|that)\b", r"\bin my (?:situation|position)\b")),
    ("it makes me feel understood", rx(r"\bunderstands? me\b", r"\bgets? me\b", r"\bfeel (?:seen|heard)\b",
                                       r"\bknew exactly\b", r"\bsaid what I\b", r"\bnot alone\b",
                                       r"\bsomeone else (?:feels|gets|knows)\b",
                                       r"\bput (?:it|into words)\b", r"\bcouldn'?t (?:explain|describe)\b",
                                       r"\bread my mind\b", r"\bI'?m not the only\b")),
    ("the meaning changed on re-listen", rx(r"\bI understand (?:it|this|now)\b",
                                            r"\bnow I (?:understand|get|see)\b",
                                            r"\bdidn'?t (?:get|understand|realise|realize)\b",
                                            r"\bhits? different", r"\bnever noticed\b",
                                            r"\bjust (?:realised|realized|noticed)\b",
                                            r"\bnow that I'?m\b", r"\bdeeper meaning\b",
                                            r"\bgets better\b", r"\bdifferent meaning\b",
                                            r"\bas (?:I|you) (?:get|got) older\b",
                                            )),
    ("it got me through something", rx(r"\bgot me through\b", r"\bhelped me\b", r"\bsaved my life\b",
                                       r"\bsaved me\b", r"\bcarried me\b", r"\bcop(?:e|ed|ing)\b",
                                       r"\bpulled me (?:out|through)\b", r"\bkept me (?:going|alive|sane)\b",
                                       r"\bget(?:s|ting)? me through\b", r"\bcomfort")),
    ("emotional release", rx(r"\bmade me cry\b", r"\bcry\b", r"\bcrying\b", r"\btears\b",
                             r"\bsob", r"\bchills\b", r"\bgoosebumps\b", r"\bshivers\b",
                             r"\bgets me every time\b", r"\bbreaks? me\b", r"\bbawl")),
    ("admiration of craft", rx(r"\bwordplay\b", r"\bdouble (?:meaning|entendre)\b", r"\brhym",
                               r"\bstorytelling\b", r"\blyricis", r"\bpoetry\b", r"\bpoem\b",
                               r"\bwriting\b", r"\bmetaphor\b", r"\bbars\b", r"\bflow\b",
                               r"\bproduction\b", r"\bmasterpiece\b", r"\bgenius\b",
                               r"\bbeat\b", r"\bvoice\b")),
    ("respect for vulnerability", rx(r"\bvulnerab", r"\bhonest\b", r"\braw\b", r"\bbrave\b",
                                     r"\bopened up\b", r"\bpour(?:ing|ed) (?:his|her) heart\b",
                                     r"\bbeing real\b", r"\bno (?:filter|mask|autotune)\b",
                                     r"\badmit", r"\bcourage")),
    ("it marks a life event", rx(r"\bmy wedding\b", r"\bgot married\b", r"\bgraduat",
                                 r"\bfuneral\b", r"\bbirthday\b", r"\bfirst (?:child|baby|job)\b",
                                 r"\bdeploy", r"\bprison\b", r"\bgot out\b", r"\bnew job\b",
                                 r"\bbeat cancer\b", r"\bmoved (?:out|away)\b")),
    ("practical use or a lesson", rx(r"\badvice\b", r"\blesson\b", r"\btaught me\b",
                                     r"\bremind(?:er|s)?\b", r"\bmantra\b", r"\bI tell myself\b",
                                     r"\bperspective\b", r"\bmotivat", r"\bI learned\b",
                                     r"\bmade me (?:think|realise|realize)\b")),
    ("recommending it to someone", rx(r"\bsent (?:this|it) to\b", r"\bshow(?:ed|ing)? (?:this|it) to\b",
                                      r"\bshared? (?:this|it)\b", r"\bput (?:them|him|her) on\b",
                                      r"\byou (?:should|need to|gotta) (?:listen|hear)\b",
                                      r"\bplayed (?:this|it) for\b", r"\brecommend")),
]

CHARACTERISTIC = [
    ("storytelling", rx(r"\bstorytelling\b", r"\bstory\b", r"\bnarrativ", r"\blike a (?:movie|film|book)\b",
                        r"\bthree verses\b", r"\bcharacter\b", r"\bplot\b")),
    ("wordplay and rhyme", rx(r"\bwordplay\b", r"\bdouble (?:meaning|entendre)\b", r"\brhym",
                              r"\bpun\b", r"\bbars\b", r"\bflow\b", r"\bscheme", r"\bmetaphor\b",
                              r"\bsimile\b", r"\bpunchline", r"\bmultisyllab", r"\bclever\b")),
    ("honesty and vulnerability", rx(r"\bvulnerab", r"\bhonest\b", r"\braw\b", r"\bno autotune\b",
                                     r"\bfrom the heart\b", r"\bgenuine\b", r"\bauthentic")),
    ("layers found on re-listen", rx(r"\bdeeper meaning\b", r"\blayers?\b", r"\bhidden\b",
                                     r"\bsymbol", r"\bnever noticed\b", r"\bforeshadow",
                                     r"\breference", r"\beaster egg\b", r"\bcallback\b")),
    ("simplicity", rx(r"\bsimple\b", r"\bplain\b", r"\beasy to (?:understand|follow)\b",
                      r"\bstraightforward\b", r"\bno big words\b")),
    ("delivery and voice", rx(r"\bdelivery\b", r"\b(?:his|her) voice\b", r"\bthe way he (?:says|sings|raps)\b",
                              r"\bemotion in (?:his|her)\b", r"\bcracks\b", r"\bscream",
                              r"\btone\b", r"\bwhisper")),
    ("production and sound", rx(r"\bbeat\b", r"\bproduction\b", r"\binstrument", r"\bmelody\b",
                                r"\bpiano\b", r"\bstrings\b", r"\bbass\b", r"\bsample\b",
                                r"\bmix\b", r"\bchord")),
]

AWARENESS = rx(r"\bmade me (?:realise|realize|think|see|understand|question)\b",
               r"\bopened my eyes\b", r"\bchanged (?:my|the way)\b", r"\bnever thought (?:of|about)\b",
               r"\bI see (?:it|things) differently\b", r"\bnow I (?:understand|know|get|see)\b",
               r"\btaught me\b", r"\bdidn'?t (?:realise|realize)\b", r"\bperspective\b",
               r"\bI learned\b", r"\bmade me look at\b", r"\bdifferent light\b")
REPEAT = rx(r"\bon repeat\b", r"\blisten(?:ed|ing)? to this (?:every|all)\b", r"\bevery day\b",
            r"\bevery (?:morning|night|year|week)\b", r"\bcom(?:e|ing) back\b",
            r"\bstill listen", r"\bnever gets old\b", r"\b\d+ times\b", r"\bonce a (?:day|week|month)\b",
            r"\bagain and again\b", r"\bcan'?t stop (?:playing|listening)\b", r"\bover and over\b")
SHARING = rx(r"\bsent (?:this|it) to\b", r"\bshow(?:ed|ing)? (?:this|it) to\b", r"\bshared? (?:this|it)\b",
             r"\bput (?:them|him|her|everyone|you) on\b", r"\byou (?:should|need to|gotta) (?:listen|hear)\b",
             r"\bplayed (?:this|it) for\b", r"\btell (?:everyone|your)\b", r"\brecommend")
NEG = rx(r"\boverrated\b", r"\btrash\b", r"\bworst\b", r"\bhate this\b", r"\bcan'?t stand\b",
         r"\bfell off\b", r"\bboring\b", r"\bcringe\b", r"\bdon'?t get the hype\b", r"\bwaste of\b")
POS = rx(r"\blove (?:this|it|him|her|you)\b", r"\bbest\b", r"\bmasterpiece\b", r"\bgoat\b",
         r"\bbeautiful\b", r"\bperfect\b", r"\bamazing\b", r"\bincredible\b", r"\bfire\b",
         r"\bgenius\b", r"\bthank\b", r"\blegend\b", r"\bgoosebumps\b", r"\bgreat\b")


# ----------------------------------------------------------------- relevance gate
# Comment-level search matches a PHRASE, not a topic, so a query like "this song
# changed my life" returns that sentence wherever it appears. Hand validation of a
# 100-row sample found k-pop discussion, a Taylor Swift community, an EDM release
# list, r/SunoAI and two pasted blocks of AI-generated text surviving into the
# corpus. This gate marks rows that are actually about a person's response to
# music. YouTube rows are on-topic by construction: they are comments on the nine
# artists' own songs.

NINE = rx(r"\bcudi\b", r"\bmescudi\b", r"\bruss\b", r"\bkendrick\b", r"\bk\.?dot\b",
          r"\beminem\b", r"\bmarshall\b", r"\bslim shady\b", r"\blil wayne\b",
          r"\bweezy\b", r"\bj\.? ?cole\b", r"\bmac miller\b", r"\bstromae\b",
          r"\bnf\b")
MUSIC_WORD = rx(r"\bsong\b", r"\bsongs\b", r"\blyric", r"\bmusic\b", r"\balbum\b",
                r"\btrack\b", r"\bverse\b", r"\bchorus\b", r"\brapper\b",
                r"\bartist\b", r"\blisten")
PERSONAL = rx(r"\bi\b", r"\bme\b", r"\bmy\b", r"\bmyself\b", r"\bwe\b", r"\bour\b",
              r"\byou\b", r"\byour\b")
AI_TEXT = rx(r"\bas an ai\b", r"\bI don'?t feel comfortable\b", r"\bI apologize, but\b",
             r"\blanguage model\b", r"\bI can'?t help with that\b",
             r"\[LOW TRANSMITTER HUM", r"\bClaude has issues\b", r"\bprompt\b.{0,20}\bsuno\b")


def on_topic(text, platform, community):
    """1 = usable for counting. Validation showed the loose version let a Lana Del
    Rey ratings table, a Wonder Woman comics analysis and psilocybin dosing advice
    through, because any comment in a music community contains a music word and a
    pronoun. Only YouTube is on-topic by construction: those rows are comments on
    the nine artists' own songs. Everything else must name one of the nine."""
    if AI_TEXT.search(text):
        return 0
    if platform == "YouTube":
        return 1
    if NINE.search(text) or NINE.search(community or ""):
        return 1
    return 0


def first(text, table, default="unclassified"):
    for label, pat in table:
        if pat.search(text):
            return label
    return default


def all_of(text, table):
    return [label for label, pat in table if pat.search(text)]


def classify(text, platform="", community=""):
    t = text or ""
    ct = content_type(t)
    out = {"content_type": ct, "on_topic": on_topic(t, platform, community)}
    if ct == "substantive":
        out["emotional_theme"] = first(t, THEMES)
        out["reason_for_resonance"] = first(t, REASONS)
        out["reasons_all"] = ";".join(all_of(t, REASONS)) or "unclassified"
        out["characteristic_named"] = first(t, CHARACTERISTIC, "not stated")
    else:
        out["emotional_theme"] = f"n/a ({ct})"
        out["reason_for_resonance"] = ("community and time-stamping" if ct == "time_stamp"
                                       else f"n/a ({ct})")
        out["reasons_all"] = out["reason_for_resonance"]
        out["characteristic_named"] = "not stated"
    out["awareness_evidence"] = 1 if (ct == "substantive" and AWARENESS.search(t)) else 0
    out["repeat_listen"] = 1 if REPEAT.search(t) else 0
    out["sharing_evidence"] = 1 if (ct == "substantive" and SHARING.search(t)) else 0
    neg, pos = bool(NEG.search(t)), bool(POS.search(t))
    out["sentiment"] = ("mixed" if neg and pos else "negative" if neg
                        else "positive" if pos else "neutral")
    return out


def main():
    # Always classify from the unredacted working copy. Classifying the
    # published file would mean classifying our own redaction markers, which
    # silently reclassified 1,130 withheld rows as substantive.
    source = WORKING if WORKING.exists() else SRC
    rows = [r for r in csv.DictReader(source.open(encoding="utf-8", newline=""))
            if None not in r.values()]
    for r in rows:
        r.update(classify(r["comment_text"], r["platform"], r["artist"]))

    if "--sample" in sys.argv:
        n = int(sys.argv[sys.argv.index("--sample") + 1])
        random.seed(20261130)
        for i, r in enumerate(random.sample(rows, n), 1):
            print(f"[{i}] {r['platform']}|{r['artist']}| type={r['content_type']} "
                  f"theme={r['emotional_theme']} reason={r['reason_for_resonance']} "
                  f"aware={r['awareness_evidence']} rpt={r['repeat_listen']}")
            print("    " + r["comment_text"][:300].replace("\n", " "))
        return

    # Withhold the text of every row classified as `quotation`, not just the ones
    # the narrow quote-mark heuristic caught at publish time. That earlier rule
    # missed unquoted reproductions of a song, which is exactly what should not sit
    # in a public repository. The classification, the length and every other field
    # are kept, so these rows still count in the analysis.
    WITHHELD = ("[comment reproduces the song rather than the commenter's own words; "
                "text withheld, classification retained]")
    n_withheld = 0
    for r in rows:
        if r["content_type"] == "quotation" and not r["comment_text"].startswith(WITHHELD_MARK):
            r["comment_text_chars"] = str(len(r["comment_text"]))
            r["comment_text"] = WITHHELD
            n_withheld += 1
        else:
            r.setdefault("comment_text_chars", str(len(r["comment_text"])))
    print(f"withheld text on {n_withheld} newly detected quotation rows")

    fields = list(rows[0].keys())
    with DST.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        w.writerows(rows)

    # Re-write the plain dataset with the same withholding, so the two files agree
    # and neither carries reproduced song text.
    base = [k for k in fields if k not in ("content_type", "emotional_theme",
                                           "reason_for_resonance", "reasons_all",
                                           "characteristic_named", "awareness_evidence",
                                           "repeat_listen", "sharing_evidence", "sentiment")]
    with SRC.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, base, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    # Every percentage in this summary is computed on YouTube only. Measured theme
    # precision is about 72% there and about 53% across all platforms, and the
    # difference is corpus relevance, not the rules. Reddit is kept in the dataset
    # for long-form qualitative reading but excluded from counting.
    sub = [r for r in rows if r["content_type"] == "substantive"
           and r["on_topic"] == 1 and r["platform"] == "YouTube"]
    N, S = len(rows), len(sub)

    def p_all(n):
        return round(100.0 * n / N, 1)

    def p_sub(n):
        return round(100.0 * n / S, 1)

    multi = Counter()
    for r in sub:
        for lab in r["reasons_all"].split(";"):
            if lab and lab != "unclassified":
                multi[lab] += 1

    summary = {
        "_warning": ("Labels are keyword rules written by Claude, not listener "
                     "self-reports and not a validated instrument. Themes, reasons and "
                     "characteristics are computed on substantive rows only; the "
                     "denominator is stated on every block."),
        "n_comments": N,
        "n_substantive_youtube_DENOMINATOR": S,
        "_denominator_note": ("All theme, reason, characteristic and flag "
                              "percentages use YouTube substantive on-topic rows "
                              "only (n=%d). Measured theme precision there is about "
                              "72%%; across all platforms it is about 53%%." % S),
        "n_off_topic_excluded": sum(1 for r in rows if r["on_topic"] == 0),
        "collected": sorted({r["collection_date"] for r in rows}),
        "by_platform": dict(Counter(r["platform"] for r in rows)),
        "n_sources": len({r["source_url"] for r in rows if r["source_url"]}),
        "sample_order": dict(Counter(r["sample_order"].split(":")[0] for r in rows)),
        "content_type_pct_of_all": {k: p_all(v) for k, v in
                                    Counter(r["content_type"] for r in rows).most_common()},
        "content_type_counts": dict(Counter(r["content_type"] for r in rows).most_common()),
        "theme_pct_of_substantive": {k: p_sub(v) for k, v in
                                     Counter(r["emotional_theme"] for r in sub).most_common()},
        "primary_reason_pct_of_substantive": {k: p_sub(v) for k, v in
                                              Counter(r["reason_for_resonance"] for r in sub).most_common()},
        "any_mention_reason_pct_of_substantive": {k: p_sub(v) for k, v in multi.most_common()},
        "characteristic_pct_of_substantive": {k: p_sub(v) for k, v in
                                              Counter(r["characteristic_named"] for r in sub).most_common()},
        "sentiment_pct_of_substantive": {k: p_sub(v) for k, v in
                                         Counter(r["sentiment"] for r in sub).most_common()},
        "flags_pct_of_substantive": {
            "awareness_evidence": p_sub(sum(int(r["awareness_evidence"]) for r in sub)),
            "repeat_listen": p_sub(sum(int(r["repeat_listen"]) for r in sub)),
            "sharing_evidence": p_sub(sum(int(r["sharing_evidence"]) for r in sub)),
        },
    }

    # per platform
    by_plat = {}
    for p in sorted({r["platform"] for r in rows}):
        pr = [r for r in rows if r["platform"] == p]
        ps = [r for r in pr if r["content_type"] == "substantive" and r["on_topic"] == 1]
        by_plat[p] = {
            "n": len(pr), "n_substantive": len(ps),
            "pct_substantive": round(100.0 * len(ps) / len(pr), 1),
            "median_chars": sorted(len(r["comment_text"]) for r in pr)[len(pr) // 2],
            "content_type": dict(Counter(r["content_type"] for r in pr).most_common()),
            "top_themes": dict(Counter(r["emotional_theme"] for r in ps).most_common(5)),
            "top_reasons": dict(Counter(r["reason_for_resonance"] for r in ps).most_common(5)),
            "awareness_pct": round(100.0 * sum(int(r["awareness_evidence"]) for r in ps)
                                   / max(len(ps), 1), 1),
        }
    summary["by_platform_detail"] = by_plat

    # per artist, YouTube only, where attribution is reliable
    by_art = {}
    for a in sorted({r["artist"] for r in rows if r["platform"] == "YouTube"}):
        ar = [r for r in rows if r["platform"] == "YouTube" and r["artist"] == a]
        asub = [r for r in ar if r["content_type"] == "substantive" and r["on_topic"] == 1]
        by_art[a] = {
            "n": len(ar), "n_substantive": len(asub),
            "pct_substantive": round(100.0 * len(asub) / len(ar), 1),
            "median_chars": sorted(len(r["comment_text"]) for r in ar)[len(ar) // 2],
            "pct_time_stamp": round(100.0 * sum(1 for r in ar if r["content_type"] == "time_stamp")
                                    / len(ar), 1),
            "awareness_pct_of_sub": round(100.0 * sum(int(r["awareness_evidence"]) for r in asub)
                                          / max(len(asub), 1), 1),
            "repeat_pct_of_sub": round(100.0 * sum(int(r["repeat_listen"]) for r in asub)
                                       / max(len(asub), 1), 1),
            "top_themes": dict(Counter(r["emotional_theme"] for r in asub).most_common(4)),
            "top_reasons": dict(Counter(r["reason_for_resonance"] for r in asub).most_common(4)),
        }
    summary["youtube_by_artist"] = by_art

    SUMMARY.write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: summary[k] for k in
                      ("n_comments", "n_substantive_youtube_DENOMINATOR", "n_off_topic_excluded", "by_platform",
                       "content_type_pct_of_all", "flags_pct_of_substantive")}, indent=2))


if __name__ == "__main__":
    main()
