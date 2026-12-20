# File Transfer MCP

A Python [Model Context Protocol (MCP)](https://modelcontextprotocol.io/) server that lets an AI client upload local files and folders to Google Drive and share them with email recipients.

Uploads are **not shared automatically**. Sharing uses a two-step confirmation flow: the server first returns a preview and a one-time confirmation token, and only sends invitations after the user explicitly approves the preview.

## Demo

[Watch the demo](Demo.mp4).

## Features

- Upload one file, multiple files, or one or more folders.
- Preserve nested folder structure, including empty folders.
- Share transfers with specific email addresses using Google Drive's viewer permissions.
- Require explicit approval before sharing; changes to recipients or message details require a new preview.
- Check transfer status and retrieve the transfer link.
- Restrict local file access to configured allowed roots.
- Use the official Google Drive API with the `drive.file` OAuth scope.

The project includes a JUMBOmail provider placeholder, but it is **not functional**. The project research found no public, documented JUMBOmail API for uploads and sharing. See [docs/research.md](docs/research.md).

## MCP tools

| Tool | Purpose |
| --- | --- |
| `upload_file` | Upload one local file. |
| `upload_multiple_files` | Upload multiple files; individual failures are reported without stopping other uploads. |
| `upload_folder` | Upload folders while preserving their structure. |
| `send_transfer` | Preview a share request, then share it after explicit confirmation. |
| `get_transfer_link` | Return the transfer link and sharing information. |
| `get_transfer_status` | Return upload results, failures, sharing state, and remote status. |

### Sharing flow

1. Call an upload tool. It returns a `transfer_id`; nothing is shared at this point.
2. Call `send_transfer` without a `confirmation_token` to get a preview and token.
3. Show the preview to the user and obtain explicit approval.
4. Call `send_transfer` again with the same details and the returned token.

The token is single-use and bound to the transfer details. If the recipient list, subject, message, or transfer contents change, request a new preview.

## Requirements

- Python 3.10 or later
- A Google account
- A Google Cloud project with the Google Drive API enabled and a Desktop OAuth client

## Installation

From the project directory:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m pip install -e .
```

On macOS or Linux, activate the environment with:

```bash
source .venv/bin/activate
```

## Google Drive setup

1. In the [Google Cloud Console](https://console.cloud.google.com/), create or select a project and enable the Google Drive API.
2. Configure the OAuth consent screen and add your account as a test user if the app remains in testing mode.
3. Create an OAuth client ID for a **Desktop app** and download its JSON credentials file.
4. Save the credentials outside the repository. The default location is:
   - Windows: `%USERPROFILE%\.file_transfer_mcp\credentials.json`
   - macOS/Linux: `~/.file_transfer_mcp/credentials.json`
5. To use a different location, set `GOOGLE_CREDENTIALS_PATH` in your `.env` file.
6. Copy `.env.example` to `.env`, activate the virtual environment, then authorize the account once:

   ```powershell
   Copy-Item .env.example .env
   python -m file_transfer_mcp.auth_setup
   ```

   On macOS/Linux, use `cp .env.example .env` instead.

The authorization flow opens a browser. The access token is stored outside the repository by default. While the OAuth app is in testing mode, Google may expire the authorization after seven days; run the authorization command again if that happens.

## Configure an MCP client

Use [mcp.example.json](mcp.example.json) as a starting point for an MCP client configuration. Update the Python executable path and `ALLOWED_ROOTS` for your machine.

For example, the server command on Windows can be:

```json
{
  "command": "C:\\path\\to\\file-transfer-mcp\\.venv\\Scripts\\python.exe",
  "args": ["-m", "file_transfer_mcp"],
  "env": {
    "ALLOWED_ROOTS": "C:\\Users\\YOUR_USER\\Documents;C:\\Users\\YOUR_USER\\Desktop",
    "REQUEST_TIMEOUT_SECONDS": "60"
  }
}
```

On Windows, separate allowed roots with `;`. On macOS/Linux, use `:` and the virtual environment interpreter at `.venv/bin/python`. Restart the MCP client after updating its configuration.

## Configuration

All settings are optional unless noted. They can be set in `.env` or in the MCP server's `env` configuration.

| Variable | Default | Description |
| --- | --- | --- |
| `TRANSFER_PROVIDER` | `google_drive` | Storage provider. The `jumbomail` provider is a non-functional placeholder. |
| `GOOGLE_CREDENTIALS_PATH` | `~/.file_transfer_mcp/credentials.json` | Path to the Google OAuth client credentials file. |
| `GOOGLE_TOKEN_PATH` | `~/.file_transfer_mcp/token.json` | Path used to store the Google authorization token. |
| `STATE_PATH` | `~/.file_transfer_mcp/transfers.json` | Path used to store transfer state. |
| `ALLOWED_ROOTS` | User home directory | Directories from which files may be uploaded. Use `;` on Windows and `:` on macOS/Linux. |
| `MAX_RECIPIENTS` | `50` | Maximum number of recipients. |
| `MAX_FILE_SIZE_GB` | No limit configured | Optional maximum size for an individual file, in GB. |
| `UPLOAD_CHUNK_MB` | `8` | Resumable upload chunk size in MB. |
| `REQUEST_TIMEOUT_SECONDS` | `60` | Timeout for an individual Google API network request. |
| `GOOGLE_ACCOUNT_HINT` | Unset | Optional account hint for the Google sign-in page. |

## Try it

Ask the connected AI client to upload a file or folder and share it with a recipient. For example:

> Upload my Documents folder and share it with `recipient@example.com`.

The AI client should show you the transfer preview and request your approval before sharing.

## Tests

Install the project dependencies, then run:

```bash
python -m unittest discover -v
```

The tests use fakes and mocks and do not require a Google account or network access.

## Security and privacy

- Set `ALLOWED_ROOTS` to directories the server is permitted to read. The default is the current user's home directory.
- Symbolic links are not followed. Hidden files and directories are skipped by default.
- Google OAuth uses the `drive.file` scope, which limits access to files created or opened by this app.
- Transfers are shared with named recipients as viewers; the server does not enable public link access.
- The server does not share files until a user approves the confirmation preview.
- Credentials, tokens, and transfer state should remain outside the repository. Do not commit `credentials.json`, `token.json`, or `.env`.
- Uploaded files remain in Google Drive until deleted there.

## Limitations

- Google controls the subject of its sharing invitation. The requested subject is included in the message content, and the transfer title is used as the folder title.
- Access for recipients without Google accounts depends on Google's sharing policies.
- Automated tests use mocked Google Drive behavior; they do not verify a live Google account or API configuration.
- `jumbomail` is intentionally unavailable unless an official API and permission for automated access become available.

## Troubleshooting

**Google authorization has expired:** Run `python -m file_transfer_mcp.auth_setup` again.

**`CERTIFICATE_VERIFY_FAILED`:** The server uses the system certificate store through `truststore`. Check whether a proxy, network filter, or antivirus is intercepting TLS, and ensure the system certificate store is up to date. Do not disable certificate verification.

**`No module named 'mcp.server.fastmcp'`:** This project currently targets MCP SDK 1.x. Reinstall dependencies from `requirements.txt`; the supported range is `mcp>=1.2.0,<2`.

## License

No license has been specified yet. Unless a license is added, standard copyright restrictions apply.
