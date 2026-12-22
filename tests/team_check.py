"""Sends mixed made-up replies through the real local model: who gets what, and what each manager records."""
import sys
import tempfile
import time
import tomllib
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import agent
import tasks
import team as teams
import voice
from brain import Brain
from trackers import PARTNER, PET
from test_agent import SETTINGS, repeating, task

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
DAY = date(2026, 12, 18)  # a Friday


def fresh(folder):
    team = teams.Team(Path(folder), SETTINGS)
    for key, found in {
        "work": [task(1, "Finish quarterly sales report", id="W1", due="2026-12-18", priority="high"), task(2, "Prepare slides for client demo", id="W2")],
        "health": [repeating("H", 1, "Go to the gym", "every 2 days", "2026-12-18")],
        "housekeeping": [repeating("HK", 1, "Do the laundry", "weekly", "2026-12-18"), task(2, "Fix the dripping tap", id="HK2")],
        "kitchen": [task(1, "Plan next week's dinners", id="K1")],
        "pets": [repeating("P", 1, f"Walk {PET}", "daily", "2026-12-18"), task(2, f"Book {PET}'s vet visit", id="P2")],
        "relationships": [task(1, "Call Mum", id="R1")],
        "money": [repeating("M", 1, "Pay the rent", "monthly", "2027-01-01")],
    }.items():
        team[key].state.update(tasks=found, next_id=3)
    return team


# In "track", each manager has a check on what his tracker should hold afterwards.
# reply; {task id: expected values}; {manager: [expected values of each new task]}; {manager: tracker check} (optional)
CASES = [
    (f"Finished the sales report, finally. Walked {PET} and did the laundry. Haven't called mum yet, will do it Sunday. "
     "New stuff: the car needs an oil change by the 28th, and we're out of rice and eggs.",
     {"W1": {"status": "done"}, "P1": {"due": "2026-12-19"}, "HK1": {"due": "2026-12-25"}, "R1": {"due": "2026-12-20"}},
     {"errands": [{"due": "2026-12-28"}]}, {"kitchen": lambda t: {i["name"] for i in t["list"]} == {"rice", "egg"}, "pets": lambda t: len(t["walks"]) == 1,
      "housekeeping": lambda t: list(t["done"]) == ["laundry"]}),
    ("Kitchen: dinners are planned. Pets: vet is booked for Tuesday\nWork:\nslides half done",
     {"K1": {"status": "done"}, "W2": {"progress": 50}, "P2": {"notes": lambda notes: any("uesday" in n["text"] for n in notes)}}, {}),
    (f"skipped the gym again, long day. tap is fixed though! remind me to water the plants every Sunday and give {PET} his flea tablet every month",
     {"HK2": {"status": "done"}}, {"housekeeping": [{"repeat": "weekly", "due": "2026-12-20"}], "pets": [{"repeat": "monthly"}]}),
    ("Leo's birthday is on Jan 14, get him a present before that. Cancel the old streaming subscription this weekend. I want to read 20 pages every day.",
     {}, {"relationships": None, "money": [{}], "growth": [{"repeat": "daily"}]}),
    (f"8.4k steps today, weighed 151.2 this morning, ate about 1900 and burned 2300. Walked {PET} twice, 30 min and 20 min. Practiced recall with her and it went great, she's at 60% I'd say.",
     {"P1": {"due": "2026-12-19"}}, {}, {"health": lambda t: t["days"]["2026-12-18"] == {"steps": 8400, "weight": 151.2, "calories_in": 1900, "calories_out": 2300},
      "pets": lambda t: sorted(w["minutes"] for w in t["walks"]) == [20, 30] and t["skills"]["recall"]["level"] == 60}),
    ("Changed the sheets in bedroom 1 and took out the trash yesterday. Bought milk, 2 lb of chicken and bananas. The spinach is going bad, threw out the old lettuce, need olive oil. Had dinner with Priya, texted Leo. I want to talk to Grandpa every week.",
     {}, {}, {"housekeeping": lambda t: "bedroom1-sheets" in t["done"] and t["done"]["trash"] == ["2026-12-17"],
      "kitchen": lambda t: {i["name"] for i in t["stock"]} == {"milk", "chicken", "banana", "spinach"} and [i["name"] for i in t["list"]] == ["olive oil"] and t["wasted"][0]["name"].endswith("lettuce"),
      "relationships": lambda t: set(t["people"]) == {"Priya", "Leo", "Grandpa"} and t["people"]["Priya"]["log"][0]["how"] == "met" and t["people"]["Grandpa"]["every"] == 7 and not t["people"]["Grandpa"]["log"]}),
    ("Nothing today, I was wiped out. Love you guys.", {}, {}),
    # A day with strength, reading, the pet and the partner (run alone with: team_check.py her)
    ("Still haven't touched the sales report, I keep avoiding it. Did 30 minutes of strength: squats at 95 lb, 3 sets. Slept 7 hours, energy about 3. "
     f"Read 40 pages of Piranesi. Took {PET} to the farmers market, she was unsure around the crowd but treats helped. {PARTNER} and I cooked dosa together.",
     {"W1": {"status": "todo"}}, {},
     {"health": lambda t: t["workouts"][0]["activity"] == "strength" and t["lifts"]["squat"][0]["weight"] == 95 and t["days"]["2026-12-18"].get("sleep") == 7,
      "growth": lambda t: "Piranesi" in t["books"], "pets": lambda t: t["outings"][0]["mood"] == "unsure",
      "marriage": lambda t: t["log"][0]["kind"] == "together" and "dosa" in t["log"][0]["what"]}),
]
HER = len(CASES) - 1


def misses(team, expected, new, track):
    bad, known = [], {t["id"]: t["status"] for m in fresh(tempfile.mkdtemp()).managers for t in m.state["tasks"]}
    by_id = {t["id"]: t for m in team.managers for t in m.state["tasks"]}
    for i, want in expected.items():
        bad += [f"{i} {k}={by_id[i][k]!r}, wanted {v!r}" for k, v in want.items()
                if not (v(by_id[i][k]) if callable(v) else by_id[i][k] == v)]
    for i, status in known.items():
        if i not in expected and by_id[i]["status"] == "done":
            bad.append(f"{i} was marked done")
    for m in team.managers:
        added, want = [t for t in m.state["tasks"] if t["id"] not in known], new.get(m.key, [])
        if want is None:
            bad += [] if added else [f"{m.name}: nothing added"]
        elif len(added) != len(want):
            bad.append(f"{m.name}: {len(added)} added, wanted {len(want)}: {[t['title'] for t in added]}")
        else:
            bad += [f"{m.name}: {k}={t[k]!r}, wanted {v!r}" for t, w in zip(added, want) for k, v in w.items() if t[k] != v]
    for key, good in track.items():
        try:
            fine = good(team[key].state["track"])
        except (KeyError, IndexError):
            fine = False
        bad += [] if fine else [f"{key} tracker: {team[key].state['track']}"]
    return bad


if __name__ == "__main__":
    brain, passed = Brain(tomllib.loads(agent.me.local("config.toml").read_text(encoding="utf-8"))), 0
    with agent.model_running(brain), tempfile.TemporaryDirectory() as folder:
        her = sys.argv[1:] == ["her"]
        for n, (reply, expected, new, *track) in enumerate(CASES):
            if her and n != HER:
                continue
            team, began = fresh(Path(folder) / str(n)), time.time()
            agent.process_replies(team, brain, [(str(n), reply, DAY, DAY, None)], save=False)
            bad = misses(team, expected, new, track[0] if track else {})
            passed += not bad
            print(f"\n{'ok  ' if not bad else 'MISS'} ({time.time() - began:.0f}s) {reply[:80]!r}", *(f"\n   - {b}" for b in bad))
            for m in team.managers:
                for line in m.state["recorded"] + [f"? {x}" for x in m.state["notices"]]:
                    print(f"     {m.name}: {line}")
            for line in team.office.state["recorded"] + [f"? {x}" for x in team.office.state["notices"]]:
                print(f"     Main: {line}", flush=True)
        print(f"\n{passed} of {1 if her else len(CASES)} as expected")

        team = fresh(Path(folder) / "plan")
        if her:  # a slow week at work: the report has sat for days past its date
            team["work"].state["tasks"][0].update(due="2026-12-12", created="2026-11-28")
        for key in (("work", "health", "pets", "growth") if her else ("health", "housekeeping", "pets", "relationships")):
            began, m = time.time(), team[key]
            voice.plan(m, brain, DAY)
            print(f"\n{m.name} ({time.time() - began:.0f}s):", m.state["voice"].get("morning", {}).get("text", "(stand-in line used)"))
            for t in m.state["tasks"]:
                if t["briefing"]:
                    print(f"   {t['title']}: {t['briefing']['context']} / {t['briefing']['first_step']}", flush=True)
        voice.write_chief_note(team, brain, DAY)
        print("\nMain:", team.office.state["voice"].get("morning", {}).get("text", "(stand-in line used)"))
