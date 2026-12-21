"""What the manager says. The local model writes his note from checked facts; these lines stand in when it can't."""
import hashlib
import json
import re

import habits
import me
import layout
import tasks

# In the morning he is clear-eyed and on your side. At night he is warm. Never shame, never orders.
MORNING = {
    "fresh": (
        "I'll be keeping your list from now on. Each morning you'll get what matters most, in order, and each night I'd like to hear how it went. The first task below is a good place to begin.",
        "A clean page. Nothing behind us, nothing to make up for. The first task below is where I'd start.",
    ),
    "proud": (
        "You did what you said you would. That isn't luck; it's a habit forming. The first task below is a good place to put that momentum.",
        "Yesterday moved, and it moved because you moved it. Today's list is ready. I'd begin with the first one while the thread is still warm.",
        "Follow-through like yesterday's is what turns plans into a life. The first task below is next.",
    ),
    "steady": (
        "Things are moving. If you finish one task fully today, rather than touching several, that will matter most. I'd choose the first one below.",
        "Good ground covered. There's usually one task we circle around; if one of these is it, today might be its day.",
        "You're on track. One task brought fully over the line will feel better than five half-done. The first below is my suggestion.",
    ),
    "stuck": (
        "A few things have stood still, and that's information, not a verdict. Look at the first task below: does it need a smaller first step, a new date, or to be let go?",
        "Some of the list hasn't moved. Often that means a task is too big or too vague to start. Ten minutes on the first one below would tell us which.",
        "Most of yesterday's list is still waiting. That happens. Pick one: shrink the first task, move it, or drop it. Any of the three is progress.",
    ),
    "reset": (
        "The list has been standing still for a while. No blame in that; lives get full. Let's make it lighter: one small step on the first task today, and tell me tonight if anything should go.",
        "It's been quiet here for some days. Rather than catching up, let's start fresh: the smallest possible step on the first task below. Ten minutes counts.",
        "Things have stalled, and pushing harder rarely fixes that. Choose the one task below that matters most, do a little of it, and let me move or drop the rest.",
    ),
}
NIGHT = {
    "glowing": (
        "Look at what you finished today. That was real work, and it's done. Put it down now and let the evening be yours.",
        "You showed up and brought things to a close. Rest well tonight; tomorrow already has a head start.",
    ),
    "gentle": (
        "Not every day ends with something ticked off, and today still counted. Rest now. Tomorrow we'll take it one step at a time.",
        "Today was what it was. You told me how it went, and that matters more than the score. Sleep well.",
    ),
    "quiet": (
        "I didn't hear from you tonight, and that's all right. I hope the evening is gentle. Whenever you're ready, a line or two is enough.",
        "No update tonight, so I'll just say this: whatever today held, you can put it down now. Tomorrow is a fresh page.",
    ),
}
# One for each night, to think about or to answer in a reply. Never required.
QUESTIONS = (
    "What did you notice today that nobody asked you to notice?",
    "When did you feel most like yourself today?",
    "What is something you believe now that you didn't believe five years ago?",
    "If today were a page in a novel, what would its first line be?",
    "What did your body let you do today that you're glad of?",
    "Whose approval did you want today, and what would happen if you didn't need it?",
    "What is a question you'd love to spend a whole year on?",
    "What small thing in your home would you like to make with your own hands?",
    "What did {pet} teach you today?",
    "What would you do this weekend if nothing had to be useful?",
    "What is one thing you know a lot about that you rarely get to talk about?",
    "What was the kindest thing you did for yourself today?",
    "Which fear spoke loudest today, and was it telling the truth?",
    "What would the woman you're becoming do differently tomorrow?",
    "What book, idea or person changed how you see something this year?",
    "Where in nature would you go tomorrow if you could go anywhere?",
    "What did you and {partner} laugh about recently?",
    "What is something you used to love that you'd like to bring back?",
    "What would a version of tomorrow look like that is half as busy and twice as good?",
    "What is a boundary you held, or wish you had held, this week?",
    "What are you proud of that no one else knows about?",
    "If you could ask a great scientist one question, who and what would it be?",
    "What colour was today?",
    "What did you make, fix or tend today, however small?",
    "What is something you're curious about but have been afraid to look foolish asking?",
    "What does a good life look like on an ordinary Tuesday?",
    "Which of your habits is quietly working in your favour?",
    "What would you tell yourself at twenty, and what might she tell you back?",
    "What would you attempt if you were certain no one was watching?",
    "What are three things that went right today?",
)

RULES = """
Write 2 to 4 short sentences, speaking straight to her as "you" and calling yourself "I". No greeting, no sign-off, no lists, no emoji.
Use only the facts given. Never invent tasks, people, numbers, feelings or reasons. Say a guess only as a guess. Don't list every fact, because they are shown next to your note. Mention one or two.
Never use these: "stops today", "excuses", "show me", "no more", "enough", "you're better than this", "you've got this", "crush it", "lazy"."""
ONLY_NOTE = '\nAnswer only with JSON: {"note": "..."}'
CHIEF = "Main manager"
CHIEF_PERSONA = ("the head of her whole team of managers. Calm, sees the big picture, "
                 "helps her decide what matters most across her whole life.")
BOSS = """You are {name}, one of the managers who help a person run her life, writing the short note at the top of her morning email. Your character: {persona}
{about}
You are clear-eyed and on her side. You notice what happened, say it plainly, and help her decide. You respect that she decides.
Never criticise her as a person. No shame, guilt, threats, sarcasm or orders, and nothing about her body, health, worth or character.
End with one concrete suggestion of where to start, the first task for today, offered as advice, not a command.
Your mood today: """ + "{mood}" + RULES
MOODS = {
    "fresh": "a list with no history yet. Say briefly how you'll work together.",
    "proud": "she followed through. Name what she did and what it shows, plainly, without gushing.",
    "steady": "some things moved. Suggest finishing one task fully today.",
    "stuck": "little moved. Name the specific pattern in the facts as a fact, offer one possible reason only as a guess, and give her a real choice: make the task smaller, move it, or let it go.",
    "reset": "work has stood still for several days. Without any blame, say so simply, suggest the smallest possible first step, about ten minutes, and say that dropping or moving tasks is a valid choice.",
}
CARER = """You are the head of a person's team of managers, at the end of the day. At night you are warm and sincere, firmly on her side, never syrupy. No pressure, no criticism, nothing undone treated as a failing.
{about}
First say something true and kind about how today went, using the facts. Then tell her to rest.
Tonight: """ + "{mood}" + RULES
NIGHTS = {
    "glowing": "she finished something today. Celebrate it, specifically.",
    "gentle": "she told you how it went but nothing was finished. Honour any effort, without consolation clichés.",
    "quiet": "she sent no update. Don't assume why, or say how the day went. Just be there.",
}


def question(day):
    names = {"pet": me.P["pet"].get("name", ""), "partner": me.P["me"]["partner_name"] and me.P["me"]["partner"]}
    usable = [q for q in QUESTIONS if all(names[k] for k in names if "{" + k + "}" in q)]
    return usable[day.toordinal() % len(usable)].format(**names)


def morning_facts(state, day, limit, counts=()):
    """Returns (mood, facts as text) for one manager, or for everyone's records together."""
    past = habits.review(state, day)
    chosen = tasks.pick(state["tasks"], day, limit)[0]
    lines = [*past["went_well"], *past["noticed"]] or ["There is no history yet."]
    lines += counts
    if chosen:
        due = layout.due_text(chosen[0], day)
        lines.append(f"First task for today: {chosen[0]['title']}" + (f" ({due})" if due else ""))
    else:
        lines.append("There are no tasks for today.")
    return past["mood"], "\n".join(lines)


def night_facts(state, day):
    today = habits.tonight(state, day)
    lines = [f"Finished today: {', '.join(today['finished'])}" if today["finished"] else "",
             f"Worked on today: {', '.join(today['worked'])}" if today["worked"] else ""]
    return today["mood"], "\n".join(x for x in lines if x) or "Nothing was reported as finished or worked on."


def counts(team, day):
    """One line per manager who has something for the day."""
    return [f"{m.name}: {len(chosen)} task{'s' * (len(chosen) != 1)} today" for m in team.managers if (chosen := m.pick(day)[0])]


def _key(day, mood, given):
    return hashlib.sha256(json.dumps([day.isoformat(), mood, given]).encode()).hexdigest()[:16]


def acceptable(note, given):
    """Every number he mentions must be in the facts, and the note must be a sensible length."""
    if not isinstance(note, str) or not 40 <= len(note) <= 700 or re.search(r"https?://|[{}<>*#]", note):
        return False
    return set(re.findall(r"\d+", note)) <= set(re.findall(r"\d+", given))


def _keep(holder, kind, day, mood, given, text):
    text = str(text).strip()
    if acceptable(text, given):
        holder["voice"][kind] = {"for": _key(day, mood, given), "text": text}


def _has(holder, kind, day, mood, given):
    return holder["voice"].get(kind, {}).get("for") == _key(day, mood, given)


def boss(name, persona, mood):
    return BOSS.replace("{name}", name).replace("{persona}", persona).replace("{about}", me.about()).replace("{mood}", MOODS[mood])


def stale(manager, day):
    """Tasks for the day that need a fresh briefing. Plain routines like feeding the dog don't need one."""
    return [t for t in manager.pick(day)[0] if not (t.get("repeat") and not t["details"])
            and (not t["briefing"] or t["briefing"]["for"] != tasks.fingerprint(t))]


def needs_plan(manager, day):
    if not manager.pick(day)[0]:
        return False
    return bool(stale(manager, day)) or not _has(manager.state, "morning", day, *morning_facts(manager.state, day, manager.per_day))


def plan(manager, brain, day):
    """The manager's own step: his note and his briefings for the day. Bad answers are dropped; stand-ins cover them."""
    mood, given = morning_facts(manager.state, day, manager.per_day)
    waiting = {t["id"]: t for t in stale(manager, day)}
    answer = brain.plan(boss(f"{manager.name} manager", manager.persona, mood), given, list(waiting.values()))
    if not answer:
        return
    _keep(manager.state, "morning", day, mood, given, answer["note"])
    for b in answer["briefings"]:
        task = waiting.get(b["id"].strip().upper())
        if task and b["context"].strip() and b["first_step"].strip():
            task["briefing"] = {"for": tasks.fingerprint(task), "context": tasks._line(b["context"], 500),
                                "first_step": tasks._line(b["first_step"], 240)}


def _chief_facts(team, day):
    return morning_facts(team.everything(), day, 3, counts(team, day))


def chief_needs_note(team, day):
    return bool(counts(team, day)) and not _has(team.office.state, "morning", day, *_chief_facts(team, day))


def write_chief_note(team, brain, day):
    mood, given = _chief_facts(team, day)
    text = brain.note(boss(CHIEF, CHIEF_PERSONA, mood) + ONLY_NOTE, given, lambda x: acceptable(x, given))
    _keep(team.office.state, "morning", day, mood, given, text or "")


def write_night_note(team, brain, day):
    mood, given = night_facts(team.everything(), day)
    text = brain.note(CARER.replace("{about}", me.about(goals=False)).replace("{mood}", NIGHTS[mood]) + ONLY_NOTE, given, lambda x: acceptable(x, given))
    _keep(team.office.state, "night", day, mood, given, text or "")


def _say(holder, kind, day, mood, given, lines, shift=0):
    if _has(holder, kind, day, mood, given):
        return holder["voice"][kind]["text"]
    return lines[mood][(day.toordinal() + shift) % len(lines[mood])]


def manager_note(manager, day):
    mood, given = morning_facts(manager.state, day, manager.per_day)
    return _say(manager.state, "morning", day, mood, given, MORNING, sum(map(ord, manager.key)))


def chief_note(team, day):
    return _say(team.office.state, "morning", day, *_chief_facts(team, day), MORNING)


def night_note(team, day):
    return _say(team.office.state, "night", day, *night_facts(team.everything(), day), NIGHT)
