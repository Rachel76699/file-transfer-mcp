"""Data models. Plain dataclasses that serialize to/from JSON."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def human_size(num: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num < 1024 or unit == "TB":
            return f"{num:.0f} {unit}" if unit == "B" else f"{num:.1f} {unit}"
        num /= 1024
    return f"{num} B"


@dataclass
class RemoteItem:
    id: str
    name: str
    link: Optional[str] = None


@dataclass
class ShareResult:
    recipient: str
    ok: bool
    error: Optional[str] = None


@dataclass
class RemoteState:
    exists: bool
    link: Optional[str] = None
    shared_with: List[str] = field(default_factory=list)
    trashed: bool = False


@dataclass
class FileRecord:
    local_path: str
    remote_path: str
    size: int
    status: str = "pending"
    remote_id: Optional[str] = None
    error: Optional[str] = None


@dataclass
class Transfer:
    id: str
    title: str
    provider: str
    container_id: str
    link: Optional[str]
    created_at: str = field(default_factory=now_iso)
    state: str = "uploading"
    files: List[FileRecord] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)
    recipients_sent: List[str] = field(default_factory=list)
    recipients_failed: Dict[str, str] = field(default_factory=dict)
    sent_at: Optional[str] = None
    pending: Optional[Dict[str, Any]] = None

    def uploaded_files(self) -> List[FileRecord]:
        return [f for f in self.files if f.status == "uploaded"]

    def failed_files(self) -> List[FileRecord]:
        return [f for f in self.files if f.status == "failed"]

    def total_uploaded_bytes(self) -> int:
        return sum(f.size for f in self.uploaded_files())

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Transfer":
        data = dict(data)
        data["files"] = [FileRecord(**f) for f in data.get("files", [])]
        return cls(**data)