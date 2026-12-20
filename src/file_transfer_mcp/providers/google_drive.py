"""Google Drive provider using the official Drive API v3."""

from __future__ import annotations

import logging
import mimetypes
import socket
from pathlib import Path
from typing import Any, List, Optional, Sequence

from ..config import Settings
from ..errors import ProviderError, ProviderTimeout
from ..models import RemoteItem, RemoteState, ShareResult
from .base import ProgressCallback, StorageProvider

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
FOLDER_MIME = "application/vnd.google-apps.folder"
RETRIES = 3
AUTH_HELP = "Run `python -m file_transfer_mcp.auth_setup` to sign in to Google Drive."


def load_credentials(settings: Settings) -> Any:
    """Load saved OAuth credentials, refreshing them when needed."""
    try:
        from google.auth.exceptions import RefreshError
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
    except ImportError as exc:
        raise ProviderError(
            "Google libraries are missing. Run: pip install -r requirements.txt"
        ) from exc

    token_path = settings.token_path
    if not token_path.exists():
        raise ProviderError(f"Not signed in to Google Drive. {AUTH_HELP}")

    creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if creds.valid:
        return creds

    if creds.expired and creds.refresh_token:
        try:
            request = Request()

            def bounded_request(url, method="GET", body=None, headers=None, **kwargs):
                return request(
                    url,
                    method=method,
                    body=body,
                    headers=headers,
                    timeout=settings.request_timeout_seconds,
                    **kwargs,
                )

            creds.refresh(bounded_request)

        except RefreshError as exc:
            raise ProviderError(
                f"Google sign-in expired or was revoked. {AUTH_HELP}"
            ) from exc

        token_path.write_text(creds.to_json(), encoding="utf-8")
        return creds

    raise ProviderError(f"Google sign-in is no longer valid. {AUTH_HELP}")


def _explain(exc: Exception) -> str:
    """Turn a googleapiclient HttpError into a short, readable message."""
    status = getattr(getattr(exc, "resp", None), "status", None)
    reason = getattr(exc, "reason", None) or str(exc)

    if status == 401:
        return f"Google rejected the credentials (401). {AUTH_HELP}"

    if status == 403 and "storageQuotaExceeded" in str(exc):
        return "Your Google Drive storage is full (free accounts have 15 GB)."

    if status == 403 and (
        "rateLimit" in str(exc) or "userRateLimit" in str(exc)
    ):
        return "Google Drive rate limit reached; please wait a minute and retry."

    if status == 403:
        return f"Google Drive denied the request (403): {reason}"

    if status == 404:
        return "The item was not found in Google Drive."

    return f"Google Drive error{f' ({status})' if status else ''}: {reason}"


class GoogleDriveProvider(StorageProvider):
    name = "google_drive"

    def __init__(self, settings: Settings, service: Any = None) -> None:
        self._settings = settings
        self._chunk = settings.chunk_size_bytes
        self._http = None

        if service is not None:
            self._svc = service
            return

        try:
            from googleapiclient.discovery import build
            import httplib2
            import google_auth_httplib2
        except ImportError as exc:
            raise ProviderError(
                "Google libraries are missing. Run: pip install -r requirements.txt"
            ) from exc

        self._http = google_auth_httplib2.AuthorizedHttp(
            load_credentials(settings),
            http=httplib2.Http(timeout=settings.request_timeout_seconds),
        )

        self._svc = build(
            "drive",
            "v3",
            http=self._http,
            cache_discovery=False,
        )

    # Helpers

    def _call(self, request: Any) -> dict:
        try:
            return request.execute(num_retries=RETRIES)

        except (TimeoutError, socket.timeout) as exc:
            raise ProviderTimeout(
                f"Google Drive request exceeded "
                f"{self._settings.request_timeout_seconds} seconds"
            ) from exc

        except ProviderError:
            raise

        except Exception as exc:
            raise ProviderError(_explain(exc)) from exc

    # Provider interface

    def create_container(self, title: str) -> RemoteItem:
        return self.create_folder(title, parent_id="")

    def create_folder(self, name: str, parent_id: str) -> RemoteItem:
        body = {
            "name": name,
            "mimeType": FOLDER_MIME,
        }

        if parent_id:
            body["parents"] = [parent_id]

        res = self._call(
            self._svc.files().create(
                body=body,
                fields="id,name,webViewLink",
            )
        )

        return RemoteItem(
            id=res["id"],
            name=res["name"],
            link=res.get("webViewLink"),
        )

    def upload_file(
        self,
        local_path: Path,
        parent_id: str,
        name: Optional[str] = None,
        progress: Optional[ProgressCallback] = None,
    ) -> RemoteItem:
        try:
            from googleapiclient.http import MediaFileUpload
        except ImportError as exc:
            raise ProviderError("Google libraries are missing.") from exc

        path = Path(local_path)
        total = path.stat().st_size
        mime = (
            mimetypes.guess_type(path.name)[0]
            or "application/octet-stream"
        )

        body = {
            "name": name or path.name,
            "parents": [parent_id],
        }

        # Zero-byte files cannot use resumable uploads.
        media = MediaFileUpload(
            str(path),
            mimetype=mime,
            resumable=total > 0,
            chunksize=self._chunk,
        )

        request = self._svc.files().create(
            body=body,
            media_body=media,
            fields="id,name,webViewLink",
        )

        try:
            if total == 0:
                res = request.execute(num_retries=RETRIES)
            else:
                res = None
                while res is None:
                    status, res = request.next_chunk(
                        num_retries=RETRIES
                    )
                    if status and progress:
                        progress(
                            int(status.resumable_progress),
                            total,
                        )

            if progress:
                progress(total, total)

        except (TimeoutError, socket.timeout) as exc:
            raise ProviderTimeout(
                f"Google Drive upload exceeded "
                f"{self._settings.request_timeout_seconds} seconds"
            ) from exc

        except Exception as exc:
            raise ProviderError(_explain(exc)) from exc

        finally:
            stream = getattr(media, "stream", None)
            if callable(stream):
                try:
                    stream().close()
                except Exception:
                    pass

        return RemoteItem(
            id=res["id"],
            name=res["name"],
            link=res.get("webViewLink"),
        )

    def share(
        self,
        container_id: str,
        recipients: Sequence[str],
        subject: str,
        message: str,
    ) -> List[ShareResult]:

        text = "\n\n".join(
            p for p in (subject, message) if p
        )

        results: List[ShareResult] = []

        for email in recipients:
            body = {
                "type": "user",
                "role": "reader",
                "emailAddress": email,
            }

            kwargs = {
                "sendNotificationEmail": True,
                "fields": "id",
            }

            if text:
                kwargs["emailMessage"] = text

            try:
                self._call(
                    self._svc.permissions().create(
                        fileId=container_id,
                        body=body,
                        **kwargs,
                    )
                )

                results.append(
                    ShareResult(recipient=email, ok=True)
                )

            except ProviderError as exc:
                log.warning(
                    "Sharing with a recipient failed: %s",
                    exc,
                )

                results.append(
                    ShareResult(
                        recipient=email,
                        ok=False,
                        error=str(exc),
                    )
                )

        return results

    def describe(self, container_id: str) -> RemoteState:
        try:
            meta = self._svc.files().get(
                fileId=container_id,
                fields="id,webViewLink,trashed",
            ).execute(num_retries=RETRIES)

        except (TimeoutError, socket.timeout) as exc:
            raise ProviderTimeout(
                f"Google Drive status check exceeded "
                f"{self._settings.request_timeout_seconds} seconds"
            ) from exc

        except Exception as exc:
            if getattr(
                getattr(exc, "resp", None),
                "status",
                None,
            ) == 404:
                return RemoteState(exists=False)

            raise ProviderError(_explain(exc)) from exc

        perms = self._call(
            self._svc.permissions().list(
                fileId=container_id,
                fields="permissions(emailAddress,role,type)",
            )
        )

        shared = sorted(
            p["emailAddress"].lower()
            for p in perms.get("permissions", [])
            if (
                p.get("type") == "user"
                and p.get("role") != "owner"
                and p.get("emailAddress")
            )
        )

        return RemoteState(
            exists=not meta.get("trashed", False),
            link=meta.get("webViewLink"),
            shared_with=shared,
            trashed=bool(meta.get("trashed", False)),
        )