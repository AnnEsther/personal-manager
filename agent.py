"""A main manager and his team. Commands: setup, morning, check, evening, add, show, publish, forget."""
import argparse
import ctypes
import email.utils
import getpass
import imaplib
import logging
import logging.handlers
import msvcrt
import secrets
import shutil
import smtplib
import socket
import subprocess
import sys
import time
import tomllib
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import alert
import notify
import game
import habits
import inbox
import layout
import me
import replies
import outfit
import tasks
import team as teams
import trackers
import voice
import weather
import website
from brain import Brain, ModelUnavailable
from mail import IMAP_HOST, Gmail, MailError

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SERVICE = "work-manager"
INBOX_SERVICE = "local-email-agent"  # the login saved by the inbox digest, offered during setup
MAX_ATTEMPTS = 3
MIN_PASSPHRASE = 16
log = logging.getLogger("agent")


# --- reading replies ---

def locate_emails(state, gmail, oldest):
    for sent in state["emails"]:
        if not sent["thrid"] and sent["created"] >= oldest:
            found = gmail.locate_sent(sent["message_id"])
            if found:
                sent["gmid"], sent["thrid"] = found


def fetch_replies(state, gmail, days):
    """New replies to recent task emails, oldest first, as (gmid, text, date written, work day, manager written to)."""
    oldest = (datetime.now() - timedelta(days=days)).isoformat()
    locate_emails(state, gmail, oldest)
    own, seen, found = {e["gmid"] for e in state["emails"]}, set(state["handled_replies"]), []
    for sent in state["emails"]:
        if sent["created"] < oldest:
            continue
        code = layout.reply_code(sent["message_id"])
        # With no thread yet, only the reply code can match.
        for gmid, body, date in gmail.own_replies(sent["thrid"] or "0", code):
            if gmid not in own and gmid not in seen:
                seen.add(gmid)
                when = written_on(date)
                found.append((gmid, replies.own_text(body), when.date(), work_day(when, sent["created"]), sent.get("manager")))
    return sorted(found, key=lambda r: int(r[0]))


def written_on(header):
    try:
        return email.utils.parsedate_to_datetime(header).astimezone()
    except (TypeError, ValueError, OverflowError):
        return datetime.now().astimezone()


def work_day(when, email_sent):
    """A reply written before noon to an earlier day's email is about that earlier day."""
    earlier = datetime.fromisoformat(email_sent).date()
    if when.hour < 12 and when.date() > earlier:
        return when.date() - timedelta(days=1)
    return when.date()


def digest_update(state, brain, text, when, day=None, manager=None, whole="", others=()):
    """One manager reads his part of an update, about the work done on `day`. Returns False if no answer was usable."""
    answer = brain.read_reply(text, state, when, manager, whole, others)
    if answer is None:
        return False
    changes, tracked, refused = answer["changes"], [], []
    if manager and answer.get("track"):
        tracked, refused = trackers.apply(manager.key, state, answer["track"], text, when, day, whole)
        # What the tracker recorded is not a new task: "clean: black jeans" is a fact, and "did the laundry" is done.
        kept = [tasks._words(tasks._line(r.get("quote"), 200)) for r in answer["track"] if isinstance(r, dict)]
        covered = lambda q: bool(q) and any(k and (q in k or k in q) for k in kept)
        if tracked:
            changes = [c for c in changes if not (isinstance(c, dict) and c.get("action") == "add" and covered(tasks._words(tasks._line(c.get("quote"), 200))))]
        # "Call Mum" added as a task needs no note saying that the call hasn't happened.
        planned = [tasks._line(c.get("quote"), 200) for c in changes if isinstance(c, dict) and c.get("action") == "add"]
        refused = [p for p in refused if not ("hasn't happened yet" in p and any(q and f'"{q}"' in p for q in planned))]
        # A quote from a sentence that went to another manager is his to record, not a problem.
        refused = [p for p in refused if not ("didn't match what you wrote" in p and any(f'"{q}"' in p for q in re.findall(r"[^.!?\n]+[.!?]?", whole) if q.strip()))]
    recorded, problems = tasks.apply_changes(
        state, changes, text, when,
        (lambda kind, task_id: habits.note_change(state, day, kind, task_id)) if day else lambda kind, task_id: None, day)
    recorded, problems = recorded + tracked, problems + refused
    unclear = [tasks._line(x, 300) for x in answer["unclear"] if tasks._line(x, 300)]
    if unclear:  # the model's own question says this better
        problems = [p for p in problems if "which task you meant" not in p]
    if not recorded and not problems and not unclear:
        problems = [f"I didn't find anything to record in this: \"{tasks._line(text, 160)}\". If I missed something, "
                    "tell me again in different words."]
    if day:
        habits.day_entry(state, day)["replied"] = True
    source = f"your reply of {when:%a %d %b}" if day else "typed in PowerShell"
    for line in recorded:
        tasks.note(state, "tracked" if line in tracked else tasks.kind_of(line), line, source)
    for line in problems + unclear:
        tasks.note(state, "not recorded", line, source)
    state["recorded"] += recorded
    state["notices"] += problems + unclear
    return True


def share(team, brain, gmid, text, written_to):
    """Splits a reply between the managers once, and remembers the split. Returns None if the model couldn't."""
    office = team.office.state
    if gmid not in office["routes"]:
        route = teams.share_out(text, team, brain, written_to)
        if route is None:
            return None
        office["routes"][gmid] = route
        office["recorded"] += [f"I didn't pass this on, because it didn't sound like a task: \"{tasks._line(x, 160)}\"" for x in route["aside"]]
        office["notices"] += [f"Which manager should handle this? \"{tasks._line(x, 160)}\"" for x in route["unsure"]]
    return office["routes"][gmid]


def failed(state, gmid, notice):
    """Counts a failed try. Returns True once it's time to give up, and says so in the next email."""
    state["attempts"][gmid] = state["attempts"].get(gmid, 0) + 1
    if state["attempts"][gmid] < MAX_ATTEMPTS:
        log.warning("A reply couldn't be read. It will be tried again at the next run.")
        return False
    state["notices"].append(notice)
    return True


def file_processed(team, config, gmail_factory):
    """Files each reply that's been fully recorded, with the email it answered, under a label and out of the inbox."""
    label, office = config["mail"].get("processed_folder", "Processed"), team.office.state
    filed = set(office.setdefault("filed", []))
    waiting = [g for g in office["handled_replies"] if g not in filed]
    if not label or not waiting:
        return
    try:
        with gmail_factory() as gmail:
            done = gmail.file_away(waiting, label)
    except (MailError, OSError, imaplib.IMAP4.error) as problem:
        log.warning("Processed replies couldn't be filed this time (%s). They'll be tried again next run.", problem)
        return
    office["filed"] = (office["filed"] + waiting)[-500:]  # emails Gmail no longer has are not tried again
    team.save()
    if done:
        log.info("Filed %d processed repl%s under %s", len(done), "y" if len(done) == 1 else "ies", label)


def handled(state, gmid):
    state["attempts"].pop(gmid, None)
    state["routes"].pop(gmid, None)
    state["handled_replies"] = (state["handled_replies"] + [gmid])[-500:]


def process_replies(team, brain, found, save=True):
    """Gives each reply to the managers it concerns. Every step is saved, so nothing is applied twice or lost."""
    office, stuck = team.office.state, set()
    store = team.save if save else lambda: None
    lost = "I couldn't understand {} after several tries, so nothing was recorded from it. Please send it again in shorter sentences."
    for gmid, text, when, day, written_to in found:
        waiting = False
        if teams.pieces(text, team.managers):
            route = share(team, brain, gmid, text, written_to)
            if route is None:
                if not failed(office, gmid, lost.format("one of your updates")):
                    store()
                    return  # keeps replies in order
                route = {"parts": {}, "whole": ""}
            habits.day_entry(office, day)["replied"] = True
            store()
            for key, part in route["parts"].items():
                manager = next((m for m in team.managers if m.key == key), None)
                if not manager or gmid in manager.state["handled_replies"]:
                    continue
                if key in stuck:
                    waiting = True
                    continue
                others = [m for m in team.managers if m.key in route.get("others", {}).get(key, [])]
                if not digest_update(manager.state, brain, part, when, day, manager, route["whole"], others):
                    if not failed(manager.state, gmid, lost.format(f"\"{tasks._line(part, 120)}\"")):
                        stuck.add(key)
                        waiting = True
                        store()
                        continue
                handled(manager.state, gmid)
                store()
                log.info("%s: reply handled", manager.name)
        if not waiting:
            handled(office, gmid)
            store()


@contextmanager
def model_running(brain):
    """Uses Ollama if it's running. Otherwise starts it, and stops it again afterwards."""
    started = start_model(brain)
    try:
        yield
    finally:
        if started:
            subprocess.run(["taskkill", "/PID", str(started.pid), "/T", "/F"], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)


def start_model(brain):
    """Returns the Ollama process if this had to start one."""
    try:
        return brain.check()
    except ModelUnavailable as e:
        program = shutil.which("ollama")
        if "not responding" not in str(e) or not program:
            raise
    process = subprocess.Popen([program, "serve"], creationflags=subprocess.CREATE_NO_WINDOW,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for attempt in range(15):
        time.sleep(2)
        try:
            brain.check()
            return process
        except ModelUnavailable:
            if attempt == 14:
                process.kill()
                raise


@contextmanager
def ai_step(team, what, store):
    """Runs a step that uses the AI. If the model can't run, the step is skipped and everything else carries on."""
    try:
        yield
    except ModelUnavailable as e:
        log.error("%s skipped: %s", what, e)
        if what == "Reading replies":
            note = "The local AI model couldn't run, so your last update hasn't been read yet. I'll try again at the next run."
            if note not in team.office.state["notices"]:
                team.office.state["notices"].append(note)
    store()


def read_replies(team, brain, found, store, save):
    if found:
        with ai_step(team, "Reading replies", store), model_running(brain):
            process_replies(team, brain, found, save)


def make_plans(team, brain, day, store):
    """Each manager prepares his own email for the day, then the main manager writes his overview."""
    dressing = outfit.prepare(team, day)
    store()
    waiting = [m for m in team.managers if voice.needs_plan(m, day)]
    if not waiting and not dressing and not voice.chief_needs_note(team, day):
        return
    with ai_step(team, "Planning", store), model_running(brain):
        for m in waiting:
            voice.plan(m, brain, day)
            store()
        if dressing:
            outfit.choose(team[outfit.KEY], brain)
            store()
        if voice.chief_needs_note(team, day):
            voice.write_chief_note(team, brain, day)


# --- the Inbox manager ---

def add_email_tasks(team, config, brain, day, store):
    """Adds the tasks you approved in your inbox digest. Returns how many."""
    place, added = inbox.folder(config), 0
    if place and (place / "data" / "handoff.json").exists():
        with ai_step(team, "Adding email tasks", store), model_running(brain):
            added = inbox.take_tasks(team, brain, place, day, store)
    return added


def run_inbox(team, config, brain, store):
    """Inbox sorts your email and sends his digest. Whatever goes wrong there, the other managers carry on."""
    place = inbox.folder(config)
    if place:
        with ai_step(team, "Inbox", store), model_running(brain):
            if inbox.run(place, "digest", 45):
                log.info("Inbox finished")


# --- sending ---

def new_message_id():
    return f"<{uuid.uuid4()}@{SERVICE}.local>"


def preview(messages):
    folder = DATA / "preview"
    folder.mkdir(exist_ok=True)
    for old in folder.glob("*.html"):
        old.unlink()
    for name, (subject, text, page) in messages:
        (folder / f"{name}.html").write_text(page, encoding="utf-8")
        print(f"{'=' * 70}\nSubject: {subject}\n\n{text}\n")
    print(f"Dry run: nothing was sent or saved. The styled versions are in {folder}.")


def send(team, gmail, message_id, message, sender, sent, manager=None):
    """Sends you an email and remembers it, so that a reply to it can be matched. sent() runs once it has gone."""
    state, (subject, text, page) = team.office.state, message
    state["emails"] = (state["emails"] + [{"message_id": message_id, "gmid": None, "thrid": None, "manager": manager,
                                           "created": datetime.now().isoformat()}])[-200:]
    team.save()  # saved first, so a reply can always be matched
    gmail.send_to_self(subject, text, page, message_id, layout.images(page), sender)
    sent()
    team.save()


def find_sent(team, gmail):
    """Notes where Gmail put the emails just sent. Any it can't find yet are looked up at the next run."""
    locate_emails(team.office.state, gmail, datetime.now().date().isoformat())
    team.save()


# --- the two daily runs ---

def morning(team, config, gmail_factory, brain, dry_run=False, force=False, passphrase=""):
    today, office = datetime.now().date(), team.office.state
    stamp, store = today.isoformat(), (lambda: None) if dry_run else team.save
    if office["last_morning"] == stamp and not force and not dry_run:
        log.info("Today's emails were already sent")
        return
    with gmail_factory() as gmail:
        found = fetch_replies(office, gmail, config["mail"]["reply_days"])
    read_replies(team, brain, found, store, not dry_run)
    if not dry_run:
        file_processed(team, config, gmail_factory)
    added = 0
    if not dry_run:  # one at a time, so nobody shares the AI model
        added = add_email_tasks(team, config, brain, today, store)
        run_inbox(team, config, brain, store)
    team.roll_repeats(today)
    make_plans(team, brain, today, store)

    site, address, out = website.pages_url(config["site"]["repo"]), config["address"], []
    standing = game.standing(team, today)
    for m in team.managers:
        chosen = m.pick(today)[0]
        already = m.state["last_morning"] == stamp and not force and not dry_run  # sent before an interrupted run
        if already or not (chosen or m.state["notices"] or trackers.needs_you(m.key, m.state, today)):
            continue

        def sent(m=m, chosen=chosen):
            m.state["last_morning"] = stamp
            m.state["recorded"], m.state["notices"] = [], []
            habits.day_entry(m.state, today)["planned"] = [t["id"] for t in chosen]

        message_id = new_message_id()
        out.append((m.key, message_id, layout.build_morning(
            m, today, address, message_id, site, habits.review(m.state, today), voice.manager_note(m, today), standing),
            layout.sender_name(m), sent))

    def chief_sent():
        office["last_morning"] = stamp
        office["recorded"], office["notices"] = [], []
        for m in team.managers:
            m.state["recorded"] = []

    # The main manager goes last, so his email is at the top of your inbox.
    message_id, place = new_message_id(), inbox.folder(config)
    out.append((None, message_id, layout.build_overview(
        team, today, address, message_id, site, habits.review(team.everything(), today), voice.chief_note(team, today),
        inbox.summary(place, today) if place else ""),
        voice.CHIEF, chief_sent))
    if dry_run:
        return preview([(key or "main", message) for key, _, message, _, _ in reversed(out)])
    with gmail_factory() as gmail:
        for key, message_id, message, sender, sent in out:
            send(team, gmail, message_id, message, sender, sent, key)
        find_sent(team, gmail)
    log.info("%d morning emails sent", len(out))
    tasks.note(team.office.state, "run", f"Morning run: {len(out)} email{'s' * (len(out) != 1)} sent")
    publish_safely(team, config, today, passphrase)  # today's plans, points and trackers


def day_ending(now):
    """The day a night email is about, or None if an evening run is so late that it's morning already."""
    return now.date() if now.hour >= 12 else now.date() - timedelta(days=1) if now.hour < 4 else None


def evening(team, config, gmail_factory, brain, dry_run=False, force=False, passphrase=""):
    now, office = datetime.now(), team.office.state
    store = (lambda: None) if dry_run else team.save
    # A late catch-up run in the morning plans for that same day.
    plan_day = now.date() + timedelta(days=1 if now.hour >= 12 else 0)
    with gmail_factory() as gmail:
        found = fetch_replies(office, gmail, config["mail"]["reply_days"])
    log.info("%d new update(s)", len(found))
    read_replies(team, brain, found, store, not dry_run)
    if not dry_run:
        file_processed(team, config, gmail_factory)
    if not dry_run:
        add_email_tasks(team, config, brain, now.date(), store)
    team.roll_repeats(plan_day)
    store()

    # The night email goes first, so you don't wait up while tomorrow is being planned.
    tonight = day_ending(now)
    if tonight and (office["last_night"] != tonight.isoformat() or found or force or dry_run):
        with ai_step(team, "Night note", store), model_running(brain):
            voice.write_night_note(team, brain, tonight)
        message_id = new_message_id()
        message = layout.build_night(team, tonight, plan_day, config["address"], message_id,
                                     website.pages_url(config["site"]["repo"]), habits.tonight(team.everything(), tonight),
                                     voice.night_note(team, tonight))
        if dry_run:
            return preview([("night", message)])

        def sent():
            office["last_night"] = tonight.isoformat()
            for state in (office, *(m.state for m in team.managers)):
                state["recorded"] = []  # questions stay, so the morning emails can ask again

        with gmail_factory() as gmail:
            send(team, gmail, message_id, message, voice.CHIEF, sent)
            find_sent(team, gmail)
        log.info("Night email sent")
        tasks.note(team.office.state, "run", "Night run: the night email was sent")
    if dry_run:
        return
    make_plans(team, brain, plan_day, store)
    publish_safely(team, config, plan_day, passphrase)


# --- the 30-minute reply check ---

SNOOZE = DATA / "snooze.json"


def check_replies(team, config, gmail_factory, brain, passphrase="", dry_run=False, now=None):
    """Looks for new replies without the AI. If there are any, asks first, then reads them and updates the board."""
    now = now or datetime.now()
    until = alert.snoozed_until(SNOOZE)
    if until and until > now:
        log.info("Reply check: snoozed until %s", until.strftime("%H:%M"))
        return "snoozed"
    with gmail_factory() as gmail:
        found = fetch_replies(team.office.state, gmail, config["mail"]["reply_days"])
    place = inbox.folder(config)
    approved = inbox.waiting_tasks(team, place) if place else 0  # from your reply to the Inbox digest
    if not found and not approved:
        return "nothing"
    choice, minutes = alert.ask(len(found) + approved)
    if choice == "snooze":
        if not dry_run:
            alert.snooze(SNOOZE, minutes, now)
            retry_later(minutes)
        log.info("Reply check: %d update(s) waiting, snoozed for %d minutes", len(found) + approved, minutes)
        return "snooze"
    log.info("Reply check: reading %d update(s) and %d approved inbox task(s)", len(found), approved)
    tasks.note(team.office.state, "run", f"Reply check: found {len(found)} new update{'s' * (len(found) != 1)}"
               + (f" and {approved} task{'s' * (approved != 1)} you approved in the Inbox digest" if approved else ""))
    if dry_run:
        return "run"
    alert.wake(SNOOZE)
    read_replies(team, brain, found, team.save, True)
    team.save()
    file_processed(team, config, gmail_factory)
    if approved:
        add_email_tasks(team, config, brain, now.date(), team.save)
    publish_safely(team, config, now.date() + timedelta(days=1 if now.hour >= 22 else 0), passphrase)
    return "run"


def retry_later(minutes):
    """Checks again once the snooze is over, as well as at the usual half-hour checks."""
    python = Path(sys.executable).with_name("pythonw.exe")
    subprocess.Popen([str(python if python.exists() else sys.executable), str(HERE / "agent.py"), "check", "--after", str(minutes * 60)], cwd=HERE,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)


# --- website ---

def update_site(team, config, day, passphrase, interactive=False):
    data = website.board(team, day)
    (DATA / "dashboard.html").write_text(website.local_page(data), encoding="utf-8")
    repo = config["site"]["repo"]
    if not repo:
        log.info("Board saved on this PC only: no website repository is set yet")
        return
    if not passphrase:
        raise website.SiteError("No website passphrase is saved. Run: agent.py setup")
    website.publish(website.public_page(data, passphrase), repo, HERE / "site-repo", interactive)
    log.info("Website updated")
    notify.post(config, "🌐 Your board on GitHub Pages is updated. Pull down or press Refresh in the app to see it.")


def publish_safely(team, config, day, passphrase):
    """A website problem is reported in the next email and never loses task changes."""
    note = "The website couldn't be updated at the last run. Details are in data\\agent.log."
    office = team.office.state
    try:
        update_site(team, config, day, passphrase)
        office["notices"] = [n for n in office["notices"] if n != note]
    except website.SiteError as e:
        log.error("Website not updated: %s", e)
        if note not in office["notices"]:
            office["notices"].append(note)
    team.save()


# --- setup ---

def new_passphrase():
    letters = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(letters) for _ in range(5)) for _ in range(4))


def setup():
    import keyring
    print("This saves your Gmail login and website passphrase in Windows Credential Manager on this PC.\n")
    address = keyring.get_password(INBOX_SERVICE, "address")
    password = keyring.get_password(INBOX_SERVICE, "app-password")
    if not (address and password and input(f"Use the Gmail login saved by your inbox digest ({address})? [Y/n] ")
            .strip().lower() in ("", "y", "yes")):
        address = input("Your Gmail address: ").strip()
        password = getpass.getpass("Gmail app password (hidden while you type): ").replace(" ", "")
    try:
        with Gmail(address, password):
            pass
    except imaplib.IMAP4.error:
        sys.exit("Gmail didn't accept that. Use a 16-letter app password, not your normal password.")
    keyring.set_password(SERVICE, "address", address)
    keyring.set_password(SERVICE, "app-password", password)
    print("Gmail connected.\n")

    if keyring.get_password(SERVICE, "site") and input("Keep the current website passphrase? [Y/n] ").strip().lower() in ("", "y", "yes"):
        print("Setup finished.")
        return
    print(f"Choose a website passphrase of at least {MIN_PASSPHRASE} characters, or press Enter to have one made for you.")
    while True:
        phrase = getpass.getpass("Passphrase (hidden while you type): ").strip()
        if not phrase:
            phrase = new_passphrase()
            print(f"\nYour website passphrase is:  {phrase}\nSave it in your password manager now. It won't be shown again.")
            break
        if len(phrase) < MIN_PASSPHRASE:
            print("Too short. Anyone can download the locked page and guess, so it needs to be long.")
        elif getpass.getpass("Type it again: ").strip() != phrase:
            print("Those didn't match.")
        else:
            break
    keyring.set_password(SERVICE, "site", phrase)
    print("Setup finished.")


def forget():
    import keyring
    for name in ("address", "app-password", "site"):
        if keyring.get_password(SERVICE, name) is not None:
            keyring.delete_password(SERVICE, name)
    print("Saved login and passphrase removed. Your tasks and the website are unchanged.")


def load_login():
    import keyring
    address, password = keyring.get_password(SERVICE, "address"), keyring.get_password(SERVICE, "app-password")
    if not address or not password:
        sys.exit("Not set up yet. Run: agent.py setup")
    return address, password


# --- running safely ---

@contextmanager
def single_run(wait_seconds):
    """Stops two runs from overlapping. Yields False if the other is still busy."""
    with open(DATA / "lock", "a+b") as f:
        deadline = time.time() + wait_seconds
        while True:
            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                if time.time() >= deadline:
                    yield False
                    return
                time.sleep(2)
        try:
            yield True
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


@contextmanager
def awake():
    """Keeps the PC from going back to sleep during a run. The screen can stay off."""
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    try:
        yield
    finally:
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)


def wait_for_network(seconds=180):
    deadline = time.time() + seconds
    while True:
        try:
            socket.create_connection((IMAP_HOST, 993), timeout=10).close()
            return
        except OSError:
            if time.time() >= deadline:
                raise
            time.sleep(5)


def show(team):
    today, any_open = datetime.now().date(), False
    for m in team.managers:
        chosen, others, blocked = m.pick(today)
        for title, group in (("today", chosen), ("also open", others), ("waiting", blocked)):
            if group:
                any_open = True
                print(f"\n{m.name}, {title}")
                for t in group:
                    print(f"  {t['title']}  ({layout.facts(t, today)})")
    if not any_open:
        print("No open tasks.")


def add(team, brain, text, dry_run):
    """Shares out new tasks straight away, the same way as a reply."""
    with model_running(brain):
        route = teams.share_out(text, team, brain)
        if route is None:
            sys.exit("The model couldn't read that. Try shorter sentences.")
        lines = [f"Not a task: {x}" for x in route["aside"]]
        lines += [f"Which manager should handle this? Start it with his name, like \"Kitchen:\". {x}" for x in route["unsure"]]
        for key, part in route["parts"].items():
            manager = team[key]
            state = manager.state
            before = len(state["recorded"]), len(state["notices"])
            if not digest_update(state, brain, part, datetime.now().date(), None, manager, text):
                lines.append(f"{manager.name}: couldn't read \"{part}\". Try shorter sentences.")
            lines += [f"{manager.name}: {x}" for x in state["recorded"][before[0]:] + state["notices"][before[1]:]]
            # You have just seen these, so they don't need repeating in an email.
            del state["recorded"][before[0]:], state["notices"][before[1]:]
    print("\n".join(lines) + ("\n\nDry run: nothing was saved." if dry_run else ""))
    if not dry_run:
        team.save()


def run(args, config, team):
    if args.command == "show":
        return show(team)
    if args.command == "add":
        if not args.text:
            sys.exit('Say what to add, for example: agent.py add "Book the venue by Friday. Feed Milo every day."')
        add(team, Brain(config), args.text, args.dry_run)
        if not args.dry_run:
            import keyring
            now = datetime.now()
            publish_safely(team, config, now.date() + timedelta(days=1 if now.hour >= 22 else 0), keyring.get_password(SERVICE, "site"))
        return

    if args.command == "place":
        found = weather.find_place(args.text or "")
        if not found:
            sys.exit('I couldn\'t find that. Try the town and state, like: agent.py place "Denver, Colorado"')
        weather.save_place(found)
        return print(f"Saved: {found['name']}. Only its rough position is sent when asking for the forecast.")

    import keyring
    phrase = keyring.get_password(SERVICE, "site")
    if args.command == "check":
        if place := inbox.folder(config):
            inbox.run(place, "check-replies", 15)
        address, password = load_login()
        config["address"] = address
        wait_for_network(60)
        check_replies(team, config, lambda: Gmail(address, password), Brain(config), phrase, args.dry_run)
        return
    if args.command == "publish":
        return update_site(team, config, datetime.now().date(), phrase, interactive=True)
    address, password = load_login()
    config["address"] = address
    wait_for_network()
    job = morning if args.command == "morning" else evening
    job(team, config, lambda: Gmail(address, password), Brain(config), args.dry_run, args.force, phrase)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("setup", "morning", "check", "evening", "add", "show", "place", "publish", "forget"))
    parser.add_argument("text", nargs="?", help="for add: the tasks, in your own words. For place: your town, like \"Denver, Colorado\"")
    parser.add_argument("--dry-run", action="store_true", help="show results without sending, saving or publishing")
    parser.add_argument("--force", action="store_true", help="send today's emails again")
    parser.add_argument("--after", type=int, default=0, help=argparse.SUPPRESS)  # seconds to wait first: a snoozed check
    args = parser.parse_args()
    if sys.stdout:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.command in ("setup", "forget"):
        return globals()[args.command]()

    DATA.mkdir(exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(DATA / "agent.log", maxBytes=200_000, backupCount=1, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[handler] + ([logging.StreamHandler()] if sys.stderr else []))
    if args.after:
        time.sleep(args.after)  # no lock held, so other runs carry on meanwhile
    with awake(), single_run(wait_seconds=3600 if args.command in ("morning", "evening") else 5) as ready:
        if not ready:
            log.info("%s skipped: another run is busy", args.command)
            sys.exit(0 if args.command == "check" else 1)  # the next check is never far away
        try:
            config = tomllib.loads(me.local("config.toml").read_text(encoding="utf-8"))
            run(args, config, teams.Team(DATA, me.local("managers.toml")))
        except (MailError, ModelUnavailable, website.SiteError, imaplib.IMAP4.error, smtplib.SMTPException, OSError) as e:
            # Server messages can quote mail or addresses, so only our own messages are logged in full.
            own = isinstance(e, (MailError, ModelUnavailable, website.SiteError))
            log.error("Stopped: %s", e if own else type(e).__name__)
            sys.exit(1)
        except Exception as e:
            log.error("Unexpected problem: %s", type(e).__name__)
            if sys.stderr:
                raise
            sys.exit(1)


if __name__ == "__main__":
    main()
