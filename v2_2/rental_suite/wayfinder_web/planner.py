"""Dated timetable routing; no straight-line or average-duration substitutes.

Inputs are caller-supplied stops, directed walks and dated vehicle legs.
The planner is pure: looking up a trip cannot reserve or confirm anything.
"""

from datetime import datetime, timedelta
import heapq
from itertools import count


def instant(value):
    value = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("An explicit date, time and timezone are required")
    return value


def plan(
    stops,
    walks,
    services,
    origin,
    destination,
    at,
    arrive_by=False,
    window_minutes=360,
    max_walking_minutes=30,
    just_in_time_departure=False,
):
    """Earliest arrival, or latest departure before an arrival deadline.

    Calendar dates and timezone offsets belong to each service leg. Overnight
    services therefore need no special midnight arithmetic. Search never falls
    back to a result for another day or pretends a missing service is available.
    """
    at = instant(at)
    if origin not in stops or destination not in stops or origin == destination:
        raise ValueError("Choose two different known locations")
    if not 1 <= window_minutes <= 1440 or not 0 <= max_walking_minutes <= 240:
        raise ValueError("Invalid search limits")
    adjacency = {node: [] for node in stops}
    for row in walks:
        minutes = row["minutes"]
        if (
            row["from"] not in stops
            or row["to"] not in stops
            or not isinstance(minutes, int)
            or minutes <= 0
        ):
            raise ValueError("Invalid directed walking connection")
        adjacency[row["to"] if arrive_by else row["from"]].append(
            dict(row, mode="walk")
        )
    for row in services:
        start, end = instant(row["depart"]), instant(row["arrive"])
        if (
            row["from"] not in stops
            or row["to"] not in stops
            or end <= start
            or row.get("mode") not in {"bus", "train", "metro", "light_rail", "ferry"}
        ):
            raise ValueError("Invalid dated service leg")
        adjacency[row["to"] if arrive_by else row["from"]].append(
            dict(row, _start=start, _end=end)
        )
    source, target = (destination, origin) if arrive_by else (origin, destination)
    # Walking budget is part of the state: the earliest arrival at a stop can
    # otherwise conceal a later arrival that needs less walking and can finish.
    sign = -1 if arrive_by else 1
    serial = count()
    queue = [(sign * at.timestamp(), next(serial), source, 0, [])]
    best = {(source, 0): sign * at.timestamp()}
    found = None
    while queue:
        priority, _, node, walked, path = heapq.heappop(queue)
        if priority != best.get((node, walked)):
            continue
        current = datetime.fromtimestamp(sign * priority, tz=at.tzinfo)
        if node == target:
            found = (current, list(reversed(path)) if arrive_by else path)
            break
        for edge in adjacency[node]:
            walk = edge["mode"] == "walk"
            next_walked = walked + (edge["minutes"] if walk else 0)
            if next_walked > max_walking_minutes:
                continue
            if walk:
                candidate = current + timedelta(minutes=edge["minutes"] * sign)
            elif arrive_by:
                if edge["_end"] > current:
                    continue
                candidate = edge["_start"]
            else:
                if edge["_start"] < current:
                    continue
                candidate = edge["_end"]
            if abs((candidate - at).total_seconds()) > window_minutes * 60:
                continue
            next_node = edge["from"] if arrive_by else edge["to"]
            score = sign * candidate.timestamp()
            if score < best.get((next_node, next_walked), float("inf")):
                best[(next_node, next_walked)] = score
                heapq.heappush(
                    queue, (score, next(serial), next_node, next_walked, path + [edge])
                )
    if found is None:
        return None
    start, edges = found
    cursor = start if arrive_by else at
    if just_in_time_departure and not arrive_by:
        initial_walk = 0
        for edge in edges:
            if edge["mode"] == "walk":
                initial_walk += edge["minutes"]
            else:
                # Match the observed planner: wait at the origin rather than
                # inflate trip duration with avoidable pre-boarding waiting.
                latest = edge["_start"] - timedelta(minutes=initial_walk)
                if latest >= at:
                    cursor = latest
                break
    actual_start = cursor
    legs = []
    waiting = 0
    for edge in edges:
        depart = cursor if edge["mode"] == "walk" else edge["_start"]
        arrive = (
            depart + timedelta(minutes=edge["minutes"])
            if edge["mode"] == "walk"
            else edge["_end"]
        )
        waiting += (depart - cursor).total_seconds() / 60
        if depart < cursor:
            raise ValueError("Disconnected service chronology")
        legs.append(
            {
                "from": stops[edge["from"]],
                "to": stops[edge["to"]],
                "mode": edge["mode"],
                "line": edge.get("line", ""),
                "trip_id": edge.get("trip_id", ""),
                "depart": depart.isoformat(),
                "arrive": arrive.isoformat(),
                "minutes": (arrive - depart).total_seconds() / 60,
                "metres": edge.get("metres"),
                "directions": edge.get("directions", ""),
                "source": edge.get("source", ""),
            }
        )
        cursor = arrive
    if arrive_by and cursor > at:
        raise ValueError("Arrival deadline exceeded")
    boardings = 0
    previous_trip = None
    for index, leg in enumerate(legs):
        if leg["mode"] == "walk":
            previous_trip = None
        else:
            trip = leg["trip_id"] or ("leg", index)
            if trip != previous_trip:
                boardings += 1
            previous_trip = trip
    return {
        "origin": stops[origin],
        "destination": stops[destination],
        "requested_at": at.isoformat(),
        "arrive_by": bool(arrive_by),
        "depart": actual_start.isoformat(),
        "arrive": cursor.isoformat(),
        "minutes": (cursor - actual_start).total_seconds() / 60,
        "walking_minutes": sum(leg["minutes"] for leg in legs if leg["mode"] == "walk"),
        "waiting_minutes": waiting,
        "transfers": max(0, boardings - 1),
        "legs": legs,
    }
