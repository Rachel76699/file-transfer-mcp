import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from file_transfer_mcp.errors import (
    ProviderError,
    ProviderNotAvailable,
    ValidationError,
)
from file_transfer_mcp.providers import get_provider
from file_transfer_mcp.providers.google_drive import GoogleDriveProvider
from file_transfer_mcp.providers.jumbomail import JumbomailProvider

from .fakes import make_settings


class JumbomailProviderTests(unittest.TestCase):

    def test_every_method_explains_why_unavailable(self):
        provider = JumbomailProvider()

        calls = [
            lambda: provider.create_container("t"),
            lambda: provider.create_folder("n", "p"),
            lambda: provider.upload_file(Path("/x"), "p"),
            lambda: provider.share("c", ["a@b.co"], "", ""),
            lambda: provider.describe("c"),
        ]

        for call in calls:
            with self.assertRaises(ProviderNotAvailable) as ctx:
                call()

            self.assertIn(
                "no public documented API",
                str(ctx.exception),
            )

    def test_factory(self):
        tmp = Path(tempfile.mkdtemp())

        self.assertIsInstance(
            get_provider(
                make_settings(tmp, provider="jumbomail")
            ),
            JumbomailProvider,
        )

        with self.assertRaises(ValidationError):
            get_provider(
                make_settings(tmp, provider="dropbox-ish")
            )


class GoogleDriveProviderTests(unittest.TestCase):
    """The Drive client is mocked; these tests check the requests we build."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.svc = MagicMock()

        self.drive = GoogleDriveProvider(
            make_settings(self.tmp),
            service=self.svc,
        )

    def test_create_folder_sets_parent_and_mime(self):
        self.svc.files().create().execute.return_value = {
            "id": "F1",
            "name": "Docs",
            "webViewLink": "L",
        }

        item = self.drive.create_folder("Docs", "PARENT")

        kwargs = self.svc.files().create.call_args.kwargs

        self.assertEqual(
            kwargs["body"]["parents"],
            ["PARENT"],
        )

        self.assertEqual(
            kwargs["body"]["mimeType"],
            "application/vnd.google-apps.folder",
        )

        self.assertEqual(
            (item.id, item.link),
            ("F1", "L"),
        )

    def test_container_has_no_parent(self):
        self.svc.files().create().execute.return_value = {
            "id": "F1",
            "name": "T",
        }

        self.drive.create_container("T")

        self.assertNotIn(
            "parents",
            self.svc.files().create.call_args.kwargs["body"],
        )

    def test_share_is_restricted_to_user_reader_with_message(self):
        self.svc.permissions().create().execute.return_value = {
            "id": "P"
        }

        res = self.drive.share(
            "F1",
            ["a@b.co"],
            "Subject",
            "Body",
        )

        kwargs = self.svc.permissions().create.call_args.kwargs

        self.assertEqual(
            kwargs["body"],
            {
                "type": "user",
                "role": "reader",
                "emailAddress": "a@b.co",
            },
        )

        self.assertTrue(
            kwargs["sendNotificationEmail"]
        )

        self.assertEqual(
            kwargs["emailMessage"],
            "Subject\n\nBody",
        )

        self.assertTrue(res[0].ok)

        self.assertNotEqual(
            kwargs["body"]["type"],
            "anyone",
        )

    def test_share_reports_per_recipient_errors(self):
        ok = MagicMock()
        ok.execute.return_value = {"id": "P"}

        bad = MagicMock()
        bad.execute.side_effect = RuntimeError("boom")

        self.svc.permissions().create.side_effect = [
            ok,
            bad,
        ]

        res = self.drive.share(
            "F1",
            ["a@b.co", "c@d.co"],
            "",
            "",
        )

        self.assertEqual(
            [result.ok for result in res],
            [True, False],
        )

        self.assertIn(
            "boom",
            res[1].error,
        )

    def test_describe_lists_non_owner_users(self):
        self.svc.files().get().execute.return_value = {
            "id": "F1",
            "webViewLink": "L",
            "trashed": False,
        }

        self.svc.permissions().list().execute.return_value = {
            "permissions": [
                {
                    "type": "user",
                    "role": "owner",
                    "emailAddress": "me@example.com",
                },
                {
                    "type": "user",
                    "role": "reader",
                    "emailAddress": "A@B.co",
                },
                {
                    "type": "anyone",
                    "role": "reader",
                },
            ]
        }

        state = self.drive.describe("F1")

        self.assertTrue(state.exists)
        self.assertEqual(
            state.shared_with,
            ["a@b.co"],
        )

    def test_describe_trashed(self):
        self.svc.files().get().execute.return_value = {
            "id": "F1",
            "trashed": True,
        }

        self.svc.permissions().list().execute.return_value = {}

        self.assertFalse(
            self.drive.describe("F1").exists
        )

    def test_describe_404(self):
        err = RuntimeError("gone")
        err.resp = MagicMock(status=404)

        self.svc.files().get().execute.side_effect = err

        self.assertFalse(
            self.drive.describe("F1").exists
        )

    def test_error_messages_are_helpful(self):
        self.svc.files().create().execute.side_effect = Exception(
            "storageQuotaExceeded"
        )

        with self.assertRaises(ProviderError):
            self.drive.create_folder("x", "p")


if __name__ == "__main__":
    unittest.main()