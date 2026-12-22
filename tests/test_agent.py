"""Automated tests. They use made-up tasks and a pretend mailbox, never Gmail, GitHub or the model."""
import contextlib
import copy
import io
import json
import re
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import me
import agent
import game
import habits
import layout
import outfit
import mail
import replies
import styles
import tasks
import team as teams
import trackers
import voice
import website
from brain import Brain, ModelUnavailable

DAY = date(2026, 12, 18)
CONFIG = {"model": {"name": "test", "url": "http://localhost:11434"}, 
          "mail": {"reply_days": 7}, "site": {"repo": ""}, "address": "me@example.com"}


def task(n, title="Task", **kw):
    return {"id": f"T{n}", "title": title, "details": "", "project": "", "priority": "medium", "status": "todo", "due": "",
            "progress": 0, "notes": [], "briefing": None, "created": "2026-12-01", "completed": ""} | kw


def change(action, quote, **kw):
    return {"quote": quote, "action": action, "task_id": "", "title": "", "details": "", "project": "", "priority": "",
            "status": "", "due": "", "progress": -1, "worked": False, "note": ""} | kw


SETTINGS = me.local("managers.toml")


def repeating(prefix, n, title, repeat, due, **kw):
    return task(n, title, id=f"{prefix}{n}", repeat=repeat, due=due, anchor=due, **{"missed": 0, "last_done": ""} | kw)


class Ranking(unittest.TestCase):
    def test_order(self):
        items = [task(1, priority="low"), task(2, priority="high"), task(3, due="2026-12-18", priority="low"),
                 task(4, due="2026-12-10", priority="low"), task(5, due="2026-12-20"), task(6, status="in progress"),
                 task(7, status="blocked", due="2026-12-01"), task(8, status="done"), task(9)]
        self.assertEqual([t["id"] for t in tasks.ranked(items, DAY)], ["T4", "T3", "T5", "T2", "T6", "T9", "T1"])

    def test_due_tasks_are_never_cut(self):
        items = [task(n, due="2026-12-17") for n in range(1, 6)] + [task(6, priority="high")]
        chosen, others, _ = tasks.pick(items, DAY, 3)
        self.assertEqual(len(chosen), 5)
        self.assertEqual([t["id"] for t in others], ["T6"])


class Changes(unittest.TestCase):
    def setUp(self):
        self.state = tasks.empty() | {"tasks": [task(1, "Quarterly report"), task(2, "Slides")], "next_id": 3}

    def apply(self, reply, *changes):
        return tasks.apply_changes(self.state, changes, reply, DAY)

    def test_complete_update_and_add(self):
        reply = "Finished the report, slides half done. New: book venue by Friday, urgent."
        done, bad = self.apply(reply, change("complete", "Finished the report", task_id="T1"),
                               change("update", "slides half done", task_id="T2", progress=50),
                               change("add", "book venue by Friday, urgent", title="Book venue", due="2026-12-25", priority="high"))
        self.assertEqual((len(done), bad), (3, []))
        a, b, c = self.state["tasks"]
        self.assertEqual((a["status"], a["progress"], a["completed"]), ("done", 100, "2026-12-18"))
        self.assertEqual((b["status"], b["progress"]), ("in progress", 50))
        self.assertEqual((c["id"], c["priority"], c["due"]), ("T3", "high", "2026-12-25"))

    def test_bad_proposals_change_nothing(self):
        before = copy.deepcopy(self.state["tasks"])
        reply = "slides are fine"
        for bad in (change("complete", "report is finished", task_id="T1"), change("complete", "", task_id="T1"),
                    change("complete", "slides", task_id="T99"), change("delete", "slides", task_id="T2"),
                    change("update", "slides", task_id="T2", due="Friday"), change("update", "slides", task_id="T2", due="1999-01-01"),
                    change("update", "slides", task_id="T2", progress=400), change("update", "slides", task_id="T2", progress="lots"),
                    change("update", "slides", task_id="T2", status="paused"), change("add", "slides", title=""),
                    change("add", "slides", title="SLIDES")):
            done, problems = self.apply(reply, bad)
            self.assertEqual((done, len(problems)), ([], 1), bad)
        self.assertEqual(self.state["tasks"], before)

    def test_quotes_may_skip_words_but_not_change_the_meaning(self):
        self.assertTrue(tasks._said("all done with the onboarding guide", "all done with slides and the onboarding guide. thanks!"))
        self.assertTrue(tasks._said("Slides done", "ok so: slides, done."))
        self.assertFalse(tasks._said("report is done", "report is not done"))
        self.assertFalse(tasks._said("report is done", "the report isn't what I'd call done"))
        self.assertFalse(tasks._said("report is done", "report is nearly done"))
        self.assertFalse(tasks._said("report done", "report was sent"))
        self.assertFalse(tasks._said("report done", "report one two three four five six seven done"))

    def test_reopen_and_remove_date(self):
        self.apply("report done", change("complete", "report done", task_id="T1"))
        self.apply("report isn't done", change("update", "report isn't done", task_id="T1", status="in progress"))
        self.assertEqual((self.state["tasks"][0]["status"], self.state["tasks"][0]["completed"]), ("in progress", ""))
        self.state["tasks"][1]["due"] = "2026-12-20"
        self.apply("no deadline for slides", change("update", "no deadline for slides", task_id="T2", due="none"))
        self.assertEqual(self.state["tasks"][1]["due"], "")

    def test_descriptions_are_added_to_not_replaced(self):
        self.state["tasks"][1]["details"] = "For the client."
        self.apply("slides need a logo", change("update", "slides need a logo", task_id="T2", details="Needs a logo."))
        self.assertEqual(self.state["tasks"][1]["details"], "For the client. Needs a logo.")

    def test_dropped_tasks_stay_in_the_file(self):
        self.apply("drop slides", change("update", "drop slides", task_id="T2", status="dropped"))
        self.assertEqual(len(self.state["tasks"]), 2)
        self.assertNotIn("T2", [t["id"] for t in tasks.ranked(self.state["tasks"], DAY)])


class Habits(unittest.TestCase):
    def state(self, *days, items=None):
        """days are newest first: (finished, worked) ids, or None for a day with no update."""
        state = tasks.empty() | {"tasks": items or [task(1, "Report", priority="high"), task(2, "Slides"), task(3, "Filing", priority="low")]}
        for n, d in enumerate(days, 1):
            entry = habits.day_entry(state, DAY - timedelta(days=n))
            entry.update(planned=["T1", "T2", "T3"], replied=d is not None)
            if d:
                entry.update(finished=list(d[0]), worked=list(d[1]))
        return state

    def mood(self, *days):
        return habits.review(self.state(*days), DAY)["mood"]

    def test_moods_follow_the_record(self):
        self.assertEqual(self.mood(), "fresh")
        self.assertEqual(self.mood((["T1", "T2"], ["T3"])), "proud")
        self.assertEqual(self.mood((["T1"], ["T2"])), "steady")
        self.assertEqual(self.mood(([], ["T2"])), "stuck")
        self.assertEqual(self.mood(([], [])), "reset")
        self.assertEqual(self.mood(None), "stuck")  # no update isn't proof that nothing was done
        self.assertEqual(self.mood((["T1"], ["T2"]), ([], []), ([], [])), "stuck")  # bad days linger a little

    def test_habits_are_noticed(self):
        text = " ".join(habits.review(self.state((["T3"], []), ([], []), None), DAY)["noticed"])
        self.assertIn('"Report" has waited 3 days', text)
        self.assertIn('You finished 1 easier task while "Report"', text)
        self.assertNotIn("Filing", text)
        self.assertIn("No update for 2 days", " ".join(habits.review(self.state(None, None), DAY)["noticed"]))

    def test_blocked_tasks_are_not_your_fault(self):
        items = [task(1, "Report", status="blocked", due="2026-12-01"), task(2, "Slides", status="done"), task(3, "Filing", status="done")]
        found = habits.review(self.state((["T2", "T3"], []), ([], []), items=items), DAY)
        self.assertEqual((found["mood"], found["noticed"]), ("proud", []))

    def test_activity_is_logged_from_changes(self):
        state = self.state(items=[task(1, "Report", due="2026-12-18"), task(2, "Slides"), task(3, "Filing")])
        log = []
        tasks.apply_changes(state, [change("update", "push the report", task_id="T1", due="2026-12-25"),
                                    change("update", "worked on slides", task_id="T2", worked=True, note="Did two."),
                                    change("complete", "filing done", task_id="T3")],
                            "push the report, worked on slides, filing done", DAY, lambda *a: log.append(a))
        self.assertEqual(log, [("postponed", "T1"), ("worked", "T2"), ("finished", "T3")])

    def test_a_morning_reply_counts_for_the_day_before(self):
        at = lambda d, h: datetime(2026, 12, d, h).astimezone()
        self.assertEqual(agent.work_day(at(19, 7), "2026-12-18T22:01:00"), DAY)
        self.assertEqual(agent.work_day(at(18, 10), "2026-12-18T08:01:00"), DAY)
        self.assertEqual(agent.work_day(at(18, 21), "2026-12-18T08:01:00"), DAY)

    def test_every_version_builds_with_a_matching_line(self):
        for mood in layout.MOODS:
            self.assertTrue(voice.MORNING[mood] and voice.MOODS[mood])
            review = {"mood": mood, "went_well": ["Good."], "noticed": ["Bad."]}
            with tempfile.TemporaryDirectory() as d:
                boss = teams.Team(Path(d), SETTINGS)["work"]
                boss.state["tasks"] = self.state()["tasks"]
                page = layout.build_morning(boss, DAY, "me@example.com", "<a@b>", "", review, "Note.")[2]
            self.assertIn(styles.MOOD_STRIP[mood][0], page)
            self.assertEqual(list(layout.images(page)), [f"work-{styles.MOOD_STRIP[mood][1]}"])
        self.assertEqual(set(layout.NIGHTS), set(voice.NIGHT))


class Repeats(unittest.TestCase):
    def after(self, repeat, due, done, **kw):
        state = tasks.empty() | {"tasks": [repeating("T", 1, "Feed", repeat, due, **kw)]}
        tasks.finish_repeat(state, state["tasks"][0], date.fromisoformat(done))
        return state["tasks"][0]["due"]

    def test_next_dates(self):
        self.assertEqual(self.after("daily", "2026-12-18", "2026-12-18"), "2026-12-19")
        self.assertEqual(self.after("daily", "2026-12-19", "2026-12-18"), "2026-12-19")  # new today, so still due tomorrow
        self.assertEqual(self.after("weekdays", "2026-12-18", "2026-12-18"), "2026-12-21")
        self.assertEqual(self.after("weekly", "2026-12-20", "2026-12-18"), "2026-12-27")  # done early
        self.assertEqual(self.after("weekly", "2026-12-13", "2026-12-18"), "2026-12-20")  # done late
        self.assertEqual(self.after("every 3 days", "2026-12-18", "2026-12-18"), "2026-12-21")
        self.assertEqual(self.after("yearly", "2024-02-29", "2024-02-29"), "2025-02-28")

    def test_month_ends_come_back(self):
        state = tasks.empty() | {"tasks": [repeating("T", 1, "Rent", "monthly", "2027-01-31")]}
        rent, dates = state["tasks"][0], []
        for _ in range(3):
            tasks.finish_repeat(state, rent, date.fromisoformat(rent["due"]))
            dates.append(rent["due"])
        self.assertEqual(dates, ["2027-02-28", "2027-03-31", "2027-04-30"])

    def test_patterns(self):
        for said, want in (("Every day", "daily"), ("every 2 weeks", "every 14 days"), ("none", ""), ("every 3 months", "every 3 months"),
                           ("every 0 days", None), ("sometimes", None)):
            self.assertEqual(tasks.clean_repeat(said), want, said)

    def test_missed_rounds_are_counted_and_noticed(self):
        state = tasks.empty() | {"tasks": [repeating("P", 1, "Brush the dog", "daily", "2026-12-15")]}
        tasks.roll_repeats(state, DAY)
        self.assertEqual((state["tasks"][0]["due"], state["tasks"][0]["missed"]), ("2026-12-18", 3))
        self.assertIn("the last 3 times", " ".join(habits.review(state, DAY)["noticed"]))

    def test_done_from_a_reply_is_logged_once_and_comes_back(self):
        state = tasks.empty() | {"prefix": "P", "next_id": 2, "tasks": [repeating("P", 1, "Feed Milo", "daily", "2026-12-18")]}
        log = []
        for _ in range(2):
            tasks.apply_changes(state, [change("complete", "fed Milo", task_id="P1")], "fed Milo", DAY, lambda *a: log.append(a), DAY)
        self.assertEqual((log, len(state["done_log"]), state["tasks"][0]["due"]), ([("finished", "P1")], 1, "2026-12-19"))
        tasks.apply_changes(state, [change("add", "walk Milo every day", title="Walk Milo", repeat="daily")], "walk Milo every day", DAY)
        self.assertEqual((state["tasks"][1]["id"], state["tasks"][1]["due"]), ("P2", "2026-12-19"))

    def test_repeats_wait_for_their_day(self):
        chosen, others, _ = tasks.pick([repeating("T", 1, "Vacuum", "weekly", "2026-12-25"), task(2)], DAY, 3)
        self.assertEqual(([t["id"] for t in chosen], [t["id"] for t in others]), (["T2"], ["T1"]))


class Sharing(unittest.TestCase):
    """The main manager's job: every sentence goes to the right manager, word for word."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.team = teams.Team(Path(self.dir.name), SETTINGS)
        self.team["work"].state["tasks"] = [task(1, "Report", id="W1")]
        self.brain = FakeBrain()

    def tearDown(self):
        self.dir.cleanup()

    def share(self, text, routes=None, to=None):
        self.brain.routes = routes or {}
        return teams.share_out(text, self.team, self.brain, to)

    def test_headings_and_ids_need_no_model(self):
        self.brain.routes = None
        got = teams.share_out("Kitchen: made soup. Need rice\nPets manager:\n- fed Milo\nWork:\nFinished:\n- report", self.team, self.brain)
        self.assertEqual(got["parts"], {"kitchen": "made soup.\nNeed rice", "pets": "fed Milo", "work": "Finished: report"})
        self.assertEqual(self.share("w1 is done")["parts"], {"work": "w1 is done"})
        self.assertEqual(self.brain.routed, 0)

    def test_the_model_shares_out_the_rest(self):
        got = self.share("Finished the report and fed Milo. Lovely weather. Sort the thing.", {1: ["work", "pets"], 2: ["none"], 3: ["gardening"]})
        self.assertEqual(got["parts"], {k: "Finished the report and fed Milo." for k in ("work", "pets")})
        self.assertEqual((got["aside"], got["unsure"]), (["Lovely weather."], ["Sort the thing."]))

    def test_a_reply_to_one_manager_stays_with_him_if_unsure(self):
        self.assertEqual(self.share("All done!", {1: []}, "pets")["parts"], {"pets": "All done!"})

    def test_ordinary_colons_are_not_headings(self):
        self.assertEqual(teams.pieces("onboarding guide: two sections left", self.team.managers), [("onboarding guide: two sections left", None)])

    def test_manager_settings_are_checked(self):
        bad = Path(self.dir.name) / "bad.toml"
        bad.write_text(SETTINGS.read_text("utf-8").replace('prefix = "HK"', 'prefix = "K"'), "utf-8")
        with self.assertRaises(ValueError):
            teams.Team(Path(self.dir.name), bad)


class Styles(unittest.TestCase):
    def test_every_manager_has_a_complete_look(self):
        with tempfile.TemporaryDirectory() as d:
            team = teams.Team(Path(d), SETTINGS)
            self.assertEqual({m.key for m in team.managers}, set(styles.STYLES) - {"main"})
            for m in team.managers:
                for mood in layout.MOODS:
                    look = styles.for_email(m.key, mood)
                    self.assertTrue((layout.ASSETS / "managers" / f"{look['banner']}.png").exists(), look["banner"])
                self.assertNotIn("http://", styles.for_board(m.key)["css"])

    def test_a_new_manager_without_a_style_still_gets_an_email(self):
        with tempfile.TemporaryDirectory() as d:
            boss = teams.Team(Path(d), SETTINGS)["work"]
            boss.key = "garden"
            boss.state["tasks"] = [task(1, "Plant tulips", id="W1")]
            page = layout.build_morning(boss, DAY, "me@example.com", "<a@b>", "", {"mood": "proud", "went_well": [], "noticed": []}, "Note.")[2]
            self.assertEqual(list(layout.images(page)), ["lace"])
            self.assertIsNone(styles.for_board("garden"))


class Outfits(unittest.TestCase):
    MILD, COLD = {"low": 64, "high": 72, "rain": 0, "snow": False, "wind": 5}, {"low": 34, "high": 45, "rain": 80, "snow": False, "wind": 5}

    def setUp(self):
        self.team = teams.Team(Path(tempfile.mkdtemp()), SETTINGS)
        self.state = self.team["outfit"].state
        no_colours = mock.patch.dict(me.P["style"], {"colours": []})  # the same result whoever's profile is on this PC
        no_colours.start()
        self.addCleanup(no_colours.stop)

    def tell(self, reply, *rows, when=DAY):
        base = {"date": "", "kind": "other", "warmth": 0, "style": "casual", "feel": "", "about": "", "item": ""}
        return trackers.apply("outfit", self.state, [base | {"quote": reply} | r for r in rows], reply, when)

    def own(self, *pieces):
        self.state["track"]["clothes"] = {n: {"kind": outfit.kind_of(n, "other"), "warmth": w, "style": style, "clean": True, "worn": 0, "wears": 0,
                                              "last": "", "feels": list(feels), "added": "2026-12-01"} for n, w, style, *feels in pieces}

    def best(self, plan="everyday", sky=None, walking=False):
        return outfit.outfits(self.state["track"], plan, DAY, sky, walking)[0][0][0]

    def test_laundry_builds_the_wardrobe(self):
        reply = "Clean now: black skinny jeans, white silk blouse"
        done, bad = self.tell(reply, {"action": "have", "item": "black skinny jeans", "kind": "top", "warmth": 3}, {"action": "have", "item": "white silk blouse", "warmth": 2},
                              {"action": "have", "item": "red ball gown"})
        clothes = self.state["track"]["clothes"]
        self.assertEqual({n: c["kind"] for n, c in clothes.items()}, {"black skinny jeans": "bottom", "white silk blouse": "top"})
        self.assertEqual((len(done), len(bad)), (2, 1))
        self.tell("wore the silk blouse and jeans", {"action": "wore", "item": "silk blouse"}, {"action": "wore", "item": "jeans"})
        self.assertEqual((clothes["white silk blouse"]["clean"], clothes["black skinny jeans"]["clean"]), (False, True))  # jeans last a few wears
        self.tell("silk blouse is washed", {"action": "have", "item": "silk blouse"})
        self.assertTrue(clothes["white silk blouse"]["clean"])

    def test_real_ai_slips_from_a_laundry_reply(self):
        """What the local model really did with a laundry update, checked in December 2026."""
        reply = "Did the laundry! Clean now: blue mom jeans and two tees, one white and one striped. My husband loves the red dress on me. I don't like wearing yellow."
        self.own(("red wrap dress", 3, "smart"))
        row = lambda quote, **r: {"quote": quote, "date": "", "kind": "top", "warmth": 2, "style": "casual", "feel": "", "about": "", "item": "", **r}
        answer = {"changes": [{"quote": "blue mom jeans", "action": "add", "title": "Clean blue mom jeans"}, {"quote": "one white", "action": "add", "title": "Clean white tee"},
                              {"quote": "I don't like wearing yellow.", "action": "add", "title": "Avoid yellow clothing"}], "unclear": [],
                  "track": [row("blue mom jeans", action="have", item="blue mom jeans", kind="bottom"), row("one white", action="have", item="white tee"),
                            row("one striped", action="have", item="striped tee"), row("My husband loves the red dress on me.", action="opinion", item="red dress", feel="sexy"),
                            row("I don't like wearing yellow.", action="opinion", item="yellow")]}
        brain = mock.Mock(read_reply=mock.Mock(return_value=answer))
        mine = "Clean now: blue mom jeans and two tees, one white and one striped. I don't like wearing yellow."
        agent.digest_update(self.state, brain, mine, DAY, DAY, self.team["outfit"], reply)
        clothes = self.state["track"]["clothes"]
        self.assertEqual(self.state["tasks"], [])  # clothes are facts, not tasks
        self.assertLessEqual({"blue mom jeans", "white tee", "striped tee"}, set(clothes))
        self.assertIn("sexy", clothes["red wrap dress"]["feels"])  # the sentence went to Relationships, but only he keeps clothes
        self.assertEqual(self.state["track"]["colours"], {"yellow": "dislike"})
        self.assertEqual(self.state["notices"], [])

    def test_he_asks_when_it_could_be_two_pieces(self):
        self.own(("black skinny jeans", 3, "casual"), ("black wide jeans", 3, "casual"))
        self.assertIn("which one", self.tell("wore the black jeans", {"action": "wore", "item": "black jeans"})[1][0])

    def test_useful_beats_fashion_and_fashion_beats_sexy(self):
        self.own(("red lace mini dress", 1, "casual", "love", "sexy"), ("grey wool sweater", 4, "casual"), ("black jeans", 3, "casual"), ("brown leather boots", 3, "casual"), ("navy rain coat", 4, "casual"))
        cold = self.best(sky=self.COLD)
        self.assertEqual({"grey wool sweater", "black jeans", "navy rain coat"} - set(cold), set())
        self.own(("red lace top", 2, "casual", "sexy"), ("white tee", 2, "casual"), ("pink skirt", 2, "casual"), ("black flats", 2, "casual"))
        self.assertIn("white tee", self.best(sky=self.MILD))  # red clashes with pink, however sexy
        self.own(("black lace top", 2, "casual", "sexy"), ("white tee", 2, "casual"), ("blue jeans", 2, "casual"), ("black flats", 2, "casual"))
        self.assertIn("black lace top", self.best(sky=self.MILD))  # equal otherwise

    def test_only_clean_wanted_clothes_and_walking_shoes(self):
        self.own(("white tee", 2, "casual"), ("blue tee", 2, "casual", "dislike"), ("green tee", 2, "casual"), ("jeans", 2, "casual"), ("black heels", 2, "casual", "sexy", "love"), ("white sneakers", 2, "casual"))
        self.state["track"]["clothes"]["white tee"]["clean"] = False
        self.assertEqual(set(self.best(walking=True)), {"green tee", "jeans", "white sneakers"})
        self.assertIn("black heels", self.best())

    def test_the_days_plans_come_from_the_other_managers(self):
        self.team["relationships"].state["tasks"] = [task(1, "White elephant party at Dana's", due=DAY.isoformat()), task(2, "Buy party food", due=DAY.isoformat())]
        self.team["pets"].state["tasks"] = [task(1, "Walk Milo", due=DAY.isoformat())]
        self.assertEqual(outfit.plans_for(self.team, {}, DAY), (["everyday", "party"], True))
        self.tell("date night on Sunday", {"action": "plan", "about": "date", "date": "2026-12-20"})
        self.assertEqual(outfit.plans_for(self.team, self.state["track"], date(2026, 12, 20))[0], ["everyday", "date"])

    def test_the_choice_is_checked_kept_and_can_be_worn(self):
        self.own(("white tee", 2, "casual"), ("green tee", 2, "casual"), ("jeans", 2, "casual"), ("white sneakers", 2, "casual"))
        sky = lambda day: {"day": self.MILD, "evening": self.MILD}
        self.assertTrue(outfit.prepare(self.team, DAY, sky))
        names = self.state["looks"]["looks"][0]["options"][1]
        class Stylist:
            def dress(self, system, facts):
                return {"note": "Easy and bright, and it moves with you.", "looks": [
                    {"occasion": 0, "choice": 1, "why": "It hides your tummy nicely.", "tip": "Add the velvet cape."}, {"occasion": 0, "choice": 9, "why": "x", "tip": "x"}]}
        outfit.choose(self.team["outfit"], Stylist())
        look = self.state["looks"]["looks"][0]
        self.assertEqual((look["pick"], look["why"]), (1, ""))  # nothing about her body gets through
        self.assertFalse(outfit.prepare(self.team, DAY, sky))
        self.assertEqual(outfit.picked(self.state, DAY), names)
        outfit.prepare(self.team, DAY + timedelta(days=1), sky)
        done, bad = self.tell("wore what you suggested", {"action": "wore", "item": "suggested"})
        self.assertEqual((len(done), bad), (1, []))
        self.assertEqual(self.state["track"]["log"]["2026-12-18"], names)

    def test_a_workout_needs_workout_clothes_and_a_cold_night_a_coat(self):
        self.own(("red wrap dress", 3, "smart"), ("black heels", 2, "smart"), ("cream knit sweater", 4, "smart"), ("camel wool coat", 5, "smart"))
        self.assertEqual(outfit.outfits(self.state["track"], "workout", DAY, None, False), ([], ["workout tops", "workout bottoms", "workout shoes"]))
        self.assertIn("camel wool coat", self.best("party", self.COLD | {"rain": 0}))

    def test_opinions(self):
        self.own(("grey sweater", 3, "casual"))
        self.tell("the grey sweater is really warm, 5 of 5", {"action": "opinion", "item": "grey sweater", "warmth": 5})
        self.tell("my husband loves the grey sweater", {"action": "opinion", "item": "grey sweater", "feel": "sexy"})
        self.tell("I don't like yellow", {"action": "me", "feel": "dislike"})
        self.assertEqual((self.state["track"]["clothes"]["grey sweater"]["warmth"], self.state["track"]["clothes"]["grey sweater"]["feels"]), (5, ["sexy"]))
        self.assertEqual(self.state["track"]["colours"], {"yellow": "dislike"})

    def test_a_full_wardrobe_is_quick_and_no_weather_is_fine(self):
        self.own(*((f"{c} {k}", 2, "casual") for c in ("black", "white", "red", "blue", "green", "pink", "navy", "grey") for k in ("tee", "blouse", "jeans", "skirt", "dress", "cardigan", "boots", "coat")))
        began = time.time()
        outfit.prepare(self.team, DAY, lambda day: {"day": self.COLD, "evening": self.COLD})
        self.assertLess(time.time() - began, 15)
        outfit.prepare(self.team, DAY, lambda day: None)
        self.assertTrue(any("look outside" in x for _, found in outfit.lines(self.state, DAY) for x in found))


class SharedSentences(unittest.TestCase):
    def test_each_manager_gets_only_his_words(self):
        text = "remind me to water the plants every Sunday and give Milo his flea tablet every month"
        mine = {"housekeeping": "remind me to water the plants every Sunday", "pets": "give Milo his flea tablet every month"}
        self.assertEqual(teams.divide(text, mine), mine)

    def test_a_shared_opening_stays_with_every_part(self):
        self.assertEqual(teams.divide("Remind me to water the plants and give Milo her tablet", {"housekeeping": "water the plants", "pets": "give Milo her tablet"}),
                         {"housekeeping": "Remind me to water the plants", "pets": "Remind me to give Milo her tablet"})
        self.assertEqual(teams.divide("New stuff: the car needs oil, and we're out of rice", {"errands": "the car needs oil", "kitchen": "we're out of rice"}),
                         {"errands": "New stuff: the car needs oil", "kitchen": "New stuff: we're out of rice"})

    def test_the_whole_sentence_goes_out_if_anything_would_be_lost(self):
        for text, a, b in (("Haven't called Mum or walked Milo today", "Haven't called Mum", "walked Milo today"),
                           ("Finished the report and the laundry", "Finished the report", "the laundry"),
                           ("Finished the report and walked the dog yesterday", "Finished the report", "walked the dog"),
                           ("Finished the report and walked the dog", "Finished the report", "walked Milo the dog"),
                           ("Finished the report and walked the dog", "Finished the report", "")):
            self.assertEqual(teams.divide(text, {"work": a, "pets": b}), {"work": text, "pets": text}, text)

    def test_two_headings_on_one_line(self):
        managers = teams.Team(Path(tempfile.mkdtemp()), SETTINGS).managers
        self.assertEqual(teams.pieces("Kitchen: dinners are planned. Pets: vet is booked for Tuesday", managers),
                         [("dinners are planned.", "kitchen"), ("vet is booked for Tuesday", "pets")])

    def test_weekly_tasks_start_on_the_day_you_named(self):
        def due(reply, **kw):
            state = tasks.empty()
            change = {"quote": reply, "action": "add", "title": "Water the plants", "repeat": "weekly", **kw}
            tasks.apply_changes(state, [change], reply, DAY)
            return state["tasks"][0]["due"]
        self.assertEqual(due("water the plants every Sunday"), "2026-12-20")
        self.assertEqual(due("water the plants every Sunday", due="2026-12-19"), "2026-12-20")
        self.assertEqual(due("water the plants every Sunday from January", due="2027-01-03"), "2027-01-03")
        self.assertEqual(due("water the plants every Friday"), "2026-12-25")  # written on a Friday
        self.assertEqual(due("water the plants every week"), "2026-12-19")
        self.assertEqual(due("water the plants every week", due="2026-12-22"), "2026-12-22")

    def test_a_split_never_hides_that_it_did_not_happen(self):
        row = {"quote": "called Mum", "action": "contact", "person": "Mum", "date": ""}
        done, bad = trackers.apply("relationships", tasks.empty(), [row], "called Mum", DAY, DAY, "Haven't walked Milo or called Mum")
        self.assertEqual((done, len(bad)), ([], 1))


class Trackers(unittest.TestCase):
    def track(self, key, reply, *rows, state=None, when=DAY, day=None):
        state = state or tasks.empty()
        return state, *trackers.apply(key, state, [{"date": "", **r} for r in rows], reply, when, day)

    def test_health_numbers_must_be_in_your_words(self):
        row = lambda quote, kind, amount, unit="": {"quote": quote, "kind": kind, "amount": amount, "unit": unit}
        reply = "weight 70 kg, 8.4k steps, ate 1,900"
        state, done, bad = self.track("health", reply, row("weight 70 kg", "weight", 70, "kg"), row("8.4k steps", "steps", 8400), row("ate 1,900", "calories_in", 1900),
                                      row("8.4k steps", "calories_out", 2200))
        self.assertEqual(state["track"]["days"]["2026-12-18"], {"weight": 154.3, "steps": 8400, "calories_in": 1900})
        self.assertEqual((len(done), len(bad)), (3, 1))

    def test_house_score_falls_as_jobs_wait(self):
        state, done, bad = self.track("housekeeping", "took out the trash", {"quote": "took out the trash", "chore": "trash"}, {"quote": "took out the trash", "chore": "garage"})
        score = lambda n: trackers.house(state["track"], DAY + timedelta(days=n))[0]
        self.assertEqual((len(done), len(bad)), (1, 1))
        self.assertEqual((score(0), score(3), score(6), score(30)), (100, 70, 0, 0))
        self.assertIsNone(trackers.house({}, DAY)[0])  # never reported isn't the same as dirty
        self.assertEqual([c["id"] for c in trackers.due_chores(state["track"], DAY + timedelta(days=3))], ["trash"])

    def test_food_moves_between_fridge_and_list(self):
        row = lambda action, item, **kw: {"quote": item, "action": action, "item": item, "amount": "", "use_by": "", **kw}
        reply = "eggs milk spinach rice"
        state, _, bad = self.track("kitchen", reply, row("need", "eggs"), row("have", "milk", use_by="2026-12-19"), row("have", "spinach"), row("need", "rice"))
        self.assertEqual(bad, [])
        self.track("kitchen", reply, row("have", "eggs"), row("out", "milk"), row("bad", "spinach"), state=state)
        past, soon, fresh = trackers.food(state["track"], DAY)
        self.assertEqual(([i["name"] for i in past], [i["name"] for i in soon], [i["name"] for i in fresh]), ([], ["spinach"], ["egg"]))
        self.assertEqual([i["name"] for i in state["track"]["list"]], ["rice", "milk"])
        self.assertEqual([i["name"] for i in trackers.food(state["track"], DAY + timedelta(days=1))[0]], ["spinach"])
        self.track("kitchen", reply, row("gone", "spinach"), state=state)
        self.assertEqual(len(state["track"]["wasted"]), 1)

    def test_things_that_did_not_happen_are_not_tracked(self):
        for text, quote, undone in (
                ("Haven't called Mum yet, will do Sunday", "called Mum", True), ("Haven\u2019t called Mum yet", "Haven\u2019t called Mum yet", True),
                ("didn't walk Milo", "walk Milo", True), ("I'll call Mum tomorrow", "call Mum", True), ("need to do the laundry", "do the laundry", True),
                ("Talked to Mum tomorrow's plan aside", "nothing", False),
                ("did the laundry but didn't call Mum", "did the laundry", False), ("Didn't call Leo, called Mum", "called Mum", False),
                ("Walked Milo and did the laundry. Haven't called Mum.", "Walked Milo", False), ("Walked Milo, didn't call Mum", "Walked Milo, didn't call Mum", False),
                ("called Mum, need to call Leo", "called Mum", False), ("Walked Milo and did the laundry. Haven't called Mum.", "Walked Milo and did the laundry.", False), ("practised recall, it didn't go well", "practised recall", False)):
            self.assertEqual(trackers.not_done(quote, text), undone, text)
        state, done, bad = self.track("relationships", "Haven't called Mum yet", {"quote": "called Mum", "action": "contact", "person": "Mum", "how": "call"})
        self.assertEqual((state["track"], done, len(bad)), ({}, [], 1))

    def test_training_builds_by_the_day(self):
        row = {"quote": "practised recall", "kind": "training", "minutes": 0, "skill": "Recall", "result": "good", "percent": -1, "note": "Good."}
        walk = {"quote": "two walks", "kind": "walk", "minutes": 0, "skill": "", "result": "", "percent": -1, "note": ""}
        state, done, _ = self.track("pets", "practised recall, two walks", row, row, walk, walk)
        self.assertEqual((state["track"]["skills"]["recall"]["level"], len(state["track"]["walks"])), (6, 2))
        self.track("pets", "practised recall", row, state=state, day=DAY - timedelta(days=1))
        self.assertEqual(state["track"]["skills"]["recall"]["level"], 12)

    def test_people_drift_and_come_back(self):
        row = lambda action, **kw: {"quote": "talked to Priya", "action": action, "person": "Priya", "how": "call", "relation": "", "every_days": 7, "level": -1, **kw}
        state, _, bad = self.track("relationships", "talked to Priya", row("contact"), {**row("contact"), "person": "Zed"})
        priya, later = state["track"]["people"]["Priya"], lambda n: DAY + timedelta(days=n)
        self.assertEqual(len(bad), 1)
        self.assertEqual(trackers.drifting(state["track"], later(7)), [])
        self.assertEqual(trackers.drifting(state["track"], later(8)), [(8, "Priya")])
        levels = [trackers.love(priya, later(n)) for n in (0, 5, 10, 200)]
        self.assertEqual(levels, sorted(levels, reverse=True))
        self.track("relationships", "talked to Priya", row("contact"), state=state, when=later(10))
        self.assertGreater(trackers.love(priya, later(10)), levels[2])

    def test_dates_must_be_recent_and_never_in_the_future(self):
        for day in ("2026-12-19", "2026-01-01", "Sunday"):
            _, done, bad = self.track("housekeeping", "did the laundry", {"quote": "did the laundry", "chore": "laundry", "date": day})
            self.assertEqual((done, len(bad)), ([], 1), day)

    def test_every_tracker_shows_up_in_emails_and_on_the_board(self):
        import preview_moods
        with tempfile.TemporaryDirectory() as d:
            team = preview_moods.sample(d)
            for key in trackers.KEYS:
                m = team[key]
                self.assertEqual(trackers.needs_you(key, m.state, DAY), key != "money", key)  # savings alone is never a reason to write
                page = layout.build_morning(m, DAY, "me@example.com", "<a@b>", "", {"mood": "steady", "went_well": [], "noticed": []}, "Note.")[1]
                self.assertTrue(any(f"== {title} ==" in page for title, found in trackers.lines(key, m.state, DAY) if found), key)
                json.dumps(trackers.blocks(key, m.state, DAY))
                self.assertEqual(trackers.blocks(key, tasks.empty(), DAY)[0]["type"], "empty")

    def test_the_ai_never_sees_the_numbers_when_writing_notes(self):
        state = tasks.empty() | {"track": {"days": {"2026-12-17": {"weight": 154.3}}}}
        self.assertNotIn("154", voice.morning_facts(state, DAY, 3)[1])


class Activity(unittest.TestCase):
    def test_every_change_is_logged_with_its_time(self):
        state = tasks.empty() | {"prefix": "W"}
        tasks.note(state, "added", "W1 Book flights: added (medium priority)", "your reply of Fri 18 Dec")
        tasks.note(state, "not recorded", 'Not recorded: "x" (it was too vague)')
        self.assertEqual([x["kind"] for x in state["activity"]], ["added", "not recorded"])
        self.assertRegex(state["activity"][0]["at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d$")
        for _ in range(tasks.KEEP_ACTIVITY + 5):
            tasks.note(state, "run", "Morning run")
        self.assertEqual(len(state["activity"]), tasks.KEEP_ACTIVITY)
        self.assertEqual([tasks.kind_of(x) for x in ("W2 A: added (low priority)", "P1 Walk: done, next due 2026-12-19", "W1 B: due moved to Friday")], ["added", "done", "changed"])

    def test_the_board_lists_activity_newest_first(self):
        with tempfile.TemporaryDirectory() as d:
            team = teams.Team(Path(d), SETTINGS)
            team["work"].state["activity"] = [{"at": "2026-12-18T22:09:00", "kind": "added", "text": "W1 A: added", "source": ""}]
            team.office.state["activity"] = [{"at": "2026-12-18T08:04:00", "kind": "run", "text": "Morning run: 3 emails sent", "source": ""}]
            found = website.board(team, DAY, datetime(2026, 12, 18, 22))["activity"]
        self.assertEqual([(x["who"], x["time"]) for x in found], [("Work", "10:09 PM"), ("Main manager", "8:04 AM")])


class Notes(unittest.TestCase):
    def test_notes_are_off_unless_set_and_never_break_a_run(self):
        import notify
        with mock.patch("urllib.request.urlopen") as sent:
            self.assertFalse(notify.post({}, "x"))
            self.assertFalse(notify.post({"notify": {"webhook": ""}}, "x"))
            self.assertFalse(notify.post({"notify": {"webhook": "http://example.com/hooks/1"}}, "x"))  # never over plain http
            sent.assert_not_called()
            sent.side_effect = OSError("offline")
            self.assertFalse(notify.post({"notify": {"webhook": "https://example.com/hooks/1"}}, "Morning run started."))
            body = json.loads(sent.call_args[0][0].data)
            self.assertTrue(body["text"].endswith("Morning run started."))


class Saving(unittest.TestCase):
    def test_round_trip_and_backups(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "tasks.json"
            for n in range(35):
                book = tasks.TaskFile(path)
                book.state["tasks"].append(task(n + 1, "Caf\u00e9"))
                book.save()
            book.save()  # nothing changed, so no extra backup
            self.assertEqual(len(tasks.TaskFile(path).state["tasks"]), 35)
            saved = sorted((Path(d) / "backups").iterdir())
            self.assertEqual(len(saved), 30)
            self.assertEqual(len(json.loads(saved[-1].read_text("utf-8"))["tasks"]), 34)


class FakeGmail:
    def __init__(self):
        self.sent, self.replies, self.fail_after, self.filed = [], [], None, []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def send_to_self(self, subject, text, page, message_id, images=None, sender=""):
        if self.fail_after is not None and len(self.sent) >= self.fail_after:
            raise OSError("test: connection lost")
        self.sent.append((subject, text, page, message_id, sender))

    def locate_sent(self, message_id):
        n = next((n for n, s in enumerate(self.sent) if s[3] == message_id), None)
        return None if n is None else (f"9{n}", f"8{n}")

    def file_away(self, gmids, label):
        self.filed += [(g, label) for g in gmids]
        return list(gmids)

    def own_replies(self, thrid, code):
        return [("9" + thrid[1:], "the task email itself", "")] + [r[1:] for r in self.replies if r[0] == thrid]


class FakeBrain:
    def __init__(self):
        self.answers, self.up, self.read, self.planned = {}, True, [], []
        self.reply_note, self.routes, self.routed, self.whole = None, {}, 0, []

    def check(self):
        if not self.up:
            raise ModelUnavailable("test: off")

    def route(self, sentences, wanted, managers, written_to=None):
        """By sentence number, or by the words in the sentence."""
        self.routed += 1
        if self.routes is None:
            return None
        found = {n: self.routes.get(n, [k for word, keys in self.routes.items() if isinstance(word, str) and word in sentences[n - 1]
                                        for k in keys])
                 for n in wanted}
        return {n: keys if isinstance(keys, dict) else dict.fromkeys(keys, "") for n, keys in found.items()}

    def read_reply(self, text, state, when, manager=None, whole="", others=()):
        self.read.append((manager.key, text))
        self.whole.append(whole)
        return self.answers.get((manager.key, text))

    def note(self, system, facts, usable):
        return self.reply_note if self.reply_note and usable(self.reply_note) else None

    def plan(self, system, facts, listed):
        self.planned.append([t["id"] for t in listed])
        return {"note": self.reply_note or "", "briefings": [
            {"id": t["id"], "context": f"About {t['title']}.", "first_step": "Open it."} for t in listed]}


class WholeRun(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        self.patches = [mock.patch.object(agent, "DATA", self.root),
                        mock.patch.object(agent, "day_ending", return_value=date.today())]  # whatever time the tests run
        for p in self.patches:
            p.start()
        self.gmail, self.brain = FakeGmail(), FakeBrain()
        self.brain.routes = {"eport": ["work"], "Milo": ["pets"], "slides": ["work"]}
        team, today = self.team(), date.today().isoformat()
        team["work"].state.update(tasks=[task(1, "Quarterly report", id="W1"), task(2, "Slides", id="W2")], next_id=3)
        team["pets"].state.update(tasks=[repeating("P", 1, "Feed Milo", "daily", today)], next_id=2)
        team.save()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.dir.cleanup()

    def team(self):
        return teams.Team(self.root, SETTINGS)

    def morning(self, **kw):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            agent.morning(self.team(), dict(CONFIG), lambda: self.gmail, self.brain, **kw)
        return out.getvalue()

    def evening(self, **kw):
        with contextlib.redirect_stdout(io.StringIO()):
            agent.evening(self.team(), dict(CONFIG), lambda: self.gmail, self.brain, **kw)

    def say(self, text, gmid="701", to=None):
        thread = f"8{len(self.gmail.sent) - 1}" if to is None else f"8{to}"  # the latest email, unless told otherwise
        self.gmail.replies.append((thread, gmid, text + "\n\nOn Fri, 18 Dec 2026 at 08:00, Me <me@example.com> wrote:\n> Today",
                                   f"{datetime.now():%a, %d %b %Y} 21:00:00 {datetime.now().astimezone():%z}"))

    def answers(self, key, text, *changes, unclear=()):
        self.brain.answers[key, text] = {"changes": list(changes), "unclear": list(unclear)}

    def status(self, key, n=0):
        return self.team()[key].state["tasks"][n]["status"]

    def test_full_day(self):
        self.morning()
        self.assertEqual([s[4] for s in self.gmail.sent], ["Work manager", "Pets manager", "Main manager"])
        work, pets, main = (s[1] for s in self.gmail.sent)
        self.assertIn("About Quarterly report.", work)
        self.assertNotIn("Milo", work)
        self.assertNotIn("report", pets.split("Report back")[0])
        self.assertIn("Pets: 1 task for today", main)

        self.say("Report done. Milo is fed.")
        self.answers("work", "Report done.", change("complete", "Report done", task_id="W1"))
        self.answers("pets", "Milo is fed.", change("complete", "Milo is fed", task_id="P1"))
        self.evening()
        self.assertEqual(self.brain.read, [("work", "Report done."), ("pets", "Milo is fed.")])
        self.assertEqual(self.brain.whole[0], "Report done. Milo is fed.")
        self.assertEqual(self.status("work"), "done")
        feed = self.team()["pets"].state["tasks"][0]
        self.assertEqual((feed["status"], feed["due"]), ("todo", (date.today() + timedelta(days=1)).isoformat()))
        self.assertEqual(len(self.gmail.sent), 4)  # one night email for everything
        subject, text, _, _, sender = self.gmail.sent[3]
        self.assertEqual(sender, "Main manager")
        self.assertEqual("🦉 Main manager · Good night, well done today", subject)
        for line in ("Work: Quarterly report", "Pets: Feed Milo"):
            self.assertIn(line, text)
        self.assertIn("Quarterly report", (self.root / "dashboard.html").read_text("utf-8"))

        self.evening()  # the same reply is never read twice, and the night email isn't repeated
        self.assertEqual((len(self.brain.read), len(self.gmail.sent)), (2, 4))
        day = self.team()["work"].state["days"][date.today().isoformat()]
        self.assertEqual((day["planned"], day["finished"], day["replied"]), (["W1", "W2"], ["W1"], True))

    def test_each_manager_has_his_own_file(self):
        saved = {p.name for p in (self.root / "managers").glob("*.json")}
        self.assertEqual(saved, {"work.json", "pets.json"})
        self.assertNotIn("Milo", (self.root / "managers" / "work.json").read_text("utf-8"))

    def test_one_manager_failing_does_not_hold_up_the_others(self):
        self.morning()
        self.say("Report done. Milo is fed.")
        self.answers("pets", "Milo is fed.", change("complete", "Milo is fed", task_id="P1"))
        self.evening()
        self.answers("work", "Report done.", change("complete", "Report done", task_id="W1"))
        self.evening()
        self.assertEqual([key for key, _ in self.brain.read], ["work", "pets", "work"])
        self.assertEqual((self.status("work"), self.brain.routed), ("done", 1))
        self.assertEqual(len(self.team()["pets"].state["done_log"]), 1)

    def test_an_interrupted_morning_carries_on_without_repeats(self):
        self.gmail.fail_after = 1
        with self.assertRaises(OSError):
            self.morning()
        self.gmail.fail_after = None
        self.morning()
        self.morning()
        self.assertEqual([s[4] for s in self.gmail.sent], ["Work manager", "Pets manager", "Main manager"])

    def test_a_vague_reply_to_one_manager_is_his(self):
        self.morning()
        self.say("All done!", to=1)
        self.evening()
        self.assertEqual(self.brain.read, [("pets", "All done!")])

    def test_unsure_parts_are_asked_about(self):
        self.morning()
        self.say("Sort out the thing")
        self.evening()
        self.morning(force=True)
        for sent in (self.gmail.sent[3], self.gmail.sent[-1]):
            self.assertIn('Which manager should handle this? "Sort out the thing"', sent[1])

    def test_a_managers_question_comes_back_in_his_own_email(self):
        self.morning()
        self.say("slides: fixed it")
        self.answers("work", "slides: fixed it", unclear=["Which one did you fix?"])
        self.evening()
        self.morning(force=True)
        self.assertIn("Work: Which one did you fix?", self.gmail.sent[3][1])
        self.assertIn("Which one did you fix?", self.gmail.sent[4][1])
        self.assertNotIn("Which one did you fix?", self.gmail.sent[5][1])

    def test_small_talk_still_counts_as_an_update(self):
        self.morning()
        self.brain.routes = {1: ["none"]}
        self.say("Long day, sorry")
        self.evening()
        self.assertIn("Today counted", self.gmail.sent[3][1])

    def test_night_email_without_an_update_is_kind(self):
        self.morning()
        self.evening()
        self.assertIn("Thinking of you tonight", self.gmail.sent[3][1])
        self.assertNotIn("overdue", self.gmail.sent[3][1].lower())

    def test_empty_list_gets_one_email_that_asks_for_tasks(self):
        team = self.team()
        team["work"].state["tasks"], team["pets"].state["tasks"] = [], []
        team.save()
        self.morning()
        self.assertEqual(len(self.gmail.sent), 1)
        self.assertIn("Your list is empty", self.gmail.sent[0][1])

    def test_several_replies_in_order(self):
        self.morning()
        self.say("slides done", "702")
        self.say("Report done", "701")
        self.answers("work", "slides done", change("complete", "slides done", task_id="W2"))
        self.answers("work", "Report done", change("complete", "Report done", task_id="W1"))
        self.evening()
        self.assertEqual([r[1] for r in self.brain.read], ["Report done", "slides done"])
        self.assertEqual((self.status("work"), self.status("work", 1)), ("done", "done"))

    def test_model_off_keeps_the_reply_and_still_sends(self):
        self.brain.up = False
        with mock.patch.object(agent.shutil, "which", return_value=None):
            self.morning()
            self.assertIn("No details recorded yet", self.gmail.sent[0][1])
            self.say("Report done")
            self.answers("work", "Report done", change("complete", "Report done", task_id="W1"))
            self.evening()
        self.assertEqual((self.status("work"), len(self.gmail.sent)), ("todo", 4))
        self.assertTrue(self.team().office.state["notices"])
        self.assertEqual(self.gmail.filed, [])  # not recorded yet, so it stays in the inbox
        self.brain.up = True
        self.evening()
        self.assertEqual(self.status("work"), "done")
        self.assertEqual(self.gmail.filed, [("701", "Processed")])
        self.evening()
        self.assertEqual(len(self.gmail.filed), 1)  # filed once

    def test_unreadable_parts_give_up_after_three_tries(self):
        self.morning()
        self.say("Report gibberish")
        for _ in range(5):
            self.evening()
        self.assertEqual(len(self.brain.read), 3)
        self.assertIn("couldn't understand", self.team()["work"].state["notices"][0])
        self.assertEqual(self.team().office.state["routes"], {})

    def test_blank_form_is_ignored(self):
        self.morning()
        self.say("\n\n".join(f"{m.name}:" for m in self.team().managers))
        self.evening()
        self.assertEqual((self.brain.read, self.team().office.state["notices"]), ([], []))

    def test_dry_runs_change_nothing(self):
        self.morning()
        self.say("Report done")
        self.answers("work", "Report done", change("complete", "Report done", task_id="W1"))
        files = lambda: {p.name: p.read_bytes() for p in [*self.root.glob("*.json"), *(self.root / "managers").glob("*.json")]}
        before = files()
        self.assertIn("Dry run", self.morning(dry_run=True))
        self.evening(dry_run=True)
        self.assertEqual((files(), len(self.gmail.sent)), (before, 3))

    def test_notes_are_used_only_if_they_stick_to_the_facts(self):
        self.brain.reply_note = "I want this moving before anything else today. Start on it now."
        self.morning()
        self.assertIn(self.brain.reply_note, self.gmail.sent[0][1])
        self.brain.reply_note = "You have ignored me for 47 days and I want this finished right now."
        team = self.team()
        for m in team.managers:
            m.state["voice"] = {}
        team.office.state["voice"] = {}
        team.save()
        self.morning(force=True)
        self.assertNotIn("47", "".join(s[1] for s in self.gmail.sent))

    def test_emails_escape_task_text(self):
        team = self.team()
        team["work"].state["tasks"][0]["title"] = "<script>x</script>"
        team.save()
        self.morning()
        self.assertNotIn("<script>", "".join(s[2] for s in self.gmail.sent))

    def test_the_inbox_digest_will_skip_every_email(self):
        self.morning()
        self.evening()
        for subject, *_, message_id, _ in self.gmail.sent:
            self.assertRegex(subject, r"^\S+ [^·]+ manager · ")
            self.assertNotIn("Inbox", subject)
            self.assertTrue(message_id.endswith("@work-manager.local>"))


class Website(unittest.TestCase):
    def setUp(self):
        with tempfile.TemporaryDirectory() as d:
            team = teams.Team(Path(d), SETTINGS)
            team["work"].state["tasks"] = [task(1, "Secret merger </script>", id="W1", details="Call Sam"),
                                           task(2, "Plan", id="W2", status="done", completed="2026-12-18")]
            team["pets"].state.update(tasks=[repeating("P", 1, "Feed Milo", "daily", "2026-12-18")],
                                      done_log=[{"id": "P1", "title": "Feed Milo", "date": "2026-12-17"}])
            self.data = website.board(team, DAY, datetime(2026, 12, 18, 22))

    def test_every_manager_has_a_page_with_only_his_tasks(self):
        pages = {m["key"]: m for m in self.data["managers"]}
        self.assertEqual(len(pages), 11)
        self.assertEqual([t["title"] for t in pages["pets"]["open"]], ["Feed Milo"])
        self.assertEqual((pages["pets"]["chart"][-2:], pages["work"]["chart"][-2:]), ([1, 0], [0, 1]))
        self.assertNotIn("Housekeeping", website.public_page(self.data, "correct horse battery"))

    def test_locked_page_round_trip(self):
        page = website.public_page(self.data, "correct horse battery")
        for text in ("Secret", "merger", "Call Sam"):
            self.assertNotIn(text, page)
        payload = website.encrypt(self.data, "correct horse battery")
        self.assertEqual(website.decrypt(payload, "correct horse battery"), self.data)
        with self.assertRaises(website.SiteError):
            website.decrypt(payload, "wrong")

    def test_readable_page_is_refused(self):
        with self.assertRaises(website.SiteError):
            website.check_private(website.local_page(self.data), self.data, "x")
        page = website.public_page(self.data, "correct horse battery") + "<p>Call Sam</p>"
        with self.assertRaises(website.SiteError):
            website.check_private(page, self.data, "correct horse battery")

    def test_local_page_cannot_be_broken_by_task_text(self):
        self.assertEqual(website.local_page(self.data).count("</script>"), 1)

    def test_publish_keeps_one_commit_and_protects_other_repositories(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            git = lambda where, *a: subprocess.run(["git", "-C", str(where), *a], capture_output=True, text=True, check=True).stdout.strip()
            remote, folder = Path(d) / "remote.git", Path(d) / "site-repo"
            remote.mkdir()
            git(remote, "init", "-q", "--bare", "-b", "main")
            code = Path(d) / "code"  # the program's own code on main, which publishing must leave alone
            git(d, "init", "-q", "-b", "main", str(code))
            (code / "agent.py").write_text("print()")
            git(code, "add", "-A")
            git(code, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "code")
            git(code, "push", "-q", str(remote), "main")
            website.publish("one", str(remote), folder)
            website.publish("two", str(remote), folder)
            board = website.BRANCH
            self.assertEqual(git(remote, "rev-list", "--count", board), "1")
            self.assertEqual(git(remote, "show", f"{board}:index.html"), "two")
            self.assertEqual(set(git(remote, "ls-tree", "--name-only", board).split()), {"index.html", ".nojekyll", *website.APP})  # installs on a phone
            self.assertIn('"display": "standalone"', git(remote, "show", f"{board}:manifest.webmanifest"))
            self.assertEqual(git(remote, "log", "-1", "--format=%an %ae %cn", board), "Task board task-board@example.invalid Task board")
            self.assertEqual(git(remote, "show", "main:agent.py"), "print()")  # the code is untouched
            with self.assertRaises(website.SiteError):  # a board branch this folder didn't publish to
                website.publish("three", str(remote), Path(d) / "another")
            self.assertEqual(git(remote, "show", f"{board}:index.html"), "two")

    def test_the_board_is_an_app(self):
        page = website.public_page(self.data, "correct horse battery")
        for needed in ('rel="manifest" href="manifest.webmanifest"', 'rel="apple-touch-icon"', "worker-src 'self'", "manifest-src 'self'", 'register("sw.js")'):
            self.assertIn(needed, page)
        manifest = json.loads((Path(website.HERE) / "pwa" / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertEqual({i["sizes"] for i in manifest["icons"]}, {"192x192", "512x512"})
        self.assertTrue(all((Path(website.HERE) / "pwa" / n).stat().st_size for n in website.APP))

    def test_pages_address(self):
        self.assertEqual(website.pages_url("https://github.com/Me/my-board.git"), "https://me.github.io/my-board/")
        self.assertEqual(website.pages_url(""), "")


class Safety(unittest.TestCase):
    def test_only_local_models(self):
        for model in ({"name": "m", "url": "https://example.com"}, {"name": "m:cloud", "url": "http://localhost:1"}):
            with self.assertRaises(ModelUnavailable):
                Brain({"model": model})

    def test_mail_module_cannot_delete(self):
        source = Path(mail.__file__).read_text("utf-8")
        for word in ('"MOVE"', '"COPY"', "EXPUNGE", "Deleted", "Trash", ".delete(", "readonly=False"):
            self.assertNotIn(word, source)
        # The only change it may make: add its own label and take the Inbox label off.
        self.assertEqual(re.findall(r'uid\("STORE", \w+, "([^"]+)", ([^)]*\))', source), [("+X-GM-LABELS", 'f"({name})'), ("-X-GM-LABELS", '"(\\\\Inbox)')])

    def test_quoted_email_is_not_read(self):
        self.assertEqual(replies.own_text("done\n\nOn Fri, Dec 18, 2026 at 8:00 AM Me <m@x.com> wrote:\n> 1. Report"), "done")


class Game(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.team = teams.Team(Path(folder.name), SETTINGS)
        self.work = self.team["work"].state

    def done(self, n, day, due="", priority="medium"):
        return {"id": f"W{n}", "title": f"Job {n}", "project": "", "priority": priority, "status": "done", "progress": 100, "due": due, "details": "",
                "notes": [], "briefing": None, "created": day, "completed": day}

    def test_points_levels_and_bonus(self):
        self.work["tasks"] = [self.done(1, DAY.isoformat(), DAY.isoformat(), "high")]
        now = game.standing(self.team, DAY)
        self.assertEqual((now["total"], now["areas"]["work"]["today"], now["streak"]), (40, 40, 1))
        self.assertEqual(game.level(0)[0], 1)
        self.assertEqual(game.level(99), (1, 99, 100))
        self.assertEqual(game.level(100), (2, 0, 200))
        self.assertIn("First leaf", [b["name"] for b in now["badges"] if b["on"]])

    def test_points_survive_cleared_records_and_never_double(self):
        self.work["tasks"] = [self.done(1, DAY.isoformat())]
        first = game.standing(self.team, DAY)["total"]
        self.assertEqual(game.standing(self.team, DAY)["total"], first)
        self.work["tasks"] = []
        self.assertEqual(game.standing(self.team, DAY)["total"], first)

    def test_streak_forgives_one_gap_a_week(self):
        on = lambda *ago: {(DAY - timedelta(days=n)).isoformat(): 1 for n in ago}
        self.assertEqual(game.streak(on(1, 2, 3), DAY), 3)          # today isn't over yet
        self.assertEqual(game.streak(on(0, 1, 3, 4), DAY), 4)       # one gap
        self.assertEqual(game.streak(on(0, 2, 4, 5), DAY), 2)       # two gaps close together
        self.assertEqual(game.streak(on(0, 3, 4), DAY), 1)          # two days in a row missed
        self.assertEqual(game.streak({}, DAY), 0)

    def test_health_points_ignore_the_numbers(self):
        def total(**day):
            self.team["health"].state.pop("xp", None)
            self.team["health"].state["track"] = {"days": {DAY.isoformat(): day}}
            return game.standing(self.team, DAY)["areas"]["health"]["total"]
        self.assertEqual(total(calories_in=900, weight=120), total(calories_in=2600, weight=190))

    def test_empty_start_has_no_badges_and_draws(self):
        now = game.standing(self.team, DAY)
        self.assertEqual((now["level"], now["total"], now["new"]), (1, 0, []))
        self.assertFalse([b["name"] for b in now["badges"] if b["on"]])
        page = layout.build_overview(self.team, DAY, "me@example.com", "<a@b>", "", {"mood": "fresh", "went_well": [], "noticed": []}, "Note.")
        self.assertIn("Level 1: Seeker", page[1])


class Voice(unittest.TestCase):
    HARSH = re.compile(r"stops today|excuses|show me|no more|enough delay|better than this|you've got this|crush|lazy|fatal|stone cold|those eyes|won't clean itself|not wearing that", re.I)

    def test_nothing_harsh_anywhere(self):
        found = [*(x for lines in voice.MORNING.values() for x in lines), *(x for lines in voice.NIGHT.values() for x in lines), *voice.QUESTIONS,
                 *(m["headline"] + m["tag"] for m in layout.MOODS.values()), *(n["headline"] + n["tag"] for n in layout.NIGHTS.values()),
                 *(s[mood] for s in styles.STYLES.values() for mood in layout.MOODS), *voice.MOODS.values(), voice.BOSS, voice.CARER]
        self.assertEqual([x for x in found if self.HARSH.search(x.split("Never use these")[0])], [])

    def test_every_prompt_knows_her(self):
        prompt = voice.boss("Work manager", "calm", "stuck")
        self.assertIn(f"{me.P['me']['partner']} is her husband", prompt)
        self.assertIn("make the task smaller, move it, or let it go", prompt)
        self.assertNotIn("{", prompt)
        self.assertNotIn("$", voice.CARER.replace("{about}", me.about(goals=False)))  # goals stay out of the night note

    def test_profile_can_be_missing(self):
        found = me.load(Path(tempfile.mkdtemp()) / "none.toml")
        self.assertEqual((found["me"]["partner"], found["goals"]), ("their partner", []))


class Strength(unittest.TestCase):
    def row(self, quote, **r):
        return {"quote": quote, "date": "", "kind": "workout", "amount": 0, "unit": "", "activity": "", "minutes": 0, "sets": 0, "exercise": "", "climb": 0, **r}

    def test_workouts_lifts_hikes_sleep(self):
        state = tasks.empty()
        reply = "Did 30 minutes of strength, squats at 95 lb for 3 sets, a 4.2 mile hike with 900 ft up, slept 7.5 hours, energy 4"
        rows = [self.row(reply, activity="strength", minutes=30), self.row(reply, kind="lift", exercise="squat", amount=95, unit="lb", sets=3),
                self.row(reply, kind="hike", amount=4.2, unit="mi", climb=900), self.row(reply, kind="sleep", amount=7.5), self.row(reply, kind="energy", amount=4)]
        done, bad = trackers.apply("health", state, rows, reply, DAY, DAY)
        self.assertEqual(bad, [])
        track = state["track"]
        self.assertEqual((track["workouts"][0]["minutes"], track["lifts"]["squat"][0]["weight"], track["hikes"][0]["distance"], track["days"][DAY.isoformat()]), (30, 95, 4.2, {"sleep": 7.5, "energy": 4}))
        lines = dict(trackers.lines("health", state, DAY + timedelta(days=1)))["Your numbers"]
        self.assertTrue(lines[0].startswith("Workouts: 1"))
        self.assertTrue(any(b["type"] == "ring" and "workouts" in b["words"] for b in trackers.blocks("health", state, DAY)))

    def test_invented_ones_are_refused(self):
        state = tasks.empty()
        reply = "Went for a walk"
        rows = [self.row(reply, activity="strength"), self.row(reply, kind="lift", exercise="deadlift", amount=100), self.row(reply, activity="walk", minutes=45), self.row(reply, kind="hike", amount=3)]
        done, bad = trackers.apply("health", state, rows, reply, DAY, DAY)
        self.assertEqual((len(done), len(bad)), (0, 4))

    def test_weight_waits_a_week_and_comes_last(self):
        state = tasks.empty()
        trackers.apply("health", state, [self.row("weighed 150", kind="weight", amount=150), self.row("slept 8 hours", kind="sleep", amount=8)], "weighed 150, slept 8 hours", DAY, DAY)
        found = dict(trackers.lines("health", state, DAY + timedelta(days=1)))["Your numbers"]
        self.assertTrue(found[-1].startswith("Weight") and found[0].startswith("Sleep"))
        self.assertFalse(any(x.startswith("Weight") for x in dict(trackers.lines("health", state, DAY + timedelta(days=9)))["Your numbers"]))

    def test_points_never_depend_on_how_much(self):
        def xp(amount):
            folder = tempfile.mkdtemp()
            team = teams.Team(Path(folder), SETTINGS)
            reply = f"squats at {amount} lb"
            trackers.apply("health", team["health"].state, [self.row(reply, kind="lift", exercise="squat", amount=amount)], reply, DAY, DAY)
            return game.standing(team, DAY)["total"]
        self.assertEqual(xp(45), xp(225))


class Getting_to_know_her(unittest.TestCase):
    def go(self, key, rows, reply):
        state = tasks.empty()
        done, bad = trackers.apply(key, state, [{"quote": reply, "date": ""} | r for r in rows], reply, DAY, DAY)
        return state["track"], done, bad

    def test_pet_outings(self):
        track, done, bad = self.go("pets", [{"kind": "outing", "place": "the farmers market", "mood": "unsure", "note": "treats helped", "minutes": 0},
                                            {"kind": "outing", "place": "the vet", "mood": "calm", "note": "", "minutes": 0}], "Took Milo to the farmers market, she was unsure but treats helped")
        self.assertEqual((track["outings"][0]["mood"], len(bad)), ("unsure", 1))
        self.assertIn("Out in the world", dict(trackers.lines("pets", {"track": track}, DAY + timedelta(days=1))))
        self.assertTrue(any(b["type"] == "split" for b in trackers.blocks("pets", {"track": track}, DAY)))

    def test_marriage(self):
        partner = trackers.PARTNER
        reply = f"{partner} and I did a hike at Tiger Mountain. Left him a love note, and we talked about the budget for next year. Haven't planned his birthday yet."
        track, done, bad = self.go("marriage", [{"kind": "together", "way": "", "what": "a hike at Tiger Mountain"}, {"kind": "care", "way": "words", "what": "Left him a love note"},
                                                {"kind": "talk", "way": "", "what": "talked about the budget for next year"}, {"kind": "care", "way": "plan", "what": "a surprise trip"},
                                                {"kind": "care", "way": "plan", "what": "planned his birthday", "quote": "Haven't planned his birthday yet"}], reply)
        self.assertEqual([x["way"] for x in track["log"]], ["together", "words", "talk"])
        self.assertEqual(len(bad), 2)  # an invented thing, and something not done yet
        self.assertEqual(trackers.care(track, DAY), 62)
        self.assertEqual(trackers.care(track, DAY + timedelta(days=3)), 50)  # slips gently on quiet days
        self.assertTrue(trackers.needs_you("marriage", {"track": track}, DAY + timedelta(days=3)))
        self.assertFalse(trackers.needs_you("marriage", {"track": track}, DAY + timedelta(days=1)))
        kinds = {b["type"] for b in trackers.blocks("marriage", {"track": track}, DAY)}
        self.assertTrue({"meters", "split", "bars", "diary"} <= kinds)
        paraphrased, _, bad = self.go("marriage", [{"kind": "together", "way": "", "what": "Cook dosa with " + partner}], f"{partner} and I cooked dosa together.")
        self.assertEqual((paraphrased["log"][0]["what"], bad), (f"{partner} and I cooked dosa together", []))  # her words, not the model's
        self.assertNotIn(partner, trackers.known_words("relationships", {"track": {}}))
        self.assertIn(partner, trackers.known_words("marriage", {"track": {}}))

    def test_books_crafts_and_reflections(self):
        reply = "Read 30 pages of Piranesi and finished it! Knitted for 40 minutes. I think I want more quiet mornings."
        track, done, bad = self.go("growth", [{"kind": "read", "title": "Piranesi", "status": "finished", "pages": 30, "minutes": 0, "craft": ""},
                                              {"kind": "practice", "title": "", "status": "", "pages": 0, "minutes": 40, "craft": "knitting"},
                                              {"kind": "practice", "title": "", "status": "", "pages": 0, "minutes": 60, "craft": "singing"},
                                              {"kind": "read", "title": "Dune", "status": "reading", "pages": 0, "minutes": 0, "craft": ""}], reply)
        self.assertEqual((track["books"]["Piranesi"]["finished"], track["practice"][0]["minutes"], len(bad)), (DAY.isoformat(), 40, 2))
        state = {"track": track}
        trackers.apply("growth", state, [{"quote": "read 20 pages", "date": "", "kind": "read", "title": "", "status": "reading", "pages": 20, "minutes": 0, "craft": ""}], "read 20 pages", DAY, DAY)
        self.assertEqual(len(track["books"]), 1)  # nothing to guess: Piranesi is finished, so no book is being read
        types = [b["type"] for b in trackers.blocks("growth", state, DAY)]
        self.assertIn("columns", types)

    def test_savings_only_when_she_gives_a_total(self):
        track, done, bad = self.go("money", [{"kind": "savings", "amount": 12400}], "Savings are at 12,400 now")
        self.assertEqual(track["savings"][-1]["amount"], 12400)
        ring = trackers.blocks("money", {"track": track}, DAY)[0]
        self.assertEqual(ring["words"], f"$12,400 of ${me.P['money']['savings_goal']:,}")
        track, done, bad = self.go("money", [{"kind": "savings", "amount": 300}], "Spent 300 on groceries")
        self.assertEqual((track, len(bad)), ({}, 1))


class Reply_check(unittest.TestCase):
    def check(self, found, answer, now=datetime(2026, 12, 18, 14, 0)):
        folder = Path(tempfile.mkdtemp())
        team = teams.Team(folder, SETTINGS)
        calls = mock.MagicMock()
        with mock.patch.object(agent, "SNOOZE", folder / "snooze.json"), mock.patch.object(agent, "fetch_replies", return_value=found), \
                mock.patch.object(agent.alert, "ask", return_value=answer) as ask, mock.patch.object(agent, "read_replies", calls.read), \
                mock.patch.object(agent, "publish_safely", calls.publish), mock.patch.object(agent, "retry_later", calls.retry):
            results = [agent.check_replies(team, {"mail": {"reply_days": 3}}, contextlib.nullcontext, None, "", now=now),
                       agent.check_replies(team, {"mail": {"reply_days": 3}}, contextlib.nullcontext, None, "", now=now + timedelta(minutes=20))]
        return results, ask.call_count, calls

    def test_tasks_approved_in_the_inbox_digest_are_taken_in_by_the_check(self):
        folder = Path(tempfile.mkdtemp())
        team, taken = teams.Team(folder, SETTINGS), mock.MagicMock()
        (folder / "inbox" / "data").mkdir(parents=True)
        (folder / "inbox" / "data" / "handoff.json").write_text(json.dumps([{"id": "a1", "title": "Pay the water bill"}]), "utf-8")
        with mock.patch.object(agent, "SNOOZE", folder / "snooze.json"), mock.patch.object(agent, "fetch_replies", return_value=[]), \
                mock.patch.object(agent.inbox, "folder", return_value=folder / "inbox"), mock.patch.object(agent.alert, "ask", return_value=("run", 0)) as ask, \
                mock.patch.object(agent, "read_replies"), mock.patch.object(agent, "publish_safely"), mock.patch.object(agent, "add_email_tasks", taken):
            self.assertEqual(agent.check_replies(team, {"mail": {"reply_days": 3}}, contextlib.nullcontext, None, "", now=datetime(2026, 12, 18, 14)), "run")
        ask.assert_called_once_with(1)
        taken.assert_called_once()
        team.office.state["inbox_taken"] = ["a1"]
        self.assertEqual(agent.inbox.waiting_tasks(team, folder / "inbox"), 0)

    def test_nothing_new_asks_nothing(self):
        results, asked, calls = self.check([], ("run", 0))
        self.assertEqual((results, asked, calls.read.called), (["nothing", "nothing"], 0, False))

    def test_no_answer_or_start_runs(self):
        reply = [("1", "did the laundry", DAY, DAY, None)]
        results, asked, calls = self.check(reply, ("run", 0))
        self.assertEqual((results[0], calls.read.call_count, calls.publish.call_count), ("run", 2, 2))
        self.assertEqual(calls.publish.call_args[0][2], date(2026, 12, 18))  # still today: tomorrow is planned at the night run

    def test_snooze_holds_until_the_time_is_up(self):
        reply = [("1", "did the laundry", DAY, DAY, None)]
        results, asked, calls = self.check(reply, ("snooze", 30))
        self.assertEqual((results, asked, calls.read.called), (["snooze", "snoozed"], 1, False))
        calls.retry.assert_called_once_with(30)
        results, asked, calls = self.check(reply, ("snooze", 15))
        self.assertEqual(results, ["snooze", "snooze"])  # 20 minutes later, a 15-minute snooze is over, so it asks again

    def test_snooze_file(self):
        path = Path(tempfile.mkdtemp()) / "snooze.json"
        self.assertIsNone(agent.alert.snoozed_until(path))
        until = agent.alert.snooze(path, 60, datetime(2026, 12, 18, 9, 30))
        self.assertEqual(agent.alert.snoozed_until(path), until)
        agent.alert.wake(path)
        self.assertIsNone(agent.alert.snoozed_until(path))

    def test_no_screen_means_the_run_goes_ahead(self):
        with mock.patch.object(agent.alert, "_window", side_effect=RuntimeError):
            self.assertEqual(agent.alert.ask(2), ("run", 0))


if __name__ == "__main__":
    unittest.main()
