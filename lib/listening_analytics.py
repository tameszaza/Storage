"""Bounded, read-only analysis of Navidrome's recorded scrobbles. No collector."""
from __future__ import annotations

import math
import sqlite3
import time
from collections import defaultdict
from datetime import date, datetime, time as day_time, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import current_app


def _zone(name):
    try:
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError):
        return ZoneInfo("UTC")


def _stamp(path):
    try:
        s = path.stat()
        return s.st_mtime_ns, s.st_size
    except OSError:
        return 0, 0


def _percentage(current, previous):
    if previous:
        return round((current - previous) / previous * 100, 1)
    return 0.0 if not current else None


def _window(period, selected_day, now):
    today = now.date()
    if period in ("30d", "90d"):
        end = today
        start = end - timedelta(days=int(period[:-1]) - 1)
        year = today.year
    elif len(period) == 4 and period.isdigit() and 1990 <= int(period) <= today.year:
        year = int(period)
        start = date(year, 1, 1)
        end = min(today, date(year, 12, 31))
    else:
        raise ValueError("Choose a supported listening range.")
    if selected_day:
        try:
            chosen = date.fromisoformat(selected_day)
        except ValueError:
            raise ValueError("Choose a valid calendar date.") from None
        if chosen.year != year or chosen > today:
            raise ValueError("Choose a recorded date in this calendar year.")
        start = end = chosen
    days = (end - start).days + 1
    previous_end = start - timedelta(days=1)
    previous_start = start - timedelta(days=days)
    return start, end, previous_start, previous_end, year, days


def _streak_summary(active_days, end, today):
    """Streaks use all recorded days through end, not the chart's range/year."""
    runs = []
    for day in sorted(d for d in active_days if d <= end):
        if runs and day == runs[-1]["end"] + timedelta(days=1):
            runs[-1]["end"] = day
            runs[-1]["days"] += 1
        else:
            runs.append({"start": day, "end": day, "days": 1})
    anchor = end
    # Today is incomplete: yesterday's run survives until local midnight.
    if end == today and end not in active_days:
        anchor -= timedelta(days=1)
    current = next((run for run in reversed(runs) if run["end"] == anchor), None)
    best = sorted(runs, key=lambda run: (-run["days"], -run["end"].toordinal()))[:6]
    serialize = lambda run: {**run, "start": run["start"].isoformat(), "end": run["end"].isoformat()}
    return {"current": current["days"] if current else 0,
            "current_start": current["start"].isoformat() if current else None,
            "current_end": current["end"].isoformat() if current else None,
            "longest": best[0]["days"] if best else 0,
            "as_of": end.isoformat(), "runs": [serialize(run) for run in best]}


def _empty(message, timezone):
    return {"available": False, "reason": message, "timezone": timezone}


def listening_analytics(period="30d", listener="", playlist_file="", selected_day="", now=None):
    zone = _zone(str(current_app.config.get("APP_TIMEZONE") or "UTC"))
    clock = now.astimezone(zone) if now is not None else datetime.now(zone)
    _window(period, selected_day, clock)  # Validate before looking at a database.
    configured = str(current_app.config.get("NAVIDROME_DB_PATH") or "").strip()
    if not configured:
        return _empty("Listening history is not configured.", str(zone))
    path = Path(configured).resolve()
    if not path.is_file():
        return _empty("Navidrome listening history is temporarily unavailable.", str(zone))
    if now is not None:
        return _collect(path, zone, period, listener, playlist_file, selected_day, clock)
    return _cached(str(path), _stamp(path), _stamp(Path(str(path) + "-wal")),
                   str(zone), period, listener, playlist_file, selected_day, int(time.time() // 30))


@lru_cache(maxsize=8)
def _cached(path, database_stamp, wal_stamp, timezone, period, listener, playlist, day, bucket):
    zone = _zone(timezone)
    return _collect(Path(path), zone, period, listener, playlist, day, datetime.now(zone))


def _collect(path, zone, period, listener, playlist_file, selected_day, now):
    start, end, previous_start, previous_end, year, days = _window(period, selected_day, now)
    midnight = lambda d: datetime.combine(d, day_time.min, zone).timestamp()
    current_lo, current_hi = midnight(start), min(midnight(end + timedelta(days=1)), now.timestamp() + 1)
    previous_lo, previous_hi = midnight(previous_start), midnight(start)
    calendar_start, calendar_end = date(year, 1, 1), date(year, 12, 31)
    lo = min(previous_lo, midnight(calendar_start))
    hi = min(midnight(calendar_end + timedelta(days=1)), now.timestamp() + 1)
    current = {"plays": 0, "seconds": 0.0, "repeat_plays": 0, "unique_tracks": 0, "active_days": 0}
    previous = dict(current)
    calendar_days = defaultdict(lambda: {"plays": 0, "seconds": 0.0})
    daily = defaultdict(lambda: {"plays": 0, "seconds": 0.0})
    tracks, artists = {}, {}
    seen, previous_seen, previous_tracks = set(), set(), set()
    previous_counts = defaultdict(int)
    usual_weekday = defaultdict(float)
    unknown_duration = 0
    connection = None
    try:
        connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0.25)
        connection.execute("PRAGMA query_only=ON")
        connection.execute("PRAGMA busy_timeout=250")
        connection.execute("PRAGMA cache_size=-2048")
        connection.execute("PRAGMA mmap_size=0")
        deadline = time.monotonic() + 2.0
        connection.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        connection.execute("BEGIN")
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"scrobbles", "media_file", "user"} <= tables:
            return _empty("This Navidrome database does not include timestamped listening history.", str(zone))
        listeners = [{"id": str(r[0]), "name": str(r[1])} for r in connection.execute('SELECT id,user_name FROM user ORDER BY user_name')]
        if listener and listener not in {r["id"] for r in listeners}:
            raise ValueError("Choose an available listener.")
        account_clause = " AND user_id=?" if listener else ""
        account_args = [listener] if listener else []
        first, last = connection.execute(
            "SELECT MIN(submission_time),MAX(submission_time) FROM scrobbles WHERE submission_time>0 AND submission_time<=?" + account_clause,
            [int(now.timestamp()), *account_args],
        ).fetchone()
        first_date = datetime.fromtimestamp(first, zone).date() if first else None
        oldest = first_date.year if first_date else now.year
        years = list(range(now.year, max(oldest, now.year - 19) - 1, -1))
        where = "s.submission_time>=? AND s.submission_time<?"
        args = [int(lo), int(hi)]
        if listener:
            where += " AND s.user_id=?"
            args.append(listener)
        if playlist_file:
            row = connection.execute("SELECT id FROM playlist WHERE path=? ORDER BY updated_at DESC LIMIT 1", ("/music/Playlists/" + playlist_file,)).fetchone()
            if not row:
                return _empty("This playlist has not been indexed in Navidrome yet.", str(zone))
            # IN builds membership once and prevents duplicate entries multiplying plays.
            where += " AND s.media_file_id IN (SELECT pt.media_file_id FROM playlist_tracks pt WHERE pt.playlist_id=?)"
            args.append(row[0])
        # Only timestamps are read for all-history streaks; track metadata remains
        # bounded to the existing calendar/comparison window. Same admission/deadline.
        history_args = list(args)
        history_args[0] = 1
        history_args[1] = int(min(midnight(end + timedelta(days=1)), now.timestamp() + 1))
        active_history = set()
        for n, (stamp,) in enumerate(connection.execute(
                "SELECT s.submission_time FROM scrobbles s WHERE " + where,
                history_args)):
            if n % 256 == 0 and time.monotonic() > deadline:
                raise sqlite3.OperationalError("Listening query budget exceeded")
            active_history.add(datetime.fromtimestamp(stamp, zone).date())
        streak_summary = _streak_summary(active_history, end, now.date())
        rows = connection.execute(
            "SELECT s.submission_time,s.user_id,s.media_file_id,m.duration,m.title,m.artist "
            "FROM scrobbles s LEFT JOIN media_file m ON m.id=s.media_file_id WHERE " + where + " ORDER BY s.submission_time", args)
        for n, row in enumerate(rows):
            if n % 256 == 0 and time.monotonic() > deadline:
                raise sqlite3.OperationalError("Listening query budget exceeded")
            timestamp, user, track, duration, title, artist = row
            local = datetime.fromtimestamp(timestamp, zone)
            day = local.date()
            try:
                duration = float(duration or 0)
            except (ValueError, TypeError):
                duration = 0
            if not math.isfinite(duration) or duration < 0 or duration > 86400:
                duration = 0
            if day.year == year:
                calendar_days[day]["plays"] += 1
                calendar_days[day]["seconds"] += duration
            identity = (user, track)
            if current_lo <= timestamp < current_hi:
                repeated = identity in seen
                seen.add(identity)
                current["plays"] += 1
                current["seconds"] += duration
                current["repeat_plays"] += int(repeated)
                unknown_duration += int(not duration)
                daily[day]["plays"] += 1
                daily[day]["seconds"] += duration
                item = tracks.setdefault(track, {"title": title or "Removed track", "artist": artist or "Unknown artist", "plays": 0, "seconds": 0.0, "repeat_plays": 0})
                item["plays"] += 1; item["seconds"] += duration; item["repeat_plays"] += int(repeated)
                item = artists.setdefault(artist or "Unknown artist", {"name": artist or "Unknown artist", "plays": 0, "seconds": 0.0})
                item["plays"] += 1; item["seconds"] += duration
            elif previous_lo <= timestamp < previous_hi:
                previous["plays"] += 1
                previous["seconds"] += duration
                previous["repeat_plays"] += int(identity in previous_seen)
                previous_seen.add(identity); previous_tracks.add(track); previous_counts[track] += 1
                usual_weekday[day.weekday()] += duration
        current["unique_tracks"] = len(tracks)
        current["active_days"] = len(daily)
        previous["unique_tracks"] = len(previous_tracks)
    except (OSError, sqlite3.Error, OverflowError):
        return _empty("Listening history is busy or unavailable. Try refreshing in a moment.", str(zone))
    finally:
        if connection is not None:
            connection.close()
    comparable = bool(first_date and first_date <= previous_start)
    for total in (current, previous):
        total["seconds"] = round(total["seconds"])
        total["repeat_rate"] = round(total["repeat_plays"] / total["plays"] * 100, 1) if total["plays"] else 0
    previous_weekdays = defaultdict(int)
    for i in range(days):
        previous_weekdays[(previous_start + timedelta(days=i)).weekday()] += 1
    trend = []
    for i in range(days):
        d = start + timedelta(days=i)
        trend.append({"date": d.isoformat(), "plays": daily[d]["plays"], "seconds": round(daily[d]["seconds"]),
                      "usual_seconds": round(usual_weekday[d.weekday()] / previous_weekdays[d.weekday()]) if comparable and previous_weekdays[d.weekday()] else None,
                      "tracked": bool(first_date and d >= first_date)})
    cells = []; streak = longest = active = 0
    for i in range((calendar_end - calendar_start).days + 1):
        d = calendar_start + timedelta(days=i); row = calendar_days[d]
        future = d > now.date(); tracked = bool(first_date and d >= first_date and not future)
        cells.append({"date": d.isoformat(), "plays": row["plays"], "seconds": round(row["seconds"]), "tracked": tracked, "future": future,
                      "in_period": start <= d <= end})
        if row["plays"]:
            active += 1; streak += 1; longest = max(longest, streak)
        else:
            streak = 0
    repeated = []
    for track, item in sorted(tracks.items(), key=lambda p: (-p[1]["repeat_plays"], -p[1]["plays"], p[1]["title"].casefold())):
        if item["repeat_plays"]:
            repeated.append({**item, "seconds": round(item["seconds"]), "previous_plays": previous_counts[track] if comparable else None})
        if len(repeated) == 6:
            break
    top_artists = sorted(artists.values(), key=lambda a: (-a["seconds"], -a["plays"], a["name"].casefold()))[:6]
    return {
        "available": True, "timezone": str(zone), "generated_at": now.isoformat(),
        "history_since": first_date.isoformat() if first_date else None,
        "range": {"key": period, "start": start.isoformat(), "end": end.isoformat(), "days": days, "day": selected_day or None},
        "years": years, "listeners": listeners, "totals": current, "streaks": streak_summary,
        "comparison": {"available": comparable, "start": previous_start.isoformat(), "end": previous_end.isoformat(),
                       "days": days, "totals": previous if comparable else None,
                       "seconds_percent": _percentage(current["seconds"], previous["seconds"]) if comparable else None,
                       "plays_percent": _percentage(current["plays"], previous["plays"]) if comparable else None,
                       "unique_percent": _percentage(current["unique_tracks"], previous["unique_tracks"]) if comparable else None,
                       "repeat_points": round(current["repeat_rate"] - previous["repeat_rate"], 1) if comparable and previous["plays"] and current["plays"] else None},
        "trend": trend, "calendar": {"year": year, "days": cells, "active_days": active, "longest_streak": longest},
        "on_repeat": repeated, "artists": [{**a, "seconds": round(a["seconds"])} for a in top_artists],
        "unknown_duration_plays": unknown_duration,
    }
