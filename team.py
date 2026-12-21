"""The managers: who they are, their own task files, and splitting your replies between them."""
import re
import tomllib
from datetime import datetime

import tasks


class Manager:
    def __init__(self, info, folder):
        self.key, self.name, self.prefix = info["key"], info["name"], info["prefix"]
        self.covers, self.persona, self.per_day = info["covers"], info["persona"], info.get("per_day", 4)
        self.book = tasks.TaskFile(folder / f"{self.key}.json")
        self.state["prefix"] = self.prefix

    @property
    def state(self):
        return self.book.state

    def pick(self, day):
        return tasks.pick(self.state["tasks"], day, self.per_day)


class Team:
    """The main manager's own file (emails, replies and who they went to), plus every manager under him."""

    def __init__(self, data, settings):
        folder = data / "managers"
        folder.mkdir(parents=True, exist_ok=True)
        listed = tomllib.loads(settings.read_text(encoding="utf-8"))["manager"]
        for field in ("key", "prefix", "name"):
            if len({m[field].lower() for m in listed}) != len(listed):
                raise ValueError(f"managers.toml: two managers have the same {field}")
        for m in listed:
            if not re.fullmatch(r"[a-z]+", m["key"]) or not re.fullmatch(r"[A-Z]{1,3}", m["prefix"]) or m["key"] == "all":
                raise ValueError("managers.toml: key must be small letters and prefix 1 to 3 capital letters")
        self.office = tasks.TaskFile(data / "office.json")
        self.managers = [Manager(m, folder) for m in listed]

    def __getitem__(self, key):
        return next(m for m in self.managers if m.key == key)

    def save(self):
        for m in self.managers:
            if m.book.path.exists() or m.state["tasks"] or m.state["notices"] or m.state["handled_replies"]:
                m.book.save()
        self.office.save()

    def roll_repeats(self, day):
        for m in self.managers:
            tasks.roll_repeats(m.state, day)

    def everything(self):
        """All managers' records as one, for the main manager's view. Ids are unique, so nothing clashes."""
        days = {}
        for m in self.managers:
            for day, entry in m.state["days"].items():
                whole = days.setdefault(day, {"planned": [], "finished": [], "worked": [], "postponed": [], "replied": False})
                for kind in ("planned", "finished", "worked", "postponed"):
                    whole[kind] += entry[kind]
                whole["replied"] |= entry["replied"]
        for day, entry in self.office.state["days"].items():  # an update with no task news in it is still an update
            if entry["replied"] and day in days:
                days[day]["replied"] = True
            elif entry["replied"]:
                days[day] = {"planned": [], "finished": [], "worked": [], "postponed": [], "replied": True}
        return {"tasks": [t for m in self.managers for t in m.state["tasks"]], "days": days}


# --- splitting a reply ---

def pieces(text, managers):
    """Cuts a reply into sentences. Returns [(sentence, manager key or None)].

    "Kitchen:" starts a section for that manager. Any other heading, like "Finished:", is kept in front of each
    sentence under it, so that "report" is still understood as "Finished: report".
    """
    names = {n.lower(): m.key for m in managers for n in (m.name, m.key)}
    found, owner, heading = [], None, ""
    # "Kitchen: dinner's planned. Pets: vet is booked" has two headings on one line.
    either = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    text = re.sub(rf"(?i)(?<=[.!?;,])\s+(?=(?:{either})(?: manager)?\s*:)", "\n", text)
    for line in text.splitlines():
        line = line.strip().lstrip("-*\u2022 ").strip()
        if not line:
            continue
        m = re.match(r"([A-Za-z ]{2,30}?)(?: manager)?\s*:\s*(.*)$", line)
        if m and m[1].strip().lower() in names:
            owner, heading, line = names[m[1].strip().lower()], "", m[2]
        elif m and not m[2]:
            heading, line = m[1].strip() + ": ", ""
        for part in re.split(r"(?<=[.!?;])\s+", line):
            if re.search(r"\w", part):
                found.append((heading + part.strip(), owner))
    return found


def owners_by_id(sentence, managers):
    """Managers whose task ids are named in the sentence."""
    said = {x.upper() for x in re.findall(r"\b[A-Za-z]{1,3}\d+\b", sentence)}
    return [m.key for m in managers if said & {t["id"] for t in m.state["tasks"]}]


JOINING = {"and", "also", "then", "plus", "but", "i"}


def divide(sentence, wanted):
    """Gives each manager only his own words of a shared sentence, as {key: words}.

    The whole sentence goes to everyone unless the parts are copied exactly, don't overlap, and leave out nothing
    but joining words. So a "haven't" at the front, or a date at the end, can't get lost.
    """
    whole, used = {key: sentence for key in wanted}, set()
    if len(wanted) < 2:
        return whole
    spans = [(m.start(), m.end(), m[0].lower()) for m in re.finditer(r"[\w'\u2019]+", sentence)]
    said, parts = [w for _, _, w in spans], {}
    for key, words in wanted.items():
        part = re.findall(r"[\w'\u2019]+", words.lower())
        at = next((i for i in range(len(said) - len(part) + 1) if said[i:i + len(part)] == part), None)
        if len(part) < 3 or at is None or used & set(range(at, at + len(part))):
            return whole
        used |= set(range(at, at + len(part)))
        parts[key] = sentence[spans[at][0]:spans[at + len(part) - 1][1]]
    left = {w for i, w in enumerate(said) if i not in used}
    first = min(used)
    if 0 < first <= 4 and not left <= JOINING:  # "Remind me to ..." belongs in front of every part
        opening = sentence[:spans[first][0]]
        parts = {k: p if sentence.startswith(p) else opening + p for k, p in parts.items()}
        left = {w for i, w in enumerate(said) if i not in used and i > first}
    return parts if left <= JOINING else whole


def share_out(text, team, brain, written_to=None):
    """Decides who gets which sentences. Returns {"parts": {key: text}, "aside": [...], "unsure": [...]}, or None.

    The model only picks names for numbered sentences. The words passed on are always exactly yours.
    """
    cut = pieces(text, team.managers)
    chosen = {n: dict.fromkeys([owner] if owner else owners_by_id(sentence, team.managers), "") for n, (sentence, owner) in enumerate(cut, 1)}
    open_ones = [n for n in chosen if not chosen[n]]
    aside, unsure = [], []
    if open_ones:
        answer = brain.route([s for s, _ in cut], open_ones, team.managers, written_to)
        if answer is None:
            return None
        keys = {m.key for m in team.managers}
        for n in open_ones:
            named = answer.get(n, {})
            chosen[n] = {k: words for k, words in named.items() if k in keys}
            if not chosen[n]:
                if "none" in named:
                    aside.append(cut[n - 1][0])
                elif written_to:
                    chosen[n] = {written_to: ""}
                else:
                    unsure.append(cut[n - 1][0])
    parts, others = {}, {}
    for n, (sentence, _) in enumerate(cut, 1):
        given = divide(sentence, chosen[n])
        for key, words in given.items():
            parts.setdefault(key, []).append(words)
            others.setdefault(key, set()).update(k for k in given if k != key and given[k] == words)
    return {"parts": {k: "\n".join(v) for k, v in parts.items()}, "others": {k: sorted(v) for k, v in others.items()}, "aside": aside, "unsure": unsure,
            "whole": text, "shared": datetime.now().isoformat()}
