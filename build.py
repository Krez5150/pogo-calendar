"""Merge selected GO Calendar feeds into one calendar, docs/pogo.ics."""
import pathlib
import re
import urllib.request

# Add or remove feeds here. go_battle_league (PvP) is left out on purpose.
FEEDS = [
    "event",
    "community_day",
    "raid_day",
    "raid_hour",
    "pokemon_spotlight_hour",
]
BASE = "https://github.com/othyn/go-calendar/releases/latest/download/gocal__{}.ics"
OUT = pathlib.Path(__file__).parent / "docs" / "pogo.ics"

events = {}
for feed in FEEDS:
    with urllib.request.urlopen(BASE.format(feed), timeout=60) as r:
        text = r.read().decode("utf-8").replace("\r\n", "\n")
    if "BEGIN:VCALENDAR" not in text or "END:VCALENDAR" not in text:
        raise SystemExit(f"{feed}: not a complete calendar, keeping the old file")
    blocks = re.findall(r"^BEGIN:VEVENT\n.*?^END:VEVENT$", text, re.S | re.M)
    print(f"{feed}: {len(blocks)} events")
    for block in blocks:
        uid = re.search(r"^UID:(.+(?:\n .+)*)", block, re.M).group(1)
        events[uid] = block

if not events:
    raise SystemExit("No events found, keeping the old file")

head = [
    "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//pogo-calendar//EN",
    "NAME:Pokémon GO", "X-WR-CALNAME:Pokémon GO",
    "REFRESH-INTERVAL;VALUE=DURATION:PT12H", "X-PUBLISHED-TTL:PT12H",
]
body = "\n".join(head + list(events.values()) + ["END:VCALENDAR"]) + "\n"
OUT.parent.mkdir(exist_ok=True)
OUT.write_bytes(body.replace("\n", "\r\n").encode("utf-8"))
print(f"Total: {len(events)} events")
