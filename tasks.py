"""The task file: loading, saving, checking changes and ranking. No AI in here."""
import calendar
import hashlib
import json
import os
import re
import shutil
from datetime import date, datetime, timedelta

PRIORITIES = ("high", "medium", "low")
STATUSES = ("todo", "in progress", "blocked", "done", "dropped")
CLOSED = ("done", "dropped")
KEEP_BACKUPS = 30


def empty():
    return {"next_id": 1, "tasks": [], "emails": [], "handled_replies": [], "attempts": {},
            "recorded": [], "notices": [], "last_morning": "", "last_night": "", "days": {}, "voice": {},
            "prefix": "T", "done_log": [], "routes": {}, "track": {}, "activity": []}


KEEP_ACTIVITY = 400


def note(state, kind, text, source=""):
    """Adds one line to the activity log shown on the board's Activity page, with the time it happened."""
    state.setdefault("activity", []).append({"at": datetime.now().isoformat(timespec="seconds"), "kind": kind, "text": _line(text, 300), "source": source})
    del state["activity"][:-KEEP_ACTIVITY]


def kind_of(line):
    """What a recorded line says happened to a task: added, done or changed."""
    return "added" if ": added (" in line else "done" if re.search(r": (?:done|already marked done)\b", line) else "changed"


class TaskFile:
    """One manager's file. Everything in it is saved in one step, so a reply can't be half applied."""

    def __init__(self, path):
        self.path = path
        self.state = empty()
        if path.exists():
            self.state |= json.loads(path.read_text(encoding="utf-8"))

    def save(self):
        text = json.dumps(self.state, indent=2, ensure_ascii=False)
        if self.path.exists():
            if self.path.read_text(encoding="utf-8") == text:
                return
            folder = self.path.parent / "backups"
            folder.mkdir(exist_ok=True)
            shutil.copy2(self.path, folder / f"{self.path.stem}-{datetime.now():%Y-%m-%d-%H%M%S-%f}.json")
            for old in sorted(folder.glob(f"{self.path.stem}-*.json"))[:-KEEP_BACKUPS]:
                old.unlink()
        temp = self.path.with_suffix(".tmp")
        with open(temp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, self.path)


# --- ranking ---

def is_open(task):
    return task["status"] not in CLOSED


def parse_day(text):
    try:
        return date.fromisoformat(text) if text else None
    except (ValueError, TypeError):
        return None


def number(task_id):
    return int(re.sub(r"\D", "", task_id))


def rank(task, today):
    due = parse_day(task["due"])
    days = (due - today).days if due else 9999
    urgency = 0 if days < 0 else 1 if days == 0 else 2 if days <= 3 else 3
    return (urgency, PRIORITIES.index(task["priority"]), task["status"] != "in progress", days,
            task["created"], number(task["id"]))


def ranked(tasks, today):
    return sorted((t for t in tasks if is_open(t) and t["status"] != "blocked"), key=lambda t: rank(t, today))


def pick(tasks, today, limit):
    """Returns (tasks for the day, other open tasks, blocked tasks). Due tasks are never left out."""
    order = ranked(tasks, today)
    must = [t for t in order if t["due"] and parse_day(t["due"]) <= today]
    # A repeating task waits for its day. It never fills a gap.
    spare = [t for t in order if t not in must and not t.get("repeat")]
    chosen = must + spare[:max(0, limit - len(must))]
    blocked = sorted((t for t in tasks if t["status"] == "blocked"), key=lambda t: rank(t, today))
    return chosen, [t for t in order if t not in chosen], blocked


def fingerprint(task):
    """Changes whenever a briefing for this task would be out of date."""
    keys = ("title", "details", "project") if task.get("repeat") else (
        "title", "details", "project", "status", "due", "progress", "notes")
    parts = [task[k] for k in keys]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()[:16]


# --- repeating tasks ---

def clean_repeat(text):
    """Returns a known pattern, "" for none, or None if it isn't understood."""
    text = re.sub(r"\s+", " ", str(text or "")).strip().lower()
    text = {"every day": "daily", "every week": "weekly", "every month": "monthly", "every year": "yearly",
            "every weekday": "weekdays", "every 1 days": "daily", "every 7 days": "weekly"}.get(text, text)
    if text in ("", "none"):
        return ""
    m = re.fullmatch(r"every (\d{1,3}) (day|week|month)s?", text)
    if m and int(m[1]):
        n = int(m[1])
        return f"every {n} months" if m[2] == "month" else f"every {n * (7 if m[2] == 'week' else 1)} days"
    return text if text in ("daily", "weekdays", "weekly", "monthly", "yearly") else None


def next_date(task, day):
    """The date after `day` in this task's pattern. Monthly tasks keep their own day, so the 31st comes back after February."""
    repeat = task["repeat"]
    if repeat == "weekdays":
        day += timedelta(days=1)
        while day.weekday() > 4:
            day += timedelta(days=1)
        return day
    m = re.fullmatch(r"every (\d+) (days|months)", repeat)
    months = {"monthly": 1, "yearly": 12}.get(repeat) or (int(m[1]) if m and m[2] == "months" else 0)
    if months:
        year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
        wanted = (parse_day(task.get("anchor")) or day).day
        return date(year, month + 1, min(wanted, calendar.monthrange(year, month + 1)[1]))
    return day + timedelta(days={"daily": 1, "weekly": 7}.get(repeat) or int(m[1]))


def finish_repeat(state, task, day):
    """Records one round as done and moves the task to its next date. Returns False if that round was already recorded."""
    if task.get("last_done") == day.isoformat():
        return False
    due = parse_day(task["due"]) or day
    after = next_date(task, due)
    if due > day and not task["missed"] and (due - day) * 2 < after - due:
        due = after  # Sunday's round done on Friday counts as Sunday's. A daily task still comes back tomorrow.
    while due <= day:
        due = next_date(task, due)
    task.update(due=due.isoformat(), status="todo", progress=0, missed=0, last_done=day.isoformat(), completed="")
    first = (day - timedelta(days=60)).isoformat()
    state["done_log"] = [x for x in state["done_log"] if x["date"] >= first] + [
        {"id": task["id"], "title": task["title"], "date": day.isoformat()}]
    return True


def roll_repeats(state, today):
    """Moves repeating tasks whose next round has come, and counts the rounds nobody reported."""
    for task in state["tasks"]:
        if task.get("repeat") and is_open(task) and task["status"] != "blocked" and parse_day(task["due"]):
            due = parse_day(task["due"])
            while next_date(task, due) <= today:
                due = next_date(task, due)
                task["missed"] += 1
            task["due"] = due.isoformat()


# --- applying proposed changes ---

def _line(value, limit):
    text = "".join(c if c.isprintable() else " " for c in str(value or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "\u2026"


def _words(text):
    return re.sub(r"[^\w]+", " ", text.lower()).strip()


# Leaving one of these out of a quote would change its meaning. "t" is what's left of "isn't".
_TURNS = {"not", "no", "never", "t", "cannot", "cant", "dont", "didnt", "isnt", "wasnt", "nothing", "none", "without",
          "except", "but", "if", "almost", "nearly", "half", "until", "unless"}


def _said(quote, reply):
    """True if the quoted words really are in the reply, in order. Stops invented changes.

    Up to 6 words may be left out, so "done with slides and the guide" can be quoted as "done with the guide".
    """
    quote, reply = _words(quote).split(), _words(reply).split()
    if not quote:
        return False
    for start in (i for i, word in enumerate(reply) if word == quote[0]):
        at, left_out = start, []
        for word in quote:
            while at < len(reply) and reply[at] != word:
                left_out.append(reply[at])
                at += 1
            at += 1
        if at <= len(reply) and len(left_out) <= 6 and not _TURNS & set(left_out):
            return True
    return False


class Rejected(Exception):
    pass


def _fields(change, when):
    """Checks every value the model supplied. Returns only those it actually set."""
    found = {}
    for key, limit in (("title", 140), ("details", 1500), ("project", 60)):
        if _line(change.get(key), limit):
            found[key] = _line(change[key], limit)
    for key, allowed in (("priority", PRIORITIES), ("status", STATUSES)):
        value = _line(change.get(key), 20).lower()
        if value:
            if value not in allowed:
                raise Rejected(f"unknown {key}")
            found[key] = value
    due = _line(change.get("due"), 20).lower()
    if due == "none":
        found["due"] = ""
    elif due:
        day = parse_day(due)
        if not day or not when - timedelta(days=366) <= day <= when + timedelta(days=1100):
            raise Rejected("the date wasn't clear")
        found["due"] = day.isoformat()
    if _line(change.get("repeat"), 30):
        repeat = clean_repeat(change["repeat"])
        if repeat is None:
            raise Rejected("I can't repeat it that way. Try daily, weekdays, weekly, monthly, yearly or every few days")
        found["repeat"] = repeat
    progress = change.get("progress", -1)
    if isinstance(progress, bool) or not isinstance(progress, (int, float)) or progress > 100:
        raise Rejected("the progress wasn't clear")
    if progress >= 0:
        found["progress"] = int(progress)
    return found


_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _weekday_start(quote, reply, when):
    """The first date for "every Sunday", if exactly one weekday is named that way in the sentence. Otherwise None."""
    sentences = [s for s in re.split(r"(?<=[.!?;])\s+|\n", reply) if _said(quote, s)] or [quote]
    for text in (quote, sentences[0]):
        days = set(re.findall(rf"\b(?:every|each|on)\s+(?:other\s+)?({'|'.join(_WEEKDAYS)})s?\b", text.lower()))
        if len(days) == 1:
            return when + timedelta(days=(_WEEKDAYS.index(days.pop()) - when.weekday() - 1) % 7 + 1)
    return None


def _describe(task, changed):
    parts = []
    if "status" in changed:
        parts.append(task["status"])
    if "progress" in changed and task["status"] != "done":
        parts.append(f"{task['progress']}%")
    if "due" in changed:
        parts.append(f"due {task['due']}" if task["due"] else "no due date")
    if "priority" in changed:
        parts.append(f"{task['priority']} priority")
    if "title" in changed:
        parts.append("renamed")
    if "details" in changed:
        parts.append("details updated")
    if "repeat" in changed:
        parts.append(f"repeats {task['repeat']}" if task["repeat"] else "no longer repeats")
    if "project" in changed:
        parts.append(f"project {task['project']}")
    return ", ".join(parts) or "note added"


def _apply_one(state, change, reply, when, log, day):
    action = change.get("action")
    quote = _line(change.get("quote"), 300)
    if action not in ("add", "update", "complete"):
        raise Rejected("unknown kind of change")
    if not _said(quote, reply):
        raise Rejected("it didn't match what you wrote")
    fields, today = _fields(change, when), when.isoformat()
    note = _line(change.get("note"), 400)
    if re.fullmatch(r"weekly|every \d+ days", fields.get("repeat", "")) and (start := _weekday_start(quote, reply, when)):
        if not fields.get("due") or parse_day(fields["due"]).weekday() != start.weekday():
            fields["due"] = start.isoformat()

    if action == "add":
        title = fields.get("title")
        if not title:
            raise Rejected("the task had no name")
        if any(is_open(t) and _words(t["title"]) == _words(title) for t in state["tasks"]):
            raise Rejected("it is already on your list")
        task = {"id": f"{state['prefix']}{state['next_id']}", "title": title, "details": "" if _words(fields.get("details", "")) == _words(quote) else fields.get("details", ""),
                "project": fields.get("project", ""), "priority": fields.get("priority", "medium"),
                "status": fields.get("status", "todo"), "due": fields.get("due", ""),
                "progress": fields.get("progress", 0), "notes": [], "briefing": None,
                "created": today, "completed": "", "repeat": fields.get("repeat", ""), "missed": 0,
                "last_done": "", "anchor": ""}
        if task["repeat"]:
            task["due"] = task["due"] or (day + timedelta(days=1)).isoformat()
            task["anchor"] = task["due"]
        state["next_id"] += 1
        state["tasks"].append(task)
        if task["status"] == "done":
            if task["repeat"]:
                finish_repeat(state, task, day)
            else:
                task.update(progress=100, completed=today)
            log("finished", task["id"])
        if note and (task["progress"] or task["status"] != "todo" or change.get("worked") is True):
            task["notes"].append({"date": today, "text": note})  # a task nobody has started has no news yet
        due = f", due {task['due']}" if task["due"] else ""
        repeats = f", repeats {task['repeat']}" if task["repeat"] else ""
        return f"{task['id']} {title}: added ({task['priority']} priority{due}{repeats})"

    wanted = _line(change.get("task_id"), 12).upper()
    task = next((t for t in state["tasks"] if t["id"] == wanted), None)
    if not task:
        raise Rejected("it wasn't clear which task you meant")
    if action == "complete":
        fields["status"] = "done"
    if fields.get("status") == "done" and task.get("repeat") and fields.get("repeat", "x"):
        del fields["status"]
        fields.pop("progress", None)
        if not finish_repeat(state, task, day):
            return f"{task['id']} {task['title']}: already marked done for that day"
        if note:
            task["notes"] = (task["notes"] + [{"date": today, "text": note}])[-20:]
        log("finished", task["id"])
        if "due" in fields and parse_day(fields["due"]) and parse_day(fields["due"]) > day:
            task["due"] = fields["due"]
        return f"{task['id']} {task['title']}: done, next due {task['due']}"
    was, old_progress, old_due = task["status"], task["progress"], task["due"]
    if fields.get("status", was) != "done":
        if was in CLOSED and "status" not in fields:
            fields["status"] = "in progress"
        if fields.get("progress", 0) > 0 and fields.get("status", was) == "todo":
            fields["status"] = "in progress"
    if fields.get("details") and task["details"]:  # add to a description, never replace it
        new = fields["details"]
        fields["details"] = task["details"] if _said(new, task["details"]) else _line(f"{task['details']} {new}", 1500)
    changed = {k for k, v in fields.items() if task.get(k, "") != v}
    if not changed and not note:
        return None
    task.update(fields)
    if task.get("repeat"):
        task["due"] = task["due"] or (day + timedelta(days=1)).isoformat()
        if "due" in changed or "repeat" in changed:
            task.update(anchor=task["due"], missed=0)
    if task["status"] == "done":
        task["progress"] = 100
        if was != "done":
            task["completed"] = today
    else:
        task["completed"] = ""
        if was == "done" and "progress" not in fields:
            task["progress"] = 50
    task["notes"].append({"date": today, "text": note or quote})
    if task["status"] == "done" and was != "done":
        log("finished", task["id"])
    elif change.get("worked") is True or (was not in CLOSED and task["progress"] > old_progress):
        log("worked", task["id"])
    if old_due and (not task["due"] or task["due"] > old_due):
        log("postponed", task["id"])
    return f"{task['id']} {task['title']}: {_describe(task, changed)}"


def apply_changes(state, changes, reply, when, log=lambda kind, task_id: None, day=None):
    """Applies proposals that pass every check. Returns (recorded lines, problem lines).

    log is told which tasks were finished, worked on or postponed. `day` is the day the work was done.
    """
    recorded, problems = [], []
    for change in changes:
        try:
            line = _apply_one(state, change, reply, when, log, day or when)
            if line:
                recorded.append(line)
        except Rejected as why:
            about = _line(change.get("quote") or change.get("title") or change.get("task_id"), 160)
            problems.append(f"Not recorded: \"{about}\" ({why}).")
    return recorded, problems
