"""
Dynamic events engine for TeamChat.

Supports two optional keys in ``state.data``:

* **time_data**  list of messages that arrive after a delay (seconds since
  state init).  Each item is a normal Message dict with extra fields:
    - ``arrive_after_s``        seconds after init to deliver
    - ``conversation_id``       target channel or DM id
    - ``conversation_type``     "channel" or "dm"

* **action_data**  list of rules that fire *once* when the current user
  sends a message matching certain conditions.  Each rule has:
    - ``trigger.conversation_id``  conversation to watch (optional)
    - ``trigger.conversation_type`` restrict to channel or DM (optional)
    - ``trigger.require_content`` require nonempty outgoing text (optional)
    - ``trigger.keywords``         list of keyword-groups (OR-of-ANDs)
    - ``delay_s``                  seconds to wait after match
    - ``message``                  the Message dict to inject
    - ``conversation_id``          where to inject
    - ``conversation_type``        "channel" or "dm"

Keyword matching uses the same OR-of-ANDs logic as MailHub:
  ``[["model","random forest"],["accuracy"]]`` means
  ``(model AND random forest) OR (accuracy)``.
"""

from __future__ import annotations

import asyncio
import copy
import math
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Set

# ── per-user registries ────────────────────────────────────────────────
# _timers tracks both timed and action-created delivery tasks.
_timers: Dict[str, Set[asyncio.Task]] = {}
_actions: Dict[str, List[Dict[str, Any]]] = {}
_fired: Dict[str, Set[int]] = {}
_start_ts: Dict[str, float] = {}
_notif_enabled: Dict[str, bool] = {}  # per-user notification toggle

_store_ref: Any = None

MAX_DYNAMIC_EVENTS_PER_USER = 100
MAX_DYNAMIC_EVENTS_TOTAL = 1000
MAX_DYNAMIC_EVENT_DELAY_SECONDS = 12 * 60 * 60


def set_store(store: Any) -> None:
    """Call once at startup to give this module access to the state store."""
    global _store_ref
    _store_ref = store


# ── helpers ─────────────────────────────────────────────────────────────
_NON_ALNUM = re.compile(r"[^a-z0-9]")


def _norm(text: str) -> str:
    return _NON_ALNUM.sub("", text.lower())


def _bounded_delay(value: Any) -> float:
    try:
        delay = float(value)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(delay):
        return 0.0
    return min(max(delay, 0.0), MAX_DYNAMIC_EVENT_DELAY_SECONDS)


def _discard_task(user_id: str, task: asyncio.Task) -> None:
    tasks = _timers.get(user_id)
    if tasks is not None:
        tasks.discard(task)
        if not tasks:
            _timers.pop(user_id, None)
    if not task.cancelled():
        task.exception()
    if user_id not in _timers and not _actions.get(user_id):
        _actions.pop(user_id, None)
        _fired.pop(user_id, None)
        _start_ts.pop(user_id, None)
        _notif_enabled.pop(user_id, None)


def _track_task(user_id: str, task: asyncio.Task) -> None:
    _timers.setdefault(user_id, set()).add(task)
    task.add_done_callback(lambda completed: _discard_task(user_id, completed))


def _registered_event_count() -> int:
    return sum(len(tasks) for tasks in _timers.values()) + sum(
        max(0, len(rules) - len(_fired.get(user_id, set())))
        for user_id, rules in _actions.items()
    )


def _message_matches_trigger(msg_data: Dict[str, Any], trigger: Dict[str, Any]) -> bool:
    """Check if an outgoing message satisfies a trigger rule."""
    # 1. optional conversation filter
    target_conv = trigger.get("conversation_id")
    if target_conv and msg_data.get("conversation_id") != target_conv:
        return False
    target_type = trigger.get("conversation_type")
    if target_type and msg_data.get("conversation_type") != target_type:
        return False
    if trigger.get("require_content") and not msg_data.get("content", "").strip():
        return False

    # 2. keyword check in content (OR-of-ANDs)
    raw_keywords = trigger.get("keywords", [])
    if not raw_keywords:
        return True

    haystack = _norm(msg_data.get("content", ""))

    if raw_keywords and isinstance(raw_keywords[0], list):
        keyword_sets: List[List[str]] = raw_keywords
    else:
        match_all = trigger.get("match_all", False)
        if match_all:
            keyword_sets = [raw_keywords]
        else:
            keyword_sets = [[kw] for kw in raw_keywords]

    return any(all(_norm(kw) in haystack for kw in group) for group in keyword_sets)


# ── delivery ───────────────────────────────────────────────────────────


async def _deliver_timed_message(
    user_id: str,
    message: Dict[str, Any],
    conversation_id: str,
    conversation_type: str,
    delay: float,
) -> None:
    """Sleep *delay* seconds then inject *message* into the conversation."""
    await asyncio.sleep(delay)
    if _store_ref is None:
        return

    injected = copy.deepcopy(message)
    injected.setdefault("messageId", f"msg_{uuid.uuid4().hex}")
    injected.setdefault("reactions", [])
    injected.setdefault("attachments", [])
    injected.setdefault("isEdited", False)
    injected.setdefault("threadId", None)
    # Always use real delivery time
    injected["timestamp"] = datetime.now(timezone.utc).isoformat()
    # Remove scheduling fields
    injected.pop("arrive_after_s", None)
    injected.pop("conversation_id", None)
    injected.pop("conversation_type", None)

    sender_id = injected.get("senderId", "")
    _resolved = {"sender_name": sender_id}  # mutable — written inside updater, read after

    def updater(existing_state):
        tc = existing_state.data.get("teamchat")
        if tc is None:
            return False
        messages = tc.setdefault("messages", {})
        conv_msgs = messages.setdefault(conversation_id, [])
        conv_msgs.append(injected)

        # Update DM preview if applicable
        if conversation_type == "dm":
            for dm in tc.get("dms", []):
                if dm["dmId"] == conversation_id:
                    dm["lastMessage"] = injected.get("content", "")[:100]
                    dm["lastTime"] = injected["timestamp"]
                    dm["unreadCount"] = dm.get("unreadCount", 0) + 1
                    break

        # Add notification (only when enable_notifications is on)
        sender_name = sender_id
        for u in tc.get("users", []):
            if u["userId"] == sender_id:
                sender_name = u.get("displayName", u.get("fullName", sender_id))
                break
        _resolved["sender_name"] = sender_name
        if _notif_enabled.get(user_id):
            tc.setdefault("notifications", []).append(
                {
                    "notificationId": f"notif_{uuid.uuid4().hex}",
                    "type": "message",
                    "messageId": injected["messageId"],
                    "channelId": conversation_id if conversation_type == "channel" else None,
                    "dmId": conversation_id if conversation_type == "dm" else None,
                    "senderId": sender_id,
                    "senderName": sender_name,
                    "preview": injected.get("content", "")[:120],
                    "timestamp": injected["timestamp"],
                    "read": False,
                }
            )

        existing_state.data["teamchat"] = tc
        existing_state.note = f"TeamChat: timed delivery ({injected.get('messageId')})"
        return True

    await _store_ref.update_state(user_id, updater, create_if_missing=False)


# ── lifecycle hooks ─────────────────────────────────────────────────────


def extract_dynamic_fields(data: Dict[str, Any]) -> tuple:
    """Pop time_data, action_data and enable_notifications from *data* (in-place)."""
    time_data = data.pop("time_data", None) or []
    action_data = data.pop("action_data", None) or []
    enable_notif = str(data.pop("enable_notifications", "")).lower() == "on"
    return time_data, action_data, enable_notif


def start_dynamic_events(
    user_id: str, time_data: List[Dict], action_data: List[Dict], enable_notifications: bool = False
) -> None:
    """Start background tasks for timed messages; register action rules."""
    cancel_dynamic_events(user_id)

    available = min(
        MAX_DYNAMIC_EVENTS_PER_USER,
        max(0, MAX_DYNAMIC_EVENTS_TOTAL - _registered_event_count()),
    )
    time_data = (
        [item for item in time_data[:available] if isinstance(item, dict)]
        if isinstance(time_data, list)
        else []
    )
    remaining = available - len(time_data)
    action_data = (
        [item for item in action_data[:remaining] if isinstance(item, dict)]
        if isinstance(action_data, list)
        else []
    )
    if not time_data and not action_data:
        return

    _start_ts[user_id] = time.monotonic()
    _fired[user_id] = set()
    _notif_enabled[user_id] = enable_notifications

    # ── schedule timed messages ──
    for item in time_data:
        delay = _bounded_delay(item.get("arrive_after_s", 0))
        conv_id = item.get("conversation_id", "")
        conv_type = item.get("conversation_type", "channel")
        msg = {
            k: v
            for k, v in item.items()
            if k not in ("arrive_after_s", "conversation_id", "conversation_type")
        }
        task = asyncio.create_task(
            _deliver_timed_message(user_id, msg, conv_id, conv_type, delay),
            name=f"tc_time_{user_id}_{msg.get('messageId', '?')}",
        )
        _track_task(user_id, task)

    # ── register action rules ──
    if action_data:
        _actions[user_id] = list(action_data)


def cancel_dynamic_events(user_id: str) -> None:
    """Cancel all pending events for a user."""
    from . import dm_model

    dm_model.cancel(user_id)
    for task in _timers.pop(user_id, set()):
        task.cancel()
    _actions.pop(user_id, None)
    _fired.pop(user_id, None)
    _start_ts.pop(user_id, None)
    _notif_enabled.pop(user_id, None)


def shutdown_dynamic_events() -> None:
    """Cancel all tasks and clear every per-user registry."""
    from . import dm_model

    dm_model.shutdown()
    user_ids = set(_timers) | set(_actions) | set(_fired) | set(_start_ts) | set(_notif_enabled)
    for user_id in user_ids:
        cancel_dynamic_events(user_id)


async def check_action_triggers(user_id: str, outgoing_message: Dict[str, Any]) -> None:
    """Called after a message send. Check each unfired action rule."""
    from . import dm_model

    rules = _actions.get(user_id)
    if not rules:
        return

    fired = _fired.setdefault(user_id, set())
    for idx, rule in enumerate(rules):
        if idx in fired:
            continue
        trigger = rule.get("trigger", {})
        if _message_matches_trigger(outgoing_message, trigger):
            fired.add(idx)
            delay = _bounded_delay(rule.get("delay_s", 0))
            reply_msg = rule.get("message", {})
            conv_id = rule.get("conversation_id", outgoing_message.get("conversation_id", ""))
            conv_type = rule.get(
                "conversation_type", outgoing_message.get("conversation_type", "channel")
            )
            if reply_msg and not dm_model.owns_sender(
                user_id, conv_id, reply_msg.get("senderId")
            ):
                task = asyncio.create_task(
                    _deliver_timed_message(user_id, reply_msg, conv_id, conv_type, delay),
                    name=f"tc_action_{user_id}_{idx}",
                )
                _track_task(user_id, task)
    if len(fired) >= len(rules):
        _actions.pop(user_id, None)
        _fired.pop(user_id, None)
        if user_id not in _timers:
            _start_ts.pop(user_id, None)
            _notif_enabled.pop(user_id, None)
