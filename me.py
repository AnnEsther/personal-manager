"""Reads profile.toml: who she is, as far as the managers need to know. Nothing here is shown on the board."""
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent


def local(name):
    """Your own settings file if you have one, otherwise the placeholder copy in examples/."""
    own = HERE / name
    return own if own.exists() else HERE / "examples" / name


FILE = local("profile.toml")


def load(path=FILE):
    try:
        found = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        found = {}
    me = {"name": "", "partner": "their partner", "partner_name": "", "home": ""} | found.get("me", {})
    return {"me": me, "pet": found.get("pet", {}), "style": {"words": "", "colours": [], "fabrics": ""} | found.get("style", {}),
            "goals": found.get("goals", {}).get("list", []), "money": {"savings_goal": 0} | found.get("money", {}),
            "voice": found.get("voice", {}).get("rules", "")}


P = load()


def people():
    """A line that tells the AI who is who in her replies."""
    me, pet = P["me"], P["pet"]
    found = [f"The person is {me['name']}." if me["name"] else ""]
    if me["partner_name"]:
        found.append(f"{me['partner']} is her husband, {me['partner_name']}.")
    if pet.get("name"):
        found.append(f"{pet['name']} is her {pet.get('kind', 'dog')}.")
    return " ".join(x for x in found if x)


def about(goals=True):
    """For notes and briefings: who she is, how to talk to her, and what she's working toward."""
    found = [people(), f"How to talk to her: {P['voice']}" if P["voice"] else ""]
    if goals and P["goals"]:
        found.append("What she's working toward (mention one only if today's task truly connects to it): " + "; ".join(P["goals"]) + ".")
    return "\n".join(x for x in found if x)
