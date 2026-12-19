"""Walk a local folder and describe what should be uploaded, preserving structure."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple


@dataclass(frozen=True)
class ScanEntry:
    local_path: Path
    rel_parts: Tuple[str, ...]
    is_dir: bool
    size: int = 0


def _hidden(name: str) -> bool:
    return name.startswith(".")


def scan_folder(root: Path, include_hidden: bool = False) -> Tuple[List[ScanEntry], List[str]]:
    """Return (entries, skipped).

    Entries are ordered parents-before-children so folders can be created in order.
    Symbolic links are never followed.
    Hidden files/folders are skipped unless include_hidden is True.
    """
    entries: List[ScanEntry] = [ScanEntry(root, (root.name,), True)]
    skipped: List[str] = []

    for current, dirnames, filenames in os.walk(root, followlinks=False):
        current_path = Path(current)
        rel = current_path.relative_to(root).parts
        base = (root.name,) + rel

        keep_dirs = []
        for d in sorted(dirnames):
            p = current_path / d
            if p.is_symlink():
                skipped.append(f"{p} (symbolic link)")
            elif not include_hidden and _hidden(d):
                skipped.append(f"{p} (hidden folder)")
            else:
                keep_dirs.append(d)
                entries.append(ScanEntry(p, base + (d,), True))
        dirnames[:] = keep_dirs

        for f in sorted(filenames):
            p = current_path / f
            if p.is_symlink():
                skipped.append(f"{p} (symbolic link)")
            elif not include_hidden and _hidden(f):
                skipped.append(f"{p} (hidden file)")
            elif not p.is_file():
                skipped.append(f"{p} (not a regular file)")
            else:
                try:
                    size = p.stat().st_size
                except OSError as exc:
                    skipped.append(f"{p} ({exc.strerror or 'unreadable'})")
                    continue
                entries.append(ScanEntry(p, base + (f,), False, size))

    return entries, skipped