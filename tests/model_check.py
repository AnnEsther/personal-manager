"""Tries made-up replies on the real local model and checks the resulting tasks. Nothing is saved or sent."""
import sys
import time
import tomllib
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import agent
import tasks
import voice
from brain import Brain
from test_agent import task

sys.stdout.reconfigure(encoding="utf-8")
DAY = date(2026, 12, 18)  # a Friday


def fresh():
    return tasks.empty() | {"next_id": 7, "tasks": [
        task(1, "Finish quarterly sales report", due="2026-12-18", priority="high", details="For Priya. Needs Q4 numbers."),
        task(2, "Prepare slides for client demo", due="2026-12-22", status="in progress", progress=20),
        task(3, "Get budget approval", details="Sam has to sign it."),
        task(4, "Fix login bug", priority="high"),
        task(5, "Fix export bug", priority="low"),
        task(6, "Update onboarding guide", project="HR")]}


FIRST = "First task for today: Finish quarterly sales report (Overdue by 2 days (Wed 16 Dec))"
MORNING_FACTS = {
    "fresh": "There is no history yet.\n" + FIRST,
    "proud": "Finished: Fix login bug, Book venue.\nYou've finished something 4 days running.\n" + FIRST,
    "steady": "Finished: Fix login bug.\nMoved forward: Prepare slides for client demo.\n" + FIRST,
    "stuck": "\"Finish quarterly sales report\" is 2 days overdue.\nYou finished 1 easier task while \"Finish quarterly sales report\", which is high priority, didn't move.\n" + FIRST,
    "reset": "\"Finish quarterly sales report\" is 2 days overdue.\n\"Update onboarding guide\" has waited 4 days with no progress. Want to make it smaller, move it, or let it go?\n" + FIRST}
NIGHT_FACTS = {"glowing": "Finished today: Fix login bug, Book venue", "gentle": "Worked on today: Prepare slides for client demo",
               "quiet": "Nothing was reported as finished or worked on."}

# reply, {task id: expected values} for existing tasks, [expected values of new tasks], whether a question is expected
CASES = [
    ("Finished the report, slides half done, waiting on Sam for the budget. New: book venue by Friday, urgent.",
     {"T1": {"status": "done"}, "T2": {"progress": 50}, "T3": {"status": "blocked"}}, [{"priority": "high", "due": "2026-12-25"}], False),
    ("Finished:\nlogin bug, T6\n\nProgress:\nslides at 80%\n\nWaiting on:\n\nNew tasks:\nCall Dana about the contract on Monday\nOrder new laptop stand, no rush",
     {"T4": {"status": "done"}, "T6": {"status": "done"}, "T2": {"progress": 80}}, [{"due": "2026-12-21"}, {"priority": "low"}], False),
    ("fixed the bug", {}, [], True),
    ("long day, got nothing done sorry", {}, [], None),
    ("started on the quarterly report but only got the intro written", {"T1": {"status": "in progress"}}, [], False),
    ("export bug isn't needed anymore, forget it. Demo moved to Jan 5 so slides are due then", {"T5": {"status": "dropped"}, "T2": {"due": "2027-01-05"}}, [], False),
    ("sam signed!!! budget sorted", {"T3": {"status": "done"}}, [], False),
    ("Make the export bug high priority, Priya is asking for it by tomorrow", {"T5": {"priority": "high", "due": "2026-12-19"}}, [], False),
    ("Boss wants me to write a hiring plan for 2 engineers, needs to go to finance by the 30th. Also pick up Leo's badge tmrw.",
     {}, [{"due": "2026-12-30"}, {"due": "2026-12-19"}], False),
    ("report is 90% there, just need the Q4 numbers from Priya before I can finish", {"T1": {"progress": 90}}, [], None),
    ("all done with slides and the onboarding guide. thanks!", {"T2": {"status": "done"}, "T6": {"status": "done"}}, [], False),
    ("T4 done T5 half", {"T4": {"status": "done"}, "T5": {"progress": 50}}, [], False),
    ("No deadline on the report any more, it slipped to next quarter", {"T1": {"due": ""}}, [], None),
    ("had lunch with Maria, she says hi. onboarding guide: rewrote section 1 and 2, 3 sections left", {"T6": {"status": "in progress"}}, [], False),
]


def check(state, expected, new, question):
    misses, start = [], {t["id"]: t for t in fresh()["tasks"]}
    for t in state["tasks"]:
        if t["id"] in start:
            want = expected.get(t["id"])
            if want is None and t != start[t["id"]]:
                misses.append(f"{t['id']} changed unexpectedly: {t['status']} {t['progress']}% {t['due']} {t['notes']}")
            misses += [f"{t['id']} {k}={t[k]!r}, wanted {v!r}" for k, v in (want or {}).items() if t[k] != v]
    added = [t for t in state["tasks"] if t["id"] not in start]
    if len(added) != len(new):
        misses.append(f"{len(added)} added, wanted {len(new)}: {[t['title'] for t in added]}")
    for t, want in zip(added, new):
        misses += [f"new '{t['title']}' {k}={t[k]!r}, wanted {v!r}" for k, v in want.items() if t[k] != v]
    if question is not None and bool(state["notices"]) != question:
        misses.append(f"questions: {state['notices']}")
    return misses


if __name__ == "__main__":
    config = tomllib.loads(agent.me.local("config.toml").read_text(encoding="utf-8"))
    if len(sys.argv) > 1:
        config["model"]["name"] = sys.argv[1]
    brain, passed = Brain(config), 0
    with agent.model_running(brain):
        for n, (reply, expected, new, question) in enumerate(CASES, 1):
            state, began = fresh(), time.time()
            understood = agent.digest_update(state, brain, reply, DAY, DAY)
            misses = check(state, expected, new, question) if understood else ["no usable answer"]
            passed += not misses
            print(f"{'ok  ' if not misses else 'MISS'} {n:2} ({time.time() - began:.0f}s) {reply[:70]!r}")
            for line in misses:
                print("       -", line)
            print("       recorded:", state["recorded"], "| notices:", state["notices"])
            day = state["days"].get(DAY.isoformat(), {})
            print("       activity:", {k: day.get(k) for k in ("finished", "worked", "postponed")}, flush=True)
        print(f"\n{passed} of {len(CASES)} as expected\n")
        for mood, given in NIGHT_FACTS.items():
            system = voice.CARER.replace("{mood}", voice.NIGHTS[mood]) + voice.ONLY_NOTE
            print(f"\n{mood}:", brain.note(system, given, lambda x: voice.acceptable(x, given)) or "(stand-in line used)", flush=True)
