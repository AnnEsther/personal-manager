"""Makes data/samples/emails.html and board.html with made-up tasks, so you can look at every design."""
import base64
import json
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import game
import habits
import layout
import outfit
import tasks
import trackers
import team as teams
import voice
import website
from test_agent import SETTINGS, repeating, task

DAY = date(2026, 12, 18)
BOARD = "https://example.github.io/board/"
ADDRESS = "me@example.com"
# manager: (tasks, something finished yesterday, {task id: (context, first step)})
LISTS = {
    "work": ([task(1, "Finish quarterly sales report", id="W1", due="2026-12-18", priority="high", status="in progress", progress=70, project="Sales"),
              task(2, "Prepare slides for client demo", id="W2", due="2026-12-22", status="in progress", progress=50),
              task(3, "Get budget approval", id="W3", status="blocked")], "Fix the login bug",
             {"W1": ("The report is for Priya, and only the Q4 numbers are missing.", "Ask Priya for the Q4 numbers."),
              "W2": ("Half of the demo slides are done.", "Outline the slides that are left.")}),
    "health": ([repeating("H", 1, "Evening workout", "every 2 days", "2026-12-18", details="Legs and core, 30 minutes."), task(2, "Book dentist check-up", id="H2", due="2026-12-21")], "Morning stretch",
               {"H1": ("Today is legs and core, 30 minutes.", "Put your shoes by the door now."), "H2": ("A routine check-up.", "Call the clinic for a time.")}),
    "housekeeping": ([task(1, "Fix the dripping tap", id="HK1", due="2026-12-18", priority="high"), repeating("HK", 2, "Change the bedding", "weekly", "2026-12-18")], "Do the laundry",
                     {"HK1": ("The bathroom tap drips. You already have the new washer.", "Turn off the water under the sink.")}),
    "kitchen": ([task(1, "Plan next week's dinners", id="K1", due="2026-12-18"), task(2, "Buy rice and eggs", id="K2", due="2026-12-19")], "Bake the birthday cake",
                {"K1": ("Five dinners to choose, with one vegetarian night.", "List what needs using up in the fridge."), "K2": ("You've run out of both.", "Add them to today's shopping.")}),
    "pets": ([repeating("P", 1, "Walk Milo", "daily", "2026-12-18"), task(2, "Order flea treatment", id="P2", due="2026-12-20")], "Brush Milo",
             {"P2": ("Milo's last tablet is used up.", "Check the size on the old box.")}),
    "relationships": ([task(1, "Buy a birthday present for Leo", id="R1", due="2026-12-23", priority="high"), repeating("R", 2, "Call Mum", "weekly", "2026-12-18")], "Write to Priya",
                      {"R1": ("Leo mentioned wanting a board game.", "Pick two games to choose between.")}),
    "marriage": ([task(1, "Book a table for date night", id="MA1", due="2026-12-19", priority="high"), repeating("MA", 2, f"Ask {trackers.PARTNER} how his week really went", "weekly", "2026-12-18")],
                 "Plan the anniversary trip", {"MA1": ("Your last date night was three weeks ago.", "Pick two places he'd like and check Friday.")}),
    "money": ([task(1, "Pay the electricity bill", id="M1", due="2026-12-18", priority="high"), task(2, "Cancel the old streaming plan", id="M2", due="2026-12-20")], "File the tax receipts",
              {"M1": ("The bill arrived last week.", "Open the bill and check the amount."), "M2": ("You no longer use it.", "Sign in and find the plan page.")}),
    "growth": ([repeating("G", 1, "Read 20 pages", "daily", "2026-12-18"), task(2, "Finish lesson 4 of the drawing course", id="G2", status="in progress", progress=40)], "Write in the journal",
               {"G2": ("You stopped partway through the shading exercise.", "Open the lesson and set up your pencils.")}),
    "errands": ([task(1, "Return the parcel", id="E1", due="2026-12-18"), task(2, "Book the car's oil change", id="E2", due="2026-12-28")], "Renew the library card",
                {"E1": ("It's packed and needs dropping off.", "Put the parcel by the door."), "E2": ("It's due before the end of the month.", "Call the garage for a time.")}),
    "outfit": ([task(1, "Take the red blazer to the dry cleaner", id="O1", due="2026-12-19"), task(2, "Sew the button on the navy blazer", id="O2")], "Sort the sock drawer",
               {"O1": ("It has a coffee mark on the left sleeve.", "Put it by the front door."), "O2": ("The button is in the sewing box.", "Find thread that matches.")})}


def sample(folder):
    team = teams.Team(Path(folder), SETTINGS)
    for m in team.managers:
        items, done, briefs = LISTS[m.key]
        items = [dict(t) for t in items]
        for t in items:
            if t["id"] in briefs:
                t["briefing"] = {"for": tasks.fingerprint(t), "context": briefs[t["id"]][0], "first_step": briefs[t["id"]][1]}
        old = [task(90 + n, title, id=f"{m.prefix}{90 + n}", status="done", completed=(DAY - timedelta(days=d)).isoformat())
               for n, (title, d) in enumerate(((done, 1), ("Sort out last week's list", 3 + len(m.key) % 4)))]
        m.state["tasks"] = items + old
        habits.day_entry(m.state, DAY - timedelta(days=1)).update(planned=[old[0]["id"], items[0]["id"]], finished=[old[0]["id"]], replied=True)
        habits.day_entry(m.state, DAY).update(planned=[items[0]["id"]], finished=[old[0]["id"]], worked=[items[1]["id"]], replied=True)
        # Three months of made-up points, so the charts have something to show.
        m.state["xp"] = {(DAY - timedelta(days=d)).isoformat(): {"tasks": (d * 7 + len(m.key) * 5) % 4 * 10, "more": 5 * (d % 3), "tracked": 5 * (d % 4), "done": 1, "early": d % 9 == 0, "late": 0}
                         for d in range(1, 75) if (d * 5 + len(m.name) * 3) % (4 + len(m.key) % 5) < 2}
    track(team)
    dress(team)
    game.standing(team, DAY)
    won = team.office.state["badges"]
    for key in won:
        won[key] = (DAY - timedelta(days=9)).isoformat()
    won["team"] = DAY.isoformat()  # one new badge, to show what that looks like
    log = lambda state, at, kind, text, source="your reply of Thu 17 Dec": state.setdefault("activity", []).append({"at": at, "kind": kind, "text": text, "source": source})
    log(team.office.state, "2026-12-18T08:04:51", "run", "Morning run: 12 emails sent", "")
    log(team["work"].state, "2026-12-17T22:09:12", "done", "W3 Send the invoice to Dana: done")
    log(team["work"].state, "2026-12-17T22:09:12", "added", "W4 Book the team offsite: added (medium priority, due 2026-12-30)")
    log(team["health"].state, "2026-12-17T22:09:40", "tracked", "Workout: strength, 30 min, 3 sets")
    log(team["marriage"].state, "2026-12-17T22:10:05", "tracked", f"Together: cooked dosa together")
    log(team["kitchen"].state, "2026-12-17T22:10:20", "not recorded", 'Not recorded: "the usual stuff" (it was too vague)')
    log(team["errands"].state, "2026-12-17T15:42:03", "added", "E7 Renew the car registration: added (high priority, due 2026-12-28)", "your inbox digest")
    log(team.office.state, "2026-12-17T15:31:10", "run", "Reply check: found 1 new update", "")
    return team


def track(team):
    """Made-up tracker history."""
    ago = lambda n: (DAY - timedelta(days=n)).isoformat()
    wave = lambda n, size: (n * 37 % 11 - 5) * size
    team["health"].state["track"] = {"days": {ago(n): {
        "steps": 7400 + wave(n, 620), "calories_in": 1950 + wave(n, 45), "calories_out": 2180 + wave(n + 3, 50), "sleep": round(7 + wave(n, .12), 1), "energy": 3 + (n % 3 == 0) - (n % 7 == 4),
        **({"weight": round(150 + n * .09 + wave(n, .12), 1)} if n % 3 == 0 else {})} for n in range(28) if n % 9 != 5},
        "workouts": [{"date": ago(n), "activity": ("strength", "jump rope", "surya namaskar", "walk", "yoga")[n % 5], "minutes": 20 + n % 4 * 10, "sets": 0} for n in range(0, 56) if n % 7 in (0, 2, 4) or n % 11 == 1],
        "lifts": {"squat": [{"date": ago(n), "weight": 65 + (55 - n) // 2, "sets": 3} for n in range(0, 56, 5)], "deadlift": [{"date": ago(n), "weight": 85 + (55 - n) // 2, "sets": 3} for n in range(2, 56, 7)]},
        "hikes": [{"date": ago(n), "distance": d, "minutes": m, "climb": c} for n, d, m, c in ((2, 4.2, 140, 900), (9, 3.1, 95, 450), (16, 6.0, 210, 1600), (30, 2.5, 70, 300))]}
    last = {"trash": 1, "recycling": 4, "laundry": 2, "vacuum": 5, "mop": 16, "dust": 9, "dishes": 0, "counters": 1, "fridge-clean": 12, "living-tidy": 2,
            "bedroom1-sheets": 3, "bedroom1-tidy": 2, "bedroom2-sheets": 17, "bedroom2-tidy": 6, "bathroom1-toilet": 4, "bathroom1-shower": 9, "bathroom1-towels": 3,
            "bathroom2-toilet": 6, "bathroom2-shower": 5, "patio1-sweep": 8, "patio1-wipe": 21, "patio2-sweep": 25}
    team["housekeeping"].state["track"] = {"done": {k: [ago(n + 21), ago(n + 7), ago(n)] if k == "trash" else [ago(n)] for k, n in last.items()}}
    food = lambda name, left, guess=True, amount="": {"name": name, "amount": amount, "added": ago(3), "use_by": ago(-left), "guess": guess}
    team["kitchen"].state["track"] = {
        "stock": [food("yogurt", -1, False), food("spinach", 0, False), food("chicken", 1, True, "2 lb"), food("strawberry", 2), food("milk", 5, False), food("cheese", 14), food("egg", 19, True, "a dozen"), food("carrot", 22)],
        "list": [{"name": n, "amount": a, "added": ago(0)} for n, a in (("rice", "5 lb"), ("banana", ""), ("olive oil", ""), ("bread", ""))], "wasted": [{"name": "lettuce", "date": ago(6)}]}
    logs = {"recall": [(12, "okay", "Came back from the gate."), (9, "good", "Three out of three."), (5, "good", ""), (1, "good", "Ignored a squirrel!")],
            "loose leash": [(10, "hard", "Pulled near the park."), (4, "okay", ""), (1, "okay", "Better on the way home.")], "stay": [(3, "good", "Held it for 20 seconds.")]}
    start, skills = {"recall": 40, "loose leash": 20, "stay": 55}, {}
    for name, found in logs.items():
        level, log = start[name], []
        for n, result, note in found:
            level += {"good": 6, "okay": 4, "hard": 2}[result]
            log.append({"date": ago(n), "minutes": 10, "result": result, "note": note, "level": level})
        skills[name] = {"level": level, "log": log}
    team["pets"].state["track"] = {"walks": [{"date": ago(n), "minutes": 25 + n * 13 % 20} for n in range(14) for _ in range(1 + (n % 3 == 0)) if n != 6], "skills": skills,
                                   "outings": [{"date": ago(n), "place": p, "mood": m, "note": h} for n, p, m, h in ((1, "the farmers market", "unsure", "treats and distance from the crowd"), (4, "Marymoor park", "calm", "her ball"),
                                               (8, "a pet store", "stressed", "leaving early"), (12, "a quiet cafe patio", "calm", "a mat to settle on"), (19, "the lake trail", "unsure", ""), (26, "Marymoor park", "calm", "her ball"))]}
    people = (("Mum", "mother", 7, [1, 8, 15]), ("Priya", "friend", 14, [4, 20]), ("Leo", "brother", 14, [11, 30]), ("Dana", "friend", 30, [24]), ("Aunt Rosa", "aunt", 30, [47]), ("Sam", "old roommate", 30, [96]), ("Grandpa", "grandfather", 7, [0, 6, 13]))
    team["relationships"].state["track"] = {"people": {n: {"relation": r, "every": e, "log": [{"date": ago(d), "how": "call"} for d in sorted(days, reverse=True)],
                                                           "set": {"level": 70, "date": ago(max(days))}} for n, r, e, days in people}}
    team["marriage"].state["track"] = {"log": [{"date": ago(n), "kind": k, "way": w, "what": x} for n, k, w, x in sorted((
        (4, "together", "together", "cooked dosa together"), (5, "care", "words", "left him a love note"), (6, "together", "together", "a hike at Rattlesnake Ledge"),
        (8, "talk", "talk", "talked about next year's plans"), (9, "care", "help", "picked up his dry cleaning"), (13, "together", "together", "game night"),
        (15, "care", "gift", "bought him the book he wanted"), (17, "care", "affection", "long hug after his hard day"), (21, "together", "together", "a film and pizza"),
        (24, "care", "plan", "planned a surprise dinner"), (40, "together", "together", "a trip to the coast")), reverse=True)]}
    team["growth"].state["track"] = {"books": {"Piranesi": {"started": ago(40), "finished": ago(22), "log": [{"date": ago(n), "pages": 30, "minutes": 0} for n in range(40, 22, -3)]},
                                               "The Name of the Wind": {"started": ago(20), "finished": "", "log": [{"date": ago(n), "pages": 25, "minutes": 0} for n in range(20, 0, -2)]},
                                               "Deep Learning (Goodfellow)": {"started": ago(30), "finished": "", "log": [{"date": ago(n), "pages": 0, "minutes": 45} for n in range(30, 0, -6)]},
                                               "Mythos": {"started": ago(90), "finished": ago(60), "log": [{"date": ago(60), "pages": 40, "minutes": 0}]}},
                                     "practice": [{"date": ago(n), "craft": ("knitting", "watercolour", "study", "writing", "singing")[n % 5], "minutes": 20 + n % 3 * 15} for n in range(30) if n % 4 != 3],
                                     "reflections": [{"date": ago(3), "text": "I feel most like myself outdoors, with a book in my bag and nowhere to be."}]}
    team["money"].state["track"] = {"savings": [{"date": ago(n), "amount": 18400 - n * 60} for n in (150, 120, 90, 60, 30, 3)]}


def dress(team):
    """A made-up wardrobe, and a day with a party in the evening."""
    ago = lambda n: (DAY - timedelta(days=n)).isoformat()
    o = team["outfit"].state
    rows = (("black skinny jeans", 3, "casual", 4), ("blue straight jeans", 3, "casual", 2), ("grey wool trousers", 3, "smart", 9), ("black satin skirt", 2, "smart", 20),
            ("white silk blouse", 2, "smart", 8), ("grey striped tee", 2, "casual", 5), ("emerald wrap top", 2, "smart", 12), ("white tee", 2, "casual", 1), ("black turtleneck", 3, "casual", 6),
            ("burgundy wrap dress", 3, "smart", 40), ("cream knit sweater", 4, "casual", 7), ("navy blazer", 3, "smart", 11), ("camel wool coat", 5, "smart", 1), ("black rain jacket", 4, "casual", 15),
            ("black ankle boots", 3, "smart", 3), ("white sneakers", 2, "casual", 1), ("black heels", 2, "smart", 25), ("cream scarf", 3, "casual", 9))
    clothes = {n: {"kind": outfit.kind_of(n, "other"), "warmth": w, "style": s, "clean": n not in ("white tee", "blue straight jeans"), "worn": 0, "wears": 3, "last": ago(d), "feels": [], "added": ago(60)} for n, w, s, d in rows}
    for n, f in (("burgundy wrap dress", ["love", "sexy"]), ("cream knit sweater", ["love", "comfy"]), ("black heels", ["sexy"]), ("black skinny jeans", ["love"])):
        clothes[n]["feels"] = f
    o["track"] = {"clothes": clothes, "log": {ago(1): ["white tee", "blue straight jeans", "white sneakers", "camel wool coat"], ago(3): ["grey striped tee", "black skinny jeans", "black ankle boots"]},
                  "colours": {"burgundy": "love"}, "plans": {DAY.isoformat(): ["party"]}}
    outfit.prepare(team, DAY, lambda day: {"day": {"low": 41, "high": 52, "rain": 60, "snow": False, "wind": 9}, "evening": {"low": 39, "high": 45, "rain": 20, "snow": False, "wind": 7}})
    look = o["looks"]["looks"]
    look[0].update(why="Warm and dry for a wet day, and the soft neutrals sit well together.", tip="Push the sleeves up once you're indoors.")
    look[1].update(why="One deep colour with simple black, so it looks polished without trying.", tip="Let the wrap neckline do the work and keep everything else simple. He'll notice.")
    o["looks"].update(chosen=True, note="Rain by day, party by night, and you're covered for both.")


def review(m, mood):
    first, second = m.state["tasks"][:2]
    done = f"Finished: {LISTS[m.key][1]}."
    stuck = f"\"{first['title']}\" has waited 4 days with no progress. Want to make it smaller, move it, or let it go?"
    return {"mood": mood, **{
        "fresh": {"went_well": [], "noticed": []}, "proud": {"went_well": [done, "You've finished something 4 days running."], "noticed": []},
        "steady": {"went_well": [done], "noticed": [f"You've pushed back the deadline for \"{second['title']}\" 2 times in two weeks."]},
        "stuck": {"went_well": [], "noticed": [stuck, "I had no update from you on this last time."]},
        "reset": {"went_well": [], "noticed": [stuck, f"You've pushed back the deadline for \"{second['title']}\" 3 times in two weeks.",
                                               "I've had no update from you on this for the last 3 days."]}}[mood]}


def emails(team):
    """{sender: {version: page}}"""
    found, standing = {}, game.standing(team, DAY)
    for n, m in enumerate(team.managers):
        found[f"{m.name} manager"] = {mood: layout.build_morning(m, DAY, ADDRESS, "<a-1@x>", BOARD, review(m, mood), voice.MORNING[mood][n % len(voice.MORNING[mood])], standing)[2]
                                      for mood in layout.MOODS}
    found["Main manager, morning overview"] = {mood: layout.build_overview(
        team, DAY, ADDRESS, "<a-1@x>", BOARD, review(team["work"], mood), voice.MORNING[mood][0])[2] for mood in layout.MOODS}
    night = layout.build_night(team, DAY, DAY + timedelta(days=1), ADDRESS, "<a-1@x>", BOARD, habits.tonight(team.everything(), DAY), voice.NIGHT["glowing"][0])[2]
    found["Main manager, night"] = dict.fromkeys(layout.MOODS, night)
    return found


GALLERY = """<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Sample emails</title>
<style>body{margin:0;background:#e9e6ec;color:#2a2430;font:16px/1.5 Verdana,"Segoe UI",sans-serif}header{position:sticky;top:0;background:#fff;padding:12px 20px;border-bottom:1px solid #c9c2d0;display:flex;flex-wrap:wrap;gap:8px;align-items:center;z-index:1}
h1{font-size:20px;margin:0 16px 0 0}button{font:inherit;min-height:44px;padding:8px 14px;border:1px solid #8d8298;border-radius:8px;background:#fff;color:#2a2430;cursor:pointer}button[aria-pressed=true]{background:#4b338f;color:#fff}
main{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,440px),1fr));gap:24px;padding:20px;align-items:start}h2{font-size:17px;margin:0 0 8px}iframe{width:100%;border:0;display:block;background:#fff}</style>
<header><h1>Sample emails</h1><span>How your week is going:</span></header><main></main>
<script>const EMAILS=/*E*/,PICTURES=/*P*/;
const names={fresh:"Clean start",proud:"Proud",steady:"Steady",stuck:"Stuck",reset:"Reset"},bar=document.querySelector("header"),main=document.querySelector("main");
const frames=Object.entries(EMAILS).map(([name,pages])=>{const s=document.createElement("section"),h=document.createElement("h2"),f=document.createElement("iframe");h.textContent=name;f.title=name;f.scrolling="no";
f.onload=()=>f.style.height=f.contentDocument.documentElement.scrollHeight+"px";s.append(h,f);main.append(s);return[f,pages,s]});
function show(mood){for(const[f,pages,s]of frames){s.hidden=!pages[mood];if(pages[mood])f.srcdoc=pages[mood].replace(/cid:([a-z-]+)/g,(_,n)=>PICTURES[n])}
for(const b of bar.querySelectorAll("button"))b.setAttribute("aria-pressed",b.dataset.mood===mood)}
for(const[m,n]of Object.entries(names)){const b=document.createElement("button");b.textContent=n;b.dataset.mood=m;b.onclick=()=>show(m);bar.append(b)}
show("proud");</script></html>"""


def main():
    out = ROOT / "data" / "samples"
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        team = sample(folder)
        pages = emails(team)
        board = website.board(team, DAY, datetime(2026, 12, 18, 22))
    pictures = {}
    for versions in pages.values():
        for page in versions.values():
            pictures |= {n: "data:image/png;base64," + base64.b64encode(p).decode() for n, p in layout.images(page).items()}
    safe = lambda x: json.dumps(x).replace("<", "\\u003c")
    (out / "emails.html").write_text(GALLERY.replace("/*E*/", safe(pages)).replace("/*P*/", safe(pictures)), encoding="utf-8")
    (out / "board.html").write_text(website.local_page(board), encoding="utf-8")
    print(f"Open {out / 'emails.html'} and {out / 'board.html'}")


if __name__ == "__main__":
    main()
