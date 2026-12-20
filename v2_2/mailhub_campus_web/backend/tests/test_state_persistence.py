import pytest
from app.state_store import StateStore
from app.state_database import StateDatabase

@pytest.mark.asyncio
async def test_restart_retains_state_and_delete_is_durable(tmp_path, monkeypatch):
    monkeypatch.setenv("STATE_STORAGE_DIR", str(tmp_path))
    original = StateStore()
    await original.replace_state("customer", {"data": {"balance": "123.45", "messages": ["hello"]}})
    restored = StateStore()
    state = await restored.get_state("customer")
    assert state.data == {"balance": "123.45", "messages": ["hello"]}
    await restored.patch_state("customer", {"balance": "99.50"}, None)
    assert (await StateStore().get_state("customer")).data["balance"] == "99.50"
    await restored.delete_state("customer")
    assert "balance" not in (await StateStore().get_state("customer")).data


@pytest.mark.asyncio
async def test_explicit_database_retains_writes_without_environment_fallback(tmp_path, monkeypatch):
    unused = tmp_path / "other-application"
    monkeypatch.setenv("STATE_STORAGE_DIR", str(unused))
    database = StateDatabase(tmp_path / "current-application")
    store = StateStore(database=database)
    await store.replace_state("teacher", {"data": {"emails": [], "receipt": "native-1"}})
    restored = StateStore(database=database)
    assert (await restored.get_state("teacher")).data["receipt"] == "native-1"
    assert not unused.exists()
