import tempfile
import unittest
from pathlib import Path

from file_transfer_mcp.errors import NotFoundError, ValidationError
from file_transfer_mcp.validation import (
    clean_text,
    validate_emails,
    validate_local_path,
)


class EmailTests(unittest.TestCase):

    def test_valid_normalized_and_deduped(self):
        out = validate_emails(
            [
                "Student@Example.com",
                " student@example.com ",
                "a.b@c.co.il",
            ],
            5,
        )

        self.assertEqual(
            out,
            [
                "student@example.com",
                "a.b@c.co.il",
            ],
        )

    def test_invalid_rejected(self):
        for bad in [
            "nope",
            "a@b",
            "a b@c.com",
            "@c.com",
            "a@",
            "",
        ]:
            with self.assertRaises(ValidationError, msg=bad):
                validate_emails([bad], 5)

    def test_empty_and_string_rejected(self):
        with self.assertRaises(ValidationError):
            validate_emails([], 5)

        with self.assertRaises(ValidationError):
            validate_emails("a@b.com", 5)

    def test_limit(self):
        with self.assertRaises(ValidationError):
            validate_emails(
                [f"u{i}@x.com" for i in range(6)],
                5,
            )


class TextTests(unittest.TestCase):

    def test_none_becomes_empty(self):
        self.assertEqual(
            clean_text(None, "x", 10),
            "",
        )

    def test_control_chars_removed(self):
        self.assertEqual(
            clean_text("hi\x00 there\x07", "x", 50),
            "hi there",
        )

    def test_single_line_enforced(self):
        with self.assertRaises(ValidationError):
            clean_text(
                "a\nb",
                "subject",
                50,
                single_line=True,
            )

    def test_too_long(self):
        with self.assertRaises(ValidationError):
            clean_text("x" * 11, "x", 10)

    def test_hebrew_ok(self):
        self.assertEqual(
            clean_text("שלום עולם", "x", 50),
            "שלום עולם",
        )


class PathTests(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.root = self.tmp / "data"
        self.root.mkdir()

        (self.root / "a.txt").write_text("x")
        (self.root / "sub").mkdir()
        (self.tmp / "outside.txt").write_text("secret")

    def v(self, path, want="file", sensitive=()):
        return validate_local_path(
            str(path),
            [self.root],
            sensitive,
            want=want,
        )

    def test_ok_file_and_dir(self):
        self.assertEqual(
            self.v(self.root / "a.txt"),
            self.root / "a.txt",
        )

        self.assertEqual(
            self.v(self.root / "sub", want="dir"),
            self.root / "sub",
        )

    def test_missing(self):
        with self.assertRaises(NotFoundError):
            self.v(self.root / "nope.txt")

    def test_wrong_kind(self):
        with self.assertRaises(ValidationError):
            self.v(self.root / "sub", want="file")

        with self.assertRaises(ValidationError):
            self.v(self.root / "a.txt", want="dir")

    def test_outside_allowed_root(self):
        with self.assertRaises(ValidationError):
            self.v(self.tmp / "outside.txt")

    def test_traversal_blocked(self):
        with self.assertRaises(ValidationError):
            self.v(
                self.root / ".." / "outside.txt"
            )

    def test_symlink_to_file_inside_allowed_root_is_blocked(self):
        link = self.root / "internal-link.txt"
        link.symlink_to(self.root / "a.txt")

        with self.assertRaises(ValidationError):
            self.v(link)

    def test_symlink_escape_blocked(self):
        link = self.root / "link.txt"
        link.symlink_to(self.tmp / "outside.txt")

        with self.assertRaises(ValidationError):
            self.v(link)

    def test_relative_rejected(self):
        with self.assertRaises(ValidationError):
            self.v("a.txt")

    def test_sensitive_file_blocked(self):
        with self.assertRaises(ValidationError):
            self.v(
                self.root / "a.txt",
                sensitive=[self.root / "a.txt"],
            )

    def test_dir_containing_secret_blocked(self):
        with self.assertRaises(ValidationError):
            self.v(
                self.root / "sub",
                want="dir",
                sensitive=[self.root / "sub" / "token.json"],
            )


if __name__ == "__main__":
    unittest.main()