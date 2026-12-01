"""Pure recurrence projection: polling never inserts notification records."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo


def stamp(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00'))


def utc(value):
    return value.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def reminder_state(task, now):
    empty = dict(next_reminder_at=None, future_reminder_at=None, reminder_occurrences=[],
                 missed_reminder_count=0, due_reminder_count=0)
    if not task.get('reminder_at') or task.get('completed'):
        return empty
    tz = ZoneInfo(task.get('due_timezone', 'UTC'))
    due = task['due_at']
    if len(due) == 10:
        # Exclusive end of the local calendar day, never a synthetic stored deadline.
        end = datetime.combine(datetime.fromisoformat(due).date() + timedelta(days=1), time(), tzinfo=tz).astimezone(timezone.utc)
        ended = now >= end
    else:
        end = stamp(due)
        ended = now > end
    if ended:
        return empty
    anchor = stamp(task['reminder_at'])
    local = anchor.astimezone(tz)
    repeat = task.get('reminder_repeat', 'none')
    offsets = sorted((d - local.weekday()) % 7 for d in task.get('reminder_weekdays', []))
    def occurrence(index):
        if repeat == 'none':
            return anchor if index == 0 else None
        if repeat == 'interval':
            return anchor + timedelta(minutes=task['reminder_interval_minutes'] * index)
        if repeat == 'weekly':
            if not offsets:
                return None
            days = index // len(offsets) * 7 + offsets[index % len(offsets)]
        else:
            days = index
        # Ambiguous local time uses its first occurrence. Spring gaps advance by the gap.
        candidate = (local + timedelta(days=days)).replace(fold=0)
        return candidate.astimezone(timezone.utc)
    span_days = max(0, (end.astimezone(tz).date() - local.date()).days)
    if repeat == 'interval':
        high = max(0, int((end - anchor).total_seconds() // (task['reminder_interval_minutes'] * 60)) + 1)
    elif repeat == 'none':
        high = 1
    else:
        high = span_days + 2
    def lower_bound(target, inclusive):
        lo, hi = 0, high
        while lo < hi:
            mid = (lo + hi) // 2
            value = occurrence(mid)
            if value is not None and (value < target if inclusive else value <= target):
                lo = mid + 1
            else:
                hi = mid
        return lo
    limit = lower_bound(end, len(due) == 10)
    ack = task.get('reminder_acknowledged_at')
    first = lower_bound(stamp(ack), False) if ack else 0
    due_end = min(limit, lower_bound(now, False))
    missed_end = min(limit, lower_bound(now, True))
    upcoming = max(first, lower_bound(now, True))
    future = max(first, lower_bound(now, False))
    result = dict(empty)
    result['next_reminder_at'] = utc(occurrence(first)) if first < limit else None
    result['future_reminder_at'] = utc(occurrence(future)) if future < limit else None
    result['due_reminder_count'] = max(0, due_end - first)
    result['missed_reminder_count'] = max(0, missed_end - first)
    result['reminder_occurrences'] = [utc(occurrence(i)) for i in range(upcoming, min(upcoming + 3, limit))]
    return result