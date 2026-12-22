"""The trackers for Health, Housekeeping, Kitchen, Pets, Relationships, Marriage, Growth and Money. The wardrobe is in outfit.py.

Each one has three parts: what the model may propose from a reply (`rows`), the checks that decide what is
saved (`apply`), and what is shown (`lines` in emails, `blocks` on the board). All scores follow fixed rules
written here, never an AI opinion. The data lives in the manager's own file, under "track".
"""
import re
import tomllib
from datetime import timedelta
from pathlib import Path

import me
import outfit
from tasks import _line, _said, parse_day

SETTINGS = tomllib.loads(me.local("trackers.toml").read_text(encoding="utf-8"))
KEYS = ("health", "housekeeping", "kitchen", "pets", "relationships", "marriage", "growth", "money", outfit.KEY)
PARTNER = me.P["me"]["partner"]
CRAFTS = {"knitting": r"knit\w*", "crochet": r"crochet\w*", "watercolour": r"water.?colou?r\w*|paint\w*|sketch\w*|draw\w*|illustrat\w*",
          "writing": r"writ\w*|wrote|poem\w*|poetry|journal\w*|stor(?:y|ies)", "singing": r"sing\w*|sang|song\w*|vocal\w*|music",
          "study": r"stud\w*|learn\w*|course\w*|lecture\w*|paper\w*|research\w*|cod\w*|AI|machine learning|tutorial\w*", "other": r"\w+"}
KEEP = 400  # days of history
# Ways of caring for a marriage. Care counts what she did, never how either of them felt about it.
CARE = {"words": "Kind words", "help": "Helping him", "gift": "Gifts", "affection": "Affection", "plan": "Plans and surprises", "other": "Other care",
        "together": "Time together", "talk": "Real talks"}
CHORES = {c["id"]: c for c in SETTINGS["chore"]}
PET = me.P["pet"].get("name") or SETTINGS["pets"]["name"]
MEASURES = {"weight": ("Weight", 50, 1500), "steps": ("Steps", 0, 150_000),
            "calories_in": ("Calories in", 0, 20_000), "calories_out": ("Calories out", 0, 20_000),
            "sleep": ("Sleep", 0, 16), "energy": ("Energy", 1, 5)}
# Workouts, and the words that show one really was mentioned.
ACTIVITIES = {"strength": r"strength|weights?|lift\w*|gym|squat\w*|deadlift\w*|press\w*|kettlebell\w*|dumbbell\w*|barbell\w*|row\w*|push.?ups?|pull.?ups?|lunges?|plank\w*",
              "jump rope": r"jump\w*|skipp\w*|rope", "surya namaskar": r"surya|namaskar\w*|sun salutation\w*", "yoga": r"yoga|stretch\w*",
              "walk": r"walk\w*", "run": r"run\w*|ran|jog\w*", "cycle": r"cycl\w*|bik\w*|spin\w*", "swim": r"swim\w*|swam", "other": r"\w+"}

_T, _N = {"type": "string"}, {"type": "number"}
_pick = lambda *names: {"type": "string", "enum": list(names)}
ROWS = {
    "health": {"kind": _pick(*MEASURES, "workout", "lift", "hike"), "amount": _N, "unit": _pick("", "lb", "kg", "mi", "km"),
               "activity": _pick("", *ACTIVITIES), "minutes": _N, "sets": _N, "exercise": _T, "climb": _N},
    "housekeeping": {"chore": _pick(*CHORES)},
    "kitchen": {"action": _pick("have", "out", "need", "bad", "gone", "skip"), "item": _T, "amount": _T, "use_by": _T},
    "pets": {"kind": _pick("walk", "training", "outing"), "minutes": _N, "skill": _T, "result": _pick("", "good", "okay", "hard"), "percent": _N, "note": _T,
             "place": _T, "mood": _pick("", "calm", "unsure", "stressed")},
    "relationships": {"action": _pick("contact", "add", "level"), "person": _T, "how": _pick("", "message", "call", "met"),
                      "relation": _T, "every_days": _N, "level": _N, "what": _T},
    "marriage": {"kind": _pick("care", "together", "talk"), "way": _pick("", "words", "help", "gift", "affection", "plan"), "what": _T},
    "growth": {"kind": _pick("read", "practice", "reflection"), "title": _T, "status": _pick("", "reading", "finished"), "pages": _N, "minutes": _N, "craft": _pick("", *CRAFTS)},
    "money": {"kind": _pick("savings"), "amount": _N},
    outfit.KEY: {name: _T if kind is str else _N if kind is int else _pick(*kind) for name, kind in outfit.FIELDS.items()},
}
GUIDE = {
    "health": """- kind: weight, steps, calories_in (eaten), calories_out (burned), sleep (hours slept), energy (how energetic they felt, 1 to 5, only if they give a number),
  workout (any exercise session), lift (one strength exercise with the weight lifted), or hike.
- amount: the number they gave. "8.4k" is 8400. For lift, the weight lifted. For hike, the distance. For workout, 0.
- unit: lb or kg for weight and lift, mi or km for hike, only if they say it. Otherwise "".
- activity: for workout only: strength, jump rope, surya namaskar, yoga, walk, run, cycle, swim or other. Otherwise "".
- minutes: how long, for workout and hike, only if they say. Otherwise 0. sets: sets or rounds, only if they say. Otherwise 0.
- exercise: for lift, the exercise in a word or two, like "squat" or "deadlift". Otherwise "". climb: for hike, the elevation gain in feet or metres, only if they say. Otherwise 0.
- A strength session with lifts gives one workout row and one lift row per exercise.
- Only numbers about themselves. Never work out or guess a number.""",
    "housekeeping": """- chore: the id of a job that is done. Use a job only if they say it was done.
- If a job exists for several rooms and they don't say which, like "changed the sheets", give a row for each matching room only if they say "both" or "all". Otherwise give no row, and ask which room in "unclear".""",
    "kitchen": """- action: "have" (bought it, or it is at home), "out" (used up or run out), "need" (wants to buy it), "bad" (going off soon, still there), "gone" (thrown away or gone bad), "skip" (no longer wants to buy it).
- item: one food, short and singular, like "egg". Give one row per food.
- amount: like "2 lb" or "a dozen", only if they say it. use_by: the date it must be used by, only if they say it.""",
    "pets": f"""- The pet is {PET}, a dog. kind: walk, training, or outing (a trip somewhere with people or dogs, like a cafe, a park, a store or a friend's house, to build her confidence).
- For outing: place in a few words, and mood: how {PET} coped: calm, unsure or stressed, only if they say. note: what helped, if they say.
- One row for each walk. "Two walks" is two rows. minutes: how long, or 0 if they don't say.
- For training, one row per skill. skill: short, like "recall" or "loose leash". result: how it went: good, okay or hard, only if they say. percent: 0 to 100 only if they say how well {PET} knows it, otherwise -1. note: what happened, in one short sentence.""",
    "relationships": """- action: "contact" (they talked, wrote, called or met), "add" (someone new to keep up with, or a change to how often), "level" (they say how close they feel, as a number 0 to 100).
- person: the name they use. One row per person. Only people in their private life.
- how: message, call or met. relation: like "sister" or "friend", only if they say it. every_days: only if they say how often, "every week" is 7, otherwise 0. level: only for the action level, otherwise -1.
- Planning to call someone is not contact.
- Their husband, {partner}, isn't tracked here. The marriage manager keeps everything about him.""".replace("{partner}", PARTNER),
    "marriage": f"""- Their husband is {PARTNER}. Only things they did, never how he reacted or how either of them feels.
- kind: care (something they did for him or for the marriage), together (something they did together, like a hike, cooking, a game night, a film, a date or a trip), talk (a real conversation about the two of them: a check-in, plans for their life, or working through a disagreement).
- way: for care only. words (thanks, praise, a love note, saying sorry), help (doing something for him or taking a load off him), gift, affection (a hug, cuddles, holding hands), plan (planning a date, a trip or a surprise). Otherwise "".
- what: the thing in a few of their words, copied exactly. One row per thing.""",
    "growth": """- kind: read (they read a book), practice (time on a craft or study: knitting, crochet, watercolour or drawing, writing, singing, or study such as AI or a course), reflection (a thought about their life, or an answer to the night's question).
- title: for read, the book's title as they write it. "" otherwise. status: for read: "finished" only if they finished it, else "reading".
- pages, minutes: only if they say. Otherwise 0. craft: for practice only.
- For reflection, the quote is the whole thought, copied exactly.""",
    "money": """- kind: savings, only when they say how much they have saved in total, like "savings are at 12,400". amount: that number.
- Never record spending, income or a single deposit as savings.""",
    outfit.KEY: outfit.GUIDE,
}


def schema(key):
    fields = {"quote": _T, **ROWS[key], "date": _T}
    return {"type": "array", "items": {"type": "object", "properties": fields, "required": list(fields)}}


def prompt(key, state):
    """Added to the manager's instructions when he reads his part of a reply."""
    track, known = state["track"], ""
    if key == "housekeeping":
        known = "Jobs:\n" + "\n".join(f"- {c['id']}: {c['room']}, {c['name']}" for c in CHORES.values())
    elif key == "kitchen":
        known = f"At home: {', '.join(i['name'] for i in track.get('stock', [])) or '(nothing listed)'}\nShopping list: {', '.join(i['name'] for i in track.get('list', [])) or '(empty)'}"
    elif key == "pets":
        known = f"Skills so far: {', '.join(track.get('skills', {})) or '(none)'}"
    elif key == "relationships":
        known = f"People so far: {', '.join(track.get('people', {})) or '(none)'}"
    elif key == "growth":
        known = f"Books so far: {', '.join(track.get('books', {})) or '(none)'}"
    elif key == outfit.KEY:
        known = f"Wardrobe so far: {', '.join(track.get('clothes', {})) or '(empty)'}"
    happened = "Only track what really happened. \"Haven't called Mum\" or \"will walk her later\" is not a fact to track.\n" if key != outfit.KEY else ""
    return (f"You also keep a tracker. Put what belongs in it in \"track\", one row per fact:\n"
            "- quote: the exact words from the update, copied letter for letter.\n"
            f"{GUIDE[key]}\n- date: the day it happened as YYYY-MM-DD, only if it was not the day of the update. Otherwise \"\".\n"
            f"{happened}"
            "Something that fits the tracker is never an \"add\" in \"changes\" and never \"unclear\". If it also finishes a listed task, "
            f"complete that task as well. Use an empty list if nothing fits.\n{known}")


def known_words(key, state):
    """Names that help the main manager see whose news it is."""
    track = state["track"]
    return list({"pets": {PET: 0, **track.get("skills", {})}, "relationships": track.get("people", {}), "marriage": {PARTNER: 0}, "growth": track.get("books", {}),
                 outfit.KEY: list(track.get("clothes", {}))[:25]}.get(key, {}))


# --- applying proposed rows ---

class Refused(Exception):
    pass


def _number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise Refused("the number didn't make sense")
    return round(value, 1) if value % 1 else int(value)


def _numbers_in(text):
    """Every number written in the text, with 8.4k read as 8400."""
    found = set()
    for digits, k in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s*(k\b)?", text.lower()):
        found.add(round(float(digits.replace(",", "")) * (1000 if k else 1), 2))
    return found


def _name(text):
    """One spelling for the same food: "Eggs" and "egg" are one thing."""
    word = _line(text, 40).lower()
    for end, new in (("ies", "y"), ("oes", "o"), ("ss", "ss"), ("s", "")):
        if word.endswith(end) and len(word) > 3 and word != "hummus":
            return word[:-len(end)] + new
    return word


def _find(names, wanted):
    return next((n for n in names if n.lower() == wanted.lower()), None)


NOT_DONE = re.compile(r"\b(?:have|had|did|do|does|was|could|would|ca|wo)n['\u2019]?t\b(?! go\b)|\b(?:not|never)\b(?! go\b)|\bno (?:walk|train|contact)"
                      r"|\b(?:will|going to|gonna|need to|needs to|have to|want to|wanted to|should|must|plan to|planning|forgot|skipped|tomorrow)\b|['\u2019]ll\b")


def not_done(quote, reply):
    """Whether the words around the quote say it hasn't happened, like "haven't called Mum" or "will call Mum"."""
    text, said = " ".join(reply.lower().split()), " ".join(quote.lower().split()).rstrip(" .!?;,:")  # its full stop ends the sentence
    at = text.find(said)
    if at < 0:
        return bool(NOT_DONE.search(said))
    before = re.split(r"[.!?;,:]\s|\bbut\b|\bthen\b", text[:at])[-1]
    after = re.split(r"[.!?;,:]|\bbut\b|\band\b|\bthen\b", text[at + len(said):])[0]
    # Every part of the quote has to be undone before it's refused, so "walked the dog, didn't call Mum" keeps the walk.
    parts = [p for p in re.split(r"[.!?;,:]\s|\bbut\b|\bthen\b", said) if p.strip()]
    parts[0], parts[-1] = before + parts[0], parts[-1] + after if len(parts) > 1 else before + said + after
    return all(NOT_DONE.search(p) for p in parts)


def claims_done(key, row):
    """Rows that say something really happened, as opposed to a wish, a setting or an item to buy."""
    return key in ("housekeeping", "pets", "marriage") or key == "relationships" and row.get("action") == "contact" \
        or key in ("kitchen", outfit.KEY) and row.get("action") in ("have", "gone", "wore")


def apply(key, state, rows, reply, when, day=None, whole=""):
    """Saves rows that pass every check. Returns (recorded lines, problem lines)."""
    recorded, problems, day = [], [], day or when
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        quote = _line(row.get("quote"), 200)
        try:
            if not _said(quote, reply) and _said(quote, whole) and key == outfit.KEY:
                reply = whole  # only he keeps clothes, so a sentence that went to someone else is still his to record
            if not _said(quote, reply):
                raise Refused("it didn't match what you wrote")
            if claims_done(key, row) and not_done(quote, whole if quote.lower() in whole.lower() else reply):
                raise Refused("it sounded like it hasn't happened yet")
            on = day
            if _line(row.get("date"), 12):
                on = parse_day(_line(row["date"], 12))
                ahead = 60 if key == outfit.KEY and row.get("action") == "plan" else 0
                if not on or not when - timedelta(days=60) <= on <= when + timedelta(days=ahead):
                    raise Refused("the date didn't make sense")
            if key == outfit.KEY:
                line = outfit.record(state["track"], row, on, quote, when, outfit.picked(state, on), sentence(quote, reply))
            else:
                line = APPLY[key](state["track"], row, on, quote, when)
            if line and line not in recorded:
                recorded.append(line)
            elif line and key == "pets":
                recorded.append(line)  # two equal walks are two walks
        except (Refused, outfit.Unsure) as why:
            problems.append(f"Not tracked: \"{quote or 'part of your update'}\" ({why}).")
    return recorded, problems


def sentence(quote, reply):
    """The whole sentence a quote comes from, so "one white" in "two tees, one white" can be read with "tees"."""
    for part in re.split(r"(?<=[.!?;\n])\s+", reply):
        if _said(quote, part):
            return part
    return quote


def _given(row, name, quote, low, high):
    """An optional number: 0 when not said, otherwise it must be in their words."""
    value = row.get(name)
    if not value or value == -1:
        return 0
    if value not in _numbers_in(quote):
        raise Refused("I couldn't find that number in your words")
    return _number(value, low, high)


def _weight_in(row, unit, amount):
    said = row.get("unit")
    if said in ("lb", "kg") and said != unit:
        amount = amount * 2.20462 if unit == "lb" else amount / 2.20462
    return round(amount, 1)


def _exercise(track, row, on, quote, kind):
    """A workout, a lift or a hike. Numbers never change the points; they're for the charts."""
    words, date = quote.lower(), on.isoformat()
    if kind == "workout":
        activity = row.get("activity") if row.get("activity") in ACTIVITIES else "other"
        if not re.search(rf"\b(?:{ACTIVITIES[activity]})\b", words) and not re.search(r"\b(?:workout|exercis\w*|train\w*|session|class)\b", words):
            raise Refused("I couldn't find that workout in your words")
        found = {"date": date, "activity": activity, "minutes": _given(row, "minutes", quote, 1, 600), "sets": _given(row, "sets", quote, 1, 200)}
        log = track.setdefault("workouts", [])
        log[:] = [w for w in log if w != found][-(KEEP * 3):] + [found]
        return f"Workout: {activity}" + (f", {found['minutes']} min" if found["minutes"] else "") + (f", {found['sets']} sets" if found["sets"] else "")
    if kind == "lift":
        name = _line(row.get("exercise"), 30).lower().strip(" .")
        if not name or not all(re.search(rf"\b{re.escape(w[:5])}", words) for w in name.split()):
            raise Refused("I couldn't find that exercise in your words")
        if row.get("amount") not in _numbers_in(quote):
            raise Refused("I couldn't find that number in your words")
        unit = SETTINGS["health"]["weight_unit"]
        weight = _number(_weight_in(row, unit, row["amount"]), 1, 1500)
        name = re.sub(r"(?<=ss|sh|ch|.x)es$|(?<![su])s$", "", name)  # "squats" and "squat" are one lift, "presses" is "press"
        track.setdefault("lifts", {}).setdefault(name, []).append({"date": date, "weight": weight, "sets": _given(row, "sets", quote, 1, 50)})
        return f"Lift: {name}, {weight:,} {unit}"
    if not re.search(r"\b(?:hik\w*|trail\w*|summit\w*|climb\w*|trek\w*)\b", words):
        raise Refused("I couldn't find that hike in your words")
    unit, said = SETTINGS["health"]["distance_unit"], row.get("unit")
    distance = _given(row, "amount", quote, .1, 100)
    if distance and said in ("mi", "km") and said != unit:
        distance = round(distance / 1.609 if unit == "mi" else distance * 1.609, 1)
    hike = {"date": date, "distance": distance, "minutes": _given(row, "minutes", quote, 1, 1440), "climb": _given(row, "climb", quote, 1, 30000)}
    track.setdefault("hikes", []).append(hike)
    return "Hike" + (f": {distance} {unit}" if distance else "") + (f", {hike['climb']:,} up" if hike["climb"] else "")


def _health(track, row, on, quote, when):
    kind = row.get("kind")
    if kind in ("workout", "lift", "hike"):
        return _exercise(track, row, on, quote, kind)
    if kind not in MEASURES:
        raise Refused("unknown measure")
    if row.get("amount") not in _numbers_in(quote):
        raise Refused("I couldn't find that number in your words")
    amount, unit = row["amount"], ""
    if kind == "weight":
        unit, said = SETTINGS["health"]["weight_unit"], row.get("unit")
        if said and said != unit and said in ("lb", "kg"):
            amount = amount * 2.20462 if unit == "lb" else amount / 2.20462
        amount, unit = round(amount, 1), " " + unit
    label, low, high = MEASURES[kind]
    amount = _number(amount, low / 2.2 if unit == " kg" else low, high)
    days = track.setdefault("days", {})
    days.setdefault(on.isoformat(), {})[kind] = amount
    for old in sorted(days)[:-KEEP]:
        del days[old]
    return f"{label}: {amount:,}{unit}"


def _housekeeping(track, row, on, quote, when):
    chore = CHORES.get(row.get("chore"))
    if not chore:
        raise Refused("unknown job")
    done = track.setdefault("done", {}).setdefault(chore["id"], [])
    if on.isoformat() not in done:
        track["done"][chore["id"]] = sorted(done + [on.isoformat()])[-60:]
    return f"Done: {chore_name(chore)}"


def chore_name(chore):
    return chore["name"] if chore["room"] == "Whole house" else f"{chore['name']} ({chore['room']})"


def keeps(name):
    """(days, whether the food was in the table)"""
    table = SETTINGS["keeps"]
    for word in sorted(table, key=len, reverse=True):
        if word != "other" and word in name.split() + [_name(w) for w in name.split()]:
            return table[word]
    return table["other"]


def _kitchen(track, row, on, quote, when):
    name, action = _name(row.get("item")), row.get("action")
    if not name or action not in ROWS["kitchen"]["action"]["enum"]:
        raise Refused("I couldn't tell which food")
    stock, shopping = track.setdefault("stock", []), track.setdefault("list", [])
    at_home = next((i for i in stock if i["name"] == name), None)
    wanted = next((i for i in shopping if i["name"] == name), None)
    amount, use_by = _line(row.get("amount"), 30), _line(row.get("use_by"), 12)
    if use_by and (not parse_day(use_by) or not -30 <= (parse_day(use_by) - when).days <= 1500):
        raise Refused("the use-by date didn't make sense")

    def drop(items, item):
        if item:
            items.remove(item)

    def buy():
        if not wanted:
            shopping.append({"name": name, "amount": amount if action == "need" else "", "added": on.isoformat()})
        elif amount and action == "need":
            wanted["amount"] = amount

    if action == "have":
        drop(stock, at_home)
        drop(shopping, wanted)
        stock.append({"name": name, "amount": amount, "added": on.isoformat(), "guess": not use_by,
                      "use_by": use_by or (on + timedelta(days=keeps(name))).isoformat()})
        return f"At home: {name}"
    if action == "bad":
        if not at_home:
            at_home = {"name": name, "amount": amount, "added": on.isoformat()}
            stock.append(at_home)
        at_home.update(use_by=use_by or on.isoformat(), guess=False)
        return f"Use up now: {name}"
    if action == "need":
        buy()
        return f"To buy: {name}"
    if action == "out":
        drop(stock, at_home)
        buy()
        return f"Used up, and on the shopping list: {name}"
    if action == "gone":
        drop(stock, at_home)
        track["wasted"] = (track.get("wasted", []) + [{"name": name, "date": on.isoformat()}])[-200:]
        return f"Thrown away: {name}"
    drop(shopping, wanted)
    return f"Off the shopping list: {name}"


def _pets(track, row, on, quote, when):
    minutes = _number(row.get("minutes") or 0, 0, 600)
    if minutes and minutes not in _numbers_in(quote) and not re.search(r"hour|hr|half|quarter", quote.lower()):
        raise Refused("I couldn't find that time in your words")
    if row.get("kind") == "outing":
        place = _line(row.get("place"), 40)
        if not place or not _said(place, quote):
            raise Refused("I couldn't tell where you went")
        mood = row.get("mood") if row.get("mood") in ("calm", "unsure", "stressed") else ""
        track["outings"] = (track.get("outings", []) + [{"date": on.isoformat(), "place": place, "mood": mood, "note": _line(row.get("note"), 200)}])[-500:]
        return f"{PET}'s outing: {place}" + (f", {mood}" if mood else "")
    if row.get("kind") == "walk":
        track["walks"] = (track.get("walks", []) + [{"date": on.isoformat(), "minutes": minutes}])[-1500:]
        return f"{PET}'s walk" + (f": {minutes} minutes" if minutes else "")
    skill = _line(row.get("skill"), 40).lower()
    if row.get("kind") != "training" or not skill:
        raise Refused("I couldn't tell which skill")
    skills = track.setdefault("skills", {})
    skill = _find(skills, skill) or skill
    log = skills.setdefault(skill, {"level": 0, "log": []})
    result = row.get("result") if row.get("result") in ("good", "okay", "hard") else ""
    percent = row.get("percent", -1)
    if isinstance(percent, (int, float)) and percent >= 0 and percent in _numbers_in(quote):
        log["level"] = _number(percent, 0, 100)
    elif not any(x["date"] == on.isoformat() for x in log["log"]):
        # One step per day of practice, so progress comes from turning up, not from long sessions.
        log["level"] = min(100, log["level"] + {"good": 6, "hard": 2}.get(result, 4))
    log["log"] = (log["log"] + [{"date": on.isoformat(), "minutes": minutes, "result": result,
                                 "note": _line(row.get("note"), 200), "level": log["level"]}])[-400:]
    return f"{PET}'s training, {skill}: now {log['level']}%"


def _relationships(track, row, on, quote, when):
    said, action = _line(row.get("person"), 40), row.get("action")
    if not said or not _said(said, quote):
        raise Refused("I couldn't tell who you meant")
    people = track.setdefault("people", {})
    name = _find(people, said) or said[0].upper() + said[1:]
    new = name not in people
    if action not in ("contact", "add", "level"):
        raise Refused("unknown kind of news")
    person = people.setdefault(name, {"relation": "", "every": SETTINGS["relationships"]["every_days"], "log": [],
                                      "set": {"level": 60, "date": on.isoformat()}})
    person["relation"] = _line(row.get("relation"), 30) or person["relation"]
    if row.get("every_days"):
        person["every"] = int(_number(row["every_days"], 1, 365))
    if action == "level":
        if row.get("level") not in _numbers_in(quote):
            raise Refused("I couldn't find that number in your words")
        person["set"] = {"level": _number(row["level"], 0, 100), "date": on.isoformat()}
        return f"{name}: love level set to {person['set']['level']}%"
    if action == "contact":
        how = row.get("how") if row.get("how") in ("message", "call", "met") else ""
        if not any(c["date"] == on.isoformat() for c in person["log"]):
            person["log"] = sorted(person["log"] + [{"date": on.isoformat(), "how": how}], key=lambda c: c["date"])[-400:]
        return f"In touch with {name}" + (" (new in your circle)" if new else "")
    return f"{name}: in your circle, every {person['every']} days"


def _marriage(track, row, on, quote, when):
    kind, what = row.get("kind"), _line(row.get("what"), 80)
    if kind not in ("care", "together", "talk"):
        raise Refused("unknown kind of news")
    if what and not _said(what, quote):
        # The model put it in his own words. Keep yours instead, but only if his main words are really in your sentence.
        said = re.findall(r"\w+", quote.lower())
        small = {"with", "that", "this", "from", "them", "they", "their", "have", "about", "into", "some", "just", "together", "for", "him", "his"}
        main = [w for w in re.findall(r"\w+", what.lower()) if len(w) > 3 and w not in small]
        what = _line(quote, 80).rstrip(" .!") if main and all(any(x.startswith(w[:4]) for x in said) for w in main) else ""
    if len(what) < 3:
        raise Refused(f"I couldn't tell what you did for you and {PARTNER}")
    way = (row.get("way") if row.get("way") in CARE else "other") if kind == "care" else kind
    entry = {"date": on.isoformat(), "kind": kind, "way": way, "what": what}
    if entry not in track.get("log", []):
        track["log"] = sorted(track.get("log", []) + [entry], key=lambda x: x["date"])[-1500:]
    return {"care": f"For {PARTNER}: {what}", "together": f"Together: {what}", "talk": f"A real talk: {what}"}[kind]


def _growth(track, row, on, quote, when):
    kind, words, date = row.get("kind"), quote.lower(), on.isoformat()
    minutes, pages = _given(row, "minutes", quote, 1, 1440), _given(row, "pages", quote, 1, 2000)
    if kind == "reflection":
        if len(quote) < 12:
            raise Refused("that was too short to keep")
        track["reflections"] = (track.get("reflections", []) + [{"date": date, "text": quote}])[-300:]
        return "Kept your reflection"
    if kind == "practice":
        craft = row.get("craft") if row.get("craft") in CRAFTS else "other"
        if not re.search(rf"\b(?:{CRAFTS[craft]})", words, re.I):
            raise Refused("I couldn't find that craft in your words")
        track["practice"] = (track.get("practice", []) + [{"date": date, "craft": craft, "minutes": minutes}])[-1500:]
        return f"Practice: {craft}" + (f", {minutes} min" if minutes else "")
    if kind != "read":
        raise Refused("unknown kind of news")
    books, title = track.setdefault("books", {}), _line(row.get("title"), 80).strip(' "\'')
    reading = [t for t, b in books.items() if not b["finished"]]
    if title and _said(title, quote):
        title = _find(books, title) or title
    elif len(reading) == 1 and re.search(r"\b(?:read\w*|book|chapter\w*|pages?|finished)\b", words):
        title = reading[0]  # "read 30 pages" means the book she's reading
    else:
        raise Refused("I couldn't tell which book")
    book = books.setdefault(title, {"started": date, "finished": "", "log": []})
    book["log"] = (book["log"] + [{"date": date, "pages": pages, "minutes": minutes}])[-400:]
    if row.get("status") == "finished" and re.search(r"\b(?:finish\w*|done|completed?)\b", words):
        book["finished"] = date
        return f"Finished reading: {title}"
    return f"Reading: {title}" + (f", {pages} pages" if pages else "") + (f", {minutes} min" if minutes else "")


def _money(track, row, on, quote, when):
    if row.get("kind") != "savings" or not re.search(r"\bsav(?:ed|ings?)\b", quote.lower()):
        raise Refused("I couldn't find your savings in your words")
    if row.get("amount") not in _numbers_in(quote):
        raise Refused("I couldn't find that number in your words")
    amount = _number(row["amount"], 0, 100_000_000)
    log = [x for x in track.get("savings", []) if x["date"] != on.isoformat()]
    track["savings"] = sorted(log + [{"date": on.isoformat(), "amount": amount}], key=lambda x: x["date"])[-400:]
    return f"Savings: ${amount:,}"


APPLY = {"health": _health, "housekeeping": _housekeeping, "kitchen": _kitchen, "pets": _pets, "relationships": _relationships, "marriage": _marriage, "growth": _growth, "money": _money}


# --- working things out ---

def ago(day, today):
    days = (today - day).days
    return "today" if days <= 0 else "yesterday" if days == 1 else f"{days} days ago"


def freshness(chore, track, today):
    """100 just after a job is done, 70 when it is due again, then down to 0. None if it has never been reported."""
    done = [d for d in track.get("done", {}).get(chore["id"], []) if d <= today.isoformat()]
    if not done:
        return None, None
    ratio = (today - parse_day(done[-1])).days / chore["every"]
    return round(100 - 30 * ratio if ratio <= 1 else max(0, 70 - 70 * (ratio - 1))), parse_day(done[-1])


def house(track, today):
    """Returns (overall score or None, {room: [(chore, score, last done)]})."""
    rooms, known = {}, []
    for chore in CHORES.values():
        score, last = freshness(chore, track, today)
        rooms.setdefault(chore["room"], []).append((chore, score, last))
        known += [score] if score is not None else []
    return round(sum(known) / len(known)) if known else None, rooms


def due_chores(track, today):
    _, rooms = house(track, today)
    due = [(score, c) for found in rooms.values() for c, score, last in found if last and (today - last).days >= c["every"]]
    return [c for _, c in sorted(due, key=lambda x: x[0])]


def food(track, today):
    """Returns (past its date, use soon, fresh), soonest first."""
    past, soon, fresh = [], [], []
    for item in sorted(track.get("stock", []), key=lambda i: i["use_by"]):
        left = (parse_day(item["use_by"]) - today).days
        (past if left < 0 else soon if left <= 2 else fresh).append(item)
    return past, soon, fresh


def love(person, today):
    """The love level: up 15 for each day in touch, down a little every day without, faster for people you want to talk to often."""
    start, contacts = parse_day(person["set"]["date"]), {c["date"] for c in person["log"]}
    level, day = float(person["set"]["level"]), start
    while day < today:
        day += timedelta(days=1)
        level = min(100, level + 15) if day.isoformat() in contacts else max(5, level - 12 / person["every"])
    return round(level)


def care(track, today):
    """The care level: up 12 for each day she did something for the marriage, down 4 for each day without.
    It measures what she reported doing, nothing else."""
    days = {x["date"] for x in track.get("log", [])}
    if not days:
        return None
    level, day = 50.0, parse_day(min(days)) - timedelta(days=1)
    while day < today:
        day += timedelta(days=1)
        level = min(100, level + 12) if day.isoformat() in days else max(0, level - 4)
    return round(level)


def _care_trail(track, today):
    return [care(track, today - timedelta(days=n)) for n in range(29, -1, -1)]


def quiet_days(track, today):
    """Days since she last reported anything for the marriage, or None."""
    log = track.get("log", [])
    return (today - parse_day(log[-1]["date"])).days if log else None


def last_contact(person):
    return parse_day(person["log"][-1]["date"]) if person["log"] else None


def drifting(track, today):
    """People you haven't been in touch with for longer than you wanted, longest first."""
    found = [((today - last_contact(p)).days, name, p) for name, p in track.get("people", {}).items() if p["log"]]
    return [(days, name) for days, name, p in sorted(found, key=lambda x: -x[0]) if days > p["every"]]


def _recent(track, kind, today, days):
    first = (today - timedelta(days=days - 1)).isoformat()
    return [(parse_day(d), v[kind]) for d, v in sorted(track.get("days", {}).items()) if first <= d <= today.isoformat() and kind in v]


# --- in the emails ---

START = {
    "health": "your workouts, lifts, hikes, sleep and energy, and your weight, steps and calories if you track them",
    "housekeeping": "which jobs you've done around the house, and when, like \"changed the sheets in bedroom 1 on Sunday\"",
    "kitchen": "what's in the fridge, what's going bad, and what you need to buy",
    "pets": f"{PET}'s walks and what you practised with her",
    "relationships": "who you've talked to, and how often you'd like to talk to each person",
    "marriage": f"what you did for {PARTNER} and for your marriage, what you did together, and your real talks",
    "growth": "what you're reading, time on your crafts and studies, and any thoughts on tonight's question",
    "money": "your total savings now and then, like \"savings are at 12,400\"",
    outfit.KEY: outfit.START,
}
FORM = {
    "health": ["Workout", "Sleep and energy", "Steps", "Weight and calories"],
    "housekeeping": ["Cleaned", "Trash and laundry"],
    "kitchen": ["Bought", "Going bad", "Used up", "Need to buy"],
    "pets": ["Walks", "Training", "Outings"],
    "relationships": ["Talked to"],
    "marriage": [f"For {PARTNER}", "Together", "We talked about"],
    "growth": ["Reading", "Crafts and study", "Tonight's question"],
    "money": ["Savings"],
    outfit.KEY: outfit.FORM,
}


def started(key, state):
    return key in KEYS and any(state["track"].values())


def _week(track, today, days=7):
    """Workouts in the seven full days before this morning."""
    return [w for w in track.get("workouts", []) if 1 <= (today - parse_day(w["date"])).days <= days]


def lines(key, state, today):
    """What the tracker says in this morning's email, as [(heading, [lines])]."""
    track = state["track"]
    if not started(key, state):
        return []
    if key == outfit.KEY:
        return outfit.lines(state, today)
    if key == "health":
        # What her body can do comes first. Weight shows only if she reported it this week, and is never commented on.
        unit, found = {"weight": " " + SETTINGS["health"]["weight_unit"], "sleep": " h", "energy": " of 5"}, []
        week = _week(track, today)
        if track.get("workouts"):
            found.append(f"Workouts: {len(week)} in the last 7 days" + (f", {sum(w['minutes'] for w in week)} minutes" if any(w["minutes"] for w in week) else ""))
        for name, log in sorted(track.get("lifts", {}).items(), key=lambda x: x[1][-1]["date"], reverse=True)[:2]:
            best = max(x["weight"] for x in log)
            found.append(f"{name.capitalize()}: {log[-1]['weight']:,} {SETTINGS['health']['weight_unit']} last time ({ago(parse_day(log[-1]['date']), today)}), best {best:,}")
        hikes = [h for h in track.get("hikes", []) if (today - parse_day(h["date"])).days <= 30]
        if hikes:
            found.append(f"Hikes: {len(hikes)} in 30 days" + (f", {round(sum(h['distance'] for h in hikes), 1)} {SETTINGS['health']['distance_unit']}" if any(h["distance"] for h in hikes) else ""))
        for kind in ("sleep", "energy", "steps", "calories_in", "calories_out", "weight"):
            label = MEASURES[kind][0]
            seen = _recent(track, kind, today, 7 if kind == "weight" else 60)
            if seen:
                week = [v for d, v in seen if 1 <= (today - d).days <= 7]
                average = f", 7-day average {round(sum(week) / len(week), 1 if kind in ('sleep', 'energy') else None):,}" if kind != "weight" and len(week) > 1 else ""
                found.append(f"{label}: {seen[-1][1]:,}{unit.get(kind, '')} ({ago(seen[-1][0], today)}{average})")
        return [("Your numbers", found)]
    if key == "housekeeping":
        score, _ = house(track, today)
        due = due_chores(track, today)
        more = [f"And {len(due) - 6} more on your board"] if len(due) > 6 else []
        return [("The house", [f"Cleanliness: {score}%"]), ("Due around the house", [chore_name(c) for c in due[:6]] + more)]
    if key == "kitchen":
        past, soon, _ = food(track, today)
        check = lambda i: " (my guess, so check it)" if i.get("guess") else ""
        return [("Past its date", [i["name"].capitalize() + check(i) for i in past]),
                ("Use these first", [i["name"].capitalize() + check(i) for i in soon]),
                ("Shopping list", [i["name"].capitalize() + (f", {i['amount']}" if i["amount"] else "") for i in track.get("list", [])])]
    if key == "pets":
        week = [w for w in track.get("walks", []) if 1 <= (today - parse_day(w["date"])).days <= 7]  # the seven full days before this morning
        skills = sorted(track.get("skills", {}).items(), key=lambda s: s[1]["log"][-1]["date"])
        return [(f"{PET}'s week", [f"{len(week)} walk{'s' * (len(week) != 1)} in the last 7 days" + (f", {sum(w['minutes'] for w in week)} minutes" if any(w["minutes"] for w in week) else "")]),
                ("Practise next", [f"{n.capitalize()}: {s['level']}%, last practised {ago(parse_day(s['log'][-1]['date']), today)}" for n, s in skills[:2]]),
                ("Out in the world", _outing_line(track, today))]
    if key == "growth":
        reading = [t for t, b in track.get("books", {}).items() if not b["finished"]]
        week = [p for p in track.get("practice", []) if 1 <= (today - parse_day(p["date"])).days <= 7]
        crafts = {}
        for p in week:
            crafts[p["craft"]] = crafts.get(p["craft"], 0) + (p["minutes"] or 0)
        return [("Reading now", reading[:3]), ("Your crafts this week", [f"{c.capitalize()}" + (f": {m} min" if m else "") for c, m in crafts.items()])]
    if key == "money":
        return [("Savings", _savings_line(track))]
    if key == "marriage":
        log, week = track.get("log", []), {x["date"] for x in track.get("log", []) if 1 <= (today - parse_day(x["date"])).days <= 7}
        last = lambda kind: next((x for x in reversed(log) if x["kind"] == kind), None)
        found = [f"Care level: {care(track, today)}%", f"You did something for your marriage on {len(week)} of the last 7 days"]
        for kind, label in (("together", "Last time together"), ("talk", "Last real talk")):
            if (x := last(kind)):
                found.append(f"{label}: {x['what']} ({ago(parse_day(x['date']), today)})")
        return [(f"You and {PARTNER}", found)]
    return [("Drifting away", [f"{name}: {days} days since you talked" for days, name in drifting(track, today)[:5]])]


def _outing_line(track, today):
    month = [o for o in track.get("outings", []) if (today - parse_day(o["date"])).days < 30]
    if not month:
        return []
    calm = sum(o["mood"] == "calm" for o in month)
    return [f"{len(month)} outing{'s' * (len(month) != 1)} in 30 days, {calm} calm. Last: {month[-1]['place']}" + (f" ({month[-1]['mood']})" if month[-1]["mood"] else "")]


def _savings_line(track):
    saved, goal = track.get("savings", []), me.P["money"]["savings_goal"]
    if not saved:
        return []
    now = saved[-1]["amount"]
    return [f"${now:,} saved" + (f", {min(100, round(now / goal * 100))}% of your ${goal:,} goal" if goal else "") + f" (as of {_label(parse_day(saved[-1]['date']))})"]


def opening(key, state, today):
    """What a manager says first on a day without tasks, as (summary, note), if he has something better than the usual."""
    return outfit.opening(state, today) if key == outfit.KEY else None


def needs_you(key, state, today):
    """Whether the tracker alone is reason enough for a morning email."""
    if not started(key, state):
        return False
    track = state["track"]
    return bool({"health": lambda: True, "pets": lambda: True, "housekeeping": lambda: due_chores(track, today),
                 "kitchen": lambda: food(track, today)[0] + food(track, today)[1] + track.get("list", []),
                 "relationships": lambda: drifting(track, today), "marriage": lambda: (quiet_days(track, today) or 0) >= 3, "growth": lambda: [b for b in track.get("books", {}).values() if not b["finished"]],
                 "money": lambda: False, outfit.KEY: lambda: any(x for _, x in outfit.lines(state, today))}[key]())


# --- on the board ---

def _days(today, n):
    return [today - timedelta(days=i) for i in range(n - 1, -1, -1)]


def _label(day):
    return f"{day:%a} {day.day} {day:%b}"


def blocks(key, state, today):
    """The tracker as simple pieces that template.html knows how to draw."""
    if key not in KEYS:
        return []
    track = state["track"]
    if not started(key, state):
        return [{"type": "empty", "text": f"Nothing tracked yet. In your next reply, mention {START[key]}."}]
    if key == outfit.KEY:
        return outfit.blocks(track, today, state)
    return [b for b in BLOCKS[key](track, today) if b]


def _health_blocks(track, today):
    unit, days, out = SETTINGS["health"]["weight_unit"], _days(today, 30), []
    table = track.get("days", {})
    get = lambda kind: [table.get(d.isoformat(), {}).get(kind) for d in days]
    workouts, lifts, hikes = track.get("workouts", []), track.get("lifts", {}), track.get("hikes", [])
    in30 = lambda found: [x for x in found if 0 <= (today - parse_day(x["date"])).days < 30]
    stats = []
    if workouts:
        stats.append([str(len([w for w in workouts if 0 <= (today - parse_day(w["date"])).days < 7])), "workouts in 7 days"])
    if hikes:
        stats.append([f"{round(sum(h['distance'] for h in in30(hikes)), 1)} {SETTINGS['health']['distance_unit']}", f"hiked in 30 days ({len(in30(hikes))} hikes)"])
    for kind, (label, *_) in MEASURES.items():
        seen = _recent(track, kind, today, KEEP)
        if seen:
            stats.append([f"{seen[-1][1]:,}" + {"weight": f" {unit}", "sleep": " h", "energy": " of 5"}.get(kind, ""), f"{label.lower()}, {_label(seen[-1][0])}"])
    out.append({"type": "stats", "items": stats})
    if workouts:
        goal, done = SETTINGS["health"]["workouts_goal"], len([w for w in workouts if 0 <= (today - parse_day(w["date"])).days < 7])
        out.append({"type": "ring", "title": "This week's workouts", "share": done / goal, "big": f"{done}/{goal}", "small": "WORKOUTS", "words": f"{done} of {goal} workouts in 7 days",
                    "note": "Rest days count too. Change the goal in trackers.toml."})
        weeks = [today - timedelta(days=7 * n + 6) for n in range(7, -1, -1)]
        out.append({"type": "bars", "title": "Workouts each week", "unit": " workouts", "days": [f"Week of {_label(w)}" for w in weeks],
                    "series": [{"name": "Workouts", "values": [sum(w <= parse_day(x["date"]) < w + timedelta(days=7) for x in workouts) for w in weeks]}]})
        minutes = {}
        for w in in30(workouts):
            minutes[w["activity"]] = minutes.get(w["activity"], 0) + (w["minutes"] or 0)
        if any(minutes.values()):
            out.append({"type": "split", "title": "Minutes by kind, last 30 days", "rows": [["", [[a.capitalize(), m] for a, m in sorted(minutes.items(), key=lambda x: -x[1]) if m]]]})
    long = _days(today, 90)
    for name, log in sorted(lifts.items(), key=lambda x: -len(x[1]))[:3]:
        best = {}
        for x in log:
            best[x["date"]] = max(best.get(x["date"], 0), x["weight"])
        if len(best) > 1:
            out.append({"type": "line", "title": f"{name.capitalize()}, heaviest each session", "unit": " " + unit, "days": [_label(d) for d in long], "series": [{"name": name, "values": [best.get(d.isoformat()) for d in long]}]})
    if hikes:
        out.append({"type": "diary", "title": "Hikes", "days": [[_label(parse_day(h["date"])), [", ".join(p for p in (f"{h['distance']} {SETTINGS['health']['distance_unit']}" if h["distance"] else "",
                     f"{h['climb']:,} up" if h["climb"] else "", f"{h['minutes']} min" if h["minutes"] else "") if p) or "A hike"]] for h in sorted(hikes, key=lambda h: h["date"], reverse=True)[:8]]})
    for title, kinds, u in (("Sleep", ["sleep"], " h"), ("Energy", ["energy"], " of 5"), ("Steps", ["steps"], ""), ("Weight", ["weight"], " " + unit), ("Calories", ["calories_in", "calories_out"], "")):
        series = [{"name": {"calories_in": "In", "calories_out": "Out"}.get(k, title), "values": get(k)} for k in kinds if any(v is not None for v in get(k))]
        if series:
            out.append({"type": "bars" if title in ("Steps", "Sleep") else "line", "title": title, "unit": u, "days": [_label(d) for d in days], "series": series})
    walked = _recent(track, "steps", today, 7)
    if walked:
        goal, (day, n) = SETTINGS["health"]["steps_goal"], walked[-1]
        out.append({"type": "ring", "title": "Steps goal", "share": n / goal, "big": f"{min(999, round(n / goal * 100))}%", "small": "OF GOAL", "words": f"{n:,} of {goal:,} steps",
                    "note": f"On {_label(day)}. You reached it on {sum(v >= goal for _, v in walked)} of the {len(walked)} days you reported this week. Change the goal in trackers.toml."})
    return out


def _house_blocks(track, today):
    score, rooms = house(track, today)
    known = sum(s is not None for found in rooms.values() for _, s, _ in found)
    trash = [d for d in track.get("done", {}).get("trash", []) if 0 <= (today - parse_day(d)).days < 30]
    sheets = {c["room"]: last for found in rooms.values() for c, _, last in found if c["id"].endswith("-sheets")}
    stats = [[str(len(trash)), "trash trips in 30 days"]] + [[ago(last, today), f"sheets, {room}"] for room, last in sheets.items() if last]
    groups = []
    for room, found in rooms.items():
        scores = [s for _, s, _ in found if s is not None]
        groups.append({"name": room, "value": round(sum(scores) / len(scores)) if scores else None, "items": [
            {"name": c["name"], "value": s, "late": bool(last) and (today - last).days >= c["every"],
             "note": (f"last done {_label(last)}, " if last else "not reported yet, ") + (f"every {c['every']} days" if c["every"] > 1 else "every day")}
            for c, s, last in found]})
    return [{"type": "gauge", "title": "Cleanliness of the house", "value": score, "note": f"From {known} of {len(CHORES)} jobs. A job counts 100% when just done and 70% when it's due again."},
            {"type": "floor", "title": "Your floor plan", "note": "The deeper the colour, the cleaner the room.", "groups": groups}, {"type": "stats", "items": stats},
            {"type": "bars", "title": "Jobs done each day", "unit": " jobs", "days": [_label(d) for d in _days(today, 14)], "series": [{"name": "Jobs", "values": [sum(d.isoformat() in done for done in track.get("done", {}).values()) for d in _days(today, 14)]}]},
            {"type": "rooms", "title": "Room by room", "groups": groups}]


def _kitchen_blocks(track, today):
    past, soon, fresh = food(track, today)
    def item(i):
        day, name = parse_day(i["use_by"]), i["name"].capitalize() + (f", {i['amount']}" if i["amount"] else "")
        whole, left = max(1, (day - parse_day(i["added"])).days), (day - today).days
        return {"name": name, "note": f"{'about ' if i.get('guess') else ''}{_label(day)}", "value": max(0, min(100, round(left / whole * 100)))}
    wasted = [w for w in track.get("wasted", []) if (today - parse_day(w["date"])).days < 30]
    return [{"type": "stats", "items": [[str(len(past) + len(soon) + len(fresh)), "foods at home"], [str(len(past) + len(soon)), "to use up"], [str(len(track.get("list", []))), "to buy"], [str(len(wasted)), "thrown away in 30 days"]]},
            {"type": "split", "title": "Fridge at a glance", "rows": [["", [["Still fresh", len(fresh)], ["Use soon", len(soon)], ["Past its date", len(past)]]]]},
            {"type": "columns", "title": "The fridge", "note": "Each bar is how much of its shelf life is left. \"About\" means the date is a guess from how long that food usually keeps. Check it before you eat it.", "columns": [
                {"name": "Past its date", "tone": "bad", "items": [item(i) for i in past]},
                {"name": "Use soon", "tone": "soon", "items": [item(i) for i in soon]},
                {"name": "Still fresh", "tone": "good", "items": [item(i) for i in fresh]}]},
            {"type": "checks", "title": "Shopping list", "items": [i["name"].capitalize() + (f", {i['amount']}" if i["amount"] else "") for i in track.get("list", [])], "none": "Nothing to buy."}]


def _pet_blocks(track, today):
    days, walks = _days(today, 14), track.get("walks", [])
    on = lambda d: [w for w in walks if w["date"] == d.isoformat()]
    timed = any(w["minutes"] for d in days for w in on(d))
    week = [w for d in days[-7:] for w in on(d)]
    skills = sorted(track.get("skills", {}).items(), key=lambda s: -s[1]["level"])
    log = sorted(({"skill": n, **x} for n, s in skills for x in s["log"]), key=lambda x: x["date"], reverse=True)
    diary = {}
    for x in log[:60]:
        detail = ", ".join(p for p in (f"{x['minutes']} min" if x["minutes"] else "", {"good": "went well", "hard": "hard today", "okay": "okay"}.get(x["result"], "")) if p)
        diary.setdefault(_label(parse_day(x["date"])), []).append(f"{x['skill'].capitalize()}, {x['level']}%" + (f" ({detail})" if detail else "") + (f": {x['note']}" if x["note"] else ""))
    return [{"type": "stats", "items": [[str(len(week)), "walks in 7 days"], [str(sum(w["minutes"] for w in week)), "minutes in 7 days"], [str(len({x["date"] for x in log if (today - parse_day(x["date"])).days < 7})), "training days in 7 days"]]},
            walks and {"type": "bars", "title": f"{PET}'s walks, {'minutes' if timed else 'number'} each day", "unit": " min" if timed else "", "days": [_label(d) for d in days],
                       "series": [{"name": "Walks", "values": [sum(w["minutes"] for w in on(d)) if timed else len(on(d)) for d in days]}], "notes": [f"{len(on(d))} walk{'s' * (len(on(d)) != 1)}" for d in days]},
            skills and {"type": "meters", "title": f"{PET}'s training", "note": "Each day of practice adds 4%, 6% if it went well, 2% if it was hard. Give a number in your reply to set it yourself.",
                        "items": [{"name": n.capitalize(), "value": s["level"], "trail": [x["level"] for x in s["log"]][-30:], "note": f"practised on {len({x['date'] for x in s['log']})} day{'s' * (len({x['date'] for x in s['log']}) != 1)}, last {_label(parse_day(s['log'][-1]['date']))}"} for n, s in skills]},
            diary and {"type": "diary", "title": "Training diary", "days": [[d, found] for d, found in list(diary.items())[:14]]},
            *_outing_blocks(track, today)]


def _outing_blocks(track, today):
    outings = track.get("outings", [])
    if not outings:
        return []
    weeks = [today - timedelta(days=7 * n + 6) for n in range(7, -1, -1)]
    count = lambda w, mood: sum(w <= parse_day(o["date"]) < w + timedelta(days=7) and o["mood"] == mood for o in outings)
    month = [o for o in outings if (today - parse_day(o["date"])).days < 30]
    return [{"type": "split", "title": f"{PET}'s confidence on outings",
             "rows": [["Last 30 days", [["Calm", sum(o["mood"] == "calm" for o in month)], ["Unsure", sum(o["mood"] == "unsure" for o in month)], ["Stressed", sum(o["mood"] == "stressed" for o in month)]]],
                      *[[f"Week of {_label(w)}", [["Calm", count(w, "calm")], ["Unsure", count(w, "unsure")], ["Stressed", count(w, "stressed")]]] for w in weeks[-4:]]]},
            {"type": "diary", "title": "Outings", "days": [[_label(parse_day(o["date"])), [o["place"] + (f", {o['mood']}" if o["mood"] else "") + (f". What helped: {o['note']}" if o["note"] else "")]]
                                                          for o in sorted(outings, key=lambda o: o["date"], reverse=True)[:10]]}]


def _love_trail(person, today):
    first = max(parse_day(person["set"]["date"]), today - timedelta(days=30))
    return [love(person, first + timedelta(days=n)) for n in range((today - first).days + 1)]


def _people_blocks(track, today):
    late = {name for _, name in drifting(track, today)}
    people = [{"name": n, "relation": p["relation"], "every": p["every"], "love": love(p, today), "late": n in late,
               "last": last_contact(p).isoformat() if p["log"] else ""} for n, p in track.get("people", {}).items()]
    if not people:
        return []
    return [{"type": "orbit", "title": "Your circle", "people": people},
            {"type": "meters", "title": "Love level", "hearts": True, "note": "Goes up 15% for each day you're in touch and slips a little every day you're not. It only measures keeping in touch, not how anyone feels.",
             "items": [{"name": p["name"] + (f", {p['relation']}" if p["relation"] else ""), "value": p["love"], "late": p["late"], "trail": _love_trail(track["people"][p["name"]], today),
                        "note": (f"last talked {_label(parse_day(p['last']))}, " if p["last"] else "no contact reported yet, ") + f"every {p['every']} days"}
                       for p in sorted(people, key=lambda p: -p["love"])]}]


def _marriage_blocks(track, today):
    log = track.get("log", [])
    if not log:
        return []
    within = lambda n: [x for x in log if 0 <= (today - parse_day(x["date"])).days < n]
    together = [x for x in log if x["kind"] == "together"]
    since = (today - parse_day(together[-1]["date"])).days if together else None
    stats = [[str(len({x["date"] for x in within(7)})), "days of care in 7"], [str(sum(x["kind"] == "together" for x in within(30))), "times together in 30 days"],
             [str(sum(x["kind"] == "talk" for x in within(30))), "real talks in 30 days"]] + ([[ago(parse_day(together[-1]["date"]), today), "last time together"]] if together else [])
    level = care(track, today)
    weeks = [today - timedelta(days=7 * n + 6) for n in range(7, -1, -1)]
    month = within(30)
    return [{"type": "stats", "items": stats},
            {"type": "meters", "title": f"Care for your marriage", "hearts": True,
             "note": "Goes up 12% on each day you did something for your marriage and slips 4% on each day you didn't. It counts what you reported doing. It doesn't measure how good a wife you are, or how either of you feels.",
             "items": [{"name": f"You and {PARTNER}", "value": level, "late": (quiet_days(track, today) or 0) >= 4, "trail": [x for x in _care_trail(track, today) if x is not None],
                        "note": f"last: {log[-1]['what']}, {_label(parse_day(log[-1]['date']))}"}]},
            {"type": "split", "title": "Kinds of care, last 30 days", "rows": [["", [[CARE[w], n] for w in CARE if (n := sum(x["way"] == w for x in month))]]]} if month else None,
            {"type": "bars", "title": "Days you showed care, each week", "unit": " days", "days": [f"Week of {_label(w)}" for w in weeks],
             "series": [{"name": "Days", "values": [len({x["date"] for x in log if w <= parse_day(x["date"]) < w + timedelta(days=7)}) for w in weeks]}]},
            {"type": "diary", "title": "Remember these", "days": [[_label(parse_day(x["date"])), [f"{CARE[x['way']]}: {x['what']}"]] for x in sorted(log, key=lambda x: x["date"], reverse=True)[:12]]}]


def _growth_blocks(track, today):
    books, practice, out = track.get("books", {}), track.get("practice", []), []
    done = sorted(((b["finished"], t) for t, b in books.items() if b["finished"]), reverse=True)
    month = [p for p in practice if (today - parse_day(p["date"])).days < 30]
    out.append({"type": "stats", "items": [[str(sum(d[:4] == str(today.year) for d, _ in done)), f"books finished in {today.year}"], [str(len(books) - len(done)), "reading now"],
                                           [str(sum(p["minutes"] or 0 for p in month)), "craft and study minutes in 30 days"], [str(len(track.get("reflections", []))), "reflections kept"]]})
    if books:
        out.append({"type": "columns", "title": "Your bookshelf", "note": "", "columns": [
            {"name": "Reading now", "tone": "soon", "items": [{"name": t, "note": f"since {_label(parse_day(b['started']))}" + (f", {sum(x['pages'] for x in b['log'])} pages so far" if any(x["pages"] for x in b["log"]) else "")}
                                                              for t, b in books.items() if not b["finished"]]},
            {"name": "Finished", "tone": "good", "items": [{"name": t, "note": _label(parse_day(d))} for d, t in done[:24]]}]})
    if practice:
        days = _days(today, 30)
        out.append({"type": "bars", "title": "Making and learning, minutes each day", "unit": " min", "days": [_label(d) for d in days],
                    "series": [{"name": "Minutes", "values": [sum(p["minutes"] or 0 for p in practice if p["date"] == d.isoformat()) for d in days]}]})
        crafts = {}
        for p in month:
            crafts[p["craft"]] = crafts.get(p["craft"], 0) + 1
        out.append({"type": "ranked", "title": "Your crafts, last 30 days", "unit": " sessions", "items": [[c.capitalize(), n] for c, n in sorted(crafts.items(), key=lambda x: -x[1])]})
    thoughts = sorted(track.get("reflections", []), key=lambda r: r["date"], reverse=True)[:6]
    if thoughts:
        out.append({"type": "diary", "title": "Your reflections", "days": [[_label(parse_day(r["date"])), [r["text"]]] for r in thoughts]})
    return out


def _money_blocks(track, today):
    saved, goal = track.get("savings", []), me.P["money"]["savings_goal"]
    if not saved:
        return []
    now, out = saved[-1]["amount"], []
    if goal:
        out.append({"type": "ring", "title": "Savings goal", "share": now / goal, "big": f"{min(100, round(now / goal * 100))}%", "small": "OF GOAL",
                    "words": f"${now:,} of ${goal:,}", "note": f"As of {_label(parse_day(saved[-1]['date']))}. Change the goal in profile.toml."})
    days = _days(today, 180)
    known = {x["date"]: x["amount"] for x in saved}
    if len(known) > 1:
        out.append({"type": "line", "title": "Savings over six months", "unit": "", "days": [_label(d) for d in days], "series": [{"name": "Savings", "values": [known.get(d.isoformat()) for d in days]}]})
    return out


BLOCKS = {"health": _health_blocks, "housekeeping": _house_blocks, "kitchen": _kitchen_blocks, "pets": _pet_blocks, "relationships": _people_blocks, "marriage": _marriage_blocks,
          "growth": _growth_blocks, "money": _money_blocks}
