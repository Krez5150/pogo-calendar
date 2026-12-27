"""Merge selected GO Calendar feeds into one calendar, docs/pogo.ics."""
import html
import json
import pathlib
import re
import urllib.request
from datetime import datetime, timedelta

import check

# Add or remove feeds here.
FEEDS = [
    "event",
    "community_day",
    "raid_day",
    "raid_hour",
    "raid_battles",
    "pokemon_spotlight_hour",
    "max_battles",
    "max_mondays",
    "pokemon_go_tour",
]
# For these feeds, keep only events with this word in the title.
ONLY = {"pokemon_go_tour": "Global"}
# These feeds' event pages only repeat the title and time, so skip them.
NO_SUMMARY = {"raid_hour", "raid_battles", "pokemon_spotlight_hour"}
# These run for a week or more as a reference, so they don't need an alert.
NO_ALERT = {"raid_battles"}

BASE = "https://github.com/othyn/go-calendar/releases/latest/download/gocal__{}.ics"
DETAILS = "https://raw.githubusercontent.com/bigfoott/ScrapedDuck/data/events.json"
OUT = pathlib.Path(__file__).parent / "docs" / "pogo.ics"


def fetch(url, timeout=60):
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (compatible; calendar-builder)"})
    with urllib.request.urlopen(request, timeout=timeout) as r:
        return r.read().decode("utf-8")


# --- Calendar text -------------------------------------------------------

def escape(text):
    return re.sub(r"([\\;,])", r"\\\1", text).replace("\n", "\\n")


def unescape(text):
    return re.sub(r"\\(.)", lambda m: "\n" if m[1] in "nN" else m[1], text)


def fold(line):
    """Split a line so that no part is longer than 75 bytes."""
    parts, size = [""], 0
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > 75:
            parts.append(" ")
            size = 1
        parts[-1] += char
        size += width
    return "\n".join(parts)


def value(block, name):
    match = re.search(rf"^{name}(?:;[^:\n]*)?:(.*)$", block, re.M)
    return match[1] if match else ""


# --- Extra details: a bonus if available, never required -----------------

def load_details():
    try:
        return {e["eventID"]: e for e in json.loads(fetch(DETAILS))}
    except Exception as error:
        print(f"Details unavailable, using basic text: {error}")
        return {}


def load_summary(url):
    """Return the one-line summary from an event's Leek Duck page."""
    if not url.startswith("https://leekduck.com/"):
        return ""
    try:
        page = fetch(url, timeout=15)
    except Exception as error:
        print(f"No summary for {url}: {error}")
        return ""
    match = re.search(r'<meta name="description" content="([^"]*)"', page)
    text = html.unescape(match[1]).strip() if match else ""
    if "Stay tuned" in text:
        return "Details haven't been announced yet."
    if text.endswith(("...", "…")):  # Cut off: end at a sentence or a whole word.
        text = text.rstrip(".…")
        sentence = re.match(r"(.*(?<![ap]\.m)[.!?])\s+[A-Z]", text, re.S)
        if sentence:
            return sentence[1]
        if not text.endswith(" "):
            text = text.rpartition(" ")[0]
        return text.rstrip(" ,") + "…"
    return text


def names(items):
    return ", ".join(item["name"] for item in items)


def times(text):
    """Turn "3x Catch XP" into "3× Catch XP"."""
    return re.sub(r"\b(\d+)x ", r"\1× ", re.sub(r"<[^>]+>", "", text))


def when(event):
    """Return the real start and end, which all-day entries don't show."""
    start, end = event.get("start") or "", event.get("end") or ""
    if not start or not end or start.endswith("Z") or end.endswith("Z"):
        return ""
    start, end = datetime.fromisoformat(start), datetime.fromisoformat(end)
    day = lambda d: f"{d:%a, %b} {d.day}, "
    clock = lambda d: f"{d.hour % 12 or 12}:{d:%M} {'AM' if d.hour < 12 else 'PM'}"
    same_day = start.date() == end.date()
    return (f"{day(start)}{clock(start)} – {'' if same_day else day(end)}{clock(end)}"
            " local time")


def raid_shinies(event, details):
    """Look up which of a Raid Hour's bosses can be shiny that week."""
    return [
        boss
        for raid in details.values()
        if raid.get("eventType") == "raid-battles"
        and (raid.get("start") or "9") <= event["start"] <= (raid.get("end") or "")
        for boss in raid["extraData"]["raidbattles"]["bosses"]
        if boss["canBeShiny"] and boss["name"].split(" (")[0] in event["name"]
    ]


def highlights(event, details):
    """Return bonuses, featured Pokémon and shinies as lines of text."""
    extra = event.get("extraData") or {}
    lines = []
    if spotlight := extra.get("spotlight"):
        lines.append(f"Bonus: {spotlight['bonus']}")
        lines.append(f"Featured: {names(spotlight['list'])}")
        if shinies := [p for p in spotlight["list"] if p["canBeShiny"]]:
            lines.append(f"Can be shiny: {names(shinies)}")
    if community := extra.get("communityday"):
        lines.append(f"Featured: {names(community['spawns'])}")
        if community["shinies"]:
            lines.append(f"Can be shiny: {names(community['shinies'])}")
        if community["bonuses"]:
            lines.append("\nBonuses:")
            lines += [f"• {times(b['text'])}" for b in community["bonuses"]]
            lines += [times(note) for note in community["bonusDisclaimers"]]
    if raids := extra.get("raidbattles"):
        lines.append(f"Raid bosses: {names(raids['bosses'])}")
        if shinies := [p for p in raids["bosses"] if p["canBeShiny"]]:
            lines.append(f"Can be shiny: {names(shinies)}")
    if event.get("eventType") == "raid-hour" and event.get("start"):
        if shinies := raid_shinies(event, details):
            lines.append(f"Can be shiny: {names(shinies)}")
    return "\n".join(lines)


def optional(function, *args):
    """Run a details function, but never let odd data stop the build."""
    try:
        return function(*args)
    except Exception as error:
        print(f"Skipped {function.__name__} for {args[0].get('eventID')}: {error!r}")
        return ""


# --- What each event says ------------------------------------------------

def make_title(title, event, summary):
    title = re.sub(r"^\[[^\]]+\]\s*", "", title)
    title = re.sub(r"^\[Makeup\]\s*(.*)", r"\1 (Makeup)", title)
    title = re.sub(r"^(.*) during Max Monday$", r"\1 Max Monday", title)
    title = re.sub(r" Formes?\)", ")", title)
    # "Mega Glalie in Mega Raids" -> "Mega Raids: Glalie"
    if raid := re.match(r"(.+) in (\S+) Raid(?:s| Battles)$", title):
        bosses, tier = raid[1].replace(f"{raid[2]} ", ""), raid[2].replace("-star", "★")
        title = f"{tier} Raids: {bosses}"
    # "A (Therian), B (Therian), and C (Therian)" -> "A, B, and C (Therian)"
    forms = re.findall(r" \([^)]+\)", title)
    if len(forms) > 1 and len(set(forms)) == 1:
        title = title.replace(forms[0], "", len(forms) - 1)
    if bonus := ((event.get("extraData") or {}).get("spotlight") or {}).get("bonus"):
        title += f" ({bonus})"
    if zones := re.search(r"time zones from (GMT\S+) (?:through|to) (GMT[^\s.,]+)", summary):
        title = title.removesuffix(" (Makeup)") + f" ({zones[1]} to {zones[2]} only)"
    return title


def make_alert(start, end):
    """Return when to alert, counted from the start of the event."""
    if len(start) == 8:  # All day: 9 AM on the first day.
        return "PT9H"
    start, end = (datetime.strptime(d, "%Y%m%dT%H%M%S") for d in (start, end))
    nine = start.replace(hour=9, minute=0)
    if start < nine < end:  # Starts early and runs for hours: 9 AM.
        return f"PT{(nine - start) // timedelta(minutes=1)}M"
    return "-PT15M" if end - start <= timedelta(hours=1) else "-PT1H"


def rewrite(block, feed, details):
    """Give an event a clear title, description and alert. Keep the rest."""
    url = value(block, "URL")
    event = details.get(unescape(value(block, "UID")), {})
    summary = "" if feed in NO_SUMMARY else load_summary(url)
    title = make_title(unescape(value(block, "SUMMARY")), event, summary)
    basic = unescape(value(block, "DESCRIPTION")).split("\n")[0]
    text = "\n\n".join(filter(None, [
        summary,
        optional(when, event) or basic,
        optional(highlights, event, details),
        url,
    ]))
    block = re.sub(r"^BEGIN:VALARM\n.*?^END:VALARM\n", "", block, flags=re.S | re.M)
    lines = []
    for line in block.split("\n"):
        if line.startswith("SUMMARY"):
            line = f"SUMMARY:{escape(title)}"
        elif line.startswith("DESCRIPTION"):
            line = f"DESCRIPTION:{escape(text)}"
        elif line == "END:VEVENT" and feed not in NO_ALERT:
            alert = make_alert(value(block, "DTSTART"), value(block, "DTEND"))
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{escape(title)}",
                      f"TRIGGER:{alert}", "END:VALARM"]
        lines.append(line)
    return "\n".join(map(fold, lines))


# --- Build ---------------------------------------------------------------

def main():
    found = {}
    for feed in FEEDS:
        text = fetch(BASE.format(feed)).replace("\r\n", "\n").replace("\n ", "")
        blocks = re.findall(r"^BEGIN:VEVENT\n.*?^END:VEVENT$", text, re.S | re.M)
        if (not text.startswith("BEGIN:VCALENDAR\n")
                or not text.rstrip().endswith("\nEND:VCALENDAR")
                or len(blocks) != text.count("BEGIN:VEVENT")):
            raise SystemExit(f"{feed}: not a complete calendar, keeping the old file")
        blocks = [b for b in blocks if ONLY.get(feed, "") in value(b, "SUMMARY")]
        print(f"{feed}: {len(blocks)} events")
        for block in blocks:
            found[value(block, "UID")] = (block, feed)

    details = load_details()
    events = [rewrite(block, feed, details) for block, feed in found.values()]
    head = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//pogo-calendar//EN",
        "NAME:Pokémon GO", "X-WR-CALNAME:Pokémon GO",
        "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H",
    ]
    body = "\n".join(head + events + ["END:VCALENDAR"]) + "\n"
    new = body.replace("\n", "\r\n").encode("utf-8")
    old = OUT.read_bytes() if OUT.exists() else b""

    if problems := check.find_problems(new) + check.find_losses(new, old):
        raise SystemExit("\n".join(problems + ["Keeping the old file"]))
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_bytes(new)
    print(f"Total: {len(events)} events")


if __name__ == "__main__":
    main()
