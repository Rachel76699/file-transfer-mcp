"""Input validation: e-mail addresses, message text, and local paths."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, List, Sequence

from .errors import NotFoundError, ValidationError

_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

MAX_SUBJECT = 200
MAX_MESSAGE = 2000
MAX_TITLE = 120


def validate_emails(recipients: Sequence[str], max_recipients: int) -> List[str]:
    """Return normalized, de-duplicated, order-preserving addresses."""
    if isinstance(recipients, str):
        raise ValidationError(
            "recipients must be a list of e-mail addresses, not a single string"
        )
    if not recipients:
        raise ValidationError("At least one recipient e-mail address is required")

    seen, result, invalid = set(), [], []
    for raw in recipients:
        email = (raw or "").strip().lower()
        if not email or len(email) > 254 or not _EMAIL_RE.match(email):
            invalid.append(raw)
            continue
        if email not in seen:
            seen.add(email)
            result.append(email)

    if invalid:
        raise ValidationError(f"Invalid e-mail address(es): {invalid}")
    if len(result) > max_recipients:
        raise ValidationError(
            f"Too many recipients ({len(result)}); the limit is {max_recipients}"
        )
    return result


def clean_text(
    value: str | None,
    field: str,
    max_len: int,
    single_line: bool = False,
) -> str:
    """Strip control characters and enforce length. Returns '' for None."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValidationError(f"{field} must be text")

    value = _CONTROL_RE.sub("", value).strip()
    if single_line and ("\n" in value or "\r" in value):
        raise ValidationError(f"{field} must be a single line")
    if len(value) > max_len:
        raise ValidationError(
            f"{field} is too long ({len(value)} characters; max {max_len})"
        )
    return value


def validate_local_path(
    raw: str,
    allowed_roots: Iterable[Path],
    sensitive: Iterable[Path] = (),
    *,
    want: str,
) -> Path:
    """Resolve a local path and make sure it is safe to read.

    The path must exist, be of the requested kind, live inside an allowed root,
    and must not be one of the server's own secret files.
    """
    if not isinstance(raw, str) or not raw.strip():
        raise ValidationError("A non-empty path is required")
    if "\x00" in raw:
        raise ValidationError("Path contains an invalid character")

    path = Path(raw.strip()).expanduser()
    if not path.is_absolute():
        raise ValidationError(f"Please provide an absolute path (got {raw!r})")

    # Reject symlinks in the supplied path, even if they point inside an allowed root.
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise ValidationError(f"Symbolic links are not allowed: {path}")

    resolved = path.resolve()

    if not resolved.exists():
        raise NotFoundError(f"Path does not exist: {resolved}")
    if want == "file" and not resolved.is_file():
        raise ValidationError(f"Not a regular file: {resolved}")
    if want == "dir" and not resolved.is_dir():
        raise ValidationError(f"Not a folder: {resolved}")

    roots = [r.resolve() for r in allowed_roots]
    if not any(resolved == r or resolved.is_relative_to(r) for r in roots):
        raise ValidationError(
            f"Path is outside the allowed locations "
            f"({', '.join(map(str, roots))}): {resolved}"
        )

    blocked = {p.resolve() for p in sensitive}
    if resolved in blocked or any(
        b.is_relative_to(resolved) for b in blocked if want == "dir"
    ):
        raise ValidationError(
            f"Refusing to upload a path that contains server secrets: {resolved}"
        )

    return resolved