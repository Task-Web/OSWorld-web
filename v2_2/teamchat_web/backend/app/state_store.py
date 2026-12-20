import asyncio
import copy
import json
import logging
import os
import secrets
import time
from typing import Any, Callable, Dict, List, Optional

from fastapi import HTTPException

from .message_history import revisions
from .models import UserState
from .state_database import StateDatabase

logger = logging.getLogger(__name__)


def _deep_merge(dest: Dict[str, Any], src: Dict[str, Any]) -> Dict[str, Any]:
    for key, value in src.items():
        if key in dest and isinstance(dest[key], dict) and isinstance(value, dict):
            dest[key] = _deep_merge(dest[key], value)
        else:
            dest[key] = copy.deepcopy(value)
    return dest


class StateStore:
    """Bounded in-memory state store keyed by user id."""

    def __init__(
        self,
        *,
        ttl_seconds: float = 12 * 60 * 60,
        max_entries: int = 1000,
        max_total_bytes: int = 1024 * 1024 * 1024,
        on_evict: Optional[Callable[[str], None]] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be greater than zero")
        if max_entries <= 0:
            raise ValueError("max_entries must be greater than zero")
        if max_total_bytes <= 0:
            raise ValueError("max_total_bytes must be greater than zero")
        self._states: Dict[str, UserState] = {}
        self._accessed_at: Dict[str, float] = {}
        self._sizes: Dict[str, int] = {}
        self._total_bytes = 0
        self._lock = asyncio.Lock()
        self._ttl_seconds = ttl_seconds
        self._max_entries = max_entries
        self._max_total_bytes = max_total_bytes
        self._on_evict = on_evict
        self._clock = clock
        directory = os.environ.get("STATE_STORAGE_DIR")
        self._database = StateDatabase(directory) if directory else None
        self._history = json.loads(os.environ.get("TEAMCHAT_HISTORY_WORKSPACES", "{}"))
        if self._history:
            if not self._database or not os.environ.get("TEAMCHAT_INTEGRATION_KEY"):
                raise ValueError(
                    "Message history requires durable storage and an integration key"
                )
            self._database.enable_history()
        if self._database:
            for user_id, body in self._database.read_all():
                self._put_locked(
                    user_id,
                    UserState.model_validate_json(body),
                    self._clock(),
                    restore=True,
                )

    def authorize_state(self, identity, authorization=None):
        if identity in self._history and not secrets.compare_digest(
            authorization or "", "Bearer " + os.environ["TEAMCHAT_INTEGRATION_KEY"]
        ):
            raise HTTPException(
                403, "Workspace initialization is restricted to its operator"
            )

    def message_history(self, identity, at=None):
        if identity not in self._history:
            raise HTTPException(404, "Message history is disabled for this workspace")
        return self._database.history(identity, at)

    @property
    def entry_count(self) -> int:
        return len(self._states)

    @property
    def total_bytes(self) -> int:
        return self._total_bytes

    @staticmethod
    def _serialized_size(state: UserState) -> int:
        return len(state.model_dump_json().encode("utf-8"))

    def _remove_locked(self, user_id: str) -> bool:
        if self._states.pop(user_id, None) is None:
            return False
        if self._database:
            self._database.delete(user_id, history=user_id in self._history)
        self._accessed_at.pop(user_id, None)
        self._total_bytes -= self._sizes.pop(user_id, 0)
        return True

    def _purge_expired_locked(self, now: float) -> List[str]:
        expired = [
            user_id
            for user_id, accessed_at in self._accessed_at.items()
            if now - accessed_at >= self._ttl_seconds
        ]
        for user_id in expired:
            self._remove_locked(user_id)
        return expired

    def _enforce_limits_locked(self) -> List[str]:
        evicted: List[str] = []
        while len(self._states) > self._max_entries or self._total_bytes > self._max_total_bytes:
            user_id = min(self._accessed_at, key=self._accessed_at.__getitem__)
            self._remove_locked(user_id)
            evicted.append(user_id)
        return evicted

    def _put_locked(
        self, user_id: str, state: UserState, now: float, *, reset=False, restore=False
    ) -> List[str]:
        size = self._serialized_size(state)
        if self._database and not restore:
            tracked = user_id in self._history
            events = ()
            if tracked:
                previous = self._states.get(user_id)
                before = (
                    previous.data.get("teamchat", {}) if previous and not reset else {}
                )
                events = revisions(
                    before,
                    state.data.get("teamchat", {}),
                    self._history[user_id] if reset else None,
                )
            self._database.write(
                user_id, state, events, reset_history=tracked and reset
            )
        if user_id in self._states:
            self._total_bytes -= self._sizes[user_id]
        self._states[user_id] = state
        self._accessed_at[user_id] = now
        self._sizes[user_id] = size
        self._total_bytes += size
        return self._enforce_limits_locked()

    def _notify_evictions(self, user_ids: List[str]) -> None:
        if self._on_evict is None:
            return
        for user_id in dict.fromkeys(user_ids):
            try:
                self._on_evict(user_id)
            except Exception:
                logger.exception("State eviction callback failed for user %s", user_id)

    async def get_state(self, user_id: str) -> UserState:
        async with self._lock:
            now = self._clock()
            evicted = self._purge_expired_locked(now)
            state = self._states.get(user_id)
            if state is None:
                state = UserState()
                evicted.extend(self._put_locked(user_id, state, now))
            else:
                self._accessed_at[user_id] = now
        self._notify_evictions(evicted)
        return state.model_copy(deep=True)

    async def replace_state(self, user_id: str, new_state: Dict[str, Any]) -> UserState:
        async with self._lock:
            now = self._clock()
            evicted = self._purge_expired_locked(now)
            if user_id in self._states:
                evicted.append(user_id)
            state = UserState(**new_state)
            evicted.extend(self._put_locked(user_id, state, now, reset=True))
        self._notify_evictions(evicted)
        return state.model_copy(deep=True)

    async def patch_state(
        self, user_id: str, patch: Dict[str, Any], note: Optional[str]
    ) -> UserState:
        async with self._lock:
            now = self._clock()
            evicted = self._purge_expired_locked(now)
            existing = self._states.get(user_id)
            state = existing.model_copy(deep=True) if existing is not None else UserState()
            base_data = copy.deepcopy(state.data)
            if "clock" in patch:
                base_data.pop("clock", None)
            updated_data = _deep_merge(base_data, patch)
            state.data = updated_data
            if note is not None:
                state.note = note
            state.touch()
            evicted.extend(self._put_locked(user_id, state, now))
        self._notify_evictions(evicted)
        return state.model_copy(deep=True)

    async def reset_state(self, user_id: str) -> UserState:
        async with self._lock:
            now = self._clock()
            evicted = self._purge_expired_locked(now)
            if user_id in self._states:
                evicted.append(user_id)
            state = UserState()
            evicted.extend(self._put_locked(user_id, state, now, reset=True))
        self._notify_evictions(evicted)
        return state.model_copy(deep=True)

    async def update_state(
        self, user_id: str, updater, *, create_if_missing: bool = True
    ) -> Optional[UserState]:
        """Apply *updater(state)* under the lock; updater mutates state in-place and returns True to save."""
        async with self._lock:
            now = self._clock()
            evicted = self._purge_expired_locked(now)
            existing = self._states.get(user_id)
            if existing is None and not create_if_missing:
                state = None
            else:
                state = existing.model_copy(deep=True) if existing is not None else UserState()
                if updater(state):
                    state.touch()
                evicted.extend(self._put_locked(user_id, state, now))
        self._notify_evictions(evicted)
        return state.model_copy(deep=True) if state is not None else None

    async def delete_state(self, user_id: str) -> None:
        async with self._lock:
            evicted = self._purge_expired_locked(self._clock())
            if self._remove_locked(user_id):
                evicted.append(user_id)
        self._notify_evictions(evicted)

    async def contains_state(self, user_id: str) -> bool:
        async with self._lock:
            evicted = self._purge_expired_locked(self._clock())
            retained = user_id in self._states
        self._notify_evictions(evicted)
        return retained
