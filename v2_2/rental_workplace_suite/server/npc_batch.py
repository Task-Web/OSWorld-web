"""Take at most one pending turn per person before reading their private state."""


def select(jobs, limit=3):
    selected = []
    actors = set()
    for job in sorted(jobs, key=lambda item: item.get("sequence", 0)):
        if job["status"] != "pending" or job["actor"] in actors:
            continue
        selected.append(job)
        actors.add(job["actor"])
        if len(selected) == limit:
            break
    return selected


def deliver(store, request, resolve):
    """Hold in-flight replies at stage boundaries; never mutate a sealed answer."""
    job = store.get("npc_job", request["id"])
    if job["status"] == "delivered":
        return {"id": job["id"], "status": "delivered"}
    if store.state()["frozen"]:
        return {"id": job["id"], "status": "deferred_until_unfreeze"}
    if store.get("person", job["actor"])["version"] != request["knowledge_version"]:
        return {"id": job["id"], "status": "stale_context"}
    return resolve(store, request["id"], request["result"])
