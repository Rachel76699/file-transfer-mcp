"""Tiny JSON persistence so transfer status survives server restarts."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Dict, Optional

from .models import Transfer


class TransferStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self._path = Path(path) if path else None
        self._lock = threading.RLock()
        self._items: Dict[str, Transfer] = {}
        self._load()

    def _load(self) -> None:
        if not self._path or not self._path.exists():
            return

        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            self._items = {
                key: Transfer.from_dict(value)
                for key, value in raw.items()
            }
        except (OSError, ValueError, TypeError, KeyError):
            # A corrupt state file must not stop the server; keep a backup.
            try:
                self._path.replace(self._path.with_suffix(".corrupt"))
            except OSError:
                pass
            self._items = {}

    def _flush(self) -> None:
        if not self._path:
            return

        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(
                {key: value.to_dict() for key, value in self._items.items()},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass

        tmp.replace(self._path)

    def get(self, transfer_id: str) -> Optional[Transfer]:
        with self._lock:
            return self._items.get(transfer_id)

    def save(self, transfer: Transfer) -> None:
        with self._lock:
            self._items[transfer.id] = transfer
            self._flush()