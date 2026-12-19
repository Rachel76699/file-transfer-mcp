"""In-memory StorageProvider used by the tests (no network, no Google libraries)."""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set

from file_transfer_mcp.config import Settings
from file_transfer_mcp.errors import ProviderError
from file_transfer_mcp.models import RemoteItem, RemoteState, ShareResult
from file_transfer_mcp.providers.base import StorageProvider


def make_settings(tmp: Path, **overrides) -> Settings:
    base = dict(
        provider="fake",
        credentials_path=tmp / "cfg" / "credentials.json",
        token_path=tmp / "cfg" / "token.json",
        state_path=tmp / "cfg" / "transfers.json",
        allowed_roots=(tmp / "data",),
        max_recipients=5,
        max_file_size_bytes=None,
        chunk_size_bytes=1024 * 1024,
        request_timeout_seconds=60,
        account_hint=None,
    )

    base.update(overrides)
    return Settings(**base)


class FakeProvider(StorageProvider):
    name = "fake"

    def __init__(self):
        self._ids = itertools.count(1)
        self.items: Dict[str, dict] = {}
        self.shares: Dict[str, List[str]] = {}
        self.share_calls: List[dict] = []

        self.fail_upload_names: Set[str] = set()
        self.fail_folder_names: Set[str] = set()
        self.fail_share_emails: Set[str] = set()

        self.fail_all_uploads = False
        self.describe_error: Optional[str] = None

    def _new(
        self,
        name: str,
        parent: Optional[str],
        is_dir: bool,
        size: int = 0,
    ) -> RemoteItem:

        item_id = f"id{next(self._ids)}"

        self.items[item_id] = {
            "name": name,
            "parent": parent,
            "is_dir": is_dir,
            "size": size,
        }

        return RemoteItem(
            id=item_id,
            name=name,
            link=f"https://fake/{item_id}",
        )

    def tree(
        self,
        root_id: str,
        prefix: str = "",
    ) -> List[str]:
        """Return all descendant paths below root_id."""
        out = []

        for item_id, item in self.items.items():
            if item["parent"] == root_id:
                path = f"{prefix}{item['name']}"

                out.append(
                    path + ("/" if item["is_dir"] else "")
                )

                if item["is_dir"]:
                    out.extend(
                        self.tree(item_id, path + "/")
                    )

        return sorted(out)

    # Provider interface

    def create_container(self, title: str) -> RemoteItem:
        return self._new(title, None, True)

    def create_folder(
        self,
        name: str,
        parent_id: str,
    ) -> RemoteItem:

        if name in self.fail_folder_names:
            raise ProviderError("cannot create folder")

        return self._new(name, parent_id, True)

    def upload_file(
        self,
        local_path,
        parent_id,
        name=None,
        progress=None,
    ) -> RemoteItem:

        path = Path(local_path)

        if (
            self.fail_all_uploads
            or path.name in self.fail_upload_names
        ):
            raise ProviderError(
                f"simulated failure for {path.name}"
            )

        size = path.stat().st_size

        if progress:
            progress(size, size)

        return self._new(
            name or path.name,
            parent_id,
            False,
            size,
        )

    def share(
        self,
        container_id: str,
        recipients: Sequence[str],
        subject: str,
        message: str,
    ):

        self.share_calls.append({
            "container": container_id,
            "recipients": list(recipients),
            "subject": subject,
            "message": message,
        })

        results = []

        for email in recipients:
            if email in self.fail_share_emails:
                results.append(
                    ShareResult(
                        email,
                        False,
                        "simulated share failure",
                    )
                )
            else:
                self.shares.setdefault(
                    container_id,
                    [],
                ).append(email)

                results.append(
                    ShareResult(email, True)
                )

        return results

    def describe(self, container_id: str) -> RemoteState:
        if self.describe_error:
            raise ProviderError(self.describe_error)

        if container_id not in self.items:
            return RemoteState(exists=False)

        return RemoteState(
            exists=True,
            link=f"https://fake/{container_id}",
            shared_with=sorted(
                self.shares.get(container_id, [])
            ),
        )