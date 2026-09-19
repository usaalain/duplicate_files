"""Find and report duplicate files in a folder.

Read-only: never deletes, moves, or overwrites scanned files.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import time
from collections import defaultdict
from pathlib import Path
from threading import Event
from typing import Callable


class ScanCancelled(Exception):
    """Raised when a scan is stopped via cancel_event."""


def format_size(num_bytes: int) -> str:
    """Format a byte count for display (B, KB, or MB)."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        kb = num_bytes / 1024
        return f"{kb:.1f} KB" if kb < 10 else f"{kb:.0f} KB"
    mb = num_bytes / (1024 * 1024)
    return f"{mb:.2f} MB" if mb < 10 else f"{mb:.1f} MB"


def get_file_hash(filepath: str, hash_algorithm: str = "sha256", chunk_size: int = 8192) -> str:
    """Calculate hash of a file's content."""
    try:
        hash_obj = hashlib.new(hash_algorithm)
    except (ValueError, TypeError):
        return ""

    try:
        with open(filepath, "rb") as f:
            while chunk := f.read(chunk_size):
                hash_obj.update(chunk)
        return hash_obj.hexdigest()
    except (PermissionError, OSError):
        return ""


def collect_duplicates(
    folder_path: str,
    recursive: bool = True,
    min_size_bytes: int = 1,
    progress_callback: Callable[[str], None] | None = None,
    cancel_event: Event | None = None,
    stats: dict | None = None,
) -> tuple[dict[str, list[str]], int, float]:
    """Scan a folder and group readable files by content hash.

    If stats is provided, it is filled with skipped_small and min_size_bytes.
    """
    if not os.path.isdir(folder_path):
        raise NotADirectoryError(f"'{folder_path}' is not a valid directory")

    def log(message: str) -> None:
        if progress_callback:
            progress_callback(message)
        else:
            print(message)

    def check_cancel() -> None:
        if cancel_event is not None and cancel_event.is_set():
            raise ScanCancelled()

    log(f"Scanning: {folder_path}")
    log(f"Recursive: {'Yes' if recursive else 'No'}")
    log("-" * 65)

    hash_to_files: dict[str, list[str]] = defaultdict(list)
    file_count = 0
    skipped_small = 0
    start_time = time.time()

    path_iter = Path(folder_path).rglob("*") if recursive else Path(folder_path).glob("*")

    for path in path_iter:
        check_cancel()
        if not path.is_file():
            continue

        file_count += 1
        try:
            size = path.stat().st_size
        except OSError:
            continue

        if size < min_size_bytes:
            skipped_small += 1
            continue

        file_hash = get_file_hash(str(path))
        if file_hash:
            hash_to_files[file_hash].append(str(path))

        if file_count % 500 == 0:
            log(f"  Processed {file_count} files...")

    elapsed = time.time() - start_time
    if stats is not None:
        stats["skipped_small"] = skipped_small
        stats["min_size_bytes"] = min_size_bytes
    return dict(hash_to_files), file_count, elapsed


def format_report(
    folder_path: str,
    recursive: bool,
    hash_to_files: dict[str, list[str]],
    file_count: int,
    elapsed: float,
    min_size_bytes: int | None = None,
    skipped_small: int = 0,
) -> str:
    """Build a human-readable duplicate report (no file changes)."""
    lines = [
        f"Folder: {folder_path}",
        f"Recursive: {'Yes' if recursive else 'No'}",
        f"Scan completed in {elapsed:.2f} seconds",
        f"Total files checked: {file_count}",
        f"Unique hashes found: {len(hash_to_files)}",
    ]
    if min_size_bytes is not None:
        lines.append(f"Min size: {min_size_bytes} bytes")
    if skipped_small:
        lines.append(f"Skipped below min size: {skipped_small}")
    lines.append("=" * 65)

    duplicates_found = False
    for _file_hash, paths in hash_to_files.items():
        if len(paths) > 1:
            duplicates_found = True
            lines.append("")
            lines.append(f"Duplicate files ({len(paths)} copies):")
            for i, p in enumerate(paths, 1):
                try:
                    size_note = f"  ({format_size(Path(p).stat().st_size)})"
                except OSError:
                    size_note = ""
                lines.append(f"  {i}. {p}{size_note}")
            lines.append("-" * 65)

    if not duplicates_found:
        lines.append("")
        lines.append("No duplicate files found.")

    return "\n".join(lines) + "\n"


def write_report(report_path: str, content: str) -> None:
    """Write a report next to the script or at an explicit path."""
    dest = Path(report_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(content, encoding="utf-8")


def find_duplicates(folder_path: str, recursive: bool = True, min_size_bytes: int = 1) -> None:
    """Find and print duplicate files in the given folder (CLI helper)."""
    stats: dict = {}
    try:
        hash_to_files, file_count, elapsed = collect_duplicates(
            folder_path=folder_path,
            recursive=recursive,
            min_size_bytes=min_size_bytes,
            stats=stats,
        )
    except NotADirectoryError as exc:
        print(f"Error: {exc}")
        return

    print()
    print(
        format_report(
            folder_path,
            recursive,
            hash_to_files,
            file_count,
            elapsed,
            min_size_bytes=min_size_bytes,
            skipped_small=int(stats.get("skipped_small", 0)),
        ),
        end="",
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Find duplicate files by content hash. Read-only; does not delete files."
    )
    parser.add_argument(
        "folder",
        nargs="?",
        default=None,
        help="Folder to scan. If omitted, uses --default-folder or prompts once.",
    )
    parser.add_argument(
        "--default-folder",
        default=str(Path.home() / "Downloads"),
        help="Fallback folder when none is passed (default: your Downloads folder).",
    )
    parser.add_argument(
        "--no-recursive",
        action="store_true",
        help="Only scan the top-level folder, not subfolders.",
    )
    parser.add_argument(
        "--min-size",
        type=int,
        default=1024,
        help="Ignore files smaller than this many bytes (default: 1024).",
    )
    parser.add_argument(
        "--report",
        metavar="FILE",
        help="Write the same report to this text file.",
    )
    parser.add_argument(
        "--pause",
        action="store_true",
        help="Wait for Enter before exiting (old interactive behavior).",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Open the desktop window instead of scanning from the command line.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.gui:
        try:
            from gui import run_gui
        except ImportError as exc:
            print(
                "Error: tkinter is required for --gui. "
                "On Windows, install Python from python.org (tcl/tk included). "
                "On Debian/Ubuntu: sudo apt install python3-tk",
                file=sys.stderr,
            )
            print(f"({exc})", file=sys.stderr)
            return 1

        run_gui()
        return 0

    recursive = not args.no_recursive
    folder = args.folder
    if not folder:
        if sys.stdin.isatty():
            typed = input(
                f"Enter folder path (Enter = default):\n  {args.default_folder}\n  → "
            ).strip()
            folder = typed or args.default_folder
        else:
            folder = args.default_folder

    print("Duplicate File Finder")
    print("=====================\n")

    stats: dict = {}
    try:
        hash_to_files, file_count, elapsed = collect_duplicates(
            folder_path=folder,
            recursive=recursive,
            min_size_bytes=args.min_size,
            stats=stats,
        )
    except NotADirectoryError as exc:
        print(f"Error: {exc}")
        return 1

    report = format_report(
        folder,
        recursive,
        hash_to_files,
        file_count,
        elapsed,
        min_size_bytes=args.min_size,
        skipped_small=int(stats.get("skipped_small", 0)),
    )
    print()
    print(report, end="")

    if args.report:
        write_report(args.report, report)
        print(f"\nReport saved to: {Path(args.report).resolve()}")

    if args.pause and sys.stdin.isatty():
        input("\nPress Enter to exit...")

    has_duplicates = any(len(paths) > 1 for paths in hash_to_files.values())
    return 2 if has_duplicates else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n\nCancelled by user.")
        sys.exit(130)
    except Exception as exc:
        print(f"\nError: {exc}")
        sys.exit(1)
