import json
import tempfile
import unittest
from pathlib import Path

from file_transfer_mcp.errors import (
    NotFoundError,
    ProviderError,
    ValidationError,
)
from file_transfer_mcp.service import TransferService
from file_transfer_mcp.store import TransferStore

from .fakes import FakeProvider, make_settings


class Base(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.data = self.tmp / "data"
        self.data.mkdir()

        self.provider = FakeProvider()
        self.settings = make_settings(self.tmp)
        self.store = TransferStore(self.settings.state_path)

        self.svc = TransferService(
            self.provider,
            self.settings,
            self.store,
        )

    def make_file(
        self,
        rel: str,
        content: str = "hello",
    ) -> str:

        path = self.data / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

        return str(path)


class UploadFileTests(Base):

    def test_single_file_keeps_name(self):
        file_path = self.make_file("report.pdf", "abc")

        res = self.svc.upload_files(
            [file_path],
            title="Hand-in",
        )

        self.assertEqual(res["state"], "uploaded")

        self.assertEqual(
            res["this_call"],
            {"uploaded": 1, "failed": 0},
        )

        transfer = self.store.get(res["transfer_id"])

        self.assertEqual(
            self.provider.tree(transfer.container_id),
            ["report.pdf"],
        )

        self.assertEqual(
            self.provider.items[transfer.container_id]["name"],
            "Hand-in",
        )

    def test_multiple_files_partial_failure(self):
        a, b, c = (
            self.make_file(name)
            for name in ("a.txt", "b.txt", "c.txt")
        )

        self.provider.fail_upload_names = {"b.txt"}

        res = self.svc.upload_files([a, b, c])

        self.assertEqual(
            res["this_call"],
            {"uploaded": 2, "failed": 1},
        )

        self.assertEqual(
            res["failed_files"][0]["file"],
            "b.txt",
        )

        self.assertEqual(res["state"], "uploaded")

    def test_all_fail_state_failed(self):
        self.provider.fail_all_uploads = True

        res = self.svc.upload_files([
            self.make_file("a.txt")
        ])

        self.assertEqual(res["state"], "failed")
        self.assertNotIn("next_step", res)

    def test_circuit_breaker_stops_after_repeated_errors(self):
        self.provider.fail_all_uploads = True

        files = [
            self.make_file(f"f{i}.txt")
            for i in range(6)
        ]

        res = self.svc.upload_files(files)

        errors = [
            file["error"]
            for file in res["failed_files"]
        ]

        self.assertEqual(
            sum("not attempted" in error for error in errors),
            3,
        )

    def test_add_to_existing_transfer(self):
        r1 = self.svc.upload_files([
            self.make_file("a.txt")
        ])

        r2 = self.svc.upload_files(
            [self.make_file("b.txt")],
            transfer_id=r1["transfer_id"],
        )

        self.assertEqual(
            r2["transfer_id"],
            r1["transfer_id"],
        )

        self.assertEqual(
            r2["total_in_transfer"]["uploaded"],
            2,
        )

    def test_duplicate_paths_uploaded_once(self):
        file_path = self.make_file("a.txt")

        res = self.svc.upload_files([
            file_path,
            file_path,
        ])

        self.assertEqual(
            res["this_call"]["uploaded"],
            1,
        )

    def test_invalid_path_creates_nothing_remote(self):
        with self.assertRaises(NotFoundError):
            self.svc.upload_files([
                str(self.data / "missing.txt")
            ])

        self.assertEqual(self.provider.items, {})

    def test_outside_root_rejected(self):
        outside = self.tmp / "outside.txt"
        outside.write_text("x")

        with self.assertRaises(ValidationError):
            self.svc.upload_files([str(outside)])

    def test_secret_files_never_uploaded(self):
        self.settings.token_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.settings.token_path.write_text("{}")

        svc = TransferService(
            self.provider,
            make_settings(
                self.tmp,
                allowed_roots=(self.tmp,),
            ),
            self.store,
        )

        with self.assertRaises(ValidationError):
            svc.upload_files([
                str(self.settings.token_path)
            ])

    def test_size_limit(self):
        svc = TransferService(
            self.provider,
            make_settings(
                self.tmp,
                max_file_size_bytes=3,
            ),
            self.store,
        )

        res = svc.upload_files([
            self.make_file("big.txt", "123456")
        ])

        self.assertEqual(
            res["this_call"]["failed"],
            1,
        )

        self.assertIn(
            "limit",
            res["failed_files"][0]["error"],
        )

    def test_empty_list_rejected(self):
        with self.assertRaises(ValidationError):
            self.svc.upload_files([])


class UploadFolderTests(Base):

    def build(self):
        self.make_file("Docs/top.txt")
        self.make_file("Docs/sub/inner.txt")
        self.make_file("Docs/sub/deeper/x.txt")

        (self.data / "Docs" / "empty").mkdir()

        self.make_file("Docs/.secret")

    def test_structure_preserved(self):
        self.build()

        res = self.svc.upload_folders([
            str(self.data / "Docs")
        ])

        transfer = self.store.get(res["transfer_id"])

        self.assertEqual(
            self.provider.tree(transfer.container_id),
            [
                "Docs/",
                "Docs/empty/",
                "Docs/sub/",
                "Docs/sub/deeper/",
                "Docs/sub/deeper/x.txt",
                "Docs/sub/inner.txt",
                "Docs/top.txt",
            ],
        )

        self.assertEqual(
            res["this_call"]["uploaded"],
            3,
        )

        self.assertTrue(
            any("hidden" in item for item in res["skipped"])
        )

    def test_include_hidden(self):
        self.build()

        res = self.svc.upload_folders(
            [str(self.data / "Docs")],
            include_hidden=True,
        )

        self.assertEqual(
            res["this_call"]["uploaded"],
            4,
        )

    def test_multiple_folders_same_basename(self):
        self.make_file("one/Docs/a.txt")
        self.make_file("two/Docs/b.txt")

        res = self.svc.upload_folders([
            str(self.data / "one" / "Docs"),
            str(self.data / "two" / "Docs"),
        ])

        self.assertEqual(
            res["this_call"]["uploaded"],
            2,
        )

        transfer = self.store.get(res["transfer_id"])

        self.assertEqual(
            self.provider.tree(transfer.container_id).count("Docs/"),
            2,
        )

    def test_failed_subfolder_marks_children_failed(self):
        self.build()
        self.provider.fail_folder_names = {"sub"}

        res = self.svc.upload_folders([
            str(self.data / "Docs")
        ])

        failed = {
            file["file"]
            for file in res.get("failed_files", [])
        }

        self.assertIn(
            "Docs/sub/inner.txt",
            failed,
        )

        self.assertIn(
            "Docs/sub/deeper/x.txt",
            failed,
        )

        self.assertEqual(
            res["this_call"]["uploaded"],
            1,
        )

    def test_file_path_rejected_as_folder(self):
        file_path = self.make_file("a.txt")

        with self.assertRaises(ValidationError):
            self.svc.upload_folders([file_path])

class SendTests(Base):

    def setUp(self):
        super().setUp()

        self.tid = self.svc.upload_files([
            self.make_file("a.txt"),
            self.make_file("b.txt"),
        ])["transfer_id"]

        self.args = {
            "recipients": ["student@example.com"],
            "subject": "Hi",
            "message": "Here you go",
        }

    def preview(self, **over):
        return self.svc.send(
            self.tid,
            **{**self.args, **over},
        )

    def test_first_call_only_previews(self):
        preview = self.preview()

        self.assertEqual(
            preview["status"],
            "confirmation_required",
        )

        self.assertEqual(
            preview["summary"]["file_count"],
            2,
        )

        self.assertEqual(
            preview["summary"]["recipients"],
            ["student@example.com"],
        )

        self.assertIn(
            "NOTHING HAS BEEN SENT",
            preview["instructions"],
        )

        self.assertEqual(
            self.provider.share_calls,
            [],
        )

    def test_confirm_sends(self):
        token = self.preview()["confirmation_token"]

        res = self.svc.send(
            self.tid,
            **self.args,
            confirmation_token=token,
        )

        self.assertEqual(res["state"], "sent")
        self.assertTrue(res["all_delivered"])

        self.assertEqual(
            len(self.provider.share_calls),
            1,
        )

        call = self.provider.share_calls[0]

        self.assertEqual(
            (call["subject"], call["message"]),
            ("Hi", "Here you go"),
        )

    def test_token_is_single_use(self):
        token = self.preview()["confirmation_token"]

        self.svc.send(
            self.tid,
            **self.args,
            confirmation_token=token,
        )

        again = self.svc.send(
            self.tid,
            **self.args,
            confirmation_token=token,
        )

        self.assertEqual(
            again["status"],
            "confirmation_required",
        )

        self.assertEqual(
            len(self.provider.share_calls),
            1,
        )

    def test_wrong_token_does_not_send(self):
        self.preview()

        res = self.svc.send(
            self.tid,
            **self.args,
            confirmation_token="bogus",
        )

        self.assertEqual(
            res["status"],
            "confirmation_required",
        )

        self.assertIn("invalid", res["note"])
        self.assertEqual(self.provider.share_calls, [])

    def test_changed_recipients_invalidate_token(self):
        token = self.preview()["confirmation_token"]

        res = self.svc.send(
            self.tid,
            recipients=["evil@example.com"],
            subject="Hi",
            message="Here you go",
            confirmation_token=token,
        )

        self.assertEqual(
            res["status"],
            "confirmation_required",
        )

        self.assertEqual(
            self.provider.share_calls,
            [],
        )

    def test_uploading_more_files_invalidates_token(self):
        token = self.preview()["confirmation_token"]

        self.svc.upload_files(
            [self.make_file("c.txt")],
            transfer_id=self.tid,
        )

        res = self.svc.send(
            self.tid,
            **self.args,
            confirmation_token=token,
        )

        self.assertEqual(
            res["status"],
            "confirmation_required",
        )

        self.assertEqual(
            res["summary"]["file_count"],
            3,
        )

    def test_partial_failure(self):
        self.provider.fail_share_emails = {
            "bad@example.com"
        }

        args = dict(
            self.args,
            recipients=[
                "student@example.com",
                "bad@example.com",
            ],
        )

        token = self.svc.send(
            self.tid,
            **args,
        )["confirmation_token"]

        res = self.svc.send(
            self.tid,
            **args,
            confirmation_token=token,
        )

        self.assertEqual(
            res["state"],
            "partially_sent",
        )

        self.assertFalse(res["all_delivered"])

        self.assertEqual(
            res["sent_to"],
            ["student@example.com"],
        )

        self.assertEqual(
            res["failed_recipients"][0]["recipient"],
            "bad@example.com",
        )

    def test_total_failure_raises(self):
        self.provider.fail_share_emails = {
            "student@example.com"
        }

        token = self.preview()["confirmation_token"]

        with self.assertRaises(ProviderError):
            self.svc.send(
                self.tid,
                **self.args,
                confirmation_token=token,
            )

        self.assertEqual(
            self.store.get(self.tid).state,
            "uploaded",
        )

    def test_retry_failed_recipient_clears_failure(self):
        self.provider.fail_share_emails = {
            "bad@example.com"
        }

        args = dict(
            self.args,
            recipients=[
                "student@example.com",
                "bad@example.com",
            ],
        )

        token = self.svc.send(
            self.tid,
            **args,
        )["confirmation_token"]

        self.svc.send(
            self.tid,
            **args,
            confirmation_token=token,
        )

        self.provider.fail_share_emails = set()

        args2 = dict(
            self.args,
            recipients=["bad@example.com"],
        )

        token2 = self.svc.send(
            self.tid,
            **args2,
        )["confirmation_token"]

        res = self.svc.send(
            self.tid,
            **args2,
            confirmation_token=token2,
        )

        self.assertEqual(res["state"], "sent")

        self.assertNotIn(
            "bad@example.com",
            self.store.get(self.tid).recipients_failed,
        )

    def test_cannot_add_files_after_send(self):
        token = self.preview()["confirmation_token"]

        self.svc.send(
            self.tid,
            **self.args,
            confirmation_token=token,
        )

        with self.assertRaises(ValidationError):
            self.svc.upload_files(
                [self.make_file("late.txt")],
                transfer_id=self.tid,
            )

    def test_invalid_email_and_unknown_transfer(self):
        with self.assertRaises(ValidationError):
            self.preview(
                recipients=["not-an-email"]
            )

        with self.assertRaises(NotFoundError):
            self.svc.send(
                "nope",
                **self.args,
            )

    def test_nothing_uploaded_cannot_send(self):
        self.provider.fail_all_uploads = True

        tid = self.svc.upload_files([
            self.make_file("z.txt")
        ])["transfer_id"]

        with self.assertRaises(ValidationError):
            self.svc.send(
                tid,
                **self.args,
            )

    def test_preview_warns_about_failed_uploads(self):
        self.provider.fail_upload_names = {"c.txt"}

        self.svc.upload_files(
            [self.make_file("c.txt")],
            transfer_id=self.tid,
        )

        self.assertIn(
            "warning",
            self.preview(),
        )


class LinkStatusTests(Base):

    def setUp(self):
        super().setUp()

        self.tid = self.svc.upload_files([
            self.make_file("a.txt")
        ])["transfer_id"]

    def test_link_before_and_after_send(self):
        self.assertIn(
            "Not shared yet",
            self.svc.link(self.tid)["note"],
        )

        args = {
            "recipients": ["x@example.com"]
        }

        token = self.svc.send(
            self.tid,
            **args,
        )["confirmation_token"]

        self.svc.send(
            self.tid,
            **args,
            confirmation_token=token,
        )

        info = self.svc.link(self.tid)

        self.assertEqual(
            info["shared_with"],
            ["x@example.com"],
        )

        self.assertIn(
            "restricted",
            info["note"],
        )

    def test_status_includes_live_remote(self):
        args = {
            "recipients": ["x@example.com"]
        }

        token = self.svc.send(
            self.tid,
            **args,
        )["confirmation_token"]

        self.svc.send(
            self.tid,
            **args,
            confirmation_token=token,
        )

        status = self.svc.status(self.tid)

        self.assertEqual(
            status["state"],
            "sent",
        )

        self.assertEqual(
            status["remote"]["shared_with"],
            ["x@example.com"],
        )

        self.assertFalse(
            status["awaiting_confirmation"]
        )

    def test_status_awaiting_confirmation(self):
        self.svc.send(
            self.tid,
            recipients=["x@example.com"],
        )

        self.assertTrue(
            self.svc.status(self.tid)["awaiting_confirmation"]
        )

    def test_status_survives_remote_error(self):
        self.provider.describe_error = "network down"

        status = self.svc.status(self.tid)

        self.assertEqual(
            status["remote_check_error"],
            "network down",
        )

        self.assertEqual(
            status["state"],
            "uploaded",
        )

    def test_status_detects_deleted_remote(self):
        transfer = self.store.get(self.tid)

        del self.provider.items[transfer.container_id]

        self.assertIn(
            "warning",
            self.svc.status(self.tid),
        )

    def test_status_caps_and_flags_long_recipient_lists(self):
        transfer = self.store.get(self.tid)

        transfer.recipients_sent = [
            f"u{i}@example.com"
            for i in range(30)
        ]

        self.store.save(transfer)

        status = self.svc.status(self.tid)

        self.assertEqual(
            len(status["recipients_sent"]),
            20,
        )

        self.assertEqual(
            status["recipients_sent_total"],
            30,
        )

        self.assertTrue(
            status["recipients_sent_truncated"]
        )

    def test_unknown_transfer(self):
        for fn in (
            self.svc.link,
            self.svc.status,
        ):
            with self.assertRaises(NotFoundError):
                fn("missing")


class PersistenceTests(Base):

    def test_state_survives_restart(self):
        tid = self.svc.upload_files([
            self.make_file("a.txt")
        ])["transfer_id"]

        svc2 = TransferService(
            self.provider,
            self.settings,
            TransferStore(self.settings.state_path),
        )

        self.assertEqual(
            svc2.status(tid)["files"]["uploaded"],
            1,
        )

    def test_corrupt_state_file_does_not_crash(self):
        self.settings.state_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.settings.state_path.write_text("{not json")

        store = TransferStore(
            self.settings.state_path
        )

        self.assertIsNone(store.get("x"))

    def test_state_file_is_valid_json(self):
        self.svc.upload_files([
            self.make_file("a.txt")
        ])

        json.loads(
            self.settings.state_path.read_text()
        )


if __name__ == "__main__":
    unittest.main()