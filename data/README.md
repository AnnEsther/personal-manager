# data

Everything the managers know about your days is kept here, on your PC only. It's created by the first run.

| File | What it holds |
|---|---|
| `office.json` | The main manager: emails sent, replies read, the game, the night notes |
| `managers/<key>.json` | Each manager's tasks, notes, habits and tracker |
| `place.json` | Your town's rough position, for the weather (`agent.py place "Town, State"`) |
| `dashboard.html` | The board, unlocked, for this PC only |
| `snooze.json` | When a snoozed reply check may ask again |
| `agent.log` | What each run did. Task text and email addresses are never written here |
| `samples/` | Made-up emails and board from `tests\preview_moods.py` |

Nothing in this folder goes into the repository.
