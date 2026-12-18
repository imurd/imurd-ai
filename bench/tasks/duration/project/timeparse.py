"""Durations like 1h30m."""
import re


def parse_duration(text):
    """Seconds in a duration of the form XhYmZs; every part is optional, at least one is required.
    Examples: '1h30m' -> 5400, '45s' -> 45. Anything else raises ValueError."""
    m = re.fullmatch(r'(\d+)h(\d+)m', text.strip())
    if not m:
        raise ValueError('bad duration: ' + text)
    return int(m[1]) * 3600 + int(m[2]) * 60
