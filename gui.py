"""Read-only desktop window for the duplicate file finder."""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from duplicate_file import ScanCancelled, collect_duplicates, format_report, format_size, write_report


def open_path(path: str) -> None:
    if sys.platform == "win32":
        os.startfile(path)  # type: ignore[attr-defined]
        return
    if sys.platform == "darwin":
        subprocess.run(["open", path], check=False)
        return
    subprocess.run(["xdg-open", path], check=False)


def reveal_in_file_manager(path: str) -> None:
    if sys.platform == "win32":
        subprocess.run(["explorer", f"/select,{path}"], check=False)
        return
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", path], check=False)
        return
    parent = str(Path(path).parent)
    subprocess.run(["xdg-open", parent], check=False)


class DuplicateFinderApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Duplicate File Finder")
        self.geometry("920x580")
        self.minsize(720, 420)

        self._msg_queue: queue.Queue[tuple] = queue.Queue()
        self._cancel = threading.Event()
        self._scan_thread: threading.Thread | None = None
        self._hash_to_files: dict[str, list[str]] = {}
        self._file_count = 0
        self._elapsed = 0.0
        self._last_folder = ""
        self._last_recursive = True
        self._last_min_size = 1024
        self._last_skipped_small = 0

        self._build()
        self.after(100, self._poll_queue)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build(self) -> None:
        pad = {"padx": 8, "pady": 4}

        top = ttk.Frame(self)
        top.pack(fill=tk.X, **pad)
        ttk.Label(top, text="Folder:").pack(side=tk.LEFT)
        self.folder_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.folder_var).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=6
        )
        ttk.Button(top, text="Browse…", command=self._browse).pack(side=tk.LEFT)

        opts = ttk.Frame(self)
        opts.pack(fill=tk.X, **pad)
        self.recursive_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opts, text="Include subfolders", variable=self.recursive_var).pack(
            side=tk.LEFT
        )
        ttk.Label(opts, text="Min size (bytes):").pack(side=tk.LEFT, padx=(16, 4))
        self.min_size_var = tk.StringVar(value="1024")
        ttk.Spinbox(
            opts, from_=0, to=10_000_000, increment=1024, textvariable=self.min_size_var, width=10
        ).pack(side=tk.LEFT)

        buttons = ttk.Frame(self)
        buttons.pack(fill=tk.X, **pad)
        self.scan_btn = ttk.Button(buttons, text="Scan", command=self._start_scan)
        self.scan_btn.pack(side=tk.LEFT)
        self.cancel_btn = ttk.Button(
            buttons, text="Cancel", command=self._cancel_scan, state=tk.DISABLED
        )
        self.cancel_btn.pack(side=tk.LEFT, padx=(6, 0))
        ttk.Button(buttons, text="Save report…", command=self._save_report).pack(
            side=tk.LEFT, padx=(16, 0)
        )
        ttk.Button(buttons, text="Open file", command=self._open_file).pack(
            side=tk.LEFT, padx=(16, 0)
        )
        ttk.Button(buttons, text="Show in Explorer", command=self._show_in_explorer).pack(
            side=tk.LEFT, padx=(6, 0)
        )

        self.status_var = tk.StringVar(value="Read-only: this window never deletes scanned files.")
        ttk.Label(self, textvariable=self.status_var, anchor=tk.W).pack(
            side=tk.BOTTOM, fill=tk.X, padx=8, pady=(0, 8)
        )

        mid = ttk.Frame(self)
        mid.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)
        columns = ("path", "size")
        self.tree = ttk.Treeview(mid, columns=columns, show="tree headings")
        self.tree.heading("#0", text="Group")
        self.tree.heading("path", text="Path")
        self.tree.heading("size", text="Size")
        self.tree.column("#0", width=140, stretch=False)
        self.tree.column("path", width=620)
        self.tree.column("size", width=100, stretch=False)
        yscroll = ttk.Scrollbar(mid, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(title="Choose folder to scan")
        if chosen:
            self.folder_var.set(chosen)

    def _busy(self) -> bool:
        return self._scan_thread is not None and self._scan_thread.is_alive()

    def _start_scan(self) -> None:
        if self._busy():
            return
        folder = self.folder_var.get().strip()
        if not folder:
            messagebox.showerror("Folder required", "Choose a folder to scan.")
            return
        if not Path(folder).is_dir():
            messagebox.showerror("Invalid folder", f"'{folder}' is not a valid directory.")
            return
        try:
            min_size = int(self.min_size_var.get().strip() or "1024")
        except ValueError:
            messagebox.showerror("Invalid min size", "Min size must be a whole number of bytes.")
            return
        if min_size < 0:
            messagebox.showerror("Invalid min size", "Min size cannot be negative.")
            return

        recursive = bool(self.recursive_var.get())
        self._cancel.clear()
        self._clear_tree()
        self.scan_btn.configure(state=tk.DISABLED)
        self.cancel_btn.configure(state=tk.NORMAL)
        self.status_var.set("Scanning…")

        def worker() -> None:
            stats: dict = {}
            try:
                hash_to_files, file_count, elapsed = collect_duplicates(
                    folder_path=folder,
                    recursive=recursive,
                    min_size_bytes=min_size,
                    progress_callback=lambda msg: self._msg_queue.put(("progress", msg)),
                    cancel_event=self._cancel,
                    stats=stats,
                )
            except ScanCancelled:
                self._msg_queue.put(("cancelled", None))
            except Exception as exc:
                self._msg_queue.put(("error", str(exc)))
            else:
                self._msg_queue.put(
                    (
                        "done",
                        (hash_to_files, file_count, elapsed, folder, recursive, min_size, stats),
                    )
                )

        self._scan_thread = threading.Thread(target=worker, daemon=True)
        self._scan_thread.start()

    def _cancel_scan(self) -> None:
        if self._busy():
            self._cancel.set()
            self.status_var.set("Cancelling…")

    def _poll_queue(self) -> None:
        while True:
            try:
                kind, payload = self._msg_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                self.status_var.set(str(payload).strip())
            elif kind == "cancelled":
                self._scan_finished()
                self.status_var.set("Scan cancelled.")
            elif kind == "error":
                self._scan_finished()
                self.status_var.set(f"Error: {payload}")
                messagebox.showerror("Scan failed", str(payload))
            elif kind == "done":
                hash_to_files, file_count, elapsed, folder, recursive, min_size, stats = payload
                self._hash_to_files = hash_to_files
                self._file_count = file_count
                self._elapsed = elapsed
                self._last_folder = folder
                self._last_recursive = recursive
                self._last_min_size = min_size
                skipped_small = int(stats.get("skipped_small", 0))
                self._last_skipped_small = skipped_small
                groups = [paths for paths in hash_to_files.values() if len(paths) > 1]
                self._fill_tree(groups)
                self._scan_finished()
                skipped_note = f", {skipped_small} below min size" if skipped_small else ""
                if groups:
                    group_word = "group" if len(groups) == 1 else "groups"
                    self.status_var.set(
                        f"Done in {elapsed:.2f}s — {len(groups)} duplicate {group_word} "
                        f"({file_count} files checked{skipped_note})."
                    )
                else:
                    self.status_var.set(
                        f"No duplicates. {file_count} files checked in {elapsed:.2f}s"
                        f"{skipped_note}."
                    )
        self.after(100, self._poll_queue)

    def _scan_finished(self) -> None:
        self.scan_btn.configure(state=tk.NORMAL)
        self.cancel_btn.configure(state=tk.DISABLED)

    def _clear_tree(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)

    def _fill_tree(self, groups: list[list[str]]) -> None:
        self._clear_tree()
        for i, paths in enumerate(groups, 1):
            parent = self.tree.insert(
                "",
                tk.END,
                text=f"Group {i} ({len(paths)} copies)",
                values=("", ""),
            )
            for path in paths:
                try:
                    size_note = format_size(Path(path).stat().st_size)
                except OSError:
                    size_note = ""
                self.tree.insert(parent, tk.END, text="", values=(path, size_note))
            self.tree.item(parent, open=True)

    def _selected_path(self) -> str | None:
        selected = self.tree.selection()
        if not selected:
            return None
        values = self.tree.item(selected[0], "values")
        if not values:
            return None
        path = values[0]
        return path or None

    def _save_report(self) -> None:
        if not self._last_folder:
            messagebox.showinfo("Nothing to save", "Run a scan first.")
            return
        dest = filedialog.asksaveasfilename(
            title="Save report",
            defaultextension=".txt",
            filetypes=[("Text", "*.txt"), ("All files", "*.*")],
            initialfile="duplicates-report.txt",
        )
        if not dest:
            return
        report = format_report(
            self._last_folder,
            self._last_recursive,
            self._hash_to_files,
            self._file_count,
            self._elapsed,
            min_size_bytes=self._last_min_size,
            skipped_small=self._last_skipped_small,
        )
        write_report(dest, report)
        self.status_var.set(f"Report saved to {dest}")

    def _open_file(self) -> None:
        path = self._selected_path()
        if not path:
            messagebox.showinfo("Select a file", "Select a file path in a duplicate group.")
            return
        try:
            open_path(path)
        except OSError as exc:
            messagebox.showerror("Could not open", str(exc))

    def _show_in_explorer(self) -> None:
        path = self._selected_path()
        if not path:
            messagebox.showinfo("Select a file", "Select a file path in a duplicate group.")
            return
        try:
            reveal_in_file_manager(path)
        except OSError as exc:
            messagebox.showerror("Could not open folder", str(exc))

    def _on_close(self) -> None:
        self._cancel.set()
        self.destroy()


def run_gui() -> None:
    app = DuplicateFinderApp()
    app.mainloop()


if __name__ == "__main__":
    run_gui()
