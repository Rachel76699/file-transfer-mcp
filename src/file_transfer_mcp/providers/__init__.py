"""Provider factory."""

from __future__ import annotations

from ..config import Settings
from ..errors import ValidationError
from .base import StorageProvider


def get_provider(settings: Settings) -> StorageProvider:
    if settings.provider == "google_drive":
        from .google_drive import GoogleDriveProvider

        return GoogleDriveProvider(settings)

    if settings.provider == "jumbomail":
        from .jumbomail import JumbomailProvider

        return JumbomailProvider()

    raise ValidationError(
        f"Unknown TRANSFER_PROVIDER {settings.provider!r} "
        "(use 'google_drive' or 'jumbomail')"
    )