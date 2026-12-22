"""Builds the morning and night emails: styled pages whose look follows the mood, plus plain-text copies."""
import html
import re
from pathlib import Path
from urllib.parse import quote

import game
import habits
import outfit
import styles
import tasks
import trackers

ASSETS = Path(__file__).resolve().parent / "assets"
# email-agent leaves out of its digest any subject with "manager ·" in it, so keep that wording.
EMBLEMS = {"main": "🦉", "work": "💼", "health": "🏔️", "housekeeping": "🕯️", "kitchen": "🌿", "pets": "🐾",
           "relationships": "🌹", "marriage": "💍", "money": "🪷", "growth": "📖", "errands": "📜", "outfit": "🧥"}


def subject_line(key, who, what):
    """Every subject reads the same way: emblem, who it's from, then what's inside."""
    return f"{EMBLEMS.get(key, '✦')} {who} manager · {what}"
HOW_TO = ("Reply to any of today's emails before tonight's run, in your own words. Say what you finished, how far you "
          "got, what you're waiting on, and any new tasks with their dates. One reply can cover everything: each part "
          "goes to the right manager.")
MONO = "Consolas,Menlo,'Courier New',monospace"
SANS = "Verdana,Segoe UI,sans-serif"
SERIF = "Georgia,serif"

# Each mood is its own version of the email. `order` is what comes first; `lace` is the trim under the heading.
MOODS = {
    "fresh": {
        "headline": "A clean page", "tag": "a fresh start", "order": ("well", "noticed", "tasks"), "lace": True, "font": SERIF,
        "bg": "#071a2b", "panel": "#0d2a43", "edge": "#35c9e0", "ink": "#e8f6fb", "soft": "#b5d3e0", "accent": "#6fe6f5",
        "card": "#f2fbfd", "title": "#0b4a63", "body": "#16323f", "meta": "#48636f", "button": "#0b6f80", "radius": "18px"},
    "proud": {
        "headline": "That was well done", "tag": "you followed through", "order": ("well", "tasks", "noticed"), "lace": True, "font": SERIF,
        "bg": "#fbdfe9", "panel": "#fff4f8", "edge": "#e0a526", "ink": "#4a1730", "soft": "#75405a", "accent": "#9a1552",
        "card": "#ffffff", "title": "#9a1552", "body": "#43233b", "meta": "#75505f", "button": "#b3165f", "radius": "22px"},
    "steady": {
        "headline": "Good morning", "tag": "steady progress", "order": ("well", "noticed", "tasks"), "lace": True, "font": SERIF,
        "bg": "#12061f", "panel": "#210c3a", "edge": "#ff4fa0", "ink": "#f6e3f2", "soft": "#d8bfe0", "accent": "#ff9cc9",
        "card": "#fff5fa", "title": "#8f0f4d", "body": "#35184a", "meta": "#6f4a72", "button": "#c2186b", "radius": "20px 4px 20px 4px"},
    "stuck": {
        "headline": "Let's look at what's stuck", "tag": "a few things are waiting", "order": ("noticed", "tasks", "well"), "lace": False, "font": SANS,
        "bg": "#1d2126", "panel": "#2b3138", "edge": "#f0a63a", "ink": "#f4f1ea", "soft": "#cfc9bd", "accent": "#ffc267",
        "card": "#fbf7ee", "title": "#5c3a00", "body": "#2f2a20", "meta": "#665c49", "button": "#8a5600", "radius": "4px"},
    "reset": {
        "headline": "A gentler start", "tag": "one small step is enough", "order": ("noticed", "tasks", "well"), "lace": False, "font": SANS,
        "bg": "#0b0b0c", "panel": "#161618", "edge": "#e5322d", "ink": "#ffffff", "soft": "#c9c9cc", "accent": "#ff7a73",
        "card": "#f5f5f5", "title": "#8e0f0b", "body": "#1c1c1e", "meta": "#57575c", "button": "#b3201b", "radius": "0"},
}
_NIGHT = {
    "lace": True, "font": SERIF, "bg": "#0c1030", "panel": "#181d4a", "edge": "#b9a7f5", "ink": "#f1edff", "soft": "#cfc8f0",
    "accent": "#ffd9a8", "card": "#f6f2ff", "title": "#4b338f", "body": "#2c2550", "meta": "#5f567f", "button": "#5a3fa8", "radius": "24px"}
NIGHTS = {
    "glowing": _NIGHT | {"headline": "Well done today", "tag": "rest now, it's done", "edge": "#ffd08a", "panel": "#2a1f52"},
    "gentle": _NIGHT | {"headline": "Today counted", "tag": "tomorrow is a new page"},
    "quiet": _NIGHT | {"headline": "Thinking of you tonight", "tag": "a quiet evening", "edge": "#8fb8e8", "panel": "#142448"},
}


def voice_question(day):
    import voice  # voice.py imports this file, so this is read only when needed
    return voice.question(day)


def reply_code(message_id):
    """A word found only in replies to this one email."""
    return "wm" + "".join(c for c in message_id.partition("@")[0] if c.isalnum())[:16]


def nice_day(day):
    return f"{day:%a} {day.day} {day:%b}"


def due_text(task, today):
    due = tasks.parse_day(task["due"])
    if not due:
        return ""
    days = (due - today).days
    if days < 0:
        return f"Overdue by {-days} day{'s' * (days != -1)} ({nice_day(due)})"
    return "Due today" if days == 0 else "Due tomorrow" if days == 1 else f"Due {nice_day(due)}"


def facts(task, today):
    parts = [task["id"], f"{task['priority'].capitalize()} priority", due_text(task, today)]
    if task["status"] == "in progress":
        parts.append(f"In progress, {task['progress']}%")
    elif task["status"] == "blocked":
        parts.append("Waiting")
    if task.get("repeat"):
        parts.append(f"Repeats {task['repeat']}")
    parts.append(task["project"])
    return " \u00b7 ".join(p for p in parts if p)


def images(page):
    """The pictures this email uses."""
    found = {}
    for name in re.findall(r'src="cid:([a-z]+(?:-[a-z]+)?)"', page):
        found[name] = (ASSETS / ("managers" if "-" in name else "") / f"{name}.png").read_bytes()
    return found


def context_lines(task):
    """(label, text) pairs that explain a task. Uses the briefing only if it is up to date."""
    briefing = task["briefing"]
    if briefing and briefing["for"] == tasks.fingerprint(task):
        return [("", briefing["context"]), ("Start with", briefing["first_step"])]
    lines = [("", task["details"])] if task["details"] else []
    if task["notes"]:
        lines.append(("Last note", task["notes"][-1]["text"]))
    if not lines and task.get("repeat"):
        return []
    return lines or [("", "No details recorded yet. Mention them in your reply and I'll include them next time.")]


class Page:
    """Collects the plain-text and styled versions of one email side by side."""

    def __init__(self, look, day, subtitle, note, sender):
        self.look, self.day, self.subtitle, self.sender = look, day, subtitle, sender
        self.text = [f"{look['headline']} (from your {sender})", "", note, "", subtitle, ""]
        self.inner = [f'<div style="font-family:{look["font"]};font-size:18px;line-height:1.6;color:{look["ink"]};'
                      f'border-left:4px solid {look["edge"]};padding:4px 0 4px 16px;margin:22px 0 0">{html.escape(note)}</div>']

    def heading(self, title):
        look = self.look
        self.text.append(f"== {title} ==")
        self.inner.append(f'<div style="font-family:{look["font"] if "head" in look else MONO};font-size:{19 if "head" in look else 17}px;font-weight:bold;color:{look["accent"]};'
                          f'margin:30px 0 12px">{html.escape(title)}</div>')

    def lines(self, title, items):
        if items:
            self.heading(title)
            self.text += [*(f"- {x}" for x in items), ""]
            self.inner += [f'<div class="l">&bull; {html.escape(x)}</div>' for x in items]

    def card(self, title, meta, body, strong=False, size=18):
        self.text += [title, f"   {meta}", *(f"   {label + ': ' if label else ''}{x}" for label, x in body), ""]
        parts = "".join(f'<div class="s">{f"<b>{label}:</b> " if label else ""}{html.escape(x)}</div>' for label, x in body)
        self.inner.append(f'<div class="card{" hot" if strong else ""}"><div class="t" style="font-size:{size}px">{html.escape(title)}</div>'
                          f'<div class="f">{html.escape(meta)}</div>{parts}</div>')

    def _bar(self, share):
        """A progress bar made of table cells, because emails can't draw anything else reliably."""
        full = max(0, min(100, round(share * 100)))
        cell = lambda width, color: f'<td width="{width}%" bgcolor="{color}" style="height:12px;line-height:12px;font-size:0">&nbsp;</td>' if width else ""
        return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border:1px solid {self.look["meta"]};margin:8px 0 4px"><tr>'
                f'{cell(full, self.look["button"])}{cell(100 - full, self.look["card"])}</tr></table>')

    def score(self, now, on_offer=0, badges=()):
        """Level, streak and points."""
        look, left = self.look, now["needs"] - now["into"]
        title = f"Level {now['level']}: {now['rank']}"
        run = now["streak"]
        facts_ = [f"{left} XP to level {now['level'] + 1}"] + ([f"\U0001F525 {run}-day streak"] if run else []) + [f"{now['week']} XP this week"]
        offer = f"On offer today: {on_offer} XP" if on_offer else ""
        won = "New badge: " + ", ".join(f"{icon} {name}" for icon, name in badges) if badges else ""
        self.text += [title, "   " + " \u00b7 ".join(facts_), *(f"   {x}" for x in (offer, won) if x), ""]
        extra = "".join(f'<div class="s"><b>{html.escape(x)}</b></div>' for x in (offer, won) if x)
        self.inner.append(f'<div class="card" style="margin-top:22px"><div class="t" style="font-size:20px">{html.escape(title)}</div>{self._bar(now["into"] / now["needs"])}'
                          f'<div class="f">{html.escape(" \u00b7 ".join(facts_))}</div>{extra}</div>')

    def week(self, days):
        """Points for each of the last seven days, as columns."""
        top = max(n for _, n in days)
        if not top:
            return
        self.heading("Your last 7 days")
        self.text += [*(f"- {nice_day(d)}: {n} XP" for d, n in days), ""]
        columns = "".join(
            f'<td width="14%" align="center" valign="bottom" style="padding:0 4px"><div class="f">{n or ""}</div>'
            + (f'<div style="background:{self.look["button"]};height:{max(3, round(n / top * 80))}px;line-height:1px;font-size:0">&nbsp;</div>' if n else "") + "</td>" for _, n in days)
        names = "".join(f'<td align="center" class="f" style="border-top:1px solid {self.look["meta"]}">{d:%a}</td>' for d, _ in days)
        self.inner.append(f'<div class="card"><div class="f" style="margin-bottom:6px">XP each day</div><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>{columns}</tr><tr>{names}</tr></table></div>')

    def ladder(self, team, areas):
        """Every manager's level."""
        self.heading("Your levels")
        rows = []
        for m in team.managers:
            now = areas[m.key]
            line = f"Level {now['level']}, {now['rank']}"
            self.text.append(f"- {m.name}: {line}, {now['week']} XP this week")
            rows.append(f'<div class="s" style="margin:10px 0 0"><b>{html.escape(m.name)}</b> <span class="f">{html.escape(line)} &middot; {now["week"]} XP this week</span></div>{self._bar(now["into"] / now["needs"])}')
        self.text.append("")
        self.inner.append(f'<div class="card">{"".join(rows)}</div>')

    def button(self, address, code, title, how, names):
        body = quote("\r\n\r\n".join(f"{n}:" for n in names) + "\r\n")
        link = f"mailto:{quote(address)}?subject={quote(subject_line('main', 'Main', f'My update · {code}'))}&body={body}"
        self.heading(title)
        self.text += [how, ""]
        self.inner.append(f'<div class="card"><div class="s" style="margin:0">{html.escape(how)}</div>'
                          f'<a class="b" href="{html.escape(link, quote=True)}">Write my update</a></div>')

    def site(self, url):
        if url:
            self.text.append(f"Your board: {url}")
            self.inner.append(f'<div class="l" style="margin-top:24px"><a style="color:{self.look["accent"]}" '
                              f'href="{html.escape(url, quote=True)}">Open your task board</a></div>')

    def finish(self):
        look = self.look
        # Gmail ignores a whole style block if it contains anything it doesn't support, so keep this simple.
        style = (f'.card{{background:{look["card"]};border:1px solid {look["edge"]};border-radius:{look["radius"]};padding:15px 17px;margin:0 0 12px}}\n'
                 f'.hot{{border:3px solid {look["edge"]}}}\n'
                 f'.t{{color:{look["title"]};font-family:{look["font"]};font-weight:bold;line-height:1.35}}\n'
                 f'.f{{color:{look["meta"]};font-size:13px;line-height:1.5}}\n'
                 f'.s{{color:{look["body"]};font-size:15px;line-height:1.55;margin:6px 0 0}}\n'
                 f'.b{{display:inline-block;border-radius:{look["radius"]};background:{look["button"]};color:#ffffff;font-size:15px;font-weight:bold;padding:11px 20px;margin:12px 8px 0 0;text-decoration:none}}\n'
                 f'.l{{color:{look["ink"]};font-size:15px;line-height:1.65}}')
        trim = ('<tr><td style="line-height:0"><img src="cid:lace" width="640" height="32" alt="" '
                'style="display:block;width:100%;height:auto"></td></tr>' if look["lace"] else
                f'<tr><td bgcolor="{look["edge"]}" style="height:6px;line-height:6px;font-size:0">&nbsp;</td></tr>')
        head, button = look.get("head", look["font"]), look.get("button_ink", "#ffffff")
        if "banner" in look:
            style = style.replace("color:#ffffff;font-size:15px;font-weight:bold", f"color:{button};font-size:15px;font-weight:bold")
            if "bevel" in look:
                style += f'\n.card{{{look["sunk"]}}}\n.b{{{look["bevel"]}}}'
            page = (
                '<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                f'<style>{style}</style></head><body style="margin:0;background:{look["bg"]}">'
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{look["bg"]}"><tr><td align="center" '
                f'style="padding:16px 8px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{look["panel"]}" '
                f'style="max-width:640px;{look.get("bevel") or "border:2px solid " + look["edge"]};border-radius:{look["radius"]};overflow:hidden;'
                f'font-family:{look["font"]};color:{look["ink"]};text-align:left">'
                f'<tr><td style="line-height:0"><img src="cid:{look["banner"]}" width="640" height="200" alt="{html.escape(look["about"])}" '
                'style="display:block;width:100%;height:auto"></td></tr>'
                f'<tr><td bgcolor="{look["strip"]}" style="padding:9px 22px;color:#ffffff;font-size:15px;font-weight:bold">'
                f'{html.escape(nice_day(self.day))}: {html.escape(look["tag"])}</td></tr>'
                f'<tr><td style="padding:24px 22px 4px"><div style="font-size:14px;color:{look["soft"]};margin-bottom:8px">From your {html.escape(self.sender)}</div>'
                f'<div style="font-family:{head};font-size:34px;line-height:1.2;color:{look["ink"]}">{html.escape(look["headline"])}</div>'
                f'<div style="font-size:15px;line-height:1.5;color:{look["soft"]};margin-top:10px">{html.escape(self.subtitle)}</div></td></tr>'
                f'<tr><td style="padding:0 20px 30px">{"".join(self.inner)}</td></tr></table></td></tr></table></body></html>')
            return "\n".join(self.text), page
        # The moods that mean business are set left and heavy; the kinder ones are centred.
        side, weight, size = ("center", "normal", 34) if look["lace"] else ("left", "bold", 32)
        page = (
            '<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<style>{style}</style></head><body style="margin:0;background:{look["bg"]}">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{look["bg"]}"><tr><td align="center" '
            f'style="padding:16px 8px"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{look["panel"]}" '
            f'style="max-width:640px;border:2px solid {look["edge"]};border-radius:{"20px" if look["lace"] else "0"};overflow:hidden;'
            f'font-family:{SANS};color:{look["ink"]};text-align:left">'
            f'<tr><td align="{side}" style="padding:28px 22px 22px;text-align:{side}">'
            f'<div style="font-size:14px;color:{look["soft"]};margin-bottom:10px">From your {html.escape(self.sender)}</div>'
            f'<div style="font-family:{look["font"]};font-size:{size}px;font-weight:{weight};line-height:1.2;color:{look["ink"]}">{html.escape(look["headline"])}</div>'
            f'<div style="font-family:{MONO};font-size:15px;font-weight:bold;color:{look["accent"]};margin-top:12px">'
            f'{html.escape(nice_day(self.day))}: {html.escape(look["tag"])}</div>'
            f'<div style="font-size:15px;line-height:1.5;color:{look["soft"]};margin-top:10px">{html.escape(self.subtitle)}</div></td></tr>'
            f'{trim}<tr><td style="padding:4px 20px 30px">{"".join(self.inner)}</td></tr></table></td></tr></table></body></html>')
        return "\n".join(self.text), page


def _due_now(task, today):
    return bool(task["due"]) and tasks.parse_day(task["due"]) <= today


def _summary(chosen, today):
    due = sum(_due_now(t, today) for t in chosen)
    return f"{len(chosen)} task{'s' * (len(chosen) != 1)} for today" + (f", {due} due or overdue." if due else ".")


def sender_name(manager):
    return f"{manager.name} manager"


def _offer(chosen, today):
    """The points up for grabs: every task on today's list, and the bonus for clearing it."""
    return sum(game.reward(t, today) for t in chosen) + (game.SWEEP if chosen else 0)


def _worth(task, today):
    return f"{facts(task, today)} \u00b7 +{game.reward(task, today)} XP"


def build_morning(manager, today, address, message_id, site_url, review, note, standing=None):
    """One manager's email. `standing` comes from game.standing. Returns subject, text, html. The review (from habits.py) picks the version."""
    chosen, others, blocked = manager.pick(today)
    look, strict = MOODS[review["mood"]], review["mood"] in ("stuck", "reset")
    look = look | (styles.for_email(manager.key, review["mood"]) or {})
    n = len(chosen)
    subject = subject_line(manager.key, manager.name,
                           f"{n} task{'s' * (n != 1)} for {nice_day(today)}" if n else f"A quick check-in, {nice_day(today)}")
    summary = _summary(chosen, today) if chosen else "No tasks for today."
    if not chosen:
        note = "Nothing on your list from me today. Here's where things stand, and what I need from you."
        summary, note = trackers.opening(manager.key, manager.state, today) or (summary, note)
    page = Page(look, today, summary, note, sender_name(manager))
    if standing:
        page.score(standing["areas"][manager.key], _offer(chosen, today))
    tracked = trackers.lines(manager.key, manager.state, today)
    if manager.key == outfit.KEY:  # you need to get dressed before anything else
        for title, found in tracked:
            page.lines(title, found)
        tracked = []
    for part in look["order"]:
        if part == "well":
            page.lines("What did move" if strict else "What you got done", review["went_well"])
        elif part == "noticed":
            page.lines("What's waiting" if strict else "Worth a look", review["noticed"])
        elif chosen:
            page.heading("Do this first")
            page.card(chosen[0]["title"], _worth(chosen[0], today), context_lines(chosen[0]), True, 22)
            if chosen[1:]:
                page.heading("Then these")
            for n, task in enumerate(chosen[1:], 2):
                page.card(f"{n}. {task['title']}", _worth(task, today), context_lines(task), _due_now(task, today))
    for title, found in tracked:
        page.lines(title, found)
    page.lines("Answer these for me", manager.state["notices"])
    page.button(address, reply_code(message_id), "Report back tonight", HOW_TO, [manager.name, *trackers.FORM.get(manager.key, [])])
    page.lines("Recorded from your last update", manager.state["recorded"])
    page.lines("Waiting on others", [f"{t['title']} ({facts(t, today)})" for t in blocked])
    page.lines("Also on my list", [f"{t['title']} ({facts(t, today)})" for t in others])
    page.site(site_url and f"{site_url}#{manager.key}")
    return (subject, *page.finish())


def build_overview(team, today, address, message_id, site_url, review, note, inbox=""):
    """The main manager's email: the few tasks that matter most, and where each area stands."""
    whole = team.everything()
    look, strict = MOODS[review["mood"]] | styles.for_email("main", review["mood"]), review["mood"] in ("stuck", "reset")
    plans = [(m, m.pick(today)[0]) for m in team.managers]
    every = [t for _, chosen in plans for t in chosen]
    owner = {t["id"]: m.name for m in team.managers for t in m.state["tasks"]}
    if every:
        summary = _summary(every, today) + " Each manager has sent you his own list."
    elif any(tasks.is_open(t) for t in whole["tasks"]):
        summary = "Nothing needs doing today."
        note = "Nothing is due today. Enjoy it, and tell me tonight if anything new comes up."
    else:
        summary = "Your list is empty. Reply with everything on your plate and I'll share it out tonight."
        note = ("I run the whole team, and none of them can help you with an empty list. Tell me what's going on at work, at home "
                "and everywhere else, with dates. Each manager will have his part in order by tomorrow morning.")
    page, standing = Page(look, today, summary, note, "main manager"), game.standing(team, today)
    page.score(standing, sum(_offer(chosen, today) for _, chosen in plans) + game.UPDATE, standing["new"])
    for part in look["order"]:
        if part == "well":
            page.lines("What did move" if strict else "What you got done", review["went_well"])
        elif part == "noticed":
            page.lines("What's waiting" if strict else "Worth a look", review["noticed"])
        elif every:
            ids = {t["id"] for t in every}
            order = [t for t in tasks.ranked(whole["tasks"], today) if t["id"] in ids]
            top = sorted(order, key=lambda t: bool(t.get("repeat")))[:3]  # one-off tasks before routines
            page.heading("If you only do three things" if len(every) > 3 else "Today")
            for n, task in enumerate(top, 1):
                page.card(f"{n}. {task['title']}", f"{owner[task['id']]} \u00b7 {_worth(task, today)}", [], n == 1, 20 if n == 1 else 18)
    page.lines("Your inbox", [inbox] if inbox else [])
    page.lines("Where each area stands", [f"{m.name}: {_summary(chosen, today)}" for m, chosen in plans if chosen])
    page.week(standing["last7"])
    page.ladder(team, standing["areas"])
    page.lines("Answer these for me", team.office.state["notices"])
    page.lines("Trackers waiting to start", [f"{m.name}: tell me {trackers.START[m.key]}." for m in team.managers
                                             if m.key in trackers.KEYS and not trackers.started(m.key, m.state)])
    page.button(address, reply_code(message_id), "Report back tonight", HOW_TO, [m.name for m in team.managers])
    page.lines("From your last update", team.office.state["recorded"])
    page.site(site_url)
    n = len(every)
    return (subject_line("main", "Main", f"Your day at a glance, {nice_day(today)}" + (f" ({n} task{'s' * (n != 1)})" if n else "")),
            *page.finish())


def build_night(team, day, tomorrow, address, message_id, site_url, today, note):
    """The main manager's night email, for every area. `today` (from habits.tonight) picks the version; `day` is ending."""
    look, standing = NIGHTS[today["mood"]] | styles.for_email("main", today["mood"]), game.standing(team, day)
    page = Page(look, day, "The whole team has its lists. Everything will be ready for you in the morning.", note, "main manager")
    page.score(standing, badges=standing["new"])
    page.lines("Points today", ([f"{standing['today']} XP in all"] if standing["today"] else [])
               + [f"{m.name}: +{n} XP" for m in team.managers if (n := standing["areas"][m.key]["today"])])
    page.lines("Level up!", [f"{name}: level {n}, {rank}" for name, n, rank in game.leveled_up(team, day)])
    for title, kind in (("You finished", "finished"), ("You moved forward", "worked")):
        page.lines(title, [f"{m.name}: {', '.join(found)}" for m in team.managers
                           if (found := habits.tonight(m.state, day)[kind])])
    for title, kind in (("All written down", "recorded"), ("When you have a moment", "notices")):
        page.lines(title, [f"{m.name}: {x}" for m in team.managers for x in m.state[kind]] + team.office.state[kind])
    coming = [t for m in team.managers for t in m.pick(tomorrow)[0] if not t.get("repeat")]
    page.week(standing["last7"])
    page.lines("A gentle look at tomorrow", [t["title"] for t in tasks.ranked(coming, tomorrow)[:3]])
    page.lines("A question for tonight", [voice_question(day)])
    if today["mood"] == "quiet":
        page.button(address, reply_code(message_id), "If you feel like it",
                    "Send me a few words about today whenever you're ready, even tomorrow morning.", ["Today"])
    page.site(site_url)
    text, styled = page.finish()
    return subject_line("main", "Main", f"Good night, {look['headline'][0].lower()}{look['headline'][1:]}"), text, styled
