import pytest
from app.state_store import StateStore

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
