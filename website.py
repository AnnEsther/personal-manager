"""The task board: a readable local page, and an encrypted copy for the public website."""
import base64
import json
import os
import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

import game
import layout
import styles
import tasks
import trackers

HERE = Path(__file__).resolve().parent
APP = ("manifest.webmanifest", "sw.js", "icon-192.png", "icon-512.png", "icon-180.png")  # in pwa/, so the board installs on a phone
ROUNDS = 600_000
SLOT = "/*PAYLOAD*/null"
BRANCH = "gh-pages"  # the board has a branch of its own; the code can live on main


class SiteError(Exception):
    pass


def board(team, today, now=None):
    """Everything the site shows, with one page per manager. `today` is the day being planned for."""
    now = now or datetime.now()
    end = now.date()
    days = [(end - timedelta(days=n)).isoformat() for n in range(13, -1, -1)]

    def view(task, group):
        due = tasks.parse_day(task["due"])
        late = bool(due) and due < today
        # Plain dates, because the page is read at any time, not only on the day it was made.
        when = f"{'Overdue, was due' if late else 'Due'} {layout.nice_day(due)}" if due else ""
        last = tasks.parse_day(task.get("last_done"))
        return {"id": task["id"], "title": task["title"], "project": task["project"], "priority": task["priority"],
                "status": task["status"], "progress": task["progress"], "due": when, "late": late, "group": group,
                "date": due.isoformat() if due else "", "xp": game.reward(task, today) if group != "done" else 0,
                "repeat": task.get("repeat", ""), "last": layout.nice_day(last) if last else "",
                "context": [list(x) for x in layout.context_lines(task)],
                "notes": task["notes"][-5:][::-1], "completed": task["completed"]}

    def page(manager):
        chosen, others, blocked = manager.pick(today)
        done = sorted((t for t in manager.state["tasks"] if t["status"] == "done" and t["completed"]),
                      key=lambda t: (t["completed"], tasks.number(t["id"])), reverse=True)
        finished = [t["completed"] for t in done] + [x["date"] for x in manager.state["done_log"]]
        return {"key": manager.key, "name": manager.name, "emblem": layout.EMBLEMS.get(manager.key, "\u2726"), "style": styles.for_board(manager.key),
                "tracker": trackers.blocks(manager.key, manager.state, end),
                "open": [view(t, "next") for t in chosen] + [view(t, "open") for t in others]
                        + [view(t, "blocked") for t in blocked],
                "done": [view(t, "done") for t in done if t["completed"] >= (end - timedelta(days=30)).isoformat()],
                "chart": [finished.count(d) for d in days]}

    return {"updated": f"{layout.nice_day(now)}, {now.hour % 12 or 12}:{now:%M %p}", "style": styles.for_board("main"), "planFor": layout.nice_day(today), "planDate": today.isoformat(), "game": _game(team, end),
            "days": [layout.nice_day(datetime.fromisoformat(d)) for d in days], "managers": [page(m) for m in team.managers], "activity": activity(team)}


def activity(team, limit=300):
    """Everything that happened, newest first, with the time: for the board's Activity page."""
    found = [(x, m.name) for m in team.managers for x in m.state.get("activity", [])] + [(x, "Main manager") for x in team.office.state.get("activity", [])]
    out = []
    for x, who in sorted(found, key=lambda f: f[0]["at"], reverse=True)[:limit]:
        at = datetime.fromisoformat(x["at"])
        out.append({"day": layout.nice_day(at), "time": f"{at.hour % 12 or 12}:{at:%M %p}", "who": who, "kind": x["kind"], "text": x["text"], "source": x.get("source", "")})
    return out


def _game(team, day):
    now = game.standing(team, day)
    return {k: v for k, v in now.items() if k != "last7"} | {"new": [list(b) for b in now["new"]]}


def _page(payload):
    template = (HERE / "template.html").read_text(encoding="utf-8")
    if template.count(SLOT) != 1:
        raise SiteError("template.html is damaged.")
    # "<" is escaped so that task text can never end the script block.
    safe = json.dumps(payload).replace("<", "\\u003c")
    return template.replace(SLOT, safe)


def _key(passphrase, salt, rounds):
    return PBKDF2HMAC(hashes.SHA256(), 32, salt, rounds).derive(passphrase.encode("utf-8"))


def encrypt(data, passphrase):
    salt, iv = os.urandom(16), os.urandom(12)
    # Padded, so the file size doesn't reveal how much is on the list.
    plain = json.dumps(data).encode()
    plain += b" " * (-len(plain) % 16384)
    sealed = AESGCM(_key(passphrase, salt, ROUNDS)).encrypt(iv, plain, None)
    b64 = lambda b: base64.b64encode(b).decode()
    return {"mode": "locked", "rounds": ROUNDS, "salt": b64(salt), "iv": b64(iv), "data": b64(sealed)}


def decrypt(payload, passphrase):
    raw = base64.b64decode
    try:
        return json.loads(AESGCM(_key(passphrase, raw(payload["salt"]), payload["rounds"])).decrypt(
            raw(payload["iv"]), raw(payload["data"]), None))
    except InvalidTag:
        raise SiteError("Wrong passphrase.") from None


def local_page(data):
    return _page({"mode": "open", "data": data})


def public_page(data, passphrase):
    page = _page(encrypt(data, passphrase))
    check_private(page, data, passphrase)
    return page


def check_private(page, data, passphrase):
    """Stops publishing unless the page is locked and shows no task text."""
    found = re.search(r'const PAYLOAD = (\{.*?\});\n', page)
    payload = json.loads(found[1]) if found else {}
    if set(payload) != {"mode", "rounds", "salt", "iv", "data"} or payload["mode"] != "locked":
        raise SiteError("The page was not encrypted, so it was not published.")
    if decrypt(payload, passphrase) != data:
        raise SiteError("The encrypted page could not be read back, so it was not published.")
    rest = page.replace(found[1], "")
    template = (HERE / "template.html").read_text(encoding="utf-8")
    if rest != template.replace(SLOT, ""):
        raise SiteError("Something readable was found outside the locked part of the page, so it was not published.")


# --- publishing ---

def _git(folder, *args, interactive=False):
    step = next(a for n, a in enumerate(args) if a != "-c" and (n == 0 or args[n - 1] != "-c"))
    env = os.environ | {"GIT_TERMINAL_PROMPT": "0"}
    if not interactive:
        env["GCM_INTERACTIVE"] = "never"  # a scheduled run must not wait for a sign-in window
    try:
        done = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, env=env,
                              timeout=180, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        raise SiteError(f'Git could not run "{step}".') from None
    if done.returncode:
        raise SiteError(f'Git could not run "{step}". Check the repository address and your GitHub sign-in.')
    return done.stdout.strip()


def publish(page, url, folder, interactive=False):
    """Replaces the website with this page, as a single commit on its own branch. Other branches are never touched."""
    if not url:
        raise SiteError("No website repository is set in config.toml yet.")
    folder.mkdir(exist_ok=True)
    if not (folder / ".git").exists():
        _git(folder, "init", "-q", "-b", BRANCH)
    extra = {p.name for p in folder.iterdir()} - {".git", "index.html", ".nojekyll", *APP}
    if extra:
        raise SiteError("site-repo contains files that don't belong there, so nothing was published.")

    # Publishing overwrites the board's branch, so first make sure that it only holds what this program put there.
    ours = folder / ".git" / "published"
    known = set(ours.read_text().split()) if ours.exists() else set()
    refs = [line.split("\t") for line in _git(folder, "ls-remote", url, interactive=interactive).splitlines()]
    if any(sha not in known for sha, name in refs if name == f"refs/heads/{BRANCH}"):
        raise SiteError(f"The {BRANCH} branch has content this program didn't publish, so nothing was published.")

    (folder / "index.html").write_text(page, encoding="utf-8", newline="\n")
    (folder / ".nojekyll").write_text("")
    for name in APP:
        (folder / name).write_bytes((HERE / "pwa" / name).read_bytes())
    _git(folder, "add", "-A")
    who = ("-c", "user.name=Task board", "-c", "user.email=task-board@example.invalid", "-c", "commit.gpgsign=false",
           "-c", f"core.hooksPath={os.devnull}")
    tree = _git(folder, "write-tree")
    commit = _git(folder, *who, "commit-tree", tree, "-m", "Update")
    ours.write_text("\n".join(known | {commit}))  # saved first, in case the connection drops during the push
    _git(folder, *who, "push", "-q", "--force", url, f"{commit}:refs/heads/{BRANCH}", interactive=interactive)
    ours.write_text(commit)


def pages_url(repo):
    """The GitHub Pages address for a repository address."""
    m = re.fullmatch(r"(?:https://github\.com/|git@github\.com:)([\w-]+)/([\w.-]+?)(?:\.git)?/?", repo or "")
    if not m:
        return ""
    user, name = m[1].lower(), m[2]
    return f"https://{user}.github.io/" + ("" if name.lower() == f"{user}.github.io" else f"{name}/")
