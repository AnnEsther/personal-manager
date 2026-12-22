"""A short note to a chat channel (a Mattermost or Slack incoming webhook) each time the board is published.

It only says that and when, never anything from your tasks or emails. The webhook's
address goes in config.toml under [notify], which stays on this PC: anyone who has it can post to that channel.
Leave it empty to turn the notes off.
"""
import json
import logging
import urllib.request
from datetime import datetime

log = logging.getLogger("agent")


def post(config, text):
    """Sends one note. Never stops a run: a failed note is only written to the log."""
    url = (config.get("notify") or {}).get("webhook", "").strip()
    if not url:
        return False
    if not url.startswith("https://"):
        log.warning("Notify: the webhook must start with https://, so no note was sent")
        return False
    body = json.dumps({"text": f"{datetime.now():%a %d %b, %I:%M %p}: {text}"}).encode()
    try:
        request = urllib.request.Request(url, body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=15) as answer:
            return 200 <= answer.status < 300
    except Exception as problem:  # noqa: BLE001 - a note must never break a run
        log.warning("Notify: the note couldn't be sent (%s)", type(problem).__name__)
        return False

