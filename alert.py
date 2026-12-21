"""The pop-up that asks before a reply run uses the graphics card.

It sits on top of everything on the main screen and plays a sound. You can start now or snooze. If nobody answers
in a minute, the run goes ahead. Closing it with X snoozes for the shortest time.
"""
import json
import logging
import winsound
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger("agent")
SNOOZES = ((15, "15 minutes"), (30, "30 minutes"), (60, "1 hour"), (120, "2 hours"), (240, "4 hours"))
WAIT = 60

# Her palette (see styles.py): parchment card, wine button, moss for snoozing.
INK, SOFT, CARD, EDGE, WINE, MOSS = "#2b2420", "#5e5246", "#f5eedd", "#b08d4a", "#5e1a2c", "#3f5a36"
SERIF = "Palatino Linotype"


def ask(count, seconds=WAIT):
    """Returns ("run", 0) or ("snooze", minutes). With no screen to show it on, the run goes ahead."""
    try:
        return _window(count, seconds)
    except Exception as e:  # no desktop (signed out, or running as a service)
        log.info("Pop-up couldn't show (%s), so the run goes ahead", type(e).__name__)
        return "run", 0


def _chime(name="SystemExclamation"):
    winsound.PlaySound(name, winsound.SND_ALIAS | winsound.SND_ASYNC)


def _window(count, seconds):
    import tkinter as tk

    answer = ["snooze", SNOOZES[0][0]]  # closing with X
    left, pending = [seconds], []
    root = tk.Tk()
    root.title("Work manager")
    root.configure(bg=EDGE)
    root.resizable(False, False)
    root.attributes("-topmost", True)

    card = tk.Frame(root, bg=CARD, padx=26, pady=20)
    card.pack(padx=2, pady=2)
    tk.Label(card, text="Your manager has your reply", font=(SERIF, 17, "italic"), fg=WINE, bg=CARD).pack(anchor="w")
    what = f"{count} new update{'s' * (count != 1)} to read. Reading uses the graphics card for about {10 * count} to {15 * count} minutes."
    tk.Label(card, text=what, font=(SERIF, 11), fg=INK, bg=CARD, wraplength=380, justify="left").pack(anchor="w", pady=(6, 12))
    clock = tk.Label(card, font=(SERIF, 11, "bold"), fg=SOFT, bg=CARD)
    clock.pack(anchor="w", pady=(0, 14))

    row = tk.Frame(card, bg=CARD)
    row.pack(fill="x")

    def done(choice, minutes=0):
        answer[:] = [choice, minutes]
        for job in pending:
            root.after_cancel(job)
        root.destroy()

    button = dict(font=(SERIF, 11), relief="flat", padx=14, pady=6, cursor="hand2", bd=0)
    start = tk.Button(row, text="Start now", bg=WINE, fg="white", activebackground="#7a2a3a", activeforeground="white",
                      command=lambda: done("run"), **button)
    start.pack(side="left")
    pick = tk.StringVar(value=SNOOZES[1][1])
    menu = tk.OptionMenu(row, pick, *(label for _, label in SNOOZES))
    menu.configure(font=(SERIF, 11), bg=CARD, fg=INK, activebackground=CARD, relief="flat", highlightthickness=1,
                   highlightbackground=EDGE, bd=0)
    menu["menu"].configure(font=(SERIF, 11), bg=CARD, fg=INK)
    menu.pack(side="right")
    tk.Button(row, text="Snooze for", bg=MOSS, fg="white", activebackground="#1f3527", activeforeground="white",
              command=lambda: done("snooze", dict((l, m) for m, l in SNOOZES)[pick.get()]), **button).pack(side="right", padx=(0, 6))
    root.protocol("WM_DELETE_WINDOW", lambda: done("snooze", SNOOZES[0][0]))

    def tick():
        if left[0] <= 0:
            return done("run")
        clock.configure(text=f"Starting by itself in {left[0]} seconds")
        if left[0] == 10:
            _chime("SystemAsterisk")
        left[0] -= 1
        root.attributes("-topmost", True)  # stay above windows opened since
        pending[:] = [root.after(1000, tick)]

    # Middle of the main screen, a little above centre. Windows places a new window itself, so this is set once it shows.
    def place():
        w, h = root.winfo_width(), root.winfo_height()
        root.geometry(f"+{(root.winfo_screenwidth() - w) // 2}+{(root.winfo_screenheight() - h) // 3}")
    root.update()
    place()
    root.after(50, place)
    root.lift()
    root.focus_force()
    start.focus_set()
    _chime()
    tick()
    root.mainloop()
    return tuple(answer)


# --- snoozing ---

def snoozed_until(path):
    try:
        return datetime.fromisoformat(json.loads(Path(path).read_text(encoding="utf-8"))["until"])
    except (OSError, ValueError, KeyError):
        return None


def snooze(path, minutes, now=None):
    until = (now or datetime.now()) + timedelta(minutes=minutes)
    Path(path).write_text(json.dumps({"until": until.isoformat(timespec="minutes")}), encoding="utf-8")
    return until


def wake(path):
    Path(path).unlink(missing_ok=True)


if __name__ == "__main__":  # try it: .venv\Scripts\python.exe alert.py
    print(ask(1))
