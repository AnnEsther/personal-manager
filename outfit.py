"""The Outfit manager's wardrobe, and how he chooses what to wear.

The order is fixed: useful first (clean, right for the weather and the plans), then fashion (colours, pieces you
love, not worn lately), then sexy. Rules here build and rank the outfits. The AI only picks between the ones that
are equally useful and says why, so it can't suggest something dirty, wrong for the weather, or not in the wardrobe.
"""
import hashlib
import itertools
import json
import re
from datetime import timedelta

import me
import tasks
import weather
from tasks import _line, parse_day

KEY = "outfit"
KINDS = ("top", "bottom", "dress", "layer", "coat", "shoes", "accessory", "other")
STYLES = ("casual", "smart", "formal", "active", "lounge")
FEELS = ("", "love", "dislike", "sexy", "comfy")
PLANS = ("work", "home", "errands", "outdoors", "party", "date", "formal", "workout")
# How often something is worn before it goes in the wash. 0 means it doesn't go in with the laundry.
WEARS = {"top": 1, "bottom": 3, "dress": 1, "layer": 3, "coat": 0, "shoes": 0, "accessory": 0, "other": 1}
ONCE = {"legging", "short", "jogger", "tight", "sock", "sweatpant"}

# The last word of a name says what it is: "dress shirt" is a top and "shirt dress" is a dress.
NOUNS = {
    "top": "shirt tshirt tee blouse tank top cami camisole turtleneck bodysuit polo kurti kurta tunic henley corset",
    "bottom": "jean trouser pant skirt legging short jogger culotte chino slack sweatpant palazzo",
    "dress": "dress jumpsuit romper gown saree sari salwar churidar lehenga playsuit",
    "layer": "sweater cardigan hoodie blazer sweatshirt jumper shawl vest jacket pullover fleece shacket",
    "coat": "coat parka raincoat trench puffer overcoat peacoat windbreaker",
    "shoes": "shoe heel boot sneaker sandal flat loafer trainer pump slipper stiletto wedge mule clog oxford",
    "accessory": "scarf belt hat beanie cap necklace earring bag purse clutch watch glove bracelet tight sock sunglasses dupatta",
    "other": "bra underwear panty lingerie pajama pyjama nightgown robe swimsuit bikini",
}
KIND_OF = {word: kind for kind, found in NOUNS.items() for word in found.split()}
NEUTRAL = {"black", "white", "grey", "gray", "beige", "cream", "ivory", "nude", "tan", "camel", "brown", "navy", "denim", "khaki", "silver", "gold", "charcoal", "taupe"}
COLOURS = NEUTRAL | {"red", "burgundy", "maroon", "wine", "pink", "blush", "rose", "coral", "orange", "rust", "peach", "yellow", "mustard", "green", "olive",
                     "emerald", "sage", "mint", "teal", "turquoise", "blue", "purple", "lavender", "lilac", "plum", "magenta"}
FAMILY = {c: name for name, found in {
    "red": "red burgundy maroon wine", "pink": "pink blush rose magenta coral peach", "orange": "orange rust", "yellow": "yellow mustard",
    "green": "green olive emerald sage mint", "blue": "blue teal turquoise", "purple": "purple lavender lilac plum"}.items() for c in found.split()}
SHADES = {"black": "#1d1b1e", "white": "#ffffff", "grey": "#8d8f94", "gray": "#8d8f94", "beige": "#dccbb0", "cream": "#f6ecd6", "ivory": "#fbf6e6", "nude": "#e2bfa4", "tan": "#c79a6b", "camel": "#b98a52", "brown": "#6e4a32", "navy": "#1f2d52", "denim": "#4a6a99", "khaki": "#a39a6d", "silver": "#c3c7cc", "gold": "#d3a93c", "charcoal": "#40434a", "taupe": "#8f7f72",
          "red": "#c8242f", "burgundy": "#6f1a2e", "maroon": "#6d1b22", "wine": "#6a1b38", "pink": "#f08fb1", "blush": "#f3c6c8", "rose": "#d9687f", "coral": "#f4785e", "orange": "#ee7f22", "rust": "#ad4a22", "peach": "#f9b890", "yellow": "#f5d13c", "mustard": "#c9971f",
          "green": "#2f8a4c", "olive": "#6d7034", "emerald": "#0b7d5a", "sage": "#9db193", "mint": "#a9e0c6", "teal": "#16787c", "turquoise": "#35b8b3", "blue": "#2f62b8", "purple": "#6b3d9e", "lavender": "#c2b1e6", "lilac": "#c9a6d6", "plum": "#6a2f5c", "magenta": "#c42a86"}
CLASH = {frozenset(x) for x in (("red", "pink"), ("red", "orange"), ("pink", "orange"), ("green", "red"), ("orange", "purple"), ("green", "purple"), ("yellow", "purple"))}
PATTERN = re.compile(r"\b(?:strip\w*|floral|plaid|check\w*|polka|leopard|print\w*|pattern\w*|paisley|graphic|tartan)\b")
SEXY = re.compile(r"\b(?:lace|lacy|silk\w*|satin|bodycon|backless|low[- ]?cut|off[- ]shoulder|slit|sheer|fitted|wrap|v[- ]neck|mini|corset|leather|stiletto|heels?|bodysuit)\b")
WET_OK = re.compile(r"\b(?:rain\w*|waterproof|puffer|parka|trench|leather|rubber|snow|winter|ankle|chelsea|windbreaker)\b")
WET_BAD = re.compile(r"\b(?:suede|canvas|sandals?|satin|silk|mules?|flats?|open[- ]toe)\b")
MINE = re.compile(r"\b(?:waistcoat|vest|tailored|oversized|structured|blazer|trousers?|knit\w*|cable|wool|linen|loafers?|oxfords?|turtleneck|moonstone|silver|leather|tweed|corduroy|brogues?)\b")
HEELS = re.compile(r"\b(?:heels?|stilettos?|pumps?|wedges?)\b")

# Warmth added up over the top half, and for the legs: [least, most] for each band, from hot to cold.
UPPER, LOWER = ((1, 2), (2, 4), (3, 6), (5, 9), (8, 14)), ((1, 2), (1, 3), (2, 4), (2, 5), (3, 5))
SUITS = {"everyday": ("casual", "smart"), "work": ("smart", "casual"), "home": ("lounge", "casual"), "errands": ("casual", "smart"), "outdoors": ("casual", "active"),
         "party": ("smart", "casual", "formal"), "date": ("smart", "formal"), "formal": ("formal", "smart"), "workout": ("active",)}
TITLES = {"party": "For the evening, going out", "date": "For your date", "formal": "For the dressy part of the day", "workout": "For your workout"}
_CHORE = re.compile(r"^(?:buy|book|plan|order|clean|find|get|send|wrap|make|call|decorate|organi[sz]e|review)\b", re.I)
_EVENTS = (("date", r"\bdate night\b|\banniversary dinner\b"), ("formal", r"\bwedding\b|\binterview\b|\bgala\b|\bfuneral\b|\bceremony\b"),
           ("party", r"\bparty\b|white elephant|\bdinner (?:with|at)\b|\bconcert\b|\bcelebration\b|\breception\b"), ("workout", r"\bgym\b|\bworkout\b|\byoga\b|\bpilates\b|\bgo (?:for a )?run\b"))

GUIDE = """- One row per piece of clothing, or per fact. Clothes they list as washed, clean, new or available are "have".
- action: "have" (clean and ready to wear), "wore", "dirty" (in the laundry or needs washing), "gone" (given away or thrown out), "opinion" (how a piece looks or feels on them), "plan" (somewhere they are going, or how they'll spend a day), "me" (what they like, avoid or what suits them, not about one piece).
- item: the piece with its colour and cut in their words, like "black skinny jeans". For something already in the wardrobe, use its name from there. For "wore" with "what you suggested" or "your pick", use "suggested". "" for plan and me.
- kind: top, bottom, dress (any one-piece outfit, also a saree or salwar), layer (sweater, cardigan, blazer, light jacket), coat, shoes, accessory, or other (underwear, sleepwear).
- warmth: 1 (very light, like a tank top or shorts) to 5 (very warm, like a parka). 2 is a normal tee, 3 is jeans or a light sweater, 4 is a thick sweater. Your best guess for "have" and "wore". For "opinion", only if they say how warm it is. Otherwise 0.
- style: casual, smart, formal, active (sportswear) or lounge. Your best guess.
- feel: only if they say so: love (looks good or they like it), dislike, sexy (they feel sexy in it, or their husband loves it), comfy. Otherwise "".
- about: for plan, one of: work, home, errands, outdoors, party, date, formal, workout. For me, what they said in a few words. Otherwise "".
- For plan, date is the day they're going, taken from the calendar.
- "Need to do laundry" is a job for someone else, not a row."""
FIELDS = {"action": ("have", "wore", "dirty", "gone", "opinion", "plan", "me"), "item": str, "kind": KINDS, "warmth": int, "style": STYLES, "feel": FEELS, "about": str}
START = "which clothes are clean after laundry, like \"clean: black skinny jeans, white silk blouse, grey wool sweater\""
FORM = ["Clean and ready", "Wore today", "Going somewhere"]


class Unsure(Exception):
    """Something couldn't be saved. The message says why."""


# --- the wardrobe ---

def _stem(word):
    return word[:-1] if word.endswith("s") and not word.endswith("ss") and word != "sunglasses" and len(word) > 3 else word


def _words(text):
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", text.lower().replace("t-shirt", "tshirt").replace("t shirt", "tshirt")) if w not in ("the", "a", "an", "my", "and", "with", "of", "pair", "new")]


def kind_of(name, guess):
    words = _words(name)
    kind = KIND_OF.get(words[-1]) if words else None
    if kind == "layer" and words[-1] == "jacket" and {"rain", "winter", "puffer", "down", "ski", "snow"} & set(words):
        kind = "coat"
    return kind or (guess if guess in KINDS else "other")


def colours(name):
    return [w for w in _words(name.replace("jeans", "denim jeans") if not COLOURS & set(_words(name)) else name) if w in COLOURS]


def find(clothes, said):
    """The piece they mean. None if it's a new one. Raises if it could be several."""
    wanted = set(_words(said))
    exact = [n for n in clothes if set(_words(n)) == wanted]
    if exact:
        return exact[0]
    close = [n for n in clothes if wanted and wanted < set(_words(n))]
    if len(close) > 1:
        raise Unsure(f"which one do you mean: {', '.join(close[:4])}?")
    return close[0] if close else None


def record(track, row, on, quote, when, pick=None, around=""):
    """Saves one checked row. Returns the line that says so. `around` is the sentence the quote comes from."""
    action = row.get("action")
    clothes = track.setdefault("clothes", {})
    feel = row.get("feel") if row.get("feel") in FEELS else ""
    item = set(_words(_line(row.get("item"), 60)))
    if action in ("opinion", "me") and item <= COLOURS:  # "I don't like wearing yellow" is about a colour, not a piece
        action, feel = "me", feel or ("dislike" if re.search(r"\b(?:don'?t|do not|never|hate|avoid|not a fan)\b", quote.lower()) else
                                      "love" if re.search(r"\b(?:love|adore|favou?rite)\b", quote.lower()) else "")
    if action == "plan":
        plan = _line(row.get("about"), 20).lower()
        if plan not in PLANS:
            raise Unsure("I couldn't tell what kind of plan it is")
        plans = track.setdefault("plans", {})
        plans.setdefault(on.isoformat(), [])
        if plan not in plans[on.isoformat()]:
            plans[on.isoformat()].append(plan)
        for old in [d for d in plans if d < (when - timedelta(days=30)).isoformat()]:
            del plans[old]
        return f"I'll dress you for this on {on:%A}: {plan}"
    if action == "me":
        named = [c for c in dict.fromkeys(_words(quote)) if c in COLOURS]
        if named and feel in ("love", "dislike"):
            track.setdefault("colours", {}).update({c: feel for c in named})
            return f"Colours you {'love' if feel == 'love' else 'would rather not wear'}: {', '.join(named)}"
        track["about_me"] = [x for x in track.get("about_me", []) if x != quote][-19:] + [quote]
        return f"Your style: {quote}"
    if action not in FIELDS["action"]:
        raise Unsure("unknown kind of news")

    said = _line(row.get("item"), 60).lower().strip(" .,")
    if said == "suggested" and action == "wore":
        if not pick:
            raise Unsure("I hadn't suggested an outfit for that day")
        for name in pick:
            _wear(track, clothes[name], name, on)
        return f"Wore my pick: {', '.join(pick)}"
    if not said:
        raise Unsure("I couldn't tell which piece")
    name, words = find(clothes, said), set(_words(quote)) | set(_words(around))
    if name:
        if not (set(_words(name)) - COLOURS) & words and not set(_words(name)) <= words:
            raise Unsure("I couldn't find that piece in your words")
    elif not set(_words(said)) <= words:
        raise Unsure("I couldn't find that piece in your words")
    new = name is None
    if new:
        if action == "gone" or action == "opinion" and not feel:
            raise Unsure("I don't have that piece in your wardrobe yet")
        name = said
        kind = kind_of(name, row.get("kind"))
        warmth = row.get("warmth")
        clothes[name] = {"kind": kind, "warmth": min(5, max(1, int(warmth))) if isinstance(warmth, (int, float)) and warmth else 3,
                         "style": row.get("style") if row.get("style") in STYLES else "casual", "clean": True, "worn": 0, "wears": 0, "last": "", "feels": [], "added": on.isoformat()}
    piece = clothes[name]
    if feel:
        opposite = {"love": "dislike", "dislike": "love"}.get(feel)
        piece["feels"] = [f for f in piece["feels"] if f not in (feel, opposite)] + [feel]
    if action == "have":
        piece.update(clean=True, worn=0)
        return f"Ready to wear: {name}" + (" (new)" if new else "")
    if action == "dirty":
        piece["clean"] = False
        return f"In the wash: {name}"
    if action == "wore":
        _wear(track, piece, name, on)
        return f"Wore: {name}"
    if action == "opinion" and not new:  # "the grey sweater is warmer than you think"
        warmth, style = row.get("warmth"), row.get("style")
        if isinstance(warmth, (int, float)) and 1 <= warmth <= 5 and re.search(r"\b(?:warm\w*|cold|cool|thin|light\w*|thick\w*|heavy|breez\w*|hot)\b", quote.lower()):
            piece["warmth"] = int(warmth)
            return f"Noted about {name}: warmth {int(warmth)} of 5"
        if not feel and style in STYLES and style in quote.lower():
            piece["style"] = style
            return f"Noted about {name}: {style}"
        if not feel:
            raise Unsure("I couldn't tell what you think of it")
    if action == "gone":
        del clothes[name]
        return f"Out of your wardrobe: {name}"
    return f"Noted about {name}: {feel}" if feel else None


def _wear(track, piece, name, on):
    day = track.setdefault("log", {}).setdefault(on.isoformat(), [])
    if name in day:
        return
    day.append(name)
    for old in sorted(track["log"])[:-400]:
        del track["log"][old]
    piece.update(worn=piece["worn"] + 1, wears=piece["wears"] + 1, last=max(piece["last"], on.isoformat()))
    limit = 1 if ONCE & set(_words(name)) else WEARS[piece["kind"]]
    if limit and piece["worn"] >= limit:
        piece["clean"] = False


# --- building outfits ---

def band(part):
    feels = part["low"] * .6 + part["high"] * .4
    return next((n for n, least in enumerate((80, 66, 52, 38)) if feels >= least), 4)


def _off(value, limits):
    return max(limits[0] - value, value - limits[1], 0)


def _useful(names, clothes, plan, sky, walking):
    """Penalty points for anything impractical. 0 is a perfect fit for the day."""
    worn = [(n, clothes[n]) for n in names]
    points = sum(3 for _, c in worn if c["style"] not in SUITS[plan] and c["kind"] not in ("coat", "accessory"))
    points += sum(1 for _, c in worn if c["style"] != SUITS[plan][0] and c["style"] in SUITS[plan] and plan in ("work", "home", "date", "formal"))
    shoes = " ".join(n for n, c in worn if c["kind"] == "shoes")
    if walking and HEELS.search(shoes):
        points += 3
    if sky:
        upper = sum(c["warmth"] for _, c in worn if c["kind"] in ("top", "dress", "layer", "coat"))
        points += _off(upper, UPPER[band(sky)])
        bare = lambda n, c: 1 if re.search(r"\b(?:mini|short|shorts|sun)\b", n) else min(c["warmth"], 3) if c["kind"] == "dress" else c["warmth"]
        points += sum(_off(bare(n, c), LOWER[band(sky)]) for n, c in worn if c["kind"] in ("bottom", "dress"))
        if sky["rain"] >= 50 or sky["snow"]:
            points += 2 * bool(WET_BAD.search(shoes)) 
        if sky["rain"] >= 50 or sky["snow"] or band(sky) >= 3:
            points += not any(c["kind"] == "coat" for _, c in worn)
    return points


def _fashion(names, clothes, track, day):
    pieces = [n for n in names if clothes[n]["kind"] != "accessory"]
    shades = [FAMILY[c] for n in pieces for c in colours(n)[:1] if c in FAMILY]
    points = {0: 1, 1: 3, 2: 1}.get(len(set(shades)), -2)
    points -= 3 * any(frozenset(p) in CLASH for p in itertools.combinations(set(shades), 2))
    points -= 2 * (sum(bool(PATTERN.search(n)) for n in pieces) > 1)
    points += len({clothes[n]["style"] for n in pieces}) == 1
    points += 2 * min(2, sum("love" in clothes[n]["feels"] for n in names))
    liked = loved(track)
    points += min(2, sum(liked.get(c) == "love" for n in names for c in colours(n)))
    points += min(2, sum(bool(MINE.search(n)) for n in names))  # her own look: tailoring, knitwear, silver
    recent = {n for d, found in track.get("log", {}).items() if 0 < (day - parse_day(d)).days <= 3 for n in found}
    points -= 2 * sum(n in recent and clothes[n]["kind"] in ("top", "dress", "bottom", "layer") for n in names)
    base = {n for n in names if clothes[n]["kind"] in ("top", "bottom", "dress")}
    points -= 3 * any(0 < (day - parse_day(d)).days <= 14 and base <= set(found) for d, found in track.get("log", {}).items())
    return points


def _sexy(names, clothes):
    return sum(3 * ("sexy" in clothes[n]["feels"]) + bool(SEXY.search(n)) for n in names)


def outfits(track, plan, day, sky, walking):
    """Every sensible outfit from clean clothes, best first, as [(names, penalty, fashion, sexy)], and what's missing."""
    clothes = track.get("clothes", {})
    avoid = {c for c, feel in track.get("colours", {}).items() if feel == "dislike"}
    ready = {k: [] for k in KINDS}
    for name, c in clothes.items():
        if c["clean"] and "dislike" not in c["feels"] and not avoid & set(colours(name)) \
                and (plan != "workout" or c["style"] == "active" or c["kind"] == "coat"):  # nobody works out in a dress
            ready[c["kind"]].append(name)
    order = lambda names, most: sorted(names, key=lambda n: (clothes[n]["style"] not in SUITS[plan], -("love" in clothes[n]["feels"]), clothes[n]["last"]))[:most]
    jackets = {"jacket", "blazer", "shawl", "vest", "cardigan", "shacket"}
    knits = [n for n in ready["layer"] if not jackets & set(_words(n))]  # a sweater can be worn on its own
    bases = [(d,) for d in order(ready["dress"], 10)] + [(t, b) for t in order(ready["top"] + knits, 15) for b in order(ready["bottom"], 10)]
    missing = [] if bases else [w for w, found in (("tops", ready["top"] + knits), ("bottoms", ready["bottom"])) if not found]
    layers, shoes, coats = order(ready["layer"], 8), order(ready["shoes"], 8), order(ready["coat"], 3)
    if not ready["shoes"]:
        missing.append("shoes")
    if plan == "workout":
        missing = [f"workout {x}" for x in missing]
    coat_day = bool(sky) and (band(sky) >= 3 or sky["rain"] >= 50 or sky["snow"])
    found = []
    for base in bases:
        for layer in (None, *(n for n in layers if n not in base)):
            for shoe in shoes or (None,):
                for coat in (None, *coats) if coat_day else (None,):
                    names = [n for n in (*base, layer, coat, shoe) if n]
                    found.append((names, _useful(names, clothes, plan, sky, walking)))
    if not found:
        return [], missing
    # Only the most useful ones go on to be judged for looks.
    best = min(p for _, p in found)
    rated = [(names, p, _fashion(names, clothes, track, day), _sexy(names, clothes)) for names, p in found if p == best]
    # Without a forecast a layer isn't needed, so the simplest version comes first among equals.
    rated.sort(key=lambda x: (-x[2], -x[3], len(x[0]), x[0]))
    return rated, missing


def extra(names, clothes, sky):
    """One finishing touch: something warm on a cold day, otherwise an accessory they love."""
    cold = bool(sky) and band(sky) >= 3
    fits = [n for n, c in sorted(clothes.items()) if c["kind"] == "accessory" and c["clean"] and "dislike" not in c["feels"]
            and (cold and {"scarf", "beanie", "glove"} & set(_words(n)) or not cold and "love" in c["feels"])]
    return names + fits[:1]


def _choices(rated, clothes, sky=None, most=5):
    """The best few, each with a different main piece."""
    kept, seen = [], set()
    for names, *_ in rated:
        base = frozenset(n for n in names if clothes[n]["kind"] in ("top", "bottom", "dress") or n == names[0])
        if base not in seen:
            seen.add(base)
            kept.append(extra(names, clothes, sky))
        if len(kept) == most:
            break
    return kept


def plans_for(team, track, day):
    """What the day holds, from what they told him and from the other managers' tasks. Returns (looks needed, walking)."""
    told = list(track.get("plans", {}).get(day.isoformat(), []))
    walking = False
    for m in team.managers:
        for t in m.state["tasks"]:
            if tasks.is_open(t) and t["due"] == day.isoformat():
                title = t["title"].lower()
                walking |= m.key == "pets" and "walk" in title
                if not _CHORE.search(title):
                    told += [plan for plan, words in _EVENTS if re.search(words, title)][:1]
        if m.key == "pets":
            walking |= any(0 <= (day - parse_day(w["date"])).days <= 7 for w in m.state["track"].get("walks", []))
    main = next((p for p in told if p in ("work", "home", "errands", "outdoors")), "everyday")
    looks = [main] + [p for p in dict.fromkeys(told) if p in ("formal", "date", "party")][:1] + ["workout"] * ("workout" in told)
    return looks, walking


def prepare(team, day, forecast=weather.forecast):
    """Works out the day's looks. Keeps the AI's choice from before if nothing has changed. Returns True if he has something to decide."""
    manager = next((m for m in team.managers if m.key == KEY), None)
    if not manager or not manager.state["track"].get("clothes"):
        return False
    track, was = manager.state["track"], manager.state.get("looks") or {}
    if was.get("for", "") < day.isoformat() and (old := picked(manager.state, parse_day(was.get("for")))):
        manager.state["picks"] = dict([*manager.state.get("picks", {}).items(), (was["for"], old)][-30:])
    sky = forecast(day)
    needed, walking = plans_for(team, track, day)
    looks = []
    for n, plan in enumerate(needed):
        part = sky and sky["evening" if plan in ("party", "date") else "day"]
        rated, missing = outfits(track, plan, day, part, walking and n == 0)
        looks.append({"plan": plan, "sky": part, "options": _choices(rated, track["clothes"], part), "pick": 0, "why": "", "tip": "", "missing": missing,
                      "fit": rated[0][1] if rated else None})
    # The exact temperature may change overnight. Only a real change in the weather calls for a new decision.
    basis = [day.isoformat(), [[x["plan"], x["options"], x["sky"] and [band(x["sky"]), x["sky"]["rain"] >= 50, x["sky"]["snow"]]] for x in looks]]
    key = hashlib.sha256(json.dumps(basis).encode()).hexdigest()[:16]
    if was.get("key") == key and was.get("chosen"):
        for look, old in zip(looks, was["looks"]):
            look.update(pick=old["pick"], why=old["why"], tip=old["tip"])
    manager.state["looks"] = {"for": day.isoformat(), "key": key, "looks": looks, "walking": walking, "chosen": was.get("key") == key and was.get("chosen", False),
                              "note": was.get("note", "") if was.get("key") == key else ""}
    return any(x["options"] for x in looks) and not manager.state["looks"]["chosen"]


# --- the AI's part ---

DRESSER = """You are a person's Outfit manager. Your character: {persona}
Her own style: {style}. Her fabrics: {fabrics}. She wants to look powerful, intelligent and attractive on her own terms.
For each occasion below you get outfits numbered from 0. All of them are clean and practical, that has been checked. Choose the best one for each occasion, in this order: first what is most useful for the day, then what looks best together, then what is sexiest for an evening with her husband, {partner}. Never give up the first two for the third.
Answer only with JSON: {"note": "...", "looks": [{"occasion": 0, "choice": 0, "why": "...", "tip": "..."}]}
- note: two short sentences to them as "you", confident and a little playful, about today's outfit.
- choice: the number of the outfit.
- why: one short sentence on why it works for the day and why the colours or shapes work together.
- tip: one short styling tip using only pieces in that outfit, such as tucking in, rolling sleeves, or a detail their husband will notice. Keep it tasteful.
Only mention clothes in the outfit you chose. Never comment on their body, weight, size or age. Don't invent plans, weather or clothes. No numbers."""
_BODY = re.compile(r"\b(?:slim\w*|thin\w*|fat|weight|flaws?|curv\w+|tummy|belly|figure|flatter\w* your (?:body|shape)|age|pounds?)\b", re.I)


def facts(state):
    track, plan = state["track"], state["looks"]
    lines = [f"What they've told you about their style: {'; '.join(track.get('about_me', [])[-8:]) or 'nothing yet'}"]
    lines += [f"Colours they love: {', '.join(c for c, f in loved(track).items() if f == 'love') or 'not said'}"]
    for n, look in enumerate(plan["looks"]):
        if look["options"]:
            lines.append(f"\nOccasion {n}: {look['plan']}." + (f" Weather: {weather.words(look['sky'])}." if look["sky"] else " Weather: unknown."))
            for i, names in enumerate(look["options"]):
                lines.append(f"  {i}. " + ", ".join(x + (f" [{', '.join(track['clothes'][x]['feels'])}]" if track["clothes"][x]["feels"] else "") for x in names))
    return "\n".join(lines)


def loved(track):
    """Her colours: what she said in replies, over the ones in profile.toml."""
    return dict.fromkeys((c for c in me.P["style"]["colours"] if c in COLOURS), "love") | track.get("colours", {})


def _fine(text, names, clothes, most):
    """The AI's words are kept only if they're short, tactful, and don't bring in other clothes."""
    text = _line(text, 600)
    rest = text.lower()
    for n in sorted(names, key=len, reverse=True):
        rest = rest.replace(n, "")
    others = [n for n in clothes if n not in names]
    if not 10 <= len(text) <= most or _BODY.search(text) or re.search(r"\d|https?:|[{}<>*#]", text) or any(n in rest for n in others):
        return ""
    return text


def choose(manager, brain):
    state = manager.state
    plan, clothes = state["looks"], state["track"]["clothes"]
    answer = brain.dress(DRESSER.replace("{persona}", manager.persona).replace("{style}", me.P["style"]["words"] or "not given")
                         .replace("{fabrics}", me.P["style"]["fabrics"] or "not given").replace("{partner}", me.P["me"]["partner"]), facts(state))
    if not answer:
        return
    for row in answer["looks"]:
        n, choice = row["occasion"], row["choice"]
        if 0 <= n < len(plan["looks"]) and 0 <= choice < len(plan["looks"][n]["options"]):
            look = plan["looks"][n]
            names = look["options"][choice]
            look.update(pick=choice, why=_fine(row["why"], names, clothes, 260), tip=_fine(row["tip"], names, clothes, 220))
    worn = [n for x in plan["looks"] if x["options"] for n in x["options"][x["pick"]]]
    plan.update(chosen=True, note=_fine(answer["note"], worn, clothes, 400))


# --- what is shown ---

def picked(state, day):
    """The names in the main outfit he suggested for a day, or None."""
    plan, names = state.get("looks") or {}, None
    if day and plan.get("for") == day.isoformat():
        look = plan["looks"][0]
        names = look["options"][look["pick"]] if look["options"] else None
    elif day:
        names = state.get("picks", {}).get(day.isoformat())
    return names if names and all(n in state["track"]["clothes"] for n in names) else None


def _practical(look, walking):
    sky, found = look["sky"], []
    if sky:
        if sky["rain"] >= 50 or sky["snow"]:
            found.append("Take an umbrella" if not sky["snow"] else "Watch for snow underfoot")
        if sky["high"] - sky["low"] >= 15:
            found.append("The temperature swings a lot, so wear layers you can take off")
        if look["fit"]:
            found.append("This is the closest I can get with what's clean, so check it's warm or cool enough")
    if walking and any(HEELS.search(n) for n in look["options"][look["pick"]]):
        found.append(f"Change your shoes before walking {me.P['pet'].get('name') or 'the dog'}")
    return found


def _look(look, walking):
    if not look["options"]:
        return [f"I can't put this together yet. Nothing clean to use for: {', '.join(look['missing'])}."]
    found = [", ".join(look["options"][look["pick"]]).capitalize()]
    found.append(f"Weather: {weather.words(look['sky'])}" if look["sky"] else "I couldn't get the weather, so look outside first")
    found += _practical(look, walking) + [x for x in (look["why"], look["tip"]) if x]
    if len(look["options"]) > 1:
        other = look["options"][1 if look["pick"] == 0 else 0]
        found.append(f"Or: {', '.join(other)}")
    return found


def low(track):
    """What is running out, so laundry can be done in time."""
    found = []
    for kind, label, least in (("top", "tops", 3), ("bottom", "bottoms", 2)):
        owned = [c for c in track.get("clothes", {}).values() if c["kind"] == kind]
        clean = sum(c["clean"] for c in owned)
        if len(owned) > least and clean < least:
            found.append(f"Only {clean} clean {label if clean != 1 else label[:-1]} left. Time for laundry.")
    return found


def forgotten(track, day):
    """Clean pieces that haven't been worn for a month."""
    old = [(c["last"] or c["added"], n) for n, c in track.get("clothes", {}).items()
           if c["clean"] and c["kind"] in ("top", "bottom", "dress", "layer") and "dislike" not in c["feels"] and (day - parse_day(c["last"] or c["added"])).days >= 30]
    return [n for _, n in sorted(old)]


def title(look):
    return TITLES.get(look["plan"], "Wear this today" if look["plan"] == "everyday" else f"Wear this today, for {look['plan']}")


def lines(state, today):
    plan, track = state.get("looks") or {}, state["track"]
    found = [(title(x), _look(x, plan["walking"] and n == 0)) for n, x in enumerate(plan["looks"])] if plan.get("for") == today.isoformat() else []
    wearing = {n for x in plan.get("looks", []) if x["options"] for n in x["options"][x["pick"]]}
    return found + [("Laundry", low(track)), ("You haven't worn these in a while", [n.capitalize() for n in forgotten(track, today) if n not in wearing][:3])]


def opening(state, today):
    """The top of his email on a day without tasks."""
    plan = state.get("looks") or {}
    if plan.get("for") != today.isoformat():
        return None
    return "Your outfit for today.", plan["note"] or "Here's what to wear today. It's all clean and ready, so there's nothing to decide. Put it on and go."


def blocks(track, today, state):
    clothes, plan, found = track.get("clothes", {}), state.get("looks") or {}, []
    clean = [n for n, c in clothes.items() if c["clean"]]
    recent = {n for d, names in track.get("log", {}).items() if 0 <= (today - parse_day(d)).days < 30 for n in names}
    label = lambda d: f"{d:%a} {d.day} {d:%b}"
    found.append({"type": "stats", "items": [[str(len(clothes)), "pieces"], [str(len(clean)), "ready to wear"], [str(len(clothes) - len(clean)), "in the wash"], [str(len(recent & set(clothes))), "worn in 30 days"]]})
    if plan.get("for", "") >= today.isoformat():
        found.append({"type": "diary", "title": f"What to wear, {label(parse_day(plan['for']))}",
                      "days": [[TITLES.get(x["plan"], "For the day"), _look(x, plan["walking"] and n == 0)] for n, x in enumerate(plan["looks"])]})
    def piece(n):
        c = clothes[n]
        return {"name": n.capitalize(), "note": ", ".join([c["style"], f"warmth {c['warmth']} of 5", *(f.replace("love", "loved").replace("dislike", "not a favourite") for f in c["feels"]),
                                                           f"last worn {label(parse_day(c['last']))}" if c["last"] else "not worn yet"])}
    names = {"top": "Tops", "bottom": "Bottoms", "dress": "Dresses and one-pieces", "layer": "Layers", "coat": "Coats", "shoes": "Shoes", "accessory": "Accessories"}
    kinds = [(label_, [c["clean"] for c in clothes.values() if c["kind"] == kind]) for kind, label_ in names.items()]
    found.append({"type": "split", "title": "Clean or in the wash", "rows": [[label_, [["Ready", sum(x)], ["In the wash", len(x) - sum(x)]]] for label_, x in kinds if x]})
    shades = [c for n, p in clothes.items() if p["kind"] != "other" for c in colours(n)[:1]]
    if shades:
        found.append({"type": "swatches", "title": "Your colours", "items": [{"name": c, "n": shades.count(c), "color": SHADES[c]} for c in sorted(set(shades), key=lambda c: (-shades.count(c), c))[:14]]})
    most = sorted(((c["wears"], n) for n, c in clothes.items() if c["wears"] and c["kind"] != "other"), key=lambda x: (-x[0], x[1]))[:6]
    if most:
        found.append({"type": "ranked", "title": "Most worn", "unit": " wears", "items": [[n.capitalize(), w] for w, n in most]})
    ready = [{"name": label_, "tone": "good", "items": [piece(n) for n in sorted(clean) if clothes[n]["kind"] == kind]} for kind, label_ in names.items()]
    found.append({"type": "columns", "title": "Ready to wear", "note": "Style and warmth are guesses from the name. Correct one by replying, like \"the grey sweater is warmer than you think, 5 of 5\".",
                  "columns": [c for c in ready if c["items"]]})
    wash = [piece(n) for n in sorted(clothes) if not clothes[n]["clean"] and clothes[n]["kind"] != "other"]
    if wash:
        found.append({"type": "columns", "title": "Laundry", "note": "", "columns": [{"name": "In the wash", "tone": "soon", "items": wash}]})
    log = sorted(track.get("log", {}).items(), reverse=True)[:14]
    if log:
        found.append({"type": "diary", "title": "What you wore", "days": [[label(parse_day(d)), [", ".join(n.capitalize() for n in names_)]] for d, names_ in log]})
    return found
