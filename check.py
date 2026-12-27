"""Check that a calendar is valid. build.py runs this before saving.

To check a file or a web address by hand: python3 check.py docs/pogo.ics
"""
import re
import sys
import urllib.request
from datetime import datetime, timezone

DATE = re.compile(r";VALUE=DATE:(\d{8})|:(\d{8}T\d{6})")  # Local time: no Z, no TZID.


def read_events(data):
    """Return each event as a list of (name, rest of line), without its alerts."""
    text = data.decode("utf-8").replace("\r\n", "\n").replace("\n ", "")
    events = []
    for block in re.findall(r"^BEGIN:VEVENT\n(.*?)^END:VEVENT$", text, re.S | re.M):
        block = re.sub(r"^BEGIN:VALARM\n.*?^END:VALARM\n", "", block, flags=re.S | re.M)
        events.append([re.match(r"([A-Z-]*)(.*)", x).groups() for x in block.splitlines()])
    return events


def parse_date(text):
    match = DATE.fullmatch(text)
    if not match:
        raise ValueError(f"not a local date or time: {text}")
    return datetime.strptime(match[1] or match[2], "%Y%m%d" if match[1] else "%Y%m%dT%H%M%S")


def find_problems(data):
    """Return a list of reasons the calendar isn't valid."""
    problems = []
    try:
        lines = data.decode("utf-8").split("\r\n")
    except UnicodeDecodeError:
        return ["Not UTF-8 text"]
    if lines[0] != "BEGIN:VCALENDAR" or lines[-2:] != ["END:VCALENDAR", ""]:
        problems.append("Not a complete calendar")
    if any("\n" in x or "\r" in x for x in lines):
        problems.append("Wrong line endings")
    if any(len(x.encode("utf-8")) > 75 for x in lines):
        problems.append("A line is longer than 75 bytes")

    open_parts = []
    for line in lines:
        if line.startswith("BEGIN:"):
            open_parts.append(line[6:])
        elif line.startswith("END:"):
            if not open_parts or open_parts.pop() != line[4:]:
                problems.append(f"Unexpected {line}")
                break
        elif line and not re.match(r" |[A-Z-]+[;:]", line):
            problems.append(f"Not a calendar line: {line}")
    if open_parts:
        problems.append(f"Never closed: {open_parts}")

    events, seen = read_events(data), set()
    if not events:
        problems.append("No events")
    for event in events:
        names, fields = [name for name, _ in event], dict(event)
        uid = fields.get("UID", "")[1:]
        for name in ("UID", "DTSTAMP", "DTSTART", "DTEND", "SUMMARY"):
            if names.count(name) != 1 or len(fields[name]) < 2:
                problems.append(f"{uid}: needs exactly one {name}")
        if uid in seen:
            problems.append(f"{uid}: duplicate UID")
        seen.add(uid)
        try:
            start, end = fields.get("DTSTART", ""), fields.get("DTEND", "")
            if parse_date(start) > parse_date(end) or len(start) != len(end):
                problems.append(f"{uid}: start and end don't fit together")
        except ValueError as error:
            problems.append(f"{uid}: {error}")
    return problems


def find_losses(new, old):
    """Return a problem if most of the upcoming events have disappeared."""
    today = datetime.now(timezone.utc).strftime("%Y%m%d")
    upcoming = {
        dict(event)["UID"] for event in read_events(old)
        if re.search(r"\d{8}", dict(event)["DTSTART"])[0] > today
    }
    lost = upcoming - {dict(event)["UID"] for event in read_events(new)}
    if len(upcoming) >= 6 and len(lost) > len(upcoming) / 2:
        return [f"{len(lost)} of {len(upcoming)} upcoming events disappeared. "
                "If that's right, delete docs/pogo.ics and run this again."]
    return []


if __name__ == "__main__":
    source = sys.argv[1]
    if source.startswith("https://"):
        with urllib.request.urlopen(source, timeout=60) as r:
            content = r.read()
    else:
        with open(source, "rb") as f:
            content = f.read()
    if found := find_problems(content):
        raise SystemExit("\n".join(found))
    print(f"Valid calendar with {len(read_events(content))} events")
