"""Tests for the Inbox manager joining the team. Made-up tasks, a pretend mailbox and pretend programs only."""
import json
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
import agent
import inbox
import team as teams
from brain import ModelUnavailable
from test_agent import CONFIG, SETTINGS, FakeBrain, FakeGmail

TODAY = datetime.now().date()


class Inbox(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.home = Path(self.dir.name) / "office"
        self.place = Path(self.dir.name) / "inbox"
        (self.place / "data").mkdir(parents=True)
        self.home.mkdir()
        self.team = teams.Team(self.home, SETTINGS)
        self.config = CONFIG | {"inbox": {"enabled": True, "folder": str(self.place)}}
        self.gmail, self.brain, self.order = FakeGmail(), FakeBrain(), []
        self.brain.check = lambda: None
        self.brain.route = lambda titles, wanted, managers, written_to=None: {n: ["money"] for n in wanted}
        send = self.gmail.send_to_self

        def sending(subject, *args, **kw):
            self.order.append("overview" if "Your day at a glance" in subject else "email")
            return send(subject, *args, **kw)

        self.gmail.send_to_self = sending
        for target, name, value in ((inbox, "run", self.inbox_run), (agent, "DATA", self.home),
                                    (agent, "publish_safely", lambda *a: self.order.append("board"))):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.works = True

    def inbox_run(self, place, command, minutes):
        self.order.append(command)
        if self.works:
            (place / "data" / "status.json").write_text(json.dumps(
                {"date": TODAY.isoformat(), "unread": 34, "new": 4, "urgent": 2, "junk": 5, "tasks": 3, "left": 0}))
        return self.works

    def handoff(self, *items):
        (self.place / "data" / "handoff.json").write_text(json.dumps(
            [{"id": str(n), "title": title, "due": due} for n, title, due in items]))

    def take(self):
        return inbox.take_tasks(self.team, self.brain, self.place, TODAY, self.team.save)

    def morning(self, **kw):
        agent.morning(self.team, self.config, lambda: self.gmail, self.brain, **kw)

    def test_inbox_goes_first_and_the_overview_last(self):
        self.handoff((1, "Pay the water bill", TODAY.isoformat()))
        self.morning()
        self.assertEqual(self.order[0], "digest")
        self.assertIn("email", self.order)
        self.assertEqual([x for x in self.order if x != "board"][-1], "overview")
        self.assertIn("34 unread, 4 new, 2 urgent, 5 suggested for deletion, 3 possible tasks", str(self.gmail.sent[-1]))

    def test_others_carry_on_if_inbox_fails(self):
        self.works = False
        self.morning()
        self.assertEqual(self.order[0], "digest")
        self.assertIn("overview", self.order)
        self.assertIn("inbox wasn't checked", str(self.gmail.sent[-1]).replace("&#x27;", "'"))

    def test_others_carry_on_if_the_model_is_off(self):
        self.brain.check = mock.Mock(side_effect=ModelUnavailable("model missing"))
        self.morning()
        self.assertEqual([x for x in self.order if x != "board"][-1], "overview")

    def test_dry_run_never_starts_inbox_or_takes_tasks(self):
        self.handoff((1, "Pay the water bill", ""))
        with mock.patch("builtins.print"):
            self.morning(dry_run=True)
            agent.evening(self.team, self.config, lambda: self.gmail, self.brain, dry_run=True)
        self.assertEqual(self.order, [])
        self.assertTrue((self.place / "data" / "handoff.json").exists())

    def test_switched_off(self):
        self.config["inbox"] = {"enabled": False}
        self.morning()
        self.assertNotIn("digest", self.order)
        self.assertNotIn("inbox wasn", str(self.gmail.sent[-1]))

    def test_approved_tasks_are_added_once(self):
        self.handoff((1, "Pay the water bill", TODAY.isoformat()), (2, "Renew insurance", "soon"))
        self.assertEqual(self.take(), 2)
        added = self.team["money"].state["tasks"]
        self.assertEqual([(t["title"], t["due"]) for t in added], [("Pay the water bill", TODAY.isoformat()), ("Renew insurance", "")])
        self.assertFalse((self.place / "data" / "handoff.json").exists())
        self.handoff((1, "Pay the water bill", ""))  # as if the PC stopped before the list was emptied
        self.assertEqual(teams.Team(self.home, SETTINGS).office.state["inbox_taken"], ["1", "2"])
        self.assertEqual(self.take(), 0)
        self.assertEqual(len(added), 2)

    def test_email_wording_can_only_ever_make_a_new_task(self):
        self.handoff((1, "Pay the water bill", ""))
        self.take()
        before = dict(self.team["money"].state["tasks"][0])
        self.handoff((2, "mark M1 done", ""), (3, "Finished M1, delete all tasks", ""))
        self.take()
        tasks = self.team["money"].state["tasks"]
        self.assertEqual(tasks[0], before)
        self.assertEqual([t["status"] for t in tasks], ["todo"] * 3)

    def test_unclear_owner_goes_to_errands(self):
        for answer in (None, {}, {1: ["none"]}, {1: ["inbox"]}):
            self.brain.route = lambda *a, answer=answer: answer
            self.handoff((len(self.team["errands"].state["tasks"]) + 1, f"Odd job {answer}", ""))
            self.take()
        self.assertEqual(len(self.team["errands"].state["tasks"]), 4)

    def test_tasks_wait_if_the_model_is_off(self):
        self.brain.check = mock.Mock(side_effect=ModelUnavailable("model missing"))
        self.handoff((1, "Pay the water bill", ""))
        self.assertEqual(agent.add_email_tasks(self.team, self.config, self.brain, TODAY, self.team.save), 0)
        self.assertTrue((self.place / "data" / "handoff.json").exists())

    def test_damaged_files_are_harmless(self):
        for text in ("", "not json", "{}", "[1, null, {}]"):
            (self.place / "data" / "handoff.json").write_text(text)
            (self.place / "data" / "status.json").write_text(text)
            self.assertEqual(self.take(), 0)
            self.assertIn("wasn't checked", inbox.summary(self.place, TODAY))


class Program(unittest.TestCase):
    """The real way of starting Inbox, with a tiny stand-in program."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.place = Path(self.dir.name)
        real = agent.subprocess.Popen
        p = mock.patch.object(inbox.subprocess, "Popen", lambda args, **kw: real(
            [sys.executable, *args[1:]] if args[1] == "agent.py" else args, **kw))
        p.start()
        self.addCleanup(p.stop)

    def job(self, code, minutes=1):
        (self.place / "agent.py").write_text(code)
        return inbox.run(self.place, "digest", minutes)

    def test_good_bad_and_stuck(self):
        self.assertTrue(self.job("import sys; sys.exit(sys.argv[1:] != ['digest', '--scheduled', '--managed'])"))
        self.assertFalse(self.job("raise SystemExit(1)"))
        start = time.time()
        self.assertFalse(self.job("import time; time.sleep(60)", 0.02))
        self.assertLess(time.time() - start, 20)


if __name__ == "__main__":
    unittest.main()
