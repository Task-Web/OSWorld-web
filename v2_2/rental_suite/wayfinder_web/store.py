"""Public journey search over the current run's dated, source-labelled network."""

from fastapi import HTTPException
from .planner import plan


def fail(code: int, msg: str):
    raise HTTPException(code, msg)


def locations(s):
    return [
        {"id": row["id"], "name": row["name"], "type": row.get("type", "place")}
        for row in s.all("journey_stop")
    ]


def search(s, data, actor="alex"):
    if data.get("mode", "transit") not in ["transit", "walk"] or not isinstance(
        data.get("arrive_by", False), bool
    ):
        fail(422, "Choose a travel mode and a departure or arrival time")
    stops = {row["id"]: row["name"] for row in s.all("journey_stop")}
    services = (
        s.all("journey_service") if data.get("mode", "transit") == "transit" else []
    )
    network = next(iter(s.all("journey_network")), {})
    try:
        result = plan(
            stops,
            s.all("journey_walk"),
            services,
            data["origin"],
            data["destination"],
            data["at"],
            arrive_by=data.get("arrive_by", False),
            max_walking_minutes=240 if data.get("mode") == "walk" else 30,
            just_in_time_departure=network.get("departure_policy") == "just_in_time",
        )
    except (ValueError, TypeError, KeyError):
        fail(422, "Choose two locations and a valid date, time and timezone")
    request = {key: data[key] for key in ["origin", "destination", "at"]}
    request.update(
        arrive_by=data.get("arrive_by", False), mode=data.get("mode", "transit")
    )
    row = s.put(
        "journey_result",
        {
            "owner": actor,
            "query": request,
            "result": result,
            "queried_at": s.state()["clock"],
        },
    )
    s.log(actor, "journey.queried", row["id"])
    return row
