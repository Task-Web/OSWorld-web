"""Private run lifecycle. Never mounted as public routes."""

import argparse
import json
from sqlalchemy import insert, select
import rental_web_core.db as db


def restore(snapshot, new_run):
    if snapshot.get("schema") != 1:
        raise ValueError("Unsupported snapshot schema")
    if not snapshot["run"]["frozen"]:
        raise ValueError("Only a frozen source may be restored")
    db.migrate()
    with db.get_engine().begin() as c:
        if c.execute(select(db.runs).where(db.runs.c.id == new_run)).first():
            raise ValueError("Refusing to overwrite existing run")
        original = snapshot["run"]
        c.execute(
            insert(db.runs).values(
                id=new_run,
                revision=original["revision"],
                clock=original["clock"],
                frozen=0,
            )
        )
        for r in snapshot["records"]:
            c.execute(
                insert(db.records).values(
                    run_id=new_run,
                    kind=r["kind"],
                    id=r["id"],
                    version=r["version"],
                    data=r["data"],
                )
            )
        for r in snapshot["audit"]:
            c.execute(insert(db.audit).values(**dict(r, run_id=new_run)))
    return {"run": new_run, "status": "restored", "records": len(snapshot["records"])}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["restore"])
    p.add_argument("--run", required=True)
    a = p.parse_args()
    print(json.dumps(restore(json.load(__import__("sys").stdin), a.run)))
