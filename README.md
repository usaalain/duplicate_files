# Duplicate File Finder

Find and report duplicate files in a folder by content hash.

This tool is **read-only**. It never deletes, moves, or overwrites the files it scans.

## Desktop GUI

Open a folder picker, scan, view duplicate groups, save a report, and open files in Explorer. Still read-only.

```powershell
py -3 gui.py
py -3 duplicate_file.py --gui
```

On Linux/macOS:

```bash
python3 gui.py
python3 duplicate_file.py --gui
```

## Command line

```powershell
py -3 duplicate_file.py "C:\path\to\folder"
py -3 duplicate_file.py "C:\path\to\folder" --report duplicates-report.txt
```

Options:

- `--no-recursive` — top-level folder only
- `--min-size 1024` — ignore files smaller than this many bytes
- `--report FILE` — write the same report to a text file
- `--pause` — wait for Enter before exiting
- `--gui` — open the desktop window instead of the CLI scan

Exit codes: `0` no duplicates, `2` duplicates found, `1` error.

## How to verify

```bash
python3 tests/test_duplicate_file.py
```

CLI check with a tiny fixture folder of two identical files and one unique file:

```bash
python3 duplicate_file.py ./testdata --min-size 1 --report ./duplicates-report.txt
```
