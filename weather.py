"""The day's forecast, for the Outfit manager. This is the only thing here that asks an outside service anything.

Open-Meteo (free, no account) gets a rough position, rounded to about 10 km, and nothing else about you.
Without a saved place, no request is made and outfits are chosen without the weather.
"""
import json
import logging
import urllib.parse
import urllib.request
from pathlib import Path

PLACE = Path(__file__).resolve().parent / "data" / "place.json"
FORECAST = "https://api.open-meteo.com/v1/forecast"
SEARCH = "https://geocoding-api.open-meteo.com/v1/search"
PARTS = {"day": (7, 18), "evening": (17, 23)}
log = logging.getLogger("agent")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _get(url, **query):
    request = urllib.request.Request(f"{url}?{urllib.parse.urlencode(query)}", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.build_opener(_NoRedirect).open(request, timeout=20) as response:
        return json.loads(response.read(500_000))


def find_place(text):
    """Looks up "Denver, Colorado". Returns {"name", "lat", "lon"} or None."""
    name, *more = [x.strip() for x in text.split(",") if x.strip()] or [""]
    if not name:
        return None
    found = _get(SEARCH, name=name, count=10).get("results") or []
    for hint in more:  # "Portland, Maine" or "Paris, France"
        hint = hint.lower()
        found = [p for p in found if hint in (str(p.get(k, "")).lower() for k in ("admin1", "admin2", "country", "country_code"))]
    if not found:
        return None
    best = found[0]
    return {"name": ", ".join(str(best[k]) for k in ("name", "admin1", "country") if best.get(k)),
            "lat": round(best["latitude"], 1), "lon": round(best["longitude"], 1)}


def save_place(place):
    PLACE.parent.mkdir(exist_ok=True)
    PLACE.write_text(json.dumps(place), encoding="utf-8")


def summarize(hourly, day):
    """Boils hourly numbers down to {"day": {...}, "evening": {...}}, in Fahrenheit. None if the day isn't covered."""
    found = {}
    for part, (start, end) in PARTS.items():
        at = [i for i, t in enumerate(hourly["time"]) if t[:10] == day.isoformat() and start <= int(t[11:13]) <= end]
        values = lambda name: [hourly[name][i] for i in at if hourly[name][i] is not None]
        feels = values("apparent_temperature")
        if not feels:
            return None
        found[part] = {"low": round(min(feels)), "high": round(max(feels)), "rain": round(max(values("precipitation_probability") or [0])),
                       "snow": sum(values("snowfall") or [0]) > .1, "wind": round(max(values("wind_speed_10m") or [0]))}
    return found


def forecast(day):
    """The forecast for one day, or None if there's no place saved or the service can't be reached."""
    try:
        place = json.loads(PLACE.read_text(encoding="utf-8"))
        answer = _get(FORECAST, latitude=place["lat"], longitude=place["lon"], timezone="auto", temperature_unit="fahrenheit",
                      wind_speed_unit="mph", start_date=day.isoformat(), end_date=day.isoformat(),
                      hourly="apparent_temperature,precipitation_probability,snowfall,wind_speed_10m")
        return summarize(answer["hourly"], day)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        log.warning("The weather forecast couldn't be read, so outfits are chosen without it")
        return None


def words(part):
    if not part:
        return ""
    more = ["snow"] if part["snow"] else [f"{part['rain']}% chance of rain"] if part["rain"] >= 30 else []
    more += [f"wind up to {part['wind']} mph"] if part["wind"] >= 20 else []
    return ", ".join([f"feels like {part['low']} to {part['high']}\u00b0F", *more])
