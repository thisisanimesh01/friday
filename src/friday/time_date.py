import calendar
import re
from datetime import datetime


def get_time():
    now = datetime.now()
    return now.strftime("Current time is %I:%M %p")


def get_date():
    today = datetime.now()
    return today.strftime("Today's date is %d %B %Y")


def get_day():
    today = datetime.now()
    return today.strftime("Today is %A")


def answer_calendar_question(text: str, *, clock=None) -> str | None:
    query = text.strip().casefold().rstrip("?.!")
    if match := re.fullmatch(r"(?:is|was|will) (\d{1,4})(?: be)? (?:a )?leap year", query):
        year = int(match[1])
        if year >= 1:
            return f"{year} is {'a' if calendar.isleap(year) else 'not a'} leap year."
    now = (clock() if clock else datetime.now().astimezone())
    if re.fullmatch(
        r"(?:(?:what(?: is|'s)|tell me|give me|check) (?:the )?)?(?:current )?(?:date and time|time and date)",
        query,
    ):
        return now.strftime("Today is %A, %d %B %Y, and the current time is %I:%M %p.")
    if re.fullmatch(
        r"(?:(?:what(?: is|'s)|tell me|give me|check) (?:the )?)?(?:current )?time(?: is it| right now| now)?",
        query,
    ) or query in {"what time is it", "what time is it right now", "time"}:
        return now.strftime("Current time is %I:%M %p.")
    if re.fullmatch(
        r"(?:(?:what(?: is|'s)|tell me|give me|check) (?:the )?)?(?:today(?:'s)? |current )?date(?: today| is it)?",
        query,
    ) or query in {"what is today", "what's today"}:
        return now.strftime("Today's date is %d %B %Y.")
    if re.fullmatch(
        r"(?:(?:what(?: is|'s)|tell me) (?:the )?)?(?:day(?: of the week)?(?: is it| today)?|today(?:'s)? day)",
        query,
    ) or query in {"what day is it", "what day is today"}:
        return now.strftime("Today is %A.")
    if re.fullmatch(r"(?:what is (?:the )?current month|what month is it|current month)", query):
        return now.strftime("The current month is %B.")
    if re.fullmatch(r"(?:what is (?:the )?current year|what year is it|current year)", query):
        return now.strftime("The current year is %Y.")
    if re.fullmatch(r"(?:what(?: is|'s) (?:my|the|our|your) time\s?zone|what time\s?zone am i in|current time\s?zone|show time\s?zone)", query):
        return now.strftime("The host's local time zone is %Z (UTC%z).")
    return None


_DATE = r"\d{4}-\d{2}-\d{2}"
_CLOCK = r"\d{1,2}:\d{2}"
_ZONE = r"(?:UTC|[A-Za-z][A-Za-z_+-]*(?:/[A-Za-z][A-Za-z_+-]*){1,3})"
_DATE_DIFF = re.compile(rf"(?:how many days|days|difference) between ({_DATE}) and ({_DATE})(?: (inclusive|exclusive))?", re.I)
_UNTIL = re.compile(rf"(?:how many )?days (?:until|to) ({_DATE})", re.I)
_AGE = re.compile(rf"(?:age (?:for|from|of someone born on)|how old is someone born on|how old am i if i was born on) ({_DATE})(?: (?:on|as of) ({_DATE}))?", re.I)
_SHIFT = re.compile(rf"(add|subtract) (\d{{1,5}}) (days?|weeks?|months?|years?) (to|from) ({_DATE})", re.I)
_TIME_DIFF = re.compile(rf"(?:time difference|how much time) between ({_CLOCK}) and ({_CLOCK})", re.I)
_ZONED = re.compile(rf"(?:convert )?({_DATE})[ t]({_CLOCK}) ({_ZONE}) (?:to|in) ({_ZONE})", re.I)
_UNDERSPECIFIED_ZONE = re.compile(
    rf"(?:convert )?(?:{_CLOCK}|\d{{1,2}}\s*(?:am|pm)) (?:[A-Za-z_+-]+/)*[A-Za-z_+-]+ (?:to|in) (?:[A-Za-z_+-]+/)*[A-Za-z_+-]+",
    re.I,
)
_DATE_REQUEST = re.compile(
    rf"(?:days |difference between |age |how old |how many days |how much time between |time difference between |"
    rf"(?:add|subtract) \d+ (?:days?|weeks?|months?|years?) |(?:convert )?{_DATE}[ t])", re.I,
)


def calculate_calendar(text: str, *, clock=None) -> tuple[str, str] | None:
    """Return a status and answer for supported explicit dates or clock values."""
    from datetime import date, timedelta, timezone
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    if not _DATE_REQUEST.match(text):
        if _UNDERSPECIFIED_ZONE.fullmatch(text):
            return "ambiguous", "Please give a date, 24-hour time, and IANA time zones such as Asia/Kolkata or UTC."
        return None
    try:
        if match := _DATE_DIFF.fullmatch(text):
            days = abs((date.fromisoformat(match[2]) - date.fromisoformat(match[1])).days)
            if (match[3] or "").lower() == "inclusive":
                return "exact", f"{days + 1} days counting both dates."
            return "exact", f"{days} day{'s' if days != 1 else ''} elapsed."
        if match := _UNTIL.fullmatch(text):
            days = (date.fromisoformat(match[1]) - (clock() if clock else datetime.now().astimezone()).date()).days
            return "exact", f"{days} day{'s' if days != 1 else ''} from the host’s local date." if days >= 0 else f"{-days} days before the host’s local date."
        if match := _AGE.fullmatch(text):
            born = date.fromisoformat(match[1])
            at = date.fromisoformat(match[2]) if match[2] else (clock() if clock else datetime.now().astimezone()).date()
            if born > at:
                return "invalid", "The birth date is after the reference date."
            years = at.year - born.year - ((at.month, at.day) < (born.month, born.day))
            return "exact", f"{years} completed years as of {at.isoformat()}."
        if match := _SHIFT.fullmatch(text):
            subtract = match[1].casefold() == "subtract"
            if subtract != (match[4].casefold() == "from"):
                return "ambiguous", "Please use add to or subtract from."
            count = int(match[2]) * (-1 if subtract else 1)
            unit = match[3].casefold().rstrip("s")
            start = date.fromisoformat(match[5])
            if unit in {"day", "week"}:
                target = start + timedelta(days=count * (7 if unit == "week" else 1))
            else:
                year, offset = divmod(start.year * 12 + start.month - 1 + count * (12 if unit == "year" else 1), 12)
                month = offset + 1
                target = date(year, month, min(start.day, calendar.monthrange(year, month)[1]))
            return "exact", target.isoformat() + "."
        if match := _TIME_DIFF.fullmatch(text):
            first, second = (datetime.strptime(clock, "%H:%M") for clock in match.groups())
            total = int(abs((second - first).total_seconds()) // 60)
            hours, minutes = divmod(total, 60)
            return "exact", f"{hours} hours and {minutes} minutes on the same day."
        if match := _ZONED.fullmatch(text):
            wall = datetime.strptime(f"{match[1]} {match[2]}", "%Y-%m-%d %H:%M")
            source, target = (ZoneInfo(zone.upper() if zone.casefold() == "utc" else zone) for zone in (match[3], match[4]))
            instants = set()
            for fold in (0, 1):
                instant = wall.replace(tzinfo=source, fold=fold).astimezone(timezone.utc)
                if instant.astimezone(source).replace(tzinfo=None) == wall:
                    instants.add(instant)
            if not instants:
                return "invalid", "That local time does not occur because of a daylight-saving transition."
            if len(instants) > 1:
                return "ambiguous", "That local time occurs twice. Convert from UTC to disambiguate."
            converted = instants.pop().astimezone(target)
            return "exact", f"{converted:%Y-%m-%d %H:%M %z} in {target.key}."
    except ZoneInfoNotFoundError:
        return "unsupported", "Use an installed IANA time zone such as Asia/Kolkata or UTC."
    except (OverflowError, ValueError):
        return "invalid", "That date or time is invalid or outside the supported calendar range."
    if re.search(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}", text) or re.search(r"\d{1,2}:\d{2}", text):
        return "ambiguous", "Please give dates as YYYY-MM-DD and use IANA time zone names for conversions."
    return None
