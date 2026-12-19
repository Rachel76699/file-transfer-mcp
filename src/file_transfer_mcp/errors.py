"""Typed, machine-readable errors returned safely to MCP clients."""


class ErrorCode:
    INVALID_INPUT = "INVALID_INPUT"
    NOT_FOUND = "NOT_FOUND"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    TIMEOUT = "TIMEOUT"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class TransferError(Exception):
    """Base class for expected, user-presentable errors."""

    code = ErrorCode.PROVIDER_ERROR
    default_hint = "Check the request and service status, then retry. If the problem continues, inspect the server log."

    def __init__(self, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint or self.default_hint


class ValidationError(TransferError):
    """The input provided to a tool is invalid."""
    code = ErrorCode.INVALID_INPUT
    default_hint = "Correct the indicated input and call the tool again."


class NotFoundError(TransferError):
    """A transfer (or local path) does not exist."""
    code = ErrorCode.NOT_FOUND
    default_hint = "Check the path or transfer_id, and verify that the resource still exists."


class ProviderError(TransferError):
    """The storage provider (e.g. Google Drive) reported a failure."""
    code = ErrorCode.PROVIDER_ERROR
    default_hint = "Check Google Drive connectivity, permissions, and available storage, then retry."


class ProviderTimeout(ProviderError):
    """An external provider did not respond before the configured timeout."""
    code = ErrorCode.TIMEOUT
    default_hint = "The operation timed out. Check the connection and retry; increase REQUEST_TIMEOUT_SECONDS if appropriate."


class ProviderNotAvailable(ProviderError):
    """The provider cannot be used at all (e.g. no public API exists)."""
    code = ErrorCode.PROVIDER_UNAVAILABLE
    default_hint = "Choose a configured provider with a documented, supported API."