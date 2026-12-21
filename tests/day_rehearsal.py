"""A whole day with the real local model and pretend mailboxes: morning, your reply, an inbox check, then the night run."""
import json
import subprocess
import sys
import tempfile
import time
import tomllib
from base64 import b64encode
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
EMAIL = ROOT.parent / "email-agent"
sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(EMAIL / "tests")]
import rehearsal_network as network
import agent
import inbox
import layout
import team as teams
from brain import Brain
from test_agent import SETTINGS, FakeGmail, task

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
start = time.time()


def say(text):
    print(f"[{time.time() - start:5.0f}s] {text}")


with tempfile.TemporaryDirectory() as d:
    place, home = Path(d) / "inbox", Path(d) / "office"
    (place / "data").mkdir(parents=True)
    home.mkdir()

    def run(_, command, minutes):
        say(f"Inbox starts: {command}")
        done = subprocess.run([str(EMAIL / ".venv/Scripts/python.exe"), str(EMAIL / "tests/managed_rehearsal.py"), str(place), command],
                              capture_output=True, text=True, timeout=minutes * 60)
        say(f"Inbox ends, code {done.returncode} {done.stderr[-600:] if done.returncode else ''}")
        return done.returncode == 0

    config = tomllib.loads(agent.me.local("config.toml").read_text(encoding="utf-8"))
    config |= {"address": "me@example.com", "site": {"repo": ""}, "inbox": {"enabled": True, "folder": str(place)}}
    today = datetime.now().date()
    team = teams.Team(home, SETTINGS)
    team["work"].state.update(tasks=[task(1, "Finish sales report", id="W1", due=today.isoformat())], next_id=2)
    team["pets"].state.update(tasks=[task(1, "Book Milo's vet visit", id="P1")], next_id=2)
    team.save()
    gmail = FakeGmail()
    with mock.patch.object(inbox, "run", run), mock.patch.object(agent, "DATA", home), \
            mock.patch.object(agent, "day_ending", return_value=today):
        agent.morning(team, config, lambda: gmail, Brain(config))
        say("Morning emails: " + " | ".join(s[0] for s in gmail.sent))
        overview = gmail.sent[-1]
        print("\n" + next(x for x in overview[1].splitlines() if "unread" in x))
        page = overview[2]
        for name, data in layout.images(page).items():
            page = page.replace(f"cid:{name}", "data:image/png;base64," + b64encode(data).decode())
        (ROOT / "data/samples").mkdir(exist_ok=True)
        (ROOT / "data/samples/day-overview.html").write_text(page, encoding="utf-8")
        (ROOT / "data/samples/day-digest.html").write_text((place / "digest.html").read_text(encoding="utf-8"), encoding="utf-8")
        text = (place / "digest.txt").read_text(encoding="utf-8")
        print(text[text.find("== Possible tasks"):].split("\n== ")[0] + "\n")

        (place / "replies.json").write_text(json.dumps([["80", "71", "delete 1\nadd all tasks"]]))
        run(place, "check-replies", 15)
        print("Approved:", (place / "data/handoff.json").read_text(encoding="utf-8") if (place / "data/handoff.json").exists() else "nothing")
        (place / "checked.txt").unlink()
        run(place, "check-replies", 15)
        say(f"Second check looked at Gmail: {(place / 'checked.txt').exists()}")

        agent.evening(team, config, lambda: gmail, Brain(config))
        say("Night email: " + gmail.sent[-1][0])
    print("\n" + gmail.sent[-1][1][:1200] + "\n")
    for m in teams.Team(home, SETTINGS).managers:
        for t in m.state["tasks"]:
            print(f"  {m.name}: {t['id']} {t['title']} | {t['due'] or 'no date'} | {t['status']}")
    print("Waiting tasks left:", (place / "data/handoff.json").exists())
    for f in place.glob("contacted-*.json"):
        network.contacted.update(json.loads(f.read_text()))
    say(f"Connected to: {network.contacted}")
