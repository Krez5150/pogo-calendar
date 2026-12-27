# Pokémon GO calendar

Pokémon GO events in one calendar, updated twice a day. Events come from [GO Calendar](https://github.com/othyn/go-calendar), with details from [ScrapedDuck](https://github.com/bigfoott/ScrapedDuck) and [Leek Duck](https://leekduck.com/events/).

- `build.py` picks the feeds, writes the titles, descriptions and alerts, and saves `docs/pogo.ics`.
- `check.py` makes sure the calendar is valid before it's saved. If it isn't, the last good one stays live.
