"""The Inbox manager: a separate program (email-agent) that the main manager starts when it's his turn.

He keeps his own folder, login and records, so nobody here can read or delete email. The main manager gets
only counts from him, and the tasks you approved in a reply to his digest.
"""
import json
import logging
import subprocess
from pathlib import Path

import tasks

HERE = Path(__file__).resolve().parent
SPARE = "errands"  # gets a task when it isn't clear whose it is
log = logging.getLogger("agent")


def folder(config):
    """Where the Inbox program is, or None if it's switched off."""
    chosen = config.get("inbox", {})
    return (HERE / chosen.get("folder", "../email-agent")).resolve() if chosen.get("enabled") else None


def run(place, command, minutes):
    """Runs one Inbox job and waits for it. Returns True if it finished properly. A stuck one is stopped."""
    python = place / ".venv" / "Scripts" / "python.exe"
    try:
        job = subprocess.Popen([str(python), "agent.py", command, "--scheduled", "--managed"], cwd=place,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               creationflags=subprocess.CREATE_NO_WINDOW)
    except OSError:
        log.error("Inbox could not be started. Is its folder in config.toml right?")
        return False
    try:
        code = job.wait(timeout=minutes * 60)
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/PID", str(job.pid), "/T", "/F"], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        job.kill()  # in case that didn't work, so nobody waits forever
        job.wait()
        log.error("Inbox took more than %d minutes and was stopped", minutes)
        return False
    if code:
        log.error("Inbox %s didn't finish. Details are in email-agent\\data\\agent.log", command)
    return code == 0


def _read(path, kind):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return kind()
    return data if isinstance(data, kind) else kind()


def summary(place, day):
    """One line for the overview, made only from counts."""
    status = _read(place / "data" / "status.json", dict)
    if status.get("date") != day.isoformat():
        return "Your inbox wasn't checked this morning, so look through it yourself today. It will be tried again tomorrow."

    def n(key):
        return status.get(key) if isinstance(status.get(key), int) else 0

    if not n("unread"):
        return "No unread email."
    parts = [f"{n('unread')} unread"] + [f"{n(key)} {words}" for key, words in (
        ("new", "new"), ("urgent", "urgent"), ("reply", "waiting for your answer"), ("suspicious", "suspicious"),
        ("unsorted", "to check yourself"), ("junk", "suggested for deletion"), ("tasks", "possible tasks")) if n(key)]
    return ", ".join(parts) + ". Details are in the inbox digest."


def waiting_tasks(team, place):
    """How many tasks you've approved in a digest that no manager has taken yet."""
    taken = set(team.office.state.get("inbox_taken", []))
    return sum(1 for t in _read(place / "data" / "handoff.json", list) if isinstance(t, dict) and t.get("id") and t["id"] not in taken)


def take_tasks(team, brain, place, day, store):
    """Gives each task you approved to the right manager. Returns how many were added.

    The AI only picks the manager. The task is made here from the title you approved, so whatever an email
    says, it can't finish, change or remove anything. If the AI can't run, the tasks wait for the next run.
    """
    path = place / "data" / "handoff.json"
    office = team.office.state
    taken = office.setdefault("inbox_taken", [])
    waiting = [t for t in _read(path, list) if isinstance(t, dict) and t.get("id") and tasks._line(t.get("title"), 140)]
    fresh = [t for t in waiting if t["id"] not in taken]
    if fresh:
        titles = [tasks._line(t["title"], 140) for t in fresh]
        owners = brain.route(titles, list(range(1, len(titles) + 1)), team.managers) or {}
        keys = {m.key: m for m in team.managers}
        spare = keys.get(SPARE, team.managers[0])
        for n, (item, title) in enumerate(zip(fresh, titles), 1):
            manager = next((keys[k] for k in owners.get(n, []) if k in keys), spare)
            due = tasks.parse_day(str(item.get("due") or ""))
            change = {"action": "add", "quote": title, "title": title, "due": due.isoformat() if due else "",
                      "details": "From an email in your inbox."}
            recorded, problems = tasks.apply_changes(manager.state, [change], title, day)
            for line in recorded:
                tasks.note(manager.state, "added", line, "your inbox digest")
            for line in problems:
                tasks.note(office, "not recorded", line, "your inbox digest")
            manager.state["recorded"] += recorded
            office["recorded"] += problems
            taken.append(item["id"])
        office["inbox_taken"] = taken[-1000:]
        log.info("%d approved email task(s) taken in", len(fresh))
        store()  # saved before the list is emptied, so nothing is lost or added twice
    if waiting:
        path.unlink(missing_ok=True)
    return len(fresh)
