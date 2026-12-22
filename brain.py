"""Reads replies and writes briefings with a model running on this PC.

The model has no tools and changes nothing. It returns JSON proposals, which tasks.py checks.
"""
import json
import re
import urllib.error
import urllib.request
from datetime import timedelta
from urllib.parse import urlparse

import me
import outfit
import tasks
import trackers

_TEXT = {"type": "string"}
CHANGES = {
    "type": "object",
    "properties": {
        "changes": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "quote": _TEXT,
                "action": {"type": "string", "enum": ["update", "complete", "add"]},
                "task_id": _TEXT, "title": _TEXT, "details": _TEXT, "project": _TEXT,
                "priority": {"type": "string", "enum": ["", *tasks.PRIORITIES]},
                "status": {"type": "string", "enum": ["", *tasks.STATUSES]},
                "due": _TEXT, "repeat": _TEXT, "progress": {"type": "integer"},
                "worked": {"type": "boolean"}, "note": _TEXT,
            },
            "required": ["quote", "action", "task_id", "title", "details", "project", "priority", "status",
                         "due", "repeat", "progress", "worked", "note"],
        }},
        "unclear": {"type": "array", "items": _TEXT},
    },
    "required": ["changes", "unclear"],
}
ROUTES = {
    "type": "object",
    "properties": {"sentences": {"type": "array", "items": {
        "type": "object", "properties": {"number": {"type": "integer"}, "managers": {"type": "array", "items": {
            "type": "object", "properties": {"key": _TEXT, "words": _TEXT}, "required": ["key", "words"]}}},
        "required": ["number", "managers"]}}},
    "required": ["sentences"],
}
PLAN = {
    "type": "object",
    "properties": {"note": _TEXT, "briefings": {"type": "array", "items": {
        "type": "object", "properties": {"id": _TEXT, "context": _TEXT, "first_step": _TEXT},
        "required": ["id", "context", "first_step"]}}},
    "required": ["note", "briefings"],
}
LOOKS = {
    "type": "object",
    "properties": {"note": _TEXT, "looks": {"type": "array", "items": {
        "type": "object", "properties": {"occasion": {"type": "integer"}, "choice": {"type": "integer"}, "why": _TEXT, "tip": _TEXT},
        "required": ["occasion", "choice", "why", "tip"]}}},
    "required": ["note", "looks"],
}
NOTE = {"type": "object", "properties": {"note": _TEXT}, "required": ["note"]}
ROUTE = """You are the main manager. A person sent one update about their whole life, cut into numbered sentences. Decide which manager handles each sentence. Answer only with JSON.

For every number you are asked about, list the managers it concerns, each with "key" and "words":
- Usually one key. Give more than one only if the sentence has separate news for different managers, like "finished the report and fed the dog".
- One piece of news goes to one manager only, the one who knows most about it. Anything for a pet, like its tablets or food, is only for pets.
- words: "" if the sentence has one manager. If it has several, copy letter for letter the part of the sentence that each one needs, so that together the parts cover the sentence: "finished the report" and "fed the dog". If a part makes no sense alone, as in "finished the report and the laundry", use "" for all of them.
- Use the managers' open tasks to recognise what a sentence is about. Use the sentences around it to understand words like "it" or "that".
- Numbers about their body, like weight, steps and calories, are for health. What food is at home, going bad, run out or needs buying is only for kitchen, never for errands. Cleaning jobs that are done are for housekeeping.
- An answer to the night's reflection question, or a thought about their own life and growth, is for growth.
- Clothes named one by one, whether washed, worn, new or given away, and what they or their partner think of them, are for outfit. So are colours they like or avoid wearing. So are places they need to dress for. Doing the laundry as a job is for housekeeping. "Did laundry, clean now: black jeans" is for both.
- Books they read, and time on crafts or study (knitting, crochet, painting, writing, singing, AI or courses), are for growth. Their total savings is for money.
- Anything they did together with their husband, or for him, is for marriage, even when it sounds like food, cooking, exercise or chores: "{partner} and I cooked dinner" or "hiked with {partner}" is for marriage, not kitchen or health. So are dates, gifts for him, his birthday, and real talks between them. Taking their pet somewhere new or busy is for pets.
- Having talked to or met someone else from their private life, like family or friends, is news for relationships, even without a task. A colleague met for work is for work.
- Use the key "none" only for small talk that contains no task, progress, plan, request, number or finished activity.
- Use an empty list if you really can't tell.""".replace("{partner}", me.P["me"].get("partner") or "my husband")

READ_REPLY = """You keep a person's task list. They wrote an end-of-day update. Turn it into changes to the list. Answer only with JSON.

Each change has these fields. Use "" for any text field, and -1 for progress, when the update doesn't say.
- quote: the exact words from the update that this change comes from, copied letter for letter. Keep it short and unbroken.
- action: "complete" if a listed task is finished, "update" for any other news about a listed task, "add" for a task that is not on the list.
- task_id: the id of the listed task, like T3. "" for add.
- title: for add, a short name starting with a verb. For update, only if they rename the task.
- details: for add, every useful fact they gave about the new task. For update, only new facts about what the task is. Progress goes in note, never here.
- project: only if they name one.
- priority: high, medium or low, only if they say so. "urgent", "asap" and "important" mean high. "whenever" and "no rush" mean low.
- status: for update only: "in progress" (they did any part of it), "blocked" (waiting on someone or something), "todo", or "dropped" (cancelled or no longer needed).
- due: a date as YYYY-MM-DD, taken from the calendar below. A weekday name means the first one listed there, never today. "none" if they remove a due date.
- repeat: only if it happens again and again: "daily", "weekdays", "weekly", "monthly", "yearly" or "every N days". For "every Sunday", use "weekly" with due on the next Sunday. Birthdays are "yearly". "none" if they want it to stop repeating.
- progress: 0 to 100, only if they give an amount. "half done" is 50, "almost done" is 90.
- worked: true only if they say they did some work on this task. false if they only changed a date, priority or detail, or say they did not get to it.
- note: one short plain sentence recording what they said about progress, decisions, or what is left. Use only their facts.

Rules:
- Make one change per task. Put all news about the same task into that one change.
- Match loosely worded mentions to the listed task they clearly mean.
- If words could mean two or more listed tasks, or you can't tell what they want, make no change for them. Put a short question in "unclear" that names the possible tasks.
- "Started", "tried" or "worked on" is not finished. Never mark a task complete unless they say it is finished, done, sent, submitted or similar.
- A repeating task that was done today is "complete", like any other. It stays on the list for next time.
- A listed task they don't mention gets no change.
- Work they say they still have to do, which is not on the list, is an "add". Finished work that is not on the list needs no change.
- Ignore greetings, small talk, and empty headings such as "Done:" with nothing after them.
- Never invent tasks, dates or priorities."""

PLAN_RULES = """Besides the note, brief them on each task listed under "Tasks to brief". In "briefings", give one entry per task:
- id: the task's id.
- context: one or two short plain sentences: what the task is and where it stands, so they can pick it up quickly.
- first_step: one short, concrete action to start with, beginning with a verb.
In briefings, be neutral and practical, with no reprimands. Where it helps, say in a few words why the task matters or how it works, so she understands rather than just obeys. Use only the facts given. Never invent names, numbers, files, tools or deadlines. If little is known, say what is missing, and make the first step finding that out. Don't mention the due date, priority, status or percentage, because they are shown separately.
Answer only with JSON: {"note": "...", "briefings": [...]}"""


class ModelUnavailable(Exception):
    """The local model can't be used at all, so the work should wait for a later run."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


# No proxies and no redirects, so a request can't leave this PC.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def calendar(today, days=21):
    # Today's weekday is left out, so "by Friday" written on a Friday means next Friday.
    names = {0: "today", 1: "tomorrow, "}
    return "\n".join(f"{d.isoformat()} = {names.get(n, '')}{f'{d:%A}' if n else ''}"
                     for n, d in ((n, today + timedelta(days=n)) for n in range(days)))


def task_line(task):
    parts = [task["id"], task["title"], task["status"], f"{task['progress']}%", f"{task['priority']} priority"]
    if task["due"]:
        parts.append(f"due {task['due']}")
    if task.get("repeat"):
        parts.append(f"repeats {task['repeat']}")
    if task["project"]:
        parts.append(f"project: {task['project']}")
    if task["details"]:
        parts.append(f"details: {task['details'][:200]}")
    if task["notes"]:
        parts.append(f"last note: {task['notes'][-1]['text'][:160]}")
    return " | ".join(parts)


class Brain:
    def __init__(self, config):
        self.model = config["model"]["name"]
        self.url = config["model"]["url"].rstrip("/")
        self.timeout = config["model"].get("timeout_seconds", 600)
        parsed = urlparse(self.url)
        if parsed.scheme != "http" or parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ModelUnavailable("The model url must be on this PC (http://localhost:11434).")
        if "cloud" in self.model.lower():
            raise ModelUnavailable("Ollama cloud models are not allowed, because they send your tasks off this PC.")

    def _post(self, path, payload, timeout):
        request = urllib.request.Request(
            self.url + path, json.dumps(payload).encode(), {"Content-Type": "application/json"})
        with _opener.open(request, timeout=timeout) as response:
            return json.load(response)

    def check(self):
        """Confirms the model is installed and really runs on this PC."""
        try:
            info = self._post("/api/show", {"model": self.model}, 15)
        except urllib.error.HTTPError as e:
            raise ModelUnavailable(f"Ollama does not have the model {self.model} (error {e.code}).") from None
        except (OSError, ValueError):
            raise ModelUnavailable("Ollama is not responding on this PC.") from None
        if info.get("remote_host") or info.get("remote_model"):
            raise ModelUnavailable(f"{self.model} runs in the cloud, so it is not allowed.")

    def _ask(self, system, prompt, schema, usable, effort, length=5000):
        payload = {
            "model": self.model, "stream": False, "format": schema, "keep_alive": "5m",
            "options": {"temperature": 0, "num_ctx": 16384, "num_predict": length},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        }
        if self.model.startswith("gpt-oss"):
            payload["think"] = effort
        for attempt in range(2):
            payload["options"]["seed"] = attempt
            try:
                text = self._post("/api/chat", payload, self.timeout)["message"]["content"]
                answer = json.loads(re.sub(r"^```(?:json)?|```$", "", text.strip()))
                if usable(answer):
                    return answer
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                pass
        self.check()  # raises if the model went away, so the reply is kept for later
        return None

    def read_reply(self, text, state, when, manager=None, whole="", others=()):
        """Returns {"changes": [...], "unclear": [...]}, or None if the answers were unusable."""
        recent = (when - timedelta(days=7)).isoformat()
        known = [t for t in state["tasks"] if tasks.is_open(t) or t["completed"] >= recent and t["completed"]]
        listed = "\n".join(task_line(t) for t in known) or "(the list is empty)"
        area = ""
        if manager:
            area = (f"You look after one area only: {manager.name}. It covers {manager.covers}.\n"
                    "Other managers handle everything else. Make no change for things outside your area, even if they are "
                    "in the same sentence, and don't ask about them.\n\n")
            if others:
                area += ("These managers got the same sentence, and will record what is theirs. Leave it to them:\n"
                         + "\n".join(f"- {m.name}: {m.covers}" for m in others) + "\n\n")
            if whole and whole.strip() != text.strip():
                area += f"Their full message, only to help you understand. Quote from the update below it:\n<message>\n{whole[:6000]}\n</message>\n\n"
        prompt = (f"{me.people()}\n\nCalendar:\n{calendar(when)}\n\nTask list:\n{listed}\n\n"
                  f"{area}The person's update, written {when.isoformat()}:\n<update>\n{text[:8000]}\n</update>")
        system, schema = READ_REPLY, CHANGES
        if manager and manager.key in trackers.KEYS:
            system += "\n\n" + trackers.prompt(manager.key, state)
            schema = {"type": "object", "properties": CHANGES["properties"] | {"track": trackers.schema(manager.key)},
                      "required": ["track", "changes", "unclear"]}
        return self._ask(system, prompt, schema, lambda a: (
            isinstance(a["changes"], list) and all(isinstance(c, dict) for c in a["changes"])
            and isinstance(a["unclear"], list) and isinstance(a.get("track", []), list)), "medium",
            9000 if manager and manager.key == outfit.KEY else 5000)  # a load of laundry is a long list

    def note(self, system, facts, usable):
        """A short note in the manager's voice, or None if no answer was acceptable."""
        answer = self._ask(system, f"Facts:\n{facts}", NOTE, lambda a: usable(a["note"].strip()), "low")
        return answer and answer["note"].strip()

    def route(self, sentences, wanted, managers, written_to=None):
        """Returns {sentence number: {manager key: his words, or ""}}, or None."""
        team = "\n".join(
            f"- {m.key}: {m.covers}. Open tasks: " + ("; ".join(
                t["title"] for t in m.state["tasks"] if tasks.is_open(t))[:700] or "none")
            + (f". Also knows: {', '.join(names)[:400]}" if (names := trackers.known_words(m.key, m.state)) else "") for m in managers)
        hint = f"This was a reply to the {written_to} manager, so anything vague probably concerns {written_to}.\n\n" if written_to else ""
        prompt = (f"{me.people()}\n\nManagers:\n{team}\n\n{hint}Sentences:\n" + "\n".join(f"{n}. {s[:600]}" for n, s in enumerate(sentences, 1))
                  + f"\n\nDecide for these numbers: {', '.join(map(str, wanted))}")
        answer = self._ask(ROUTE, prompt, ROUTES, lambda a: all(
            isinstance(s["number"], int) and all(isinstance(m["key"], str) and isinstance(m["words"], str) for m in s["managers"]) for s in a["sentences"]), "low")
        return answer and {s["number"]: {m["key"].strip().lower(): m["words"] for m in s["managers"]} for s in answer["sentences"]}

    def dress(self, system, facts):
        """Picks one of the numbered outfits for each occasion. Returns {"note", "looks"} or None."""
        return self._ask(system, facts, LOOKS, lambda a: isinstance(a["note"], str) and all(
            type(x["occasion"]) is int and type(x["choice"]) is int and isinstance(x["why"], str) and isinstance(x["tip"], str) for x in a["looks"]), "low")

    def plan(self, system, facts, listed):
        """One manager's note and his task briefings, in a single question. Returns {"note", "briefings"} or None."""
        about = "\n\n".join(self._about(t) for t in listed) or "(none)"
        return self._ask(f"{system}\n\n{PLAN_RULES}", f"Facts for the note:\n{facts}\n\nTasks to brief:\n{about}", PLAN,
                         lambda a: isinstance(a["note"], str) and all(
                             isinstance(b[k], str) for b in a["briefings"] for k in ("id", "context", "first_step")), "low")

    def _about(self, task):
        notes = " / ".join(f"{n['date']}: {n['text']}" for n in task["notes"][-6:]) or "(none)"
        return (f"{task['id']}: {task['title']}\nProject: {task['project'] or '(not given)'}\n"
                f"Details: {task['details'] or '(none given)'}\nNotes, oldest first: {notes}")
