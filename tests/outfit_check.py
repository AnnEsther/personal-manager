"""Runs two made-up laundry updates and one outfit choice through the real local model. Nothing is saved or sent."""
import sys
import tempfile
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import agent
import outfit
import team as teams
from brain import Brain
from preview_moods import DAY, sample
from test_agent import SETTINGS

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
REPLIES = ("Did the laundry! Clean now: black skinny jeans, white silk blouse, grey wool sweater, red wrap dress, blue mom jeans and two tees, one white and one striped. "
           "My husband loves the red dress on me. I also have black ankle boots and white sneakers. I don't like wearing yellow.",
           "Wore the black jeans with the grey sweater and the boots today. The boots are so comfy. We have date night on Sunday. Gave away the striped tee.")

if __name__ == "__main__":
    brain = Brain(tomllib.loads(agent.me.local("config.toml").read_text(encoding="utf-8")))
    print('started')
    with agent.model_running(brain), tempfile.TemporaryDirectory() as folder:
        team = teams.Team(Path(folder), SETTINGS)
        for n, reply in enumerate(REPLIES):
            began = time.time()
            agent.process_replies(team, brain, [(str(n), reply, DAY, DAY, None)], save=False)
            print(f"\n({time.time() - began:.0f}s) {reply}")
            for m in [team.office, *team.managers]:
                state = m.state
                print(*(f"   {getattr(m, 'name', 'Main')}: {x}" for x in state["recorded"] + [f"? {x}" for x in state["notices"]]), sep="\n")
                state["recorded"], state["notices"] = [], []
        for name, c in team["outfit"].state["track"].get("clothes", {}).items():
            print("  ", name, {k: c[k] for k in ("kind", "warmth", "style", "clean", "feels")})
        team, began = sample(Path(folder) / "looks"), time.time()
        outfit.choose(team["outfit"], brain)
        print(f"\nOutfits ({time.time() - began:.0f}s):", team["outfit"].state["looks"]["note"] or "(note dropped)")
        for title, found in outfit.lines(team["outfit"].state, DAY):
            print("  ", title, *found, sep="\n      ")
