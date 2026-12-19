"""One-time Google sign-in.

Run: python -m file_transfer_mcp.auth_setup
"""

from __future__ import annotations

import os
import sys

from .config import load_settings
from .providers.google_drive import SCOPES
from .tls import use_system_certificates


def main() -> int:
    use_system_certificates()

    try:
        from dotenv import load_dotenv
        load_dotenv()
    except ImportError:
        pass

    settings = load_settings()

    if not settings.credentials_path.exists():
        print(
            f"credentials file not found: {settings.credentials_path}\n"
            "Download the OAuth 'Desktop app' client JSON from Google Cloud Console "
            "and save it there (see README, step 2), or set GOOGLE_CREDENTIALS_PATH.",
            file=sys.stderr,
        )
        return 1

    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    flow = InstalledAppFlow.from_client_secrets_file(
        str(settings.credentials_path),
        SCOPES,
    )
    extra = {"login_hint": settings.account_hint} if settings.account_hint else {}
    creds = flow.run_local_server(port=0, prompt="consent", **extra)

    settings.token_path.parent.mkdir(parents=True, exist_ok=True)
    settings.token_path.write_text(creds.to_json(), encoding="utf-8")

    try:
        os.chmod(settings.token_path, 0o600)
    except OSError:
        pass

    try:
        about = (
            build("drive", "v3", credentials=creds, cache_discovery=False)
            .about()
            .get(fields="user(emailAddress)")
            .execute()
        )
        email = about["user"]["emailAddress"]
        print(f"Signed in as: {email}")

        if settings.account_hint and email.lower() != settings.account_hint.lower():
            print(f"Warning: expected {settings.account_hint}", file=sys.stderr)

    except Exception as exc:
        print(f"Signed in (could not verify the account name: {exc})")

    print(f"Token saved to {settings.token_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())