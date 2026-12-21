"""Works out how the recent days went, from what was recorded. No AI in here, so he never scolds you for something made up.

state["days"] holds one entry per day: the tasks he gave you, and which of them you reported finishing,
working on or postponing.
"""
from datetime import date, timedelta

import tasks

KEEP_DAYS = 60
LOOK_BACK = 14
SILENT = 0.25          # what a day with no update counts for: better than "nothing done", because he can't know
PROUD, STEADY, FIRM = 0.65, 0.35, 0.15
SMALL = {"low": 2, "medium": 1, "high": 0}


def day_entry(state, day):
    days = state["days"]
    entry = days.setdefault(day.isoformat(), {"planned": [], "finished": [], "worked": [], "postponed": [], "replied": False})
    for old in sorted(days)[:-KEEP_DAYS]:
        del days[old]
    return entry


def note_change(state, day, kind, task_id):
    """kind is finished, worked or postponed."""
    entry = day_entry(state, day)
    if task_id not in entry[kind]:
        entry[kind].append(task_id)


def _score(entry, skip):
    """0 to 1: how much of the day's list moved. Finishing counts 1, working on it counts a half."""
    planned = [i for i in entry["planned"] if i not in skip or i in entry["finished"]]
    if not planned:
        return None
    if not entry["replied"]:
        return SILENT
    worked = set(entry["worked"]) - set(entry["finished"])
    return min(1, (len(entry["finished"]) + len(worked) / 2) / len(planned))


def _plural(n, word):
    return f"{n} {word}{'s' * (n != 1)}"


def review(state, today):
    """Looks at the days before `today`. Returns the mood, what went well and what he noticed."""
    by_id = {t["id"]: t for t in state["tasks"]}
    skip = {i for i, t in by_id.items() if t["status"] in ("blocked", "dropped")}
    first = (today - timedelta(days=LOOK_BACK)).isoformat()
    days = [(d, e) for d, e in sorted(state["days"].items(), reverse=True) if first <= d < today.isoformat()]
    planned_days = [(d, e) for d, e in days if e["planned"]]
    title = lambda i: by_id[i]["title"]

    scores = [s for s in (_score(e, skip) for _, e in planned_days[:5]) if s is not None]
    recent = planned_days and (today - date.fromisoformat(planned_days[0][0])).days <= 3
    if not scores or not recent:
        mood = "fresh"
    else:
        level = scores[0] if len(scores) == 1 else 0.6 * scores[0] + 0.4 * sum(scores[1:]) / len(scores[1:])
        if scores[0] >= 0.9:  # a great day earns praise at once, whatever came before
            level = 1
        mood = "proud" if level >= PROUD else "steady" if level >= STEADY else "stuck" if level >= FIRM else "reset"

    went_well, noticed = [], []
    last = planned_days[0][1] if recent else None
    if last:
        finished = [title(i) for i in last["finished"] if i in by_id]
        worked = [title(i) for i in last["worked"] if i in by_id and i not in last["finished"]]
        if finished:
            went_well.append("Finished: " + ", ".join(finished) + ".")
        if worked:
            went_well.append("Moved forward: " + ", ".join(worked) + ".")
    run = 0
    for _, entry in planned_days:
        if not entry["finished"]:
            break
        run += 1
    if run >= 2 and recent:
        went_well.append(f"You've finished something {run} days running.")

    # The habits, worst first.
    active = [t for t in state["tasks"] if tasks.is_open(t) and t["id"] not in skip]
    for task in sorted(active, key=lambda t: t["due"] or "9999"):
        due = tasks.parse_day(task["due"])
        if due and due < today:
            noticed.append((100 + (today - due).days, f"\"{task['title']}\" is {_plural((today - due).days, 'day')} past its date. Still worth doing, or time for a new date?"))
    for task in active:
        still = 0
        for _, entry in planned_days:
            if task["id"] not in entry["planned"] or task["id"] in entry["finished"] + entry["worked"]:
                break
            still += 1
        if still >= 2 and not task.get("repeat"):
            noticed.append((50 + still, f"\"{task['title']}\" has waited {still} days with no progress. Want to make it smaller, move it, or let it go?"))
        if task.get("missed", 0) >= 2:
            noticed.append((48 + min(task["missed"], 20), f"I haven't heard that \"{task['title']}\" was done the last {task['missed']} times. Is it still the right routine?"))
        moved = sum(task["id"] in e["postponed"] for _, e in days)
        if moved >= 2:
            noticed.append((40 + moved, f"The date for \"{task['title']}\" has moved {moved} times in two weeks. Perhaps the task, not the date, needs rethinking."))
    silent = 0
    for _, entry in planned_days:
        if entry["replied"]:
            break
        silent += 1
    if silent and recent:
        noticed.append((45 + 10 * (silent > 1), "I had no update from you last time, so this is going on what I know." if silent == 1
                        else f"No update for {silent} days. Whenever you're ready, one line is enough."))
    if last and last["replied"]:
        waiting = [i for i in last["planned"] if i in by_id and i not in skip and by_id[i]["priority"] == "high"
                   and i not in last["finished"] + last["worked"]]
        easier = [i for i in last["finished"] if i in by_id and SMALL[by_id[i]["priority"]] > 0]
        if waiting and easier:
            noticed.append((60, f"You finished {_plural(len(easier), 'easier task')} while \"{title(waiting[0])}\", "
                                "which is high priority, waited. Big tasks often need a smaller first step."))
    noticed = [text for _, text in sorted(noticed, key=lambda x: -x[0])]
    return {"mood": mood, "went_well": went_well, "noticed": noticed[:4]}


def tonight(state, day):
    """How today went, for the night email. Returns the version and the titles."""
    by_id = {t["id"]: t["title"] for t in state["tasks"]}
    entry = state["days"].get(day.isoformat())
    if not entry or not entry["replied"]:
        return {"mood": "quiet", "finished": [], "worked": []}
    finished = [by_id[i] for i in entry["finished"] if i in by_id]
    worked = [by_id[i] for i in entry["worked"] if i in by_id and i not in entry["finished"]]
    return {"mood": "glowing" if finished else "gentle", "finished": finished, "worked": worked}
