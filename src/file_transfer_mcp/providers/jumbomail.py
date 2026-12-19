"""JUMBOmail provider (intentionally NOT functional).

Research found no public, documented JUMBOmail API for uploading or sending transfers.
The Terms of Service prohibit automated access without express written permission.

We do not invent an API, scrape the website, or bypass its restrictions.
"""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence

from ..errors import ProviderNotAvailable
from ..models import RemoteItem, RemoteState, ShareResult
from .base import ProgressCallback, StorageProvider

_REASON = (
    "The JUMBOmail provider is not available: JUMBOmail has no public documented API, and its "
    "Terms of Service forbid automated access without written permission. Use "
    "TRANSFER_PROVIDER=google_drive, or ask support@jumbomail.me for official API access."
)


class JumbomailProvider(StorageProvider):
    name = "jumbomail"

    def create_container(self, title: str) -> RemoteItem:
        raise ProviderNotAvailable(_REASON)

    def create_folder(self, name: str, parent_id: str) -> RemoteItem:
        raise ProviderNotAvailable(_REASON)

    def upload_file(
        self,
        local_path: Path,
        parent_id: str,
        name: Optional[str] = None,
        progress: Optional[ProgressCallback] = None,
    ) -> RemoteItem:
        raise ProviderNotAvailable(_REASON)

    def share(
        self,
        container_id: str,
        recipients: Sequence[str],
        subject: str,
        message: str,
    ) -> List[ShareResult]:
        raise ProviderNotAvailable(_REASON)

    def describe(self, container_id: str) -> RemoteState:
        raise ProviderNotAvailable(_REASON)