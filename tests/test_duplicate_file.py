import hashlib
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from duplicate_file import (
    ScanCancelled,
    collect_duplicates,
    format_report,
    get_file_hash,
    write_report,
)


class DuplicateFileTests(unittest.TestCase):
    def test_get_file_hash_matches_hashlib(self):
        with TemporaryDirectory() as raw:
            p = Path(raw) / "a.bin"
            data = b"hello world"
            p.write_bytes(data)
            self.assertEqual(get_file_hash(str(p), "sha256"), hashlib.sha256(data).hexdigest())

    def test_get_file_hash_invalid_algorithm_returns_empty(self):
        with TemporaryDirectory() as raw:
            p = Path(raw) / "a.bin"
            p.write_bytes(b"x")
            self.assertEqual(get_file_hash(str(p), "not-a-hash"), "")

    def test_collect_duplicates_detects_duplicate_files(self):
        with TemporaryDirectory() as raw:
            d = Path(raw) / "scan"
            d.mkdir()
            (d / "one.txt").write_text("same")
            (d / "two.txt").write_text("same")
            (d / "three.txt").write_text("different")
            hashes, file_count, elapsed = collect_duplicates(
                str(d), recursive=True, min_size_bytes=1
            )
            self.assertEqual(file_count, 3)
            self.assertGreaterEqual(elapsed, 0)
            self.assertTrue(any(len(paths) == 2 for paths in hashes.values()))

    def test_format_report_includes_duplicate_section(self):
        with TemporaryDirectory() as raw:
            h = {"deadbeef": [str(Path(raw) / "a"), str(Path(raw) / "b")]}
            report = format_report(raw, True, h, file_count=2, elapsed=0.01)
            self.assertIn("Duplicate files (2 copies):", report)

    def test_write_report_creates_file(self):
        with TemporaryDirectory() as raw:
            out = Path(raw) / "report.txt"
            write_report(str(out), "hello")
            self.assertTrue(out.exists())
            self.assertEqual(out.read_text(encoding="utf-8"), "hello")

    def test_progress_callback_receives_messages(self):
        with TemporaryDirectory() as raw:
            d = Path(raw) / "scan"
            d.mkdir()
            (d / "one.txt").write_text("same")
            (d / "two.txt").write_text("same")
            messages: list[str] = []
            buf = io.StringIO()
            with redirect_stdout(buf):
                collect_duplicates(
                    str(d),
                    recursive=True,
                    min_size_bytes=1,
                    progress_callback=messages.append,
                )
            self.assertTrue(messages)
            self.assertTrue(any("Scanning:" in m for m in messages))
            self.assertEqual(buf.getvalue(), "")

    def test_cancel_event_stops_scan(self):
        with TemporaryDirectory() as raw:
            d = Path(raw) / "scan"
            d.mkdir()
            (d / "one.txt").write_text("same")
            (d / "two.txt").write_text("same")
            cancel = Event()
            cancel.set()
            with self.assertRaises(ScanCancelled):
                collect_duplicates(
                    str(d),
                    recursive=True,
                    min_size_bytes=1,
                    cancel_event=cancel,
                )


if __name__ == "__main__":
    unittest.main()
