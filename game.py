"""Turns what you've done into points, levels, streaks and badges. Fixed rules only, worked out from the records.

Points are never taken away, and a missed day a week doesn't break a streak. Health earns points for telling him
how it went, never for a weight or a calorie number, so there is nothing to win by eating less.
"""
from datetime import timedelta

import trackers
from tasks import parse_day

FINISH = {"high": 30, "medium": 20, "low": 10}
ROUTINE, ON_TIME, WORKED, SWEEP, UPDATE, TRACKED, TRACKED_MOST = 10, 10, 5, 15, 10, 5, 6
STEP, CHIEF_STEP = 50, 150   # how steep the levels are, for one manager and for the whole team
RANKS = {
    "": ("Seeker", "Wanderer", "Scholar", "Sage", "Sovereign"),
    "work": ("Apprentice", "Engineer", "Architect", "Principal", "Luminary"),
    "health": ("First steps", "Trail walker", "Hiker", "Mountaineer", "Summit"),
    "housekeeping": ("Hearth-keeper", "Homemaker", "Steward", "Warden of the hearth", "Keeper of the cottage"),
    "kitchen": ("Kitchen hand", "Home cook", "Hearth cook", "Feast maker", "Keeper of the table"),
    "pets": ("New friend", "Walk companion", "Trusted guide", "Pack leader", "Kindred spirit"),
    "relationships": ("Letter writer", "Good friend", "Confidante", "Heart keeper", "Keeper of the circle"),
    "marriage": ("Sweetheart", "Partner", "Companion", "Soulmate", "Keeper of the vow"),
    "money": ("Coin counter", "Budgeter", "Treasurer", "Steward of plenty", "Golden lotus"),
    "growth": ("Seeker", "Student", "Scholar", "Sage", "Enlightened"),
    "errands": ("Messenger", "Clerk", "Fixer", "Quartermaster", "Keeper of seals"),
    "outfit": ("Basics", "Well dressed", "Stylist", "Tastemaker", "Icon"),
}


def reward(task, today):
    """What finishing a task today would earn."""
    due = parse_day(task["due"])
    return (ROUTINE if task.get("repeat") else FINISH[task["priority"]]) + (ON_TIME if due and due >= today else 0)


def _tracked(key, track):
    """How many things were reported on each day, whatever the numbers were."""
    found = []
    if key == "health":
        found = [d for d, kinds in track.get("days", {}).items() for _ in kinds] + [w["date"] for w in track.get("workouts", [])] \
            + [x["date"] for log in track.get("lifts", {}).values() for x in log] + [h["date"] for h in track.get("hikes", [])]
    elif key == "housekeeping":
        found = [d for done in track.get("done", {}).values() for d in done]
    elif key == "kitchen":
        found = [i["added"] for i in track.get("stock", []) + track.get("list", [])]
    elif key == "pets":
        found = [w["date"] for w in track.get("walks", [])] + [x["date"] for s in track.get("skills", {}).values() for x in s["log"]] + [o["date"] for o in track.get("outings", [])]
    elif key == "relationships":
        found = [c["date"] for p in track.get("people", {}).values() for c in p["log"]]
    elif key == "marriage":
        found = [x["date"] for x in track.get("log", [])]
    elif key == "growth":
        found = [x["date"] for b in track.get("books", {}).values() for x in b["log"]] + [p["date"] for p in track.get("practice", [])] + [r["date"] for r in track.get("reflections", [])]
    elif key == "money":
        found = [x["date"] for x in track.get("savings", [])]
    elif key == "outfit":
        found = [*track.get("log", {}), *(c["added"] for c in track.get("clothes", {}).values())]
    return {d: found.count(d) for d in set(found)}


def _earned(manager):
    """{day: {"tasks", "more", "tracked", "done", "early", "late"}} from one manager's records."""
    state, days = manager.state, {}
    entry = lambda d: days.setdefault(d, {"tasks": 0, "more": 0, "tracked": 0, "done": 0, "early": 0, "late": 0})
    for t in state["tasks"]:
        if t["status"] == "done" and (done := parse_day(t["completed"])):
            e = entry(t["completed"])
            e["tasks"] += reward(t, done)
            e["done"] += 1
            due = parse_day(t["due"])
            e["early"] += bool(due and due > done)
            e["late"] += bool(due and (done - due).days >= 3)
    for x in state["done_log"]:
        e = entry(x["date"])
        e["tasks"] += ROUTINE
        e["done"] += 1
    for d, x in state["days"].items():
        worked = len(set(x["worked"]) - set(x["finished"])) * WORKED
        sweep = SWEEP if x["planned"] and set(x["planned"]) <= set(x["finished"]) else 0
        if worked or sweep:
            entry(d)["more"] += worked + sweep
    for d, n in _tracked(manager.key, state["track"]).items():
        entry(d)["tracked"] = min(n, TRACKED_MOST) * TRACKED
    return days


def bank(team, today):
    """Writes down the points for each day. A day's points can only grow, even after old records are cleared."""
    def keep(state, days):
        book = state.setdefault("xp", {})
        for d, new in days.items():
            if d <= today.isoformat():
                old = book.get(d, {})
                book[d] = {k: max(v, old.get(k, 0)) for k, v in new.items()}
    for m in team.managers:
        keep(m.state, _earned(m))
    blank = {"tasks": 0, "tracked": 0, "done": 0, "early": 0, "late": 0}
    keep(team.office.state, {d: blank | {"more": UPDATE} for d, x in team.office.state["days"].items() if x["replied"]})


def points(entry):
    return entry["tasks"] + entry["more"] + entry["tracked"]


def level(total, step=STEP):
    """(level, points into it, points it takes). Each level takes a bit more than the last."""
    n = 1
    while total >= step * n * (n + 1):
        n += 1
    start = step * n * (n - 1)
    return n, total - start, 2 * step * n


def rank(key, n):
    names = RANKS.get(key, RANKS[""])
    return names[sum(n >= least for least in (3, 5, 8, 12))]


def streak(days, today):
    """Days in a row with something to show. Today only counts once there is, and one gap in seven days is forgiven."""
    found, day, since = 0, today if today.isoformat() in days else today - timedelta(days=1), 7
    while True:
        if day.isoformat() in days:
            found, since = found + 1, since + 1
        elif since >= 6 and (day - timedelta(days=1)).isoformat() in days and found:
            since = 0
        else:
            return found
        day -= timedelta(days=1)


def _badges(team, total, best_day, run, week):
    books = [m.state.get("xp", {}) for m in team.managers]
    add = lambda k: sum(e[k] for b in books for e in b.values())
    track = {m.key: m.state["track"] for m in team.managers}
    updates = len(team.office.state.get("xp", {}))
    areas = sum(1 for v in week.values() if v)
    house_score, rooms = trackers.house(track.get("housekeeping", {}), total["today"])
    known = sum(s is not None for found in rooms.values() for _, s, _ in found)
    past, soon, fresh = trackers.food(track.get("kitchen", {}), total["today"])
    people = track.get("relationships", {}).get("people", {})
    close = sum(bool(p["log"]) for p in people.values()) if not trackers.drifting(track.get("relationships", {}), total["today"]) else 0
    skills = [s["level"] for s in track.get("pets", {}).get("skills", {}).values()]
    return [
        ("first", "\U0001F331", "First leaf", "Finish your first task", add("done"), 1),
        ("ten", "\U0001F33F", "Fern", "Finish 10 tasks", add("done"), 10),
        ("fifty", "\U0001F332", "Evergreen", "Finish 50 tasks", add("done"), 50),
        ("hundred", "\U0001F333", "Ancient oak", "Finish 100 tasks", add("done"), 100),
        ("three", "\u2728", "Firefly", "Keep a 3-day streak", run, 3),
        ("week", "\U0001F319", "Full moon", "Keep a 7-day streak", run, 7),
        ("month", "\U0001F98B", "Monarch", "Keep a 30-day streak", run, 30),
        ("updates", "\U0001F48C", "Faithful letters", "Send 10 evening updates", updates, 10),
        ("early", "\U0001F426", "Early bird", "Finish 5 tasks before their due date", add("early"), 5),
        ("comeback", "\U0001F343", "Second wind", "Finish something 3 or more days overdue", add("late"), 1),
        ("bigday", "\U0001F304", "Golden hour", "Earn 100 points in one day", best_day, 100),
        ("balance", "\U0001F344", "Fairy ring", "Score in 5 areas in one week", areas, 5),
        ("team", "\U0001F48E", "Moonstone", "Score with every manager in one week", areas, len(team.managers)),
        ("house", "\U0001F56F\uFE0F", "Candlelit cottage", "Get the house to 90%, with 12 jobs reported", min(house_score or 0, 90) if known >= 12 else 0, 90),
        ("fridge", "\U0001F33E", "Full larder", "Have 5 foods at home and none past its date", 0 if past else len(soon + fresh), 5),
        ("walks", "\U0001F43E", "Forest paths", f"Take {trackers.PET} on 10 walks", len(track.get("pets", {}).get("walks", [])), 10),
        ("pupil", "\U0001F3BE", "Star pupil", f"Get one of {trackers.PET}'s skills to 80%", max(skills, default=0), 80),
        ("circle", "\U0001F49E", "Close circle", "Be up to date with 3 people and leave nobody drifting", close, 3),
        ("wardrobe", "\U0001F9E5", "Well stocked", "Get 25 pieces into your wardrobe", len(track.get("outfit", {}).get("clothes", {})), 25),
    ]


def standing(team, today):
    """Everything the emails and the board show about the game."""
    bank(team, today)
    office = team.office.state
    books = {m.key: m.state["xp"] for m in team.managers}
    per_day = {}
    for book in (*books.values(), office["xp"]):
        for d, e in book.items():
            per_day[d] = per_day.get(d, 0) + points(e)
    per_day = {d: n for d, n in per_day.items() if n}
    since = lambda n: (today - timedelta(days=n - 1)).isoformat()
    recent = lambda book, n: sum(points(e) for d, e in book.items() if d >= since(n))
    week = {k: recent(b, 7) for k, b in books.items()}
    total, run = sum(per_day.values()), streak(per_day, today)
    earned = office.setdefault("badges", {})
    badges, new = [], []
    for key, icon, name, how, have, need in _badges(team, {"today": today}, max(per_day.values(), default=0), run, week):
        if have >= need and key not in earned:
            earned[key] = today.isoformat()
        if earned.get(key) == today.isoformat():
            new.append((icon, name))
        badges.append({"icon": icon, "name": name, "how": how, "have": have if key not in earned else need, "need": need, "on": earned.get(key, "")})

    def line(key, amount, step, book):
        n, into, needs = level(amount, step)
        return {"level": n, "rank": rank(key, n), "into": into, "needs": needs, "total": amount, "today": points(book[today.isoformat()]) if today.isoformat() in book else 0}
    areas = {}
    for m in team.managers:
        book = {d: e for d, e in books[m.key].items() if points(e)}
        areas[m.key] = line(m.key, sum(map(points, book.values())), STEP, book) | {
            "week": week[m.key], "streak": streak(book, today), "balance": min(100, round(recent(book, 14) / 1.2)),
            "days": [points(book[d]) if d in book else 0 for d in (since(n) for n in range(14, 0, -1))]}
    n, into, needs = level(total, CHIEF_STEP)
    first = today - timedelta(days=today.weekday() + 7 * 11)  # twelve weeks, Monday to Sunday
    return {"level": n, "rank": rank("", n), "into": into, "needs": needs, "total": total, "streak": run, "today": per_day.get(today.isoformat(), 0),
            "week": sum(v for d, v in per_day.items() if d >= since(7)), "areas": areas, "badges": badges, "new": new,
            "last7": [(d, per_day.get(d.isoformat(), 0)) for d in (today - timedelta(days=i) for i in range(6, -1, -1))],
            "heat": [[f"{d:%a} {d.day} {d:%b}", per_day.get(d.isoformat(), 0) if d <= today else None] for d in (first + timedelta(days=i) for i in range(84))]}


def leveled_up(team, today):
    """Who went up a level today, as [(name, level, rank)]."""
    found = []
    for name, key, books, step in [("You", "", [m.state.get("xp", {}) for m in team.managers] + [team.office.state.get("xp", {})], CHIEF_STEP),
                                   *((m.name, m.key, [m.state.get("xp", {})], STEP) for m in team.managers)]:
        now = sum(points(e) for b in books for e in b.values())
        before = now - sum(points(b[today.isoformat()]) for b in books if today.isoformat() in b)
        if level(now, step)[0] > level(before, step)[0]:
            found.append((name, level(now, step)[0], rank(key, level(now, step)[0])))
    return found
