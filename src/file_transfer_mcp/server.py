"""MCP server exposing the six file-transfer tools (stdio transport).

With stdio transport, stdout carries the protocol.
All logging goes to stderr.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from functools import lru_cache
from typing import Annotated, Any, Dict, List, Optional

from pydantic import Field
from mcp.server.fastmcp import FastMCP

from .config import load_settings
from .errors import ErrorCode, TransferError
from .providers import get_provider
from .service import TransferService
from .store import TransferStore
from .tls import use_system_certificates

log = logging.getLogger("file_transfer_mcp")

mcp = FastMCP(
    "file-transfer",
    instructions=(
        "Upload local files/folders to cloud storage and share them with recipients by e-mail. "
        "Typical flow: upload_file / upload_multiple_files / upload_folder -> ask the user for "
        "recipients -> send_transfer (returns a preview) -> show the preview and get explicit "
        "user approval -> send_transfer again with the confirmation_token. "
        "NEVER confirm on the user's behalf and never invent e-mail addresses or file paths."
    ),
)


@lru_cache(maxsize=1)
def get_service() -> TransferService:
    settings = load_settings()
    return TransferService(
        get_provider(settings),
        settings,
        TransferStore(settings.state_path),
    )


async def _run(
    method: str,
    *args: Any,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Run a blocking service method in a worker thread and convert errors to results."""
    try:
        service = get_service()
        result = await asyncio.to_thread(
            getattr(service, method),
            *args,
            **kwargs,
        )
        return {"ok": True, **result}

    except TransferError as exc:
        return {
            "ok": False,
            "error": {
                "code": exc.code,
                "message": exc.message,
                "hint": exc.hint,
            },
            "error_type": type(exc).__name__,
        }

    except Exception as exc:
        log.exception("Unexpected error in %s", method)
        return {
            "ok": False,
            "error": {
                "code": ErrorCode.INTERNAL_ERROR,
                "message": (
                    f"Unexpected error: {type(exc).__name__}: {exc}"
                ),
                "hint": (
                    "Check the server log. Do not retry repeatedly "
                    "until the cause is understood."
                ),
            },
            "error_type": "UnexpectedError",
        }


@mcp.tool()
async def upload_file(
    path: Annotated[str, Field(min_length=1, max_length=4096)],
    title: Optional[Annotated[str, Field(max_length=120)]] = None,
    transfer_id: Optional[
        Annotated[str, Field(min_length=1, max_length=64)]
    ] = None,
) -> Dict[str, Any]:
    """Upload ONE local file and put it in a transfer.

    Args:
        path: Absolute path of the file on this computer.
        title: Optional name for a NEW transfer.
        transfer_id: Add the file to an existing, not-yet-sent transfer.

    Nothing is shared until send_transfer is confirmed.
    """
    return await _run(
        "upload_files",
        [path],
        transfer_id=transfer_id,
        title=title,
    )


@mcp.tool()
async def upload_multiple_files(
    paths: Annotated[
        List[Annotated[str, Field(min_length=1, max_length=4096)]],
        Field(min_length=1, max_length=500),
    ],
    title: Optional[Annotated[str, Field(max_length=120)]] = None,
    transfer_id: Optional[
        Annotated[str, Field(min_length=1, max_length=64)]
    ] = None,
) -> Dict[str, Any]:
    """Upload several local files into one transfer.

    Args:
        paths: Absolute paths of the files.
        title: Optional name for a NEW transfer.
        transfer_id: Add files to an existing, not-yet-sent transfer.

    Files that fail are reported individually; the others are still uploaded.
    """
    return await _run(
        "upload_files",
        paths,
        transfer_id=transfer_id,
        title=title,
    )


@mcp.tool()
async def upload_folder(
    folder_paths: Annotated[
        List[Annotated[str, Field(min_length=1, max_length=4096)]],
        Field(min_length=1, max_length=500),
    ],
    title: Optional[Annotated[str, Field(max_length=120)]] = None,
    transfer_id: Optional[
        Annotated[str, Field(min_length=1, max_length=64)]
    ] = None,
    include_hidden: bool = False,
) -> Dict[str, Any]:
    """Upload one or more local folders, preserving folder structure.

    Args:
        folder_paths: Absolute paths of the folders.
        title: Optional name for a NEW transfer.
        transfer_id: Add folders to an existing, not-yet-sent transfer.
        include_hidden: Also upload hidden files/folders. Default False.

    Symbolic links are never followed.
    """
    return await _run(
        "upload_folders",
        folder_paths,
        transfer_id=transfer_id,
        title=title,
        include_hidden=include_hidden,
    )


@mcp.tool()
async def send_transfer(
    transfer_id: Annotated[str, Field(min_length=1, max_length=64)],
    recipients: Annotated[
        List[Annotated[str, Field(min_length=3, max_length=254)]],
        Field(min_length=1, max_length=50),
    ],
    subject: Optional[Annotated[str, Field(max_length=200)]] = None,
    message: Optional[Annotated[str, Field(max_length=2000)]] = None,
    confirmation_token: Optional[
        Annotated[str, Field(min_length=1, max_length=128)]
    ] = None,
) -> Dict[str, Any]:
    """Share an uploaded transfer by e-mail. TWO-STEP process.

    Step 1:
        Call WITHOUT confirmation_token. Nothing is sent.
        The tool returns a preview and a token.

    Show the preview to the user and ask for approval.

    Step 2:
        Only after explicit user approval, call again with the SAME
        arguments plus confirmation_token.

    Any change to recipients, subject, or message requires a new preview.
    """
    return await _run(
        "send",
        transfer_id,
        recipients,
        subject=subject,
        message=message,
        confirmation_token=confirmation_token,
    )


@mcp.tool()
async def get_transfer_link(
    transfer_id: Annotated[str, Field(min_length=1, max_length=64)],
) -> Dict[str, Any]:
    """Get the download/view link and sharing information."""
    return await _run("link", transfer_id)


@mcp.tool()
async def get_transfer_status(
    transfer_id: Annotated[str, Field(min_length=1, max_length=64)],
) -> Dict[str, Any]:
    """Get upload results, failures, sharing state, and live remote status."""
    return await _run("status", transfer_id)


def main() -> None:
    use_system_certificates()

    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    mcp.run()


if __name__ == "__main__":
    main()