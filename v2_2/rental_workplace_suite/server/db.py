"""Database adapter re-exported from rental_web_core."""

import rental_web_core.db as _core_db
from sqlalchemy import select, update  # noqa: F401

for _name in dir(_core_db):
    if not _name.startswith("_") and _name != "engine":
        globals()[_name] = getattr(_core_db, _name)


def __getattr__(name: str):
    if name == "engine":
        return _core_db.get_engine()
    return getattr(_core_db, name)
