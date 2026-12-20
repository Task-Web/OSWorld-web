import copy
from contextvars import ContextVar
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from .state_store import StateStore
from . import message_history
from .exchange import timestamp, record_sent

_read_version = ContextVar("teamchat_read_version", default=None)

AVATAR_URLS = [
    "data:image/svg+xml;utf8,%3Csvg%20xmlns%3D%27http%3A//www.w3.org/2000/svg%27%20width%3D%27200%27%20height%3D%27200%27%20viewBox%3D%270%200%20200%20200%27%3E%3Crect%20width%3D%27100%25%27%20height%3D%27100%25%27%20fill%3D%27%232563eb%27/%3E%3Ctext%20x%3D%2750%25%27%20y%3D%2754%25%27%20dominant-baseline%3D%27middle%27%20text-anchor%3D%27middle%27%20fill%3D%27%23ffffff%27%20font-family%3D%27sans-serif%27%20font-size%3D%2768%27%3EU1%3C/text%3E%3C/svg%3E",
    "data:image/svg+xml;utf8,%3Csvg%20xmlns%3D%27http%3A//www.w3.org/2000/svg%27%20width%3D%27200%27%20height%3D%27200%27%20viewBox%3D%270%200%20200%20200%27%3E%3Crect%20width%3D%27100%25%27%20height%3D%27100%25%27%20fill%3D%27%230891b2%27/%3E%3Ctext%20x%3D%2750%25%27%20y%3D%2754%25%27%20dominant-baseline%3D%27middle%27%20text-anchor%3D%27middle%27%20fill%3D%27%23ffffff%27%20font-family%3D%27sans-serif%27%20font-size%3D%2768%27%3EU2%3C/text%3E%3C/svg%3E",
    "data:image/svg+xml;utf8,%3Csvg%20xmlns%3D%27http%3A//www.w3.org/2000/svg%27%20width%3D%27200%27%20height%3D%27200%27%20viewBox%3D%270%200%20200%20200%27%3E%3Crect%20width%3D%27100%25%27%20height%3D%27100%25%27%20fill%3D%27%23059669%27/%3E%3Ctext%20x%3D%2750%25%27%20y%3D%2754%25%27%20dominant-baseline%3D%27middle%27%20text-anchor%3D%27middle%27%20fill%3D%27%23ffffff%27%20font-family%3D%27sans-serif%27%20font-size%3D%2768%27%3EU3%3C/text%3E%3C/svg%3E",
    "data:image/svg+xml;utf8,%3Csvg%20xmlns%3D%27http%3A//www.w3.org/2000/svg%27%20width%3D%27200%27%20height%3D%27200%27%20viewBox%3D%270%200%20200%20200%27%3E%3Crect%20width%3D%27100%25%27%20height%3D%27100%25%27%20fill%3D%27%237c3aed%27/%3E%3Ctext%20x%3D%2750%25%27%20y%3D%2754%25%27%20dominant-baseline%3D%27middle%27%20text-anchor%3D%27middle%27%20fill%3D%27%23ffffff%27%20font-family%3D%27sans-serif%27%20font-size%3D%2768%27%3EU4%3C/text%3E%3C/svg%3E",
    "data:image/svg+xml;utf8,%3Csvg%20xmlns%3D%27http%3A//www.w3.org/2000/svg%27%20width%3D%27200%27%20height%3D%27200%27%20viewBox%3D%270%200%20200%20200%27%3E%3Crect%20width%3D%27100%25%27%20height%3D%27100%25%27%20fill%3D%27%23d97706%27/%3E%3Ctext%20x%3D%2750%25%27%20y%3D%2754%25%27%20dominant-baseline%3D%27middle%27%20text-anchor%3D%27middle%27%20fill%3D%27%23ffffff%27%20font-family%3D%27sans-serif%27%20font-size%3D%2768%27%3EU5%3C/text%3E%3C/svg%3E",
    "data:image/svg+xml;utf8,%3Csvg%20xmlns%3D%27http%3A//www.w3.org/2000/svg%27%20width%3D%27200%27%20height%3D%27200%27%20viewBox%3D%270%200%20200%20200%27%3E%3Crect%20width%3D%27100%25%27%20height%3D%27100%25%27%20fill%3D%27%23dc2626%27/%3E%3Ctext%20x%3D%2750%25%27%20y%3D%2754%25%27%20dominant-baseline%3D%27middle%27%20text-anchor%3D%27middle%27%20fill%3D%27%23ffffff%27%20font-family%3D%27sans-serif%27%20font-size%3D%2768%27%3EU6%3C/text%3E%3C/svg%3E",
]
WORKSPACE_ICON_URL = "data:image/svg+xml;utf8,%3Csvg%20xmlns%3D%27http%3A//www.w3.org/2000/svg%27%20width%3D%2764%27%20height%3D%2764%27%20viewBox%3D%270%200%2064%2064%27%3E%3Crect%20width%3D%27100%25%27%20height%3D%27100%25%27%20fill%3D%27%231e3a8a%27/%3E%3Ctext%20x%3D%2750%25%27%20y%3D%2754%25%27%20dominant-baseline%3D%27middle%27%20text-anchor%3D%27middle%27%20fill%3D%27%23ffffff%27%20font-family%3D%27sans-serif%27%20font-size%3D%2721%27%3EWS%3C/text%3E%3C/svg%3E"
ATTACHMENT_IMAGE_URLS = [
    "data:image/svg+xml;utf8,%3Csvg%20xmlns%3D%27http%3A//www.w3.org/2000/svg%27%20width%3D%27400%27%20height%3D%27300%27%20viewBox%3D%270%200%20400%20300%27%3E%3Crect%20width%3D%27100%25%27%20height%3D%27100%25%27%20fill%3D%27%230891b2%27/%3E%3Ctext%20x%3D%2750%25%27%20y%3D%2754%25%27%20dominant-baseline%3D%27middle%27%20text-anchor%3D%27middle%27%20fill%3D%27%23ffffff%27%20font-family%3D%27sans-serif%27%20font-size%3D%27102%27%3EIMG7%3C/text%3E%3C/svg%3E",
    "data:image/svg+xml;utf8,%3Csvg%20xmlns%3D%27http%3A//www.w3.org/2000/svg%27%20width%3D%27400%27%20height%3D%27300%27%20viewBox%3D%270%200%20400%20300%27%3E%3Crect%20width%3D%27100%25%27%20height%3D%27100%25%27%20fill%3D%27%23059669%27/%3E%3Ctext%20x%3D%2750%25%27%20y%3D%2754%25%27%20dominant-baseline%3D%27middle%27%20text-anchor%3D%27middle%27%20fill%3D%27%23ffffff%27%20font-family%3D%27sans-serif%27%20font-size%3D%27102%27%3EIMG8%3C/text%3E%3C/svg%3E",
]


def _hours_ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


def _initial_teamchat_state() -> Dict[str, Any]:
    users = [
        {
            "userId": "user_1",
            "fullName": "John Smith",
            "displayName": "John",
            "email": "john.smith@company.com",
            "avatar": AVATAR_URLS[0],
            "title": "Senior Developer",
            "status": "online",
            "statusMessage": "In a meeting until 3pm",
            "timeZone": "America/New_York",
        },
        {
            "userId": "user_2",
            "fullName": "Sarah Johnson",
            "displayName": "Sarah",
            "email": "sarah.johnson@company.com",
            "avatar": AVATAR_URLS[1],
            "title": "Designer",
            "status": "online",
            "statusMessage": "Working on new designs",
            "timeZone": "America/New_York",
        },
        {
            "userId": "user_3",
            "fullName": "Mike Chen",
            "displayName": "Mike",
            "email": "mike.chen@company.com",
            "avatar": AVATAR_URLS[2],
            "title": "Product Manager",
            "status": "away",
            "statusMessage": "Out for lunch",
            "timeZone": "America/Los_Angeles",
        },
        {
            "userId": "user_4",
            "fullName": "Emily Davis",
            "displayName": "Emily",
            "email": "emily.davis@company.com",
            "avatar": AVATAR_URLS[3],
            "title": "Developer",
            "status": "online",
            "statusMessage": "",
            "timeZone": "America/New_York",
        },
        {
            "userId": "user_5",
            "fullName": "Alex Kim",
            "displayName": "Alex",
            "email": "alex.kim@company.com",
            "avatar": AVATAR_URLS[4],
            "title": "Marketing Manager",
            "status": "busy",
            "statusMessage": "Do not disturb",
            "timeZone": "America/Chicago",
        },
        {
            "userId": "user_6",
            "fullName": "Lisa Anderson",
            "displayName": "Lisa",
            "email": "lisa.anderson@company.com",
            "avatar": AVATAR_URLS[5],
            "title": "HR Manager",
            "status": "online",
            "statusMessage": "",
            "timeZone": "America/New_York",
        },
    ]

    channels = [
        {
            "channelId": "general",
            "name": "general",
            "description": "Company-wide announcements and general discussion",
            "isPrivate": False,
            "isStarred": True,
            "members": [user["userId"] for user in users],
            "createdBy": "user_1",
            "createdAt": "2024-01-01T10:00:00Z",
            "pinnedMessages": [],
        },
        {
            "channelId": "engineering",
            "name": "engineering",
            "description": "Engineering team discussions and updates",
            "isPrivate": False,
            "isStarred": True,
            "members": ["user_1", "user_2", "user_4"],
            "createdBy": "user_1",
            "createdAt": "2024-01-05T10:00:00Z",
            "pinnedMessages": [],
        },
        {
            "channelId": "design",
            "name": "design",
            "description": "Design team collaboration and feedback",
            "isPrivate": False,
            "isStarred": False,
            "members": ["user_1", "user_2", "user_3"],
            "createdBy": "user_2",
            "createdAt": "2024-01-05T10:00:00Z",
            "pinnedMessages": [],
        },
        {
            "channelId": "random",
            "name": "random",
            "description": "Non-work banter and water cooler conversation",
            "isPrivate": False,
            "isStarred": False,
            "members": [user["userId"] for user in users],
            "createdBy": "user_1",
            "createdAt": "2024-01-02T10:00:00Z",
            "pinnedMessages": [],
        },
    ]

    messages: Dict[str, List[Dict[str, Any]]] = {
        "general": [
            {
                "messageId": "msg_1",
                "senderId": "user_3",
                "content": "Good morning team! Hope everyone had a great weekend 🌞",
                "timestamp": _hours_ago(24),
                "threadId": None,
                "reactions": [
                    {"emoji": "👋", "users": ["user_1", "user_2", "user_4"]},
                    {"emoji": "☕", "users": ["user_5"]},
                ],
                "attachments": [],
                "isEdited": False,
            },
            {
                "messageId": "msg_3",
                "senderId": "user_6",
                "content": "Reminder: Team building event this Friday at 4pm! Please RSVP in the thread.",
                "timestamp": _hours_ago(20),
                "threadId": None,
                "reactions": [{"emoji": "🎉", "users": ["user_1", "user_2", "user_4", "user_5"]}],
                "attachments": [],
                "isEdited": False,
            },
            {
                "messageId": "msg_thread_1_1",
                "senderId": "user_1",
                "content": "Count me in! 🙋‍♂️",
                "timestamp": _hours_ago(19),
                "threadId": "thread_1",
                "reactions": [],
                "attachments": [],
                "isEdited": False,
            },
            {
                "messageId": "msg_thread_1_2",
                "senderId": "user_2",
                "content": "I'll be there too!",
                "timestamp": _hours_ago(18),
                "threadId": "thread_1",
                "reactions": [],
                "attachments": [],
                "isEdited": False,
            },
        ],
        "engineering": [
            {
                "messageId": "msg_eng_1",
                "senderId": "user_1",
                "content": "Starting work on the new API endpoints today. @Emily want to pair on this?",
                "timestamp": _hours_ago(4),
                "threadId": None,
                "reactions": [{"emoji": "👍", "users": ["user_4"]}],
                "attachments": [],
                "isEdited": False,
            },
            {
                "messageId": "msg_eng_2",
                "senderId": "user_4",
                "content": "## API Design Notes\n\nHere's what I'm thinking for the endpoints:\n\n- `GET /api/users` - list all users\n- `POST /api/users` - create a new user\n- `PUT /api/users/:id` - update user\n\n> Make sure we follow **REST conventions** and use proper status codes\n\n```python\n@app.get('/api/users')\nasync def list_users():\n    return await db.fetch_all(users)\n```\n\n1. First, define the schemas\n2. Then implement the handlers\n3. Finally, add tests\n\nLet me know if this looks good!",
                "timestamp": _hours_ago(3),
                "threadId": None,
                "reactions": [{"emoji": "🔥", "users": ["user_1"]}],
                "attachments": [],
                "isEdited": False,
            },
            {
                "messageId": "msg_eng_3",
                "senderId": "user_1",
                "content": "Here's the architecture diagram for the new feature",
                "timestamp": _hours_ago(2),
                "threadId": None,
                "reactions": [{"emoji": "🚀", "users": ["user_4", "user_2"]}],
                "attachments": [
                    {
                        "type": "image",
                        "url": ATTACHMENT_IMAGE_URLS[0],
                        "name": "architecture-diagram.png",
                        "size": "245 KB",
                    }
                ],
                "isEdited": False,
            },
        ],
        "design": [
            {
                "messageId": "msg_des_1",
                "senderId": "user_2",
                "content": "New design system components are ready for review!",
                "timestamp": _hours_ago(8),
                "threadId": None,
                "reactions": [{"emoji": "🎨", "users": ["user_1", "user_3"]}],
                "attachments": [
                    {
                        "type": "image",
                        "url": ATTACHMENT_IMAGE_URLS[1],
                        "name": "design-system.png",
                        "size": "512 KB",
                    }
                ],
                "isEdited": False,
            },
            {
                "messageId": "msg_des_4",
                "senderId": "user_2",
                "content": "Absolutely! They're production-ready.",
                "timestamp": _hours_ago(6.5),
                "threadId": None,
                "reactions": [{"emoji": "✅", "users": ["user_1", "user_3"]}],
                "attachments": [],
                "isEdited": False,
            },
        ],
        "random": [
            {
                "messageId": "msg_rand_1",
                "senderId": "user_5",
                "content": "Anyone tried that new coffee shop downtown? ☕",
                "timestamp": _hours_ago(6),
                "threadId": None,
                "reactions": [{"emoji": "☕", "users": ["user_1", "user_5"]}],
                "attachments": [],
                "isEdited": False,
            },
            {
                "messageId": "msg_rand_3",
                "senderId": "user_2",
                "content": "I went there yesterday! Got the vanilla latte. So good!",
                "timestamp": _hours_ago(5),
                "threadId": None,
                "reactions": [{"emoji": "😋", "users": ["user_5", "user_3"]}],
                "attachments": [],
                "isEdited": False,
            },
        ],
        "dm_1": [
            {
                "messageId": "msg_dm_1_1",
                "senderId": "user_1",
                "content": "Hey Sarah, I reviewed the new designs. They look fantastic!",
                "timestamp": _hours_ago(3),
                "threadId": None,
                "reactions": [],
                "attachments": [],
                "isEdited": False,
            },
            {
                "messageId": "msg_dm_1_2",
                "senderId": "user_2",
                "content": "Thanks for the design feedback!",
                "timestamp": _hours_ago(2),
                "threadId": None,
                "reactions": [{"emoji": "❤️", "users": ["user_1"]}],
                "attachments": [],
                "isEdited": False,
            },
        ],
        "dm_2": [
            {
                "messageId": "msg_dm_2_1",
                "senderId": "user_3",
                "content": "Can we discuss the roadmap for next quarter?",
                "timestamp": _hours_ago(13),
                "threadId": None,
                "reactions": [],
                "attachments": [],
                "isEdited": False,
            },
            {
                "messageId": "msg_dm_2_2",
                "senderId": "user_1",
                "content": "Let's schedule that meeting",
                "timestamp": _hours_ago(12),
                "threadId": None,
                "reactions": [],
                "attachments": [],
                "isEdited": False,
            },
        ],
        "dm_3": [
            {
                "messageId": "msg_dm_3_1",
                "senderId": "user_4",
                "content": "Can you review my PR when you get a chance?",
                "timestamp": _hours_ago(4),
                "threadId": None,
                "reactions": [],
                "attachments": [],
                "isEdited": False,
            },
            {
                "messageId": "msg_dm_3_2",
                "senderId": "user_1",
                "content": "Code review looks good!",
                "timestamp": _hours_ago(3),
                "threadId": None,
                "reactions": [{"emoji": "✅", "users": ["user_4"]}],
                "attachments": [],
                "isEdited": False,
            },
        ],
    }

    threads = {
        "thread_1": {
            "threadId": "thread_1",
            "parentMessageId": "msg_3",
            "channelId": "general",
            "dmId": None,
            "replies": ["msg_thread_1_1", "msg_thread_1_2"],
            "followers": ["user_1", "user_2", "user_4", "user_6"],
        }
    }

    dms = [
        {
            "dmId": "dm_1",
            "participants": ["user_1", "user_2"],
            "lastMessage": "Thanks for the design feedback!",
            "lastTime": _hours_ago(2),
            "unreadCount": 0,
        },
        {
            "dmId": "dm_2",
            "participants": ["user_1", "user_3"],
            "lastMessage": "Let's schedule that meeting",
            "lastTime": _hours_ago(12),
            "unreadCount": 0,
        },
        {
            "dmId": "dm_3",
            "participants": ["user_1", "user_4"],
            "lastMessage": "Code review looks good!",
            "lastTime": _hours_ago(3),
            "unreadCount": 0,
        },
    ]

    workspace = {
        "workspaceId": "ws_1",
        "workspaceName": "Acme Corp",
        "icon": WORKSPACE_ICON_URL,
    }

    return {
        "currentUser": users[0],
        "workspace": workspace,
        "users": users,
        "channels": channels,
        "messages": messages,
        "threads": threads,
        "dms": dms,
        "callHistory": [],
        "settings": {
            "theme": "light",
            "notifications": "all",
            "displayDensity": "comfortable",
            "showAvatars": True,
            "use24Hour": False,
        },
        "invitations": [],
        "notifications": [],
    }


class TeamChatService:
    def __init__(self, store: StateStore) -> None:
        self.store = store

    async def get_state(self, user_id: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        state = await self.store.get_state(user_id)
        teamchat_state = copy.deepcopy(state.data.get("teamchat"))
        if teamchat_state is None:
            teamchat_state = _initial_teamchat_state()
            await self.store.patch_state(user_id, {"teamchat": teamchat_state}, note="Initialized TeamChat mock data")
            state = await self.store.get_state(user_id)
        _read_version.set((user_id, state.meta.version))
        return state.model_dump(), teamchat_state

    async def _save(self, user_id: str, teamchat_state: Dict[str, Any], note: Optional[str] = None) -> Dict[str, Any]:
        expected = _read_version.get()
        def update(state):
            if expected != (user_id, state.meta.version):
                raise HTTPException(409, "Workspace changed; refresh and retry")
            state.data["teamchat"] = teamchat_state
            state.note = note
            return True
        updated = await self.store.update_state(user_id, update, create_if_missing=False)
        if updated is None:
            raise HTTPException(404, "Workspace not found")
        return updated.model_dump()

    async def send_message(
        self,
        user_id: str,
        conversation_id: str,
        conversation_type: str,
        content: str,
        attachments: Optional[List[Dict[str, Any]]] = None,
        mentions: Optional[List[str]] = None,
        thread_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        await self.get_state(user_id)
        result = {}
        def update(state):
            teamchat_state = state.data["teamchat"]
            current_user = teamchat_state.get("currentUser")
            if not current_user:
                raise HTTPException(status_code=400, detail="No active user")

            if conversation_type == "channel":
                exists = any(
                    channel.get("channelId") == conversation_id
                    for channel in teamchat_state.get("channels", [])
                )
            else:
                exists = any(
                    dm.get("dmId") == conversation_id for dm in teamchat_state.get("dms", [])
                )
            if not exists:
                raise HTTPException(status_code=404, detail="Conversation not found")

            if current_user["userId"] not in message_history.conversation_members(
                teamchat_state
            ).get(conversation_id, ()):
                raise HTTPException(403, "You are not a member of this conversation")

            if thread_id:
                thread = teamchat_state.get("threads", {}).get(thread_id)
                if not thread:
                    raise HTTPException(status_code=404, detail="Thread not found")
                thread_conversation = thread.get("channelId") or thread.get("dmId")
                if thread_conversation != conversation_id:
                    raise HTTPException(status_code=409, detail="Thread belongs to another conversation")

            known_users = {user.get("userId") for user in teamchat_state.get("users", [])}
            if any(mentioned not in known_users for mentioned in mentions or []):
                raise HTTPException(status_code=404, detail="Mentioned user not found")

            message = {
                "messageId": f"msg_{uuid.uuid4().hex}",
                "senderId": current_user["userId"],
                "content": content,
                "timestamp": timestamp(state.data),
                "threadId": thread_id,
                "reactions": [],
                "attachments": attachments or [],
                "mentions": mentions or [],
                "isEdited": False,
            }

            messages = teamchat_state.setdefault("messages", {})
            conversation_messages = messages.setdefault(conversation_id, [])
            conversation_messages.append(message)

            if thread_id:
                threads = teamchat_state.setdefault("threads", {})
                thread = threads.get(thread_id)
                if thread:
                    thread.setdefault("replies", []).append(message["messageId"])

            if conversation_type == "dm":
                teamchat_state["dms"] = self._update_dm_preview(teamchat_state.get("dms", []), conversation_id, content)

            if mentions:
                teamchat_state["notifications"] = self._append_mentions(
                    teamchat_state.get("notifications", []), mentions, current_user["userId"], conversation_id, conversation_type, message["messageId"]
                )

            record_sent(state, conversation_id, conversation_type, message)
            state.note = "New message"
            result.update(user_id=user_id, teamchat=teamchat_state, message=message)
            return True
        if await self.store.update_state(user_id, update, create_if_missing=False) is None:
            raise HTTPException(404, "Workspace not found")
        return result

    @staticmethod
    def _update_dm_preview(dms: List[Dict[str, Any]], dm_id: str, content: str) -> List[Dict[str, Any]]:
        updated: List[Dict[str, Any]] = []
        for dm in dms:
            if dm["dmId"] == dm_id:
                updated.append(
                    {
                        **dm,
                        "lastMessage": content,
                        "lastTime": datetime.now(timezone.utc).isoformat(),
                        "unreadCount": 0,
                    }
                )
            else:
                updated.append(dm)
        return updated

    @staticmethod
    def _append_mentions(
        notifications: List[Dict[str, Any]],
        mentioned_user_ids: List[str],
        author_id: str,
        conversation_id: str,
        conversation_type: str,
        message_id: str,
    ) -> List[Dict[str, Any]]:
        now = datetime.now(timezone.utc).isoformat()
        for user_id in mentioned_user_ids:
            if user_id == author_id:
                continue
            notifications.append(
                {
                    "notificationId": f"notif_{uuid.uuid4().hex}",
                    "type": "mention",
                    "messageId": message_id,
                    "channelId": conversation_id if conversation_type == "channel" else None,
                    "dmId": conversation_id if conversation_type == "dm" else None,
                    "userId": user_id,
                    "timestamp": now,
                    "read": False,
                }
            )
        return notifications

    async def create_thread(
        self, user_id: str, parent_message_id: str, conversation_id: str, conversation_type: str
    ) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        messages = teamchat_state.get("messages", {}).get(conversation_id)
        if messages is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if not any(message.get("messageId") == parent_message_id for message in messages):
            raise HTTPException(status_code=404, detail="Parent message not found")
        threads = teamchat_state.setdefault("threads", {})
        existing = next((t for t in threads.values() if t.get("parentMessageId") == parent_message_id), None)
        if existing:
            return {"threadId": existing["threadId"], "teamchat": teamchat_state}

        thread_id = f"thread_{uuid.uuid4().hex}"
        current_user = teamchat_state["currentUser"]["userId"]
        threads[thread_id] = {
            "threadId": thread_id,
            "parentMessageId": parent_message_id,
            "channelId": conversation_id if conversation_type == "channel" else None,
            "dmId": conversation_id if conversation_type == "dm" else None,
            "replies": [],
            "followers": [current_user],
        }

        state = await self._save(user_id, teamchat_state, note="Thread created")
        return {"threadId": thread_id, "teamchat": teamchat_state}

    async def toggle_reaction(
        self, user_id: str, conversation_id: str, message_id: str, emoji: str
    ) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        messages = teamchat_state.get("messages", {}).get(conversation_id, [])
        message = next((m for m in messages if m["messageId"] == message_id), None)
        if not message:
            raise HTTPException(status_code=404, detail="Message not found")

        current_user = teamchat_state["currentUser"]["userId"]
        reactions = message.setdefault("reactions", [])
        existing = next((r for r in reactions if r["emoji"] == emoji), None)
        if existing:
            if current_user in existing["users"]:
                existing["users"] = [u for u in existing["users"] if u != current_user]
                if not existing["users"]:
                    reactions[:] = [r for r in reactions if r["emoji"] != emoji]
            else:
                existing["users"].append(current_user)
        else:
            reactions.append({"emoji": emoji, "users": [current_user]})

        state = await self._save(user_id, teamchat_state, note="Reaction updated")
        return {"teamchat": teamchat_state}

    async def edit_message(
        self, user_id: str, conversation_id: str, message_id: str, content: str
    ) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        messages = teamchat_state.get("messages", {}).get(conversation_id, [])
        for entry in messages:
            if entry["messageId"] == message_id:
                if entry["senderId"] != teamchat_state["currentUser"]["userId"]:
                    raise HTTPException(403, "You can only edit your own messages")
                entry["content"] = content
                entry["isEdited"] = True
                entry["editedAt"] = datetime.now(timezone.utc).isoformat()
                break
        else:
            raise HTTPException(status_code=404, detail="Message not found")

        state = await self._save(user_id, teamchat_state, note="Message edited")
        return {"teamchat": teamchat_state}

    async def delete_message(self, user_id: str, conversation_id: str, message_id: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        messages = teamchat_state.get("messages", {}).get(conversation_id, [])
        entry = next((m for m in messages if m['messageId'] == message_id), None)
        if entry and entry['senderId'] != teamchat_state['currentUser']['userId']:
            raise HTTPException(403, 'You can only delete your own messages')
        filtered = [m for m in messages if m["messageId"] != message_id]
        if len(filtered) == len(messages):
            raise HTTPException(status_code=404, detail="Message not found")
        teamchat_state["messages"][conversation_id] = filtered
        state = await self._save(user_id, teamchat_state, note="Message deleted")
        return {"teamchat": teamchat_state}

    async def toggle_pin(self, user_id: str, channel_id: str, message_id: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        channel = next(
            (item for item in teamchat_state.get("channels", []) if item["channelId"] == channel_id),
            None,
        )
        if not channel:
            raise HTTPException(status_code=404, detail="Channel not found")
        if not any(
            message.get("messageId") == message_id
            for message in teamchat_state.get("messages", {}).get(channel_id, [])
        ):
            raise HTTPException(status_code=404, detail="Message not found")
        pins = channel.get("pinnedMessages", [])
        if message_id in pins:
            channel["pinnedMessages"] = [mid for mid in pins if mid != message_id]
        else:
            channel["pinnedMessages"] = pins + [message_id]
        state = await self._save(user_id, teamchat_state, note="Pin updated")
        return {"teamchat": teamchat_state}

    async def toggle_star(self, user_id: str, channel_id: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        channel = next(
            (item for item in teamchat_state.get("channels", []) if item["channelId"] == channel_id),
            None,
        )
        if not channel:
            raise HTTPException(status_code=404, detail="Channel not found")
        channel["isStarred"] = not channel.get("isStarred", False)
        state = await self._save(user_id, teamchat_state, note="Channel star toggled")
        return {"teamchat": teamchat_state}

    async def update_channel_description(self, user_id: str, channel_id: str, description: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        channel = next(
            (item for item in teamchat_state.get("channels", []) if item["channelId"] == channel_id),
            None,
        )
        if not channel:
            raise HTTPException(status_code=404, detail="Channel not found")
        channel["description"] = description
        state = await self._save(user_id, teamchat_state, note="Channel description updated")
        return {"teamchat": teamchat_state}

    async def create_channel(
        self, user_id: str, name: str, description: Optional[str], is_private: bool
    ) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        channel_id = f"channel_{uuid.uuid4().hex}"
        creator = teamchat_state["currentUser"]["userId"]
        new_channel = {
            "channelId": channel_id,
            "name": name,
            "description": description or "",
            "isPrivate": is_private,
            "isStarred": False,
            "members": [creator],
            "pinnedMessages": [],
            "createdAt": datetime.now(timezone.utc).isoformat(),
            "createdBy": creator,
        }
        teamchat_state.setdefault("channels", []).append(new_channel)
        teamchat_state.setdefault("messages", {})[channel_id] = []
        state = await self._save(user_id, teamchat_state, note="Channel created")
        return {"teamchat": teamchat_state, "channel": new_channel}

    async def invite_channel_member(
        self, user_id: str, channel_id: str, member_id: str
    ) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        channel = next((ch for ch in teamchat_state.get("channels", []) if ch["channelId"] == channel_id), None)
        if not channel:
            raise HTTPException(status_code=404, detail="Channel not found")
        if not any(user["userId"] == member_id for user in teamchat_state.get("users", [])):
            raise HTTPException(status_code=404, detail="User not found")
        members = channel.setdefault("members", [])
        if member_id not in members:
            members.append(member_id)
        state = await self._save(user_id, teamchat_state, note="Channel member invited")
        return {"teamchat": teamchat_state, "channel": channel}

    async def remove_channel_member(
        self, user_id: str, channel_id: str, member_id: str
    ) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        channel = next((ch for ch in teamchat_state.get("channels", []) if ch["channelId"] == channel_id), None)
        if not channel:
            raise HTTPException(status_code=404, detail="Channel not found")
        if not any(user["userId"] == member_id for user in teamchat_state.get("users", [])):
            raise HTTPException(status_code=404, detail="User not found")
        members = channel.setdefault("members", [])
        if member_id in members:
            channel["members"] = [uid for uid in members if uid != member_id]
            state = await self._save(user_id, teamchat_state, note="Channel member removed")
            return {"teamchat": teamchat_state, "channel": channel}
        return {"teamchat": teamchat_state, "channel": channel}

    async def create_dm(self, user_id: str, participant_id: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        current_user = teamchat_state.get("currentUser")
        if not current_user:
            raise HTTPException(status_code=400, detail="No active user")
        if participant_id == current_user["userId"]:
            raise HTTPException(status_code=400, detail="Cannot create DM with yourself")
        if not any(user["userId"] == participant_id for user in teamchat_state.get("users", [])):
            raise HTTPException(status_code=404, detail="User not found")

        participants = {current_user["userId"], participant_id}
        existing = next(
            (dm for dm in teamchat_state.get("dms", []) if set(dm.get("participants", [])) == participants),
            None,
        )
        if existing:
            messages = teamchat_state.setdefault("messages", {})
            if existing["dmId"] not in messages:
                messages[existing["dmId"]] = []
                state = await self._save(user_id, teamchat_state, note="DM hydrated")
                return {"teamchat": teamchat_state, "dm": existing}
            return {"teamchat": teamchat_state, "dm": existing}

        dm_id = f"dm_{uuid.uuid4().hex}"
        new_dm = {
            "dmId": dm_id,
            "participants": [current_user["userId"], participant_id],
            "lastMessage": "",
            "lastTime": datetime.now(timezone.utc).isoformat(),
            "unreadCount": 0,
        }
        teamchat_state.setdefault("dms", []).append(new_dm)
        teamchat_state.setdefault("messages", {})[dm_id] = []
        state = await self._save(user_id, teamchat_state, note="DM created")
        return {"teamchat": teamchat_state, "dm": new_dm}

    async def join_channel(self, user_id: str, channel_id: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        channel = next(
            (item for item in teamchat_state.get("channels", []) if item["channelId"] == channel_id),
            None,
        )
        if not channel:
            raise HTTPException(status_code=404, detail="Channel not found")
        actor = teamchat_state["currentUser"]["userId"]
        if actor not in channel.setdefault("members", []):
            channel["members"].append(actor)
        state = await self._save(user_id, teamchat_state, note="Joined channel")
        return {"teamchat": teamchat_state}

    async def leave_channel(self, user_id: str, channel_id: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        channel = next(
            (item for item in teamchat_state.get("channels", []) if item["channelId"] == channel_id),
            None,
        )
        if not channel:
            raise HTTPException(status_code=404, detail="Channel not found")
        actor = teamchat_state["currentUser"]["userId"]
        channel["members"] = [uid for uid in channel.get("members", []) if uid != actor]
        state = await self._save(user_id, teamchat_state, note="Left channel")
        return {"teamchat": teamchat_state}

    async def toggle_thread_follow(self, user_id: str, thread_id: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        thread = teamchat_state.get("threads", {}).get(thread_id)
        if not thread:
            raise HTTPException(status_code=404, detail="Thread not found")
        followers = thread.get("followers", [])
        if user_id in followers:
            thread["followers"] = [uid for uid in followers if uid != user_id]
        else:
            thread["followers"] = followers + [user_id]
        state = await self._save(user_id, teamchat_state, note="Thread follow toggled")
        return {"teamchat": teamchat_state}

    async def update_profile(self, user_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        users = teamchat_state.get("users", [])
        current = teamchat_state.get("currentUser", {})
        updates = {k: v for k, v in updates.items() if k != "userId"}
        new_current = {**current, **updates}
        teamchat_state["currentUser"] = new_current
        teamchat_state["users"] = [new_current if u["userId"] == user_id else u for u in users]
        state = await self._save(user_id, teamchat_state, note="Profile updated")
        return {"teamchat": teamchat_state}

    async def start_call(self, user_id: str, dm_id: str, call_type: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        dm = next((d for d in teamchat_state.get("dms", []) if d["dmId"] == dm_id), None)
        if not dm:
            raise HTTPException(status_code=404, detail="DM not found")
        call_id = f"call_{uuid.uuid4().hex}"
        call = {
            "callId": call_id,
            "type": call_type,
            "participants": dm["participants"],
            "dmId": dm_id,
            "startTime": datetime.now(timezone.utc).isoformat(),
            "duration": 0,
            "status": "calling",
        }
        teamchat_state.setdefault("callHistory", []).append(call)
        state = await self._save(user_id, teamchat_state, note="Call started")
        return {"teamchat": teamchat_state, "callId": call_id}

    async def end_call(self, user_id: str, call_id: str, duration: Optional[int]) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        calls = teamchat_state.get("callHistory", [])
        call = next((item for item in calls if item["callId"] == call_id), None)
        if not call:
            raise HTTPException(status_code=404, detail="Call not found")
        if call.get("status") != "calling":
            raise HTTPException(status_code=409, detail="Call has already ended")
        call["duration"] = duration if duration is not None else call.get("duration", 0)
        call["status"] = "completed"
        call["endTime"] = datetime.now(timezone.utc).isoformat()
        state = await self._save(user_id, teamchat_state, note="Call ended")
        return {"teamchat": teamchat_state}

    async def update_settings(self, user_id: str, settings: Dict[str, Any]) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        teamchat_state["settings"] = {**teamchat_state.get("settings", {}), **settings}
        state = await self._save(user_id, teamchat_state, note="Settings updated")
        return {"teamchat": teamchat_state}

    async def send_invitation(self, user_id: str, email: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        invitation = {
            "invitationId": f"inv_{uuid.uuid4().hex}",
            "email": email,
            "sentBy": user_id,
            "sentAt": datetime.now(timezone.utc).isoformat(),
            "status": "pending",
        }
        teamchat_state.setdefault("invitations", []).append(invitation)
        state = await self._save(user_id, teamchat_state, note="Invitation sent")
        return {"teamchat": teamchat_state}

    async def mark_notification_read(self, user_id: str, notification_id: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        notifications = teamchat_state.get("notifications", [])
        notification = next(
            (item for item in notifications if item["notificationId"] == notification_id), None
        )
        if not notification:
            raise HTTPException(status_code=404, detail="Notification not found")
        notification["read"] = True
        teamchat_state["notifications"] = notifications
        state = await self._save(user_id, teamchat_state, note="Notification read")
        return {"teamchat": teamchat_state}

    async def clear_notifications(self, user_id: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        teamchat_state["notifications"] = []
        state = await self._save(user_id, teamchat_state, note="Notifications cleared")
        return {"teamchat": teamchat_state}

    async def mark_dm_read(self, user_id: str, dm_id: str) -> Dict[str, Any]:
        _, teamchat_state = await self.get_state(user_id)
        dm = next((item for item in teamchat_state.get("dms", []) if item["dmId"] == dm_id), None)
        if not dm:
            raise HTTPException(status_code=404, detail="DM not found")
        dm["unreadCount"] = 0
        state = await self._save(user_id, teamchat_state, note="DM marked as read")
        return {"teamchat": teamchat_state}

    async def list_channels(self, user_id: str) -> List[Dict[str, Any]]:
        _, teamchat_state = await self.get_state(user_id)
        return teamchat_state.get("channels", [])

    async def list_dms(self, user_id: str) -> List[Dict[str, Any]]:
        _, teamchat_state = await self.get_state(user_id)
        return teamchat_state.get("dms", [])

    async def conversation_history(self, user_id: str, conversation_id: str) -> List[Dict[str, Any]]:
        _, teamchat_state = await self.get_state(user_id)
        return teamchat_state.get("messages", {}).get(conversation_id, [])

    async def get_thread(self, user_id: str, thread_id: str) -> Dict[str, Any]:
        state, teamchat_state = await self.get_state(user_id)
        thread = teamchat_state.get("threads", {}).get(thread_id)
        if not thread:
            raise HTTPException(status_code=404, detail="Thread not found")
        messages = teamchat_state.get("messages", {})
        parent_conversation = thread.get("channelId") or thread.get("dmId")
        parent_message = None
        if parent_conversation:
            for msg in messages.get(parent_conversation, []):
                if msg["messageId"] == thread["parentMessageId"]:
                    parent_message = msg
                    break
        replies = []
        if parent_conversation:
            id_set = set(thread.get("replies", []))
            replies = [msg for msg in messages.get(parent_conversation, []) if msg["messageId"] in id_set]
        return {"thread": thread, "parent": parent_message, "replies": replies, "teamchat": teamchat_state}
