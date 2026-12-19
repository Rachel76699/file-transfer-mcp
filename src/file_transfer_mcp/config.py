"""Configuration, read from environment variables (optionally loaded from a .env file)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional, Tuple

APP_HOME = Path.home() / ".file_transfer_mcp"


@dataclass(frozen=True)
class Settings:
    provider: str
    credentials_path: Path
    token_path: Path
    state_path: Path
    allowed_roots: Tuple[Path, ...]
    max_recipients: int
    max_file_size_bytes: Optional[int]
    chunk_size_bytes: int
    request_timeout_seconds: int
    account_hint: Optional[str]

    @property
    def sensitive_paths(self) -> Tuple[Path, ...]:
        """Files that must never be uploaded (they contain secrets)."""
        return (
            self.credentials_path.resolve(),
            self.token_path.resolve(),
            self.state_path.resolve(),
        )


def _int(env: Mapping[str, str], key: str, default: int) -> int:
    raw = env.get(key, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"Environment variable {key} must be an integer, got {raw!r}") from exc
    if value <= 0:
        raise ValueError(f"Environment variable {key} must be positive")
    return value


def load_settings(env: Optional[Mapping[str, str]] = None) -> Settings:
    env = os.environ if env is None else env

    roots_raw = env.get("ALLOWED_ROOTS", "").strip()
    if roots_raw:
        roots = tuple(
            Path(p).expanduser().resolve() for p in roots_raw.split(os.pathsep) if p.strip()
        )
    else:
        roots = (Path.home().resolve(),)

    max_gb = env.get("MAX_FILE_SIZE_GB", "").strip()
    max_bytes = int(float(max_gb) * 1024**3) if max_gb else None

    return Settings(
        provider=env.get("TRANSFER_PROVIDER", "google_drive").strip().lower(),
        credentials_path=Path(
            env.get("GOOGLE_CREDENTIALS_PATH", str(APP_HOME / "credentials.json"))
        ).expanduser(),
        token_path=Path(env.get("GOOGLE_TOKEN_PATH", str(APP_HOME / "token.json"))).expanduser(),
        state_path=Path(env.get("STATE_PATH", str(APP_HOME / "transfers.json"))).expanduser(),
        allowed_roots=roots,
        max_recipients=_int(env, "MAX_RECIPIENTS", 50),
        max_file_size_bytes=max_bytes,
        chunk_size_bytes=_int(env, "UPLOAD_CHUNK_MB", 8) * 1024 * 1024,
        request_timeout_seconds=_int(env, "REQUEST_TIMEOUT_SECONDS", 60),
        account_hint=env.get("GOOGLE_ACCOUNT_HINT", "").strip() or None,
    )