"""Date maths for the countdown.

Everything works in the machine's *local* calendar date, so the number is
correct regardless of timezone, DST shifts, or how long the machine was asleep.
Nothing is ever hardcoded: the day count is derived from today's date on every
recalculation.

The editorial and dial layouts also want to know how far *through* the wait you
are, which needs an origin as well as a target - `start` is the day the
countdown was set.
"""

import datetime as _dt

DEFAULT_TARGET = _dt.date(2027, 6, 30)

BEFORE = "before"
TODAY = "today"
AFTER = "after"


def parse_date(text, fallback=DEFAULT_TARGET):
    """Read an ISO yyyy-mm-dd string, falling back if it is missing or junk."""
    if isinstance(text, _dt.date):
        return text
    try:
        return _dt.date.fromisoformat(str(text))
    except (TypeError, ValueError):
        return fallback


def format_date(date):
    return date.isoformat()


def _spoken(date):
    """JUNE 30, 2027 - no zero padding, which %d would give us."""
    return f"{date.strftime('%B').upper()} {date.day}, {date.year}"


def _whole_months(a, b):
    """Whole calendar months from a to b (negative if b is before a)."""
    months = (b.year - a.year) * 12 + (b.month - a.month)
    if b.day < a.day:
        months -= 1
    return months


class Countdown:
    """An immutable snapshot of the countdown for one local date."""

    __slots__ = ("state", "days", "hero", "unit", "caption", "as_of", "target",
                 "start", "progress", "label", "date_line", "short_date")

    def __init__(self, as_of, target=DEFAULT_TARGET, start=None):
        self.as_of = as_of
        self.target = target
        self.start = start or as_of
        delta = (target - as_of).days
        spoken = _spoken(target)

        if delta > 0:
            self.state = BEFORE
            self.days = delta
            self.hero = f"{delta}"
            self.unit = "DAY" if delta == 1 else "DAYS"
            self.caption = f"UNTIL {spoken}"
            self.label = "DAY REMAINING" if delta == 1 else "DAYS REMAINING"
        elif delta == 0:
            self.state = TODAY
            self.days = 0
            self.hero = "TODAY"
            self.unit = ""
            self.caption = spoken
            self.label = "THE DAY"
        else:
            self.state = AFTER
            self.days = -delta
            self.hero = f"{-delta}"
            self.unit = "DAY" if -delta == 1 else "DAYS"
            self.caption = f"SINCE {spoken}"
            self.label = "DAY SINCE" if -delta == 1 else "DAYS SINCE"

        # Sentence case, deliberately: it is the one line of non-caps type in
        # the editorial layout and what gives that layout its voice.
        self.date_line = f"{target.day} {target.strftime('%B')} {target.year}"
        self.short_date = f"{target.day} {target.strftime('%b').upper()} {target.year}"
        self.progress = self._progress()

    def _progress(self):
        span = (self.target - self.start).days
        if span <= 0:
            return 1.0 if self.as_of >= self.target else 0.0
        done = (self.as_of - self.start).days
        return max(0.0, min(1.0, done / span))

    # -- the secondary readout on the editorial layout -----------------------
    def meta_variants(self):
        """Richest-to-sparsest secondary lines; the renderer takes the first
        one that fits the column."""
        if self.state == TODAY:
            return [""]
        weeks = self.days // 7
        months = abs(_whole_months(min(self.as_of, self.target),
                                   max(self.as_of, self.target)))
        # Rounding a long countdown can otherwise show 100% a day early.
        pct = min(99, round(self.progress * 100))
        # A part that has counted down to zero is noise, not information:
        # "0 WEEKS · 0 MONTHS · 99% DONE" in the last week says nothing.
        parts = []
        if weeks >= 1:
            parts.append(f"{weeks} WEEK" + ("" if weeks == 1 else "S"))
        if months >= 1:
            parts.append(f"{months} MONTH" + ("" if months == 1 else "S"))
        if self.state == BEFORE and pct >= 1:
            # On day one this is honestly 0%, but "0% DONE" reads as a bug
            # rather than as information. It appears once it means something.
            parts.append(f"{pct}% DONE")

        dot = "  ·  "
        out = []
        for cut in range(len(parts), 0, -1):
            text = dot.join(parts[:cut])
            if text not in out:
                out.append(text)
        out.append("")
        return out

    def key(self):
        """What the renderer caches on - identical keys render identically."""
        return (self.state, self.hero, self.unit, self.caption, self.label,
                self.date_line, tuple(self.meta_variants()),
                round(self.progress, 4))

    def tooltip(self):
        pretty = f"{self.target.strftime('%B')} {self.target.day}, {self.target.year}"
        if self.state == TODAY:
            return f"Today is {pretty}"
        noun = "day" if self.days == 1 else "days"
        joiner = "until" if self.state == BEFORE else "since"
        return f"{self.days} {noun} {joiner} {pretty}"


def now_local_date():
    return _dt.datetime.now().date()


def current(target=DEFAULT_TARGET, start=None):
    return Countdown(now_local_date(), target, start)


def ms_until_next_local_midnight(now=None):
    """Milliseconds from now until 00:00:00 local time tomorrow.

    Used to schedule the next recalculation so the widget is not burning a
    timer tick every second for a value that only changes once a day.
    """
    now = now or _dt.datetime.now()
    tomorrow = now.date() + _dt.timedelta(days=1)
    midnight = _dt.datetime.combine(tomorrow, _dt.time.min)
    return max(0, int((midnight - now).total_seconds() * 1000))
