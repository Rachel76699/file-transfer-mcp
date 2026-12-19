# Provider Research and Architecture Decision

## Research question

Is there an official, permitted way for an AI application to upload files and folders to JUMBOmail and send them, either on its free plan or another plan?

## Findings

The project research, checked in December 2026, found:

- JUMBOmail's website and terms of service describe access through its website, extensions, and JUMBOforms, but the research did not find public API documentation for uploading or sending transfers.
- Section 4.4(d) of the terms was understood to prohibit automated access without express written permission and to prohibit bypassing restrictions.
- Sending may require email verification, which involves a human step.
- The free service has limits on transfer size, recipients, and retention.
- JUMBOforms status notifications are outbound notifications; they do not provide an upload or send API.
- Third-party review sites mention an API but do not provide official API documentation.
- A browser extension using an internal service interface is not a public API.

**Conclusion:** The research did not identify a documented public JUMBOmail API for uploading and sending transfers. Automating the website without written permission was therefore rejected.

## Options considered

| Option | Benefits | Drawbacks | Decision |
| --- | --- | --- | --- |
| Request an API or written permission from JUMBOmail | Permitted and potentially stable | Depends on their response and may require a business account | Recommended, but cannot be assumed |
| Automate the website with a browser | Technically possible | The research found this conflicts with the terms; it is brittle and may encounter email verification or account restrictions | Rejected |
| Use Google Drive's official API | Documented API, folder support, email sharing, and resumable uploads | Not JUMBOmail; Google controls the sharing-email subject | Selected |
| Keep a provider abstraction | Allows another provider to be added without changing MCP tools | Adds a small amount of initial implementation work | Selected |

## Architecture decision

The MCP server uses a `StorageProvider` interface:

- **`GoogleDriveProvider`** is the functional provider and uses Google's Drive API with the `drive.file` scope.
- **`JumbomailProvider`** is an intentionally non-functional placeholder. It raises a clear error unless an official API and permission become available.

```text
AI client -- MCP/stdio --> server.py --> service.py --> StorageProvider
                                                    |--> GoogleDriveProvider (available)
                                                    `--> JumbomailProvider (unavailable)
```

The service handles input validation, explicit two-step sharing confirmation, and JSON-backed transfer state.

## MCP tools

| Tool | Parameters |
| --- | --- |
| `upload_file` | `path`, optional `title`, optional `transfer_id` |
| `upload_multiple_files` | `paths`, optional `title`, optional `transfer_id` |
| `upload_folder` | `folder_paths`, optional `title`, optional `transfer_id`, optional `include_hidden` |
| `send_transfer` | `transfer_id`, `recipients`, optional `subject`, optional `message`, optional `confirmation_token` |
| `get_transfer_link` | `transfer_id` |
| `get_transfer_status` | `transfer_id` |

## Requirements and implementation

- **Do not invent an API:** JUMBOmail is not represented as a working integration; Google Drive uses its documented API.
- **Do not bypass restrictions:** Browser automation of JUMBOmail was not implemented.
- **Require approval before sharing:** A one-time confirmation token is tied to recipients, subject, message, and transfer contents.
- **Preserve folder structure:** Folder trees, including empty folders, are represented in Drive.
- **Support large files:** Resumable uploads use configurable chunks (8 MB by default) and retry behavior.
- **Protect privacy:** The implementation uses a restricted OAuth scope, shares with specified recipients only, restricts local paths, and keeps secrets outside source code.

## Sources and scope

The findings above summarize the project's research into JUMBOmail's terms, website, support information, and third-party listings. Terms and product capabilities can change; confirm current requirements with JUMBOmail before building an integration. In particular, do not treat third-party review listings or undocumented internal interfaces as authorization to automate the service.
