"""The storage-provider interface. Tools and service logic depend only on this."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Callable, List, Optional, Sequence

from ..models import RemoteItem, RemoteState, ShareResult

ProgressCallback = Callable[[int, int], None]


class StorageProvider(ABC):
    name: str = "base"

    @abstractmethod
    def create_container(self, title: str) -> RemoteItem:
        """Create the top-level folder that holds one transfer."""

    @abstractmethod
    def create_folder(self, name: str, parent_id: str) -> RemoteItem:
        """Create a sub-folder inside an existing remote folder."""

    @abstractmethod
    def upload_file(
        self,
        local_path: Path,
        parent_id: str,
        name: Optional[str] = None,
        progress: Optional[ProgressCallback] = None,
    ) -> RemoteItem:
        """Upload one file, keeping its original name unless name is given."""

    @abstractmethod
    def share(
        self,
        container_id: str,
        recipients: Sequence[str],
        subject: str,
        message: str,
    ) -> List[ShareResult]:
        """Grant each recipient access and notify them."""

    @abstractmethod
    def describe(self, container_id: str) -> RemoteState:
        """Return the live remote state."""