"""The GUI polling endpoint delivers a private revision exactly once."""
import json
import sqlite3

import pytest

from app.teamchat_service import _initial_teamchat_state


@pytest.mark.asyncio
@pytest.mark.parametrize("multiple", [False, True])
async def test_market_revision_polling_is_private_idempotent_and_scoped(
    async_client, monkeypatch, tmp_path, multiple
):
    path = tmp_path / "market.sqlite"
    monkeypatch.setenv("OSWORLD_MARKET_DB", str(path))
    user = "market-private-test"
    chat = _initial_teamchat_state()
    chat["messages"]["dm_chen"] = []
    chat["dms"].append(dict(dmId="dm_chen", unreadCount=0))
    if multiple:
        for conv in ("dm_hannah", "dm_mia", "dm_zoe"):
            chat["messages"][conv] = []
            chat["dms"].append(dict(dmId=conv, unreadCount=0))
    seed = await async_client.put(
        "/api/state", params={"cookie": user}, json={"data": {"teamchat": chat}}
    )
    assert seed.status_code == 200
    config = {
        "revisionMessage": {
            "messageId": "revision-test",
            "senderId": "chen",
            "content": "PRIVATE new constraint",
        }
    }
    if multiple:
        config["revisionMessages"] = [
            dict(
                conversation="dm_" + sender,
                message=dict(
                    messageId="update-" + sender,
                    senderId=sender,
                    content="PRIVATE new constraint for " + sender,
                ),
            )
            for sender in ("hannah", "mia", "zoe")
        ]
    state = {"phase": "booking", "checkpoint": None}
    with sqlite3.connect(path) as db:
        db.executescript(
            "CREATE TABLE markets(id TEXT,config TEXT,state TEXT);CREATE TABLE bindings(site TEXT,identity TEXT,market TEXT);"
        )
        db.execute(
            "INSERT INTO markets VALUES (?,?,?)",
            ("attempt", json.dumps(config), json.dumps(state)),
        )
        db.execute("INSERT INTO bindings VALUES (?,?,?)", ("teamchat", user, "attempt"))
    for who in (user, "unrelated-market-user"):
        result = await async_client.get(
            "/api/teamchat/workspace", params={"cookie": who}
        )
        assert result.status_code == 200 and "PRIVATE new constraint" not in result.text
    state = {"phase": "replanning", "checkpoint": {"at": 1000}}
    with sqlite3.connect(path) as db:
        db.execute("UPDATE markets SET state=?", (json.dumps(state),))
    for _ in range(2):
        result = await async_client.get(
            "/api/teamchat/workspace", params={"cookie": user}
        )
        assert result.status_code == 200, result.text
        actual = result.json()["teamchat"]
        assert len(actual["messages"]["dm_chen"]) == 1
        if multiple:
            for sender in ("hannah", "mia", "zoe"):
                assert len(actual["messages"]["dm_" + sender]) == 1
                assert (
                    sum(
                        n["messageId"] == "update-" + sender
                        for n in actual["notifications"]
                    )
                    == 1
                )
        assert (
            sum(n["messageId"] == "revision-test" for n in actual["notifications"]) == 1
        )
        assert "PRIVATE new constraint" not in json.dumps(
            {k: v for k, v in actual["messages"].items() if not k.startswith("dm_")}
        )
    assert (
        "PRIVATE new constraint"
        not in (
            await async_client.get(
                "/api/teamchat/workspace", params={"cookie": "unrelated-market-user"}
            )
        ).text
    )
