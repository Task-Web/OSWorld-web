def cost_center(s, logical):
    registry = next(iter(s.all("cost_center_registry")), {})
    return registry.get("codes", {}).get(logical, logical)
