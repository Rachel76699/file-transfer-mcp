"""Core logic behind the MCP tools. Independent of the MCP SDK and of any one provider."""

from __future__ import annotations

import logging
import secrets
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .config import Settings
from .errors import NotFoundError, ProviderError, TransferError, ValidationError
from .models import FileRecord, Transfer, human_size, now_iso
from .providers.base import StorageProvider
from .scanner import scan_folder
from .store import TransferStore
from .validation import (
    MAX_MESSAGE,
    MAX_SUBJECT,
    MAX_TITLE,
    clean_text,
    validate_emails,
    validate_local_path,
)

log = logging.getLogger(__name__)

MAX_PATHS_PER_CALL = 500
MAX_LIST = 20
BREAKER_LIMIT = 3

STATE_DESCRIPTIONS = {
    "uploading": "Upload in progress",
    "uploaded": "Uploaded, not yet shared with anyone",
    "failed": "Upload failed (no file was uploaded successfully)",
    "partially_sent": "Shared with some recipients; others failed",
    "sent": "Shared with all requested recipients",
}


class TransferService:
    def __init__(
        self,
        provider: StorageProvider,
        settings: Settings,
        store: TransferStore,
    ) -> None:
        self._provider = provider
        self._settings = settings
        self._store = store

    # ================================================================
    # Uploads
    # ================================================================

    def upload_files(
        self,
        paths: Sequence[str],
        transfer_id: Optional[str] = None,
        title: Optional[str] = None,
    ) -> Dict[str, Any]:

        files = self._validate_many(paths, want="file")
        transfer = self._prepare_transfer(transfer_id, title)

        guard = {"fails": 0}
        new: List[FileRecord] = []

        for path in files:
            rec = self._upload_one(
                transfer,
                path,
                transfer.container_id,
                path.name,
                path.stat().st_size,
                guard,
            )
            new.append(rec)

        return self._finish_upload(transfer, new)

    def upload_folders(
        self,
        folder_paths: Sequence[str],
        transfer_id: Optional[str] = None,
        title: Optional[str] = None,
        include_hidden: bool = False,
    ) -> Dict[str, Any]:

        folders = self._validate_many(folder_paths, want="dir")

        # Scan everything first so nothing is created remotely if a scan fails.
        scans = [
            (folder, *scan_folder(folder, include_hidden))
            for folder in folders
        ]

        transfer = self._prepare_transfer(transfer_id, title)
        guard = {"fails": 0}
        new: List[FileRecord] = []

        for _root, entries, skipped in scans:
            transfer.skipped.extend(skipped)
            dir_ids: Dict[Tuple[str, ...], str] = {}

            for entry in entries:
                parent_parts = entry.rel_parts[:-1]

                parent_id = (
                    transfer.container_id
                    if not parent_parts
                    else dir_ids.get(parent_parts)
                )

                remote_path = "/".join(entry.rel_parts)

                if entry.is_dir:
                    if parent_id is None:
                        transfer.skipped.append(
                            f"{remote_path} "
                            "(parent folder could not be created)"
                        )
                        continue

                    try:
                        item = self._provider.create_folder(
                            entry.rel_parts[-1],
                            parent_id,
                        )
                        dir_ids[entry.rel_parts] = item.id

                    except ProviderError as exc:
                        transfer.skipped.append(
                            f"{remote_path} (folder not created: {exc})"
                        )

                    continue

                if parent_id is None:
                    rec = FileRecord(
                        str(entry.local_path),
                        remote_path,
                        entry.size,
                        "failed",
                        error="its parent folder could not be created",
                    )
                    transfer.files.append(rec)
                    new.append(rec)
                    continue

                new.append(
                    self._upload_one(
                        transfer,
                        entry.local_path,
                        parent_id,
                        remote_path,
                        entry.size,
                        guard,
                    )
                )

        return self._finish_upload(transfer, new)

    # ================================================================
    # Helpers
    # ================================================================

    def _validate_many(
        self,
        raw_paths: Sequence[str],
        want: str,
    ) -> List[Path]:

        if isinstance(raw_paths, str):
            raw_paths = [raw_paths]

        if not raw_paths:
            raise ValidationError("At least one path is required")

        if len(raw_paths) > MAX_PATHS_PER_CALL:
            raise ValidationError(
                f"Too many paths in one call (max {MAX_PATHS_PER_CALL})"
            )

        seen = set()
        result = []

        for raw in raw_paths:
            path = validate_local_path(
                raw,
                self._settings.allowed_roots,
                self._settings.sensitive_paths,
                want=want,
            )

            if path not in seen:
                seen.add(path)
                result.append(path)

        return result

    def _require(self, transfer_id: str) -> Transfer:
        if not isinstance(transfer_id, str) or not transfer_id.strip():
            raise ValidationError("transfer_id is required")

        transfer = self._store.get(transfer_id.strip())

        if transfer is None:
            raise NotFoundError(
                f"No transfer with id {transfer_id!r}"
            )

        return transfer

    def _prepare_transfer(
        self,
        transfer_id: Optional[str],
        title: Optional[str],
    ) -> Transfer:

        if transfer_id:
            transfer = self._require(transfer_id)

            if transfer.state in ("sent", "partially_sent"):
                raise ValidationError(
                    "This transfer was already shared; adding files would "
                    "silently change what recipients can see. Start a new "
                    "transfer instead (omit transfer_id)."
                )

            return transfer

        clean = clean_text(
            title,
            "title",
            MAX_TITLE,
            single_line=True,
        )

        clean = clean or f"Transfer {datetime.now():%Y-%m-%d %H:%M}"

        item = self._provider.create_container(clean)

        transfer = Transfer(
            id=uuid.uuid4().hex[:12],
            title=item.name,
            provider=self._provider.name,
            container_id=item.id,
            link=item.link,
        )

        self._store.save(transfer)
        return transfer

    def _upload_one(
        self,
        transfer: Transfer,
        local: Path,
        parent_id: str,
        remote_path: str,
        size: int,
        guard: Dict[str, int],
    ) -> FileRecord:

        rec = FileRecord(
            local_path=str(local),
            remote_path=remote_path,
            size=size,
        )

        transfer.files.append(rec)

        limit = self._settings.max_file_size_bytes

        if limit is not None and size > limit:
            rec.status = "failed"
            rec.error = (
                f"file is {human_size(size)}, above the configured "
                f"limit of {human_size(limit)}"
            )

        elif guard["fails"] >= BREAKER_LIMIT:
            rec.status = "failed"
            rec.error = "not attempted: repeated upload errors"

        else:
            try:
                log.info(
                    "Uploading %s (%s)",
                    local.name,
                    human_size(size),
                )

                item = self._provider.upload_file(
                    local,
                    parent_id,
                    progress=_progress_logger(local.name),
                )

                rec.status = "uploaded"
                rec.remote_id = item.id
                guard["fails"] = 0

            except (ProviderError, OSError) as exc:
                rec.status = "failed"
                rec.error = str(exc)
                guard["fails"] += 1

                log.warning(
                    "Upload failed for %s: %s",
                    local.name,
                    exc,
                )

        self._store.save(transfer)
        return rec

    def _finish_upload(
        self,
        transfer: Transfer,
        new: List[FileRecord],
    ) -> Dict[str, Any]:

        transfer.state = (
            "uploaded"
            if transfer.uploaded_files()
            else "failed"
        )

        # Contents changed, so any earlier confirmation is void.
        transfer.pending = None
        self._store.save(transfer)

        ok_now = sum(
            1 for record in new
            if record.status == "uploaded"
        )

        failed_now = [
            record for record in new
            if record.status == "failed"
        ]

        result: Dict[str, Any] = {
            "transfer_id": transfer.id,
            "title": transfer.title,
            "state": transfer.state,
            "this_call": {
                "uploaded": ok_now,
                "failed": len(failed_now),
            },
            "total_in_transfer": {
                "uploaded": len(transfer.uploaded_files()),
                "failed": len(transfer.failed_files()),
                "size": human_size(
                    transfer.total_uploaded_bytes()
                ),
            },
        }

        if failed_now:
            result["failed_files"] = [
                {
                    "file": record.remote_path,
                    "error": record.error,
                }
                for record in failed_now[:MAX_LIST]
            ]

            result["failed_files_truncated"] = (
                len(failed_now) > MAX_LIST
            )

            result["failed_files_omitted"] = max(
                0,
                len(failed_now) - MAX_LIST,
            )

        if transfer.skipped:
            result["skipped"] = transfer.skipped[-MAX_LIST:]

            result["skipped_truncated"] = (
                len(transfer.skipped) > MAX_LIST
            )

            result["skipped_omitted"] = max(
                0,
                len(transfer.skipped) - MAX_LIST,
            )

        if transfer.uploaded_files():
            result["next_step"] = (
                "Ask the user for recipient e-mail address(es) and an "
                "optional subject/message, then call send_transfer "
                "(it first returns a preview that needs user approval)."
            )

        return result

    # ================================================================
    # Sending and confirmation
    # ================================================================

    def send(
        self,
        transfer_id: str,
        recipients: Sequence[str],
        subject: Optional[str] = None,
        message: Optional[str] = None,
        confirmation_token: Optional[str] = None,
    ) -> Dict[str, Any]:

        transfer = self._require(transfer_id)

        if not transfer.uploaded_files():
            raise ValidationError(
                "Nothing has been uploaded to this transfer yet"
            )

        emails = validate_emails(
            recipients,
            self._settings.max_recipients,
        )

        request = {
            "recipients": emails,
            "subject": clean_text(
                subject,
                "subject",
                MAX_SUBJECT,
                single_line=True,
            ),
            "message": clean_text(
                message,
                "message",
                MAX_MESSAGE,
            ),
        }

        pending = transfer.pending

        confirmed = bool(
            confirmation_token
            and pending
            and secrets.compare_digest(
                str(confirmation_token),
                pending["token"],
            )
            and pending["request"] == request
        )

        if not confirmed:
            return self._preview(
                transfer,
                request,
                had_token=bool(confirmation_token),
            )

        results = self._provider.share(
            transfer.container_id,
            emails,
            request["subject"],
            request["message"],
        )

        transfer.pending = None

        ok = [
            result.recipient
            for result in results
            if result.ok
        ]

        bad = {
            result.recipient: (result.error or "unknown error")
            for result in results
            if not result.ok
        }

        if not ok:
            self._store.save(transfer)
            details = "; ".join(
                f"{key}: {value}"
                for key, value in bad.items()
            )
            raise ProviderError(
                f"Could not share with any recipient. {details}"
            )

        for email in ok:
            if email not in transfer.recipients_sent:
                transfer.recipients_sent.append(email)

            transfer.recipients_failed.pop(email, None)

        transfer.recipients_failed.update(bad)

        transfer.state = (
            "partially_sent"
            if bad
            else "sent"
        )

        transfer.sent_at = now_iso()
        self._store.save(transfer)

        out: Dict[str, Any] = {
            "transfer_id": transfer.id,
            "state": transfer.state,
            "all_delivered": not bad,
            "sent_to": ok,
            "link": transfer.link,
            "message": (
                f"Shared {len(transfer.uploaded_files())} file(s) "
                f"with {len(ok)} recipient(s)."
            ),
        }

        if bad:
            out["failed_recipients"] = [
                {
                    "recipient": key,
                    "error": value,
                }
                for key, value in bad.items()
            ]

        return out

    def _preview(
        self,
        transfer: Transfer,
        request: Dict[str, Any],
        had_token: bool,
    ) -> Dict[str, Any]:

        token = secrets.token_urlsafe(9)

        transfer.pending = {
            "token": token,
            "request": request,
            "created_at": now_iso(),
        }

        self._store.save(transfer)

        uploaded = transfer.uploaded_files()
        names = [
            record.remote_path
            for record in uploaded
        ]

        out: Dict[str, Any] = {
            "transfer_id": transfer.id,
            "status": "confirmation_required",
            "confirmation_token": token,
            "summary": {
                "title": transfer.title,
                "file_count": len(uploaded),
                "total_size": human_size(
                    transfer.total_uploaded_bytes()
                ),
                "files": names[:25],
                "more_files": max(0, len(names) - 25),
                "files_truncated": len(names) > 25,
                "recipients": request["recipients"],
                "subject": request["subject"] or "(none)",
                "message": request["message"] or "(none)",
                "access": (
                    "Only the listed recipients can open the files; "
                    "each gets an e-mail."
                ),
            },
            "instructions": (
                "NOTHING HAS BEEN SENT YET. Show this summary to the user "
                "and ask for explicit approval. Only after they approve, "
                "call send_transfer again with exactly the same "
                "recipients/subject/message plus this confirmation_token."
            ),
        }

        if had_token:
            out["note"] = (
                "The provided confirmation_token was invalid, expired, "
                "or the request changed since the preview. A new preview "
                "was created; approval is needed again."
            )

        if transfer.failed_files():
            out["warning"] = (
                f"{len(transfer.failed_files())} file(s) failed to upload "
                "and will NOT be shared."
            )

        return out

    # ================================================================
    # Read-only operations
    # ================================================================

    def link(self, transfer_id: str) -> Dict[str, Any]:
        transfer = self._require(transfer_id)

        if not transfer.link:
            raise ProviderError(
                "The provider did not return a link for this transfer"
            )

        shared = bool(transfer.recipients_sent)

        return {
            "transfer_id": transfer.id,
            "link": transfer.link,
            "shared_with": transfer.recipients_sent[:MAX_LIST],
            "shared_with_total": len(transfer.recipients_sent),
            "shared_with_truncated": (
                len(transfer.recipients_sent) > MAX_LIST
            ),
            "note": (
                "Access is restricted: only the listed recipients "
                "(and the owner) can open it."
                if shared
                else "Not shared yet: for now only the owner's "
                "Google account can open this link."
            ),
        }

    def status(self, transfer_id: str) -> Dict[str, Any]:
        transfer = self._require(transfer_id)

        out: Dict[str, Any] = {
            "transfer_id": transfer.id,
            "title": transfer.title,
            "state": transfer.state,
            "state_description": STATE_DESCRIPTIONS.get(
                transfer.state,
                transfer.state,
            ),
            "created_at": transfer.created_at,
            "sent_at": transfer.sent_at,
            "files": {
                "uploaded": len(transfer.uploaded_files()),
                "failed": len(transfer.failed_files()),
                "size": human_size(
                    transfer.total_uploaded_bytes()
                ),
            },
            "recipients_sent": transfer.recipients_sent[:MAX_LIST],
            "recipients_sent_total": len(transfer.recipients_sent),
            "recipients_sent_truncated": (
                len(transfer.recipients_sent) > MAX_LIST
            ),
            "awaiting_confirmation": transfer.pending is not None,
            "link": transfer.link,
        }

        if transfer.recipients_failed:
            failed_recipients = list(
                transfer.recipients_failed.items()
            )

            out["recipients_failed"] = dict(
                failed_recipients[:MAX_LIST]
            )

            out["recipients_failed_truncated"] = (
                len(failed_recipients) > MAX_LIST
            )

        if transfer.failed_files():
            failed = transfer.failed_files()

            out["failed_files"] = [
                {
                    "file": record.remote_path,
                    "error": record.error,
                }
                for record in failed[:MAX_LIST]
            ]

            out["failed_files_truncated"] = (
                len(failed) > MAX_LIST
            )

        if transfer.skipped:
            out["skipped"] = transfer.skipped[-MAX_LIST:]
            out["skipped_truncated"] = (
                len(transfer.skipped) > MAX_LIST
            )

        try:
            live = self._provider.describe(
                transfer.container_id
            )

            out["remote"] = {
                "exists": live.exists,
                "shared_with": live.shared_with[:MAX_LIST],
                "shared_with_total": len(live.shared_with),
                "shared_with_truncated": (
                    len(live.shared_with) > MAX_LIST
                ),
            }

            if not live.exists:
                out["warning"] = (
                    "The remote folder no longer exists "
                    "(it was deleted or trashed)."
                )

        except TransferError as exc:
            out["remote_check_error"] = str(exc)

        return out


def _progress_logger(
    name: str,
) -> Callable[[int, int], None]:

    marks = {"next": 25}

    def cb(sent: int, total: int) -> None:
        if total <= 0:
            return

        pct = sent * 100 // total

        while pct >= marks["next"] and marks["next"] < 100:
            log.info(
                "  %s: %d%%",
                name,
                marks["next"],
            )
            marks["next"] += 25

    return cb