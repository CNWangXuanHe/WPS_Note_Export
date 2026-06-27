from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class User:
    wps_sid: str
    kso_sid: str
    uid: str
    nickname: str = ''
    avatar_url: str = ''

    def to_cookie_string(self) -> str:
        parts = []
        if self.wps_sid:
            parts.append(f"wps_sid={self.wps_sid}")
        if self.kso_sid:
            parts.append(f"kso_sid={self.kso_sid}")
        if self.uid:
            parts.append(f"uid={self.uid}")
        return '; '.join(parts)


@dataclass
class Note:
    note_id: str
    title: str
    content: str
    group_id: str
    group_name: str
    content_version: int
    created_time: Optional[datetime] = None
    has_images: bool = False
    content_with_local_images: str = ''


@dataclass
class CalendarNote:
    note_id: str
    title: str
    summary: str
    content: str
    remind_time: Optional[datetime] = None
    raw_data: Dict[str, Any] = field(default_factory=dict)
    content_with_local_images: str = ''


@dataclass
class FilterOptions:
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    group_ids: List[str] = field(default_factory=list)
    only_with_images: bool = False
