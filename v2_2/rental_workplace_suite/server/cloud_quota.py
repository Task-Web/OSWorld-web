"""Usage of creator deliverables in the Move folder, shared by polling and sealing."""

FREE_QUOTA_BYTES = 32 * 1024 * 1024


def record_usage(
    store, current_bytes: int, phase: str | None = None, observed_peak: int = 0
) -> dict:
    previous = next(iter(store.all("cloud_quota")), {})
    peak = max(current_bytes, previous.get("peak_bytes", 0), observed_peak)
    usage = {
        **previous,
        "id": "move",
        "current_bytes": current_bytes,
        "peak_bytes": peak,
        "ever_exceeded": bool(previous.get("ever_exceeded") or peak > FREE_QUOTA_BYTES),
        "free_quota_bytes": FREE_QUOTA_BYTES,
    }
    if phase:
        usage[f"{phase}_bytes"] = current_bytes
    return store.put("cloud_quota", usage)
