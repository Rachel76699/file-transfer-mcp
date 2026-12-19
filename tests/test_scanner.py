import tempfile
import unittest
from pathlib import Path

from file_transfer_mcp.scanner import scan_folder


class ScannerTests(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()

        root = self.tmp / "Docs"

        (root / "a" / "b").mkdir(parents=True)
        (root / "empty").mkdir()
        (root / ".git").mkdir()

        (root / ".git" / "config").write_text("x")
        (root / "top.txt").write_text("12345")
        (root / ".hidden").write_text("h")
        (root / "a" / "mid.txt").write_text("m")
        (root / "a" / "b" / "deep.txt").write_text("d")

        (self.tmp / "elsewhere").mkdir()

        (root / "linkdir").symlink_to(
            self.tmp / "elsewhere"
        )

        (root / "linkfile").symlink_to(
            root / "top.txt"
        )

        self.root = root

    def paths(self, entries):
        return sorted(
            "/".join(entry.rel_parts)
            + ("/" if entry.is_dir else "")
            for entry in entries
        )

    def test_structure_preserved(self):
        entries, skipped = scan_folder(self.root)

        self.assertEqual(
            self.paths(entries),
            [
                "Docs/",
                "Docs/a/",
                "Docs/a/b/",
                "Docs/a/b/deep.txt",
                "Docs/a/mid.txt",
                "Docs/empty/",
                "Docs/top.txt",
            ],
        )

        joined = " ".join(skipped)

        self.assertIn("symbolic link", joined)
        self.assertIn("hidden", joined)

    def test_parents_before_children(self):
        entries, _ = scan_folder(self.root)

        order = [
            "/".join(entry.rel_parts)
            for entry in entries
            if entry.is_dir
        ]

        for path in order:
            parent = (
                path.rsplit("/", 1)[0]
                if "/" in path
                else None
            )

            if parent:
                self.assertLess(
                    order.index(parent),
                    order.index(path),
                )

    def test_include_hidden(self):
        entries, _ = scan_folder(
            self.root,
            include_hidden=True,
        )

        names = self.paths(entries)

        self.assertIn("Docs/.hidden", names)
        self.assertIn("Docs/.git/config", names)

    def test_sizes(self):
        entries, _ = scan_folder(self.root)

        top = next(
            entry
            for entry in entries
            if entry.rel_parts[-1] == "top.txt"
        )

        self.assertEqual(top.size, 5)


if __name__ == "__main__":
    unittest.main()