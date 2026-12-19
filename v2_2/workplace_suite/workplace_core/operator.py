from fastapi import Request
from fastapi.responses import Response
from sqlalchemy import select, update
from workplace_core.db import transaction, runs
import workplace_core.domain as D


def register(app, RUN, actor):
    @app.post("/operator/office/recover/{key}")
    def office_recover(key: str):
        from onedrive_web.office import recover_unconnected

        return recover_unconnected(RUN, key)

    @app.get("/operator/office/render/{file_id}")
    def office_render(file_id: str):
        from onedrive_web.office import conversion_request, service_request, fetch_saved
        from fastapi.responses import Response

        with transaction(RUN) as s:
            payload = conversion_request(s, file_id)
        result = service_request("/converter", payload, timeout=120)
        if (
            result.get("error")
            or not result.get("endConvert")
            or not result.get("fileUrl")
        ):
            D.fail(502, "Document conversion did not complete")
        return Response(fetch_saved(result["fileUrl"]), media_type="application/pdf")

    @app.get("/operator/snapshot")
    def snapshot():
        from workplace_core.db import records

        with transaction(RUN) as s:
            return {
                "schema": 1,
                "run": s.state(),
                "records": [
                    dict(r)
                    for r in s.c.execute(
                        select(records).where(records.c.run_id == RUN)
                    ).mappings()
                ],
                "audit": s.history(),
            }

    @app.post("/operator/freeze")
    def freeze():
        with transaction(RUN) as s:
            if any(not row["closed"] for row in s.all("office_session")):
                D.fail(
                    409,
                    "Close all document editors and wait for saving before sealing the run",
                )
            s.c.execute(update(runs).where(runs.c.id == RUN).values(frozen=1))
            s.log("operator", "run.frozen", RUN)
        return {"frozen": True}
