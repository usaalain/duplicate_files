
""" This is another test. Updating file from local and pushing it to remote repo

import os
import hashlib
from collections import defaultdict
from pathlib import Path
import time



def get_file_hash(filepath: str, hash_algorithm="sha256", chunk_size=8192) -> str:
    """Calculate hash of a file's content"""
    hash_obj = hashlib.new(hash_algorithm)
    
    try:
        with open(filepath, "rb") as f:
            while chunk := f.read(chunk_size):
                hash_obj.update(chunk)
        return hash_obj.hexdigest()
    except (PermissionError, OSError):
        return ""
def find_duplicates(folder_path: str, recursive: bool = True, min_size_bytes: int = 1) -> None:
    """
    Find and report duplicate files in the given folder
    
    Args:
        folder_path: path to scan
        recursive: scan subfolders too?
        min_size_bytes: ignore files smaller than this size
    """
    if not os.path.isdir(folder_path):
        print(f"Error: '{folder_path}' is not a valid directory")
        return

    print(f"\nScanning: {folder_path}")
    print(f"Recursive: {'Yes' if recursive else 'No'}")
    print("-" * 65)

    # Group files by their hash
    hash_to_files = defaultdict(list)
    file_count = 0
    start_time = time.time()

    # Choose iterator
    if recursive:
        path_iter = Path(folder_path).rglob("*")
    else:
        path_iter = Path(folder_path).glob("*")

    for path in path_iter:
        if not path.is_file():
            continue

        file_count += 1
        size = path.stat().st_size

        if size < min_size_bytes:
            continue

        file_hash = get_file_hash(str(path))
        if file_hash:  # only if we could read the file
            hash_to_files[file_hash].append(str(path))

        # Progress feedback
        if file_count % 500 == 0:
            print(f"  Processed {file_count} files...")

    elapsed = time.time() - start_time
    print(f"\nScan completed in {elapsed:.2f} seconds")
    print(f"Total files checked: {file_count}")
    print(f"Unique hashes found: {len(hash_to_files)}")
    print("=" * 65)

    # Report duplicates
    duplicates_found = False

    for file_hash, paths in hash_to_files.items():
        if len(paths) > 1:
            duplicates_found = True
            print(f"\nDuplicate files ({len(paths)} copies):")
            for i, p in enumerate(paths, 1):
                size_mb = Path(p).stat().st_size / (1024 * 1024)
                print(f"  {i}. {p}  ({size_mb:.2f} MB)")
            print("-" * 65)

    if not duplicates_found:
        print("\nNo duplicate files found.")

def main():
    # ────────────────────────────────────────────────
    #           ←←←  Customize here  ←←←
    # ────────────────────────────────────────────────
    FOLDER_TO_SCAN = r"C:\Users\Downloads"
    # FOLDER_TO_SCAN = r"D:\Photos\2024"
    # FOLDER_TO_SCAN = str(Path.home() / "Pictures")

    RECURSIVE = True           # scan subfolders?
    IGNORE_BELOW_SIZE = 1024   # bytes (1 KB)
    # ────────────────────────────────────────────────

    print("Duplicate File Finder")
    print("=====================\n")

    folder = input(f"Enter folder path (Enter = default):\n  {FOLDER_TO_SCAN}\n  → ").strip()
    if folder:
        FOLDER_TO_SCAN = folder

    find_duplicates(
        folder_path=FOLDER_TO_SCAN,
        recursive=RECURSIVE,
        min_size_bytes=IGNORE_BELOW_SIZE
    )

    input("\nPress Enter to exit...")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nCancelled by user.")
    except Exception as e:
        print(f"\nError: {e}")



