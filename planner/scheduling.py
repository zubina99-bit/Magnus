"""Deterministic study-time planner.

All inputs and outputs are timezone-aware datetimes. Weekly availability is stored as
local weekday + clock minutes and is converted using the student's IANA timezone, so
"Monday 6–9 PM" stays 6–9 PM local even across daylight-saving changes.
"""
from datetime import datetime, time, timedelta, timezone

BLOCK_MINUTES = 60      # longest single study block
MIN_BLOCK_MINUTES = 15  # shortest block we propose (unless less than that is needed)
STEP_MINUTES = 15       # search starts at the next quarter hour


def ceil_to_step(dt, step=STEP_MINUTES):
    dt = dt.astimezone(timezone.utc).replace(second=0, microsecond=0) + (
        timedelta(minutes=1) if dt.second or dt.microsecond else timedelta(0))
    extra = dt.minute % step
    return dt + timedelta(minutes=(step - extra) % step)


def minutes_between(a, b):
    return int((b - a).total_seconds() // 60)


def overlaps(a_start, a_end, b_start, b_end):
    """Half-open intervals: touching ends (6 PM end, 6 PM start) do not overlap."""
    return a_start < b_end and b_start < a_end


def availability_windows(availability, tz, start, end):
    """Turn weekly local availability into UTC windows clipped to [start, end)."""
    windows = []
    day = start.astimezone(tz).date() - timedelta(days=1)
    last = end.astimezone(tz).date()
    while day <= last:
        for slot in availability:
            if slot["weekday"] != day.weekday():
                continue
            local_start = datetime.combine(day, time(0), tzinfo=tz) + timedelta(minutes=slot["start_minute"])
            local_end = datetime.combine(day, time(0), tzinfo=tz) + timedelta(minutes=slot["end_minute"])
            # Rebuild through wall-clock time so DST shifts keep local clock times.
            ws = datetime.combine(local_start.date(), local_start.time(), tzinfo=tz).astimezone(timezone.utc)
            we = datetime.combine(local_end.date(), local_end.time(), tzinfo=tz).astimezone(timezone.utc)
            ws, we = max(ws, start), min(we, end)
            if ws < we:
                windows.append((ws, we))
        day += timedelta(days=1)
    windows.sort()
    merged = []
    for ws, we in windows:
        if merged and ws <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], we))
        else:
            merged.append((ws, we))
    return merged


def subtract_busy(windows, busy):
    free = []
    busy = sorted(busy)
    for ws, we in windows:
        cur = ws
        for bs, be in busy:
            if be <= cur or bs >= we:
                continue
            if bs > cur:
                free.append((cur, bs))
            cur = max(cur, be)
            if cur >= we:
                break
        if cur < we:
            free.append((cur, we))
    return free


def counted_minutes(task_id, due, events):
    """Minutes of this task's study sessions that finish by the deadline and don't clash with a shift."""
    shifts = [(e["start"], e["end"]) for e in events if e["kind"] == "shift"]
    total = 0
    for e in events:
        if e["kind"] != "study" or e.get("task_id") != task_id or e["end"] > due:
            continue
        if any(overlaps(e["start"], e["end"], s, en) for s, en in shifts):
            continue
        total += minutes_between(e["start"], e["end"])
    return total


def plan_study_sessions(task_id, estimate_minutes, due, events, availability, tz, now,
                        block=BLOCK_MINUTES, min_block=MIN_BLOCK_MINUTES):
    """Return the earliest study blocks that fit before `due`.

    events: dicts with kind ("shift"/"study"), start, end (aware datetimes), task_id.
    availability: dicts with weekday (0=Monday), start_minute, end_minute (local clock).
    """
    already = counted_minutes(task_id, due, events)
    needed = max(estimate_minutes - already, 0)
    sessions = []
    start = ceil_to_step(now)
    if needed and start < due:
        windows = availability_windows(availability, tz, start, due)
        free = subtract_busy(windows, [(e["start"], e["end"]) for e in events])
        left = needed
        for fs, fe in free:
            cur = fs
            while left > 0:
                room = minutes_between(cur, fe)
                if room < min(min_block, left):
                    break
                length = min(block, left, room)
                sessions.append((cur, cur + timedelta(minutes=length)))
                cur += timedelta(minutes=length)
                left -= length
            if left == 0:
                break
    planned = sum(minutes_between(s, e) for s, e in sessions)
    return {
        "estimate_minutes": estimate_minutes,
        "counted_minutes": already,
        "needed_minutes": needed,
        "planned_minutes": planned,
        "shortfall_minutes": needed - planned,
        "sessions": sessions,
    }
