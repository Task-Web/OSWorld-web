from datetime import datetime, timezone
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field

from .youtube_seed import get_default_youtube_state


class StateMeta(BaseModel):
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    version: int = 1
    type: str = "unrestricted"
    task_mode: Optional[str] = None


class UserState(BaseModel):
    meta: StateMeta = Field(default_factory=StateMeta)
    data: Dict[str, Any] = Field(default_factory=get_default_youtube_state)
    note: Optional[str] = None

    def touch(self) -> None:
        self.meta.updated_at = datetime.now(timezone.utc)
        self.meta.version += 1
