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


def answer_calendar_question(text: str) -> str | None:
    query = text.strip().casefold().rstrip("?.!")
    if match := re.fullmatch(r"(?:is|was|will) (\d{1,4})(?: be)? (?:a )?leap year", query):
        year = int(match[1])
        if year >= 1:
            return f"{year} is {'a' if calendar.isleap(year) else 'not a'} leap year."
    now = datetime.now().astimezone()
    if re.fullmatch(r"(?:what is (?:the )?current month|what month is it|current month)", query):
        return now.strftime("The current month is %B.")
    if re.fullmatch(r"(?:what is (?:the )?current year|what year is it|current year)", query):
        return now.strftime("The current year is %Y.")
    if re.fullmatch(r"(?:what(?: is|'s) (?:my|the|our|your) time\s?zone|what time\s?zone am i in|current time\s?zone|show time\s?zone)", query):
        return now.strftime("The host's local time zone is %Z (UTC%z).")
    return None
