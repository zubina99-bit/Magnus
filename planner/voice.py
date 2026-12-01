"""Deterministic English plan drafts; no audio storage or external AI service."""
import re
from datetime import date, datetime, time, timedelta, timezone

MONTHS = {name.lower(): n for n, name in enumerate(
    ('January February March April May June July August September October November December').split(), 1)}
WEEKDAYS = 'monday tuesday wednesday thursday friday saturday sunday'.split()
NUMBERS = dict(zip('one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split(), range(1, 21)))
ORDINALS = dict(zip('first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth'.split(), range(1, 21)))


def number_words(text):
    text = text.lower().replace('twenty-', 'twenty ').replace('thirty-', 'thirty ')
    values = {**NUMBERS, **ORDINALS}
    for tens, n in [('twenty', 20), ('thirty', 30)]:
        text = re.sub(r'\b' + tens + r'\s+(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|one|two|three|four|five|six|seven|eight|nine)\b',
                      lambda m: str(n + values[m[1]]), text)
    return re.sub(r'\b(' + '|'.join(values) + r')\b', lambda m: str(values[m[0]]), text)


def spoken_time(text):
    text = number_words(text)
    m = re.search(r'\b(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)\b', text)
    if m:
        hour, minute = int(m[1]), int(m[2] or 0)
        if not 1 <= hour <= 12 or minute > 59:
            raise ValueError('Enter a valid time, such as 7 PM.')
        hour = hour % 12 + (12 if m[3].startswith('p') else 0)
        return time(hour, minute)
    if 'noon' in text:
        return time(12)
    if 'midnight' in text:
        return time(0)
    m = re.search(r'\bat\s+(\d{1,2}):(\d{2})\b', text)
    if m and int(m[1]) < 24 and int(m[2]) < 60:
        return time(int(m[1]), int(m[2]))
    return None


def spoken_date(text, reference):
    normalized = number_words(text)
    explicit = None
    m = re.search(r'\b(\d{4})-(\d{2})-(\d{2})\b', normalized)
    if m:
        explicit = date(int(m[1]), int(m[2]), int(m[3]))
    m = re.search(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b', normalized)
    if m:
        explicit = date(int(m[3]), int(m[1]), int(m[2]))
    m = re.search(r'\b(' + '|'.join(MONTHS) + r')\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b', normalized)
    if m:
        explicit = date(int(m[3] or reference.year), MONTHS[m[1]], int(m[2]))
        if not m[3] and explicit < reference:
            explicit = explicit.replace(year=explicit.year + 1)
    weekday_match = re.search(r'\b(next\s+)?(' + '|'.join(WEEKDAYS) + r')\b', normalized)
    weekday_date = None
    if weekday_match:
        index = WEEKDAYS.index(weekday_match[2])
        days = (index - reference.weekday()) % 7
        weekday_date = reference + timedelta(days=days or 7)
    if explicit:
        if weekday_match and explicit.weekday() != WEEKDAYS.index(weekday_match[2]):
            return explicit, [explicit.isoformat(), weekday_date.isoformat()]
        return explicit, []
    if weekday_date:
        return weekday_date, []
    if re.search(r'\btomorrow\b', normalized):
        return reference + timedelta(days=1), []
    if re.search(r'\btoday\b', normalized):
        return reference, []
    return None, []


def utc(dt):
    return dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def parse_plan(transcript, tz, now, previous=None):
    """Merge a follow-up into a browser-held draft; all fields remain editable."""
    draft = {k: v for k, v in (previous or {}).items() if k in {
        'title', 'category', 'due_date', 'due_time', 'reminder_at', 'reminder_repeat',
        'reminder_interval_minutes', 'estimate_minutes', 'reminder_requested', 'date_choices', 'reminder_day_before', 'reminder_weekdays'}}
    draft.setdefault('category', 'College')
    draft.setdefault('reminder_repeat', 'none')
    draft.setdefault('due_time', None)
    local_now = now.astimezone(tz)
    text = transcript.strip()
    lower = text.lower()
    # Dates/times after "remind" describe the reminder, not the deadline.
    deadline_text = re.split(r'\b(?:remind|reminder)\b', lower, maxsplit=1)[0]
    due_segment = re.split(r'\b(?:due|deadline)\b', deadline_text, maxsplit=1)
    if len(due_segment) > 1 or not previous or not draft.get('due_date'):
        day, choices = spoken_date(deadline_text, local_now.date())
        if day:
            draft['due_date'] = day.isoformat()
            draft['date_choices'] = choices
        clock = spoken_time(due_segment[-1])
        if clock:
            draft['due_time'] = clock.strftime('%H:%M')
    if not previous:
        title = re.split(r'\b(?:due|deadline|remind|set a reminder|i need)\b', text, maxsplit=1, flags=re.I)[0]
        title = re.sub(r'^(?:add|create|plan)\s+(?:a\s+)?(?:task\s+)?', '', title, flags=re.I).strip(' ,.;')
        draft['title'] = title
        if re.search(r'\b(work|shift|bookstore|availability|client|clients)\b', title, re.I):
            draft['category'] = 'Work'
        elif re.search(r'\b(car|personal|doctor|groceries|appointment)\b', title, re.I):
            draft['category'] = 'Personal'
    normalized = number_words(lower)
    effort = re.search(r'(?:i need|takes?|requires?|estimate(?:d)?(?: effort)?(?: is)?)\s+(\d+)\s*(hours?|minutes?)', normalized)
    if effort:
        draft['estimate_minutes'] = int(effort[1]) * (60 if effort[2].startswith('hour') else 1)
    if re.search(r'\b(remind|reminder|every|daily)\b', lower):
        draft['reminder_requested'] = True
    reminder_text = re.split(r'\b(?:remind|reminder)\b', lower, maxsplit=1)[-1]
    interval = re.search(r'every\s+(\d+)\s*(hours?|minutes?)', number_words(reminder_text))
    daily = bool(re.search(r'\b(every day|daily)\b', reminder_text))
    weekly = bool(re.search(r'\b(weekly|every week)\b', reminder_text)) or ((bool(re.search(r'\bevery\b', reminder_text)) or draft.get('reminder_repeat') == 'weekly') and any(day in reminder_text for day in WEEKDAYS))
    if weekly:
        draft['reminder_repeat'] = 'weekly'
        draft['reminder_weekdays'] = [i for i, day in enumerate(WEEKDAYS) if re.search(r'\b' + day + r's?\b', reminder_text)]
        draft['reminder_interval_minutes'] = None
    elif interval:
        draft['reminder_repeat'] = 'interval'
        draft['reminder_interval_minutes'] = int(interval[1]) * (60 if interval[2].startswith('hour') else 1)
    elif daily:
        draft['reminder_repeat'] = 'daily'
        draft['reminder_interval_minutes'] = None
    elif re.search(r'\b(once|no repeat|do not repeat|does not repeat)\b', reminder_text):
        draft['reminder_repeat'] = 'none'
        draft['reminder_interval_minutes'] = None
    if 'day before' in reminder_text:
        draft['reminder_day_before'] = True
    if daily or interval or weekly:
        draft['reminder_day_before'] = False
    if draft.get('reminder_requested'):
        clock = spoken_time(reminder_text)
        reminder_day, _ = spoken_date(reminder_text, local_now.date())
        if draft.get('reminder_day_before') and draft.get('due_date'):
            reminder_day = date.fromisoformat(draft['due_date']) - timedelta(days=1)
            clock = clock or (time.fromisoformat(draft['due_time']) if draft.get('due_time') else None)
        if (daily or weekly) and clock:
            reminder_day = local_now.date()
            candidate = datetime.combine(reminder_day, clock, tzinfo=tz)
            if candidate < local_now:
                reminder_day += timedelta(days=1)
            if weekly and draft.get('reminder_weekdays'):
                while reminder_day.weekday() not in draft['reminder_weekdays']:
                    reminder_day += timedelta(days=1)
        if clock and (reminder_day or 'at' in reminder_text):
            reminder_day = reminder_day or local_now.date()
            candidate = datetime.combine(reminder_day, clock, tzinfo=tz)
            if not daily and not spoken_date(reminder_text, local_now.date())[0] and not draft.get('reminder_day_before') and candidate <= local_now:
                candidate += timedelta(days=1)
            draft['reminder_at'] = utc(candidate)

    questions = []
    if not draft.get('title'):
        questions.append('What is the task title?')
    if not draft.get('due_date'):
        questions.append('What date is it due?')
    if draft.get('date_choices'):
        questions.append('The weekday and date differ. Which date did you mean?')
    if draft.get('reminder_requested') and not draft.get('reminder_at'):
        questions.append('When should the first reminder be?' if draft.get('reminder_repeat') == 'interval' else 'When should I remind you, and should it repeat?')
    if draft.get('reminder_repeat') == 'weekly' and not draft.get('reminder_weekdays'):
        questions.append('Which weekdays should I remind you?')
    draft['questions'] = questions
    draft['timezone'] = str(tz)
    return draft


def next_reminder(task, now):
    from reminders import reminder_state
    return reminder_state(task, now)['next_reminder_at']
