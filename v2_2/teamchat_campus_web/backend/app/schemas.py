from typing import Any, Dict, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from .models import StateMeta, UserState


class StateRequest(BaseModel):
    data: Dict[str, Any] = Field(default_factory=dict)
    note: Optional[str] = None
    meta: Optional[StateMeta] = None


class StatePatchRequest(BaseModel):
    data: Dict[str, Any] = Field(default_factory=dict)
    note: Optional[str] = None


class StateResponse(BaseModel):
    user_id: str
    state: UserState


class InfoResponse(BaseModel):
    app_name: str
    python_version: str
    env: Dict[str, str]
    request: Dict[str, Any]


class TeamChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TeamChatAttachment(TeamChatRequest):
    id: str
    name: str
    size: str
    url: str
    type: str
    mimeType: str
    filename: str


class TeamChatMessageRequest(TeamChatRequest):
    conversation_id: str = Field(min_length=1)
    conversation_type: Literal["channel", "dm"]
    content: str = Field(min_length=1, max_length=10000)
    attachments: Optional[list[TeamChatAttachment]] = None
    mentions: Optional[list[str]] = None
    thread_id: Optional[str] = None


class TeamChatThreadRequest(TeamChatRequest):
    parent_message_id: str
    conversation_id: str
    conversation_type: Literal["channel", "dm"]


class TeamChatReactionRequest(TeamChatRequest):
    conversation_id: str
    message_id: str
    emoji: str


class TeamChatEditRequest(TeamChatRequest):
    conversation_id: str
    content: str


class TeamChatDeleteRequest(TeamChatRequest):
    conversation_id: str


class TeamChatPinRequest(TeamChatRequest):
    channel_id: str
    message_id: str


class TeamChatChannelDescriptionRequest(TeamChatRequest):
    channel_id: str
    description: str


class TeamChatChannelCreateRequest(TeamChatRequest):
    name: str
    description: Optional[str] = None
    is_private: bool = False


class TeamChatChannelMemberInviteRequest(TeamChatRequest):
    channel_id: str
    user_id: str


class TeamChatChannelMemberRemoveRequest(TeamChatRequest):
    channel_id: str
    user_id: str


class TeamChatDmCreateRequest(TeamChatRequest):
    participant_id: str


class TeamChatCallStartRequest(TeamChatRequest):
    dm_id: str
    type: Literal["audio", "video"]


class TeamChatCallEndRequest(TeamChatRequest):
    call_id: str
    duration: Optional[int] = Field(default=None, ge=0)


class TeamChatProfileValues(TeamChatRequest):
    fullName: Optional[str] = None
    displayName: Optional[str] = None
    title: Optional[str] = None
    statusMessage: Optional[str] = None
    email: Optional[str] = None
    timeZone: Optional[str] = None


class TeamChatProfileUpdateRequest(TeamChatRequest):
    updates: TeamChatProfileValues


class TeamChatSettingsValues(TeamChatRequest):
    theme: Optional[str] = None
    notifications: Optional[str] = None
    displayDensity: Optional[str] = None
    showAvatars: Optional[bool] = None
    use24Hour: Optional[bool] = None


class TeamChatSettingsRequest(TeamChatRequest):
    settings: TeamChatSettingsValues


class TeamChatInviteRequest(TeamChatRequest):
    email: str


class TeamChatNotificationRequest(TeamChatRequest):
    notification_id: str


class TeamChatMarkDmReadRequest(TeamChatRequest):
    dm_id: str
