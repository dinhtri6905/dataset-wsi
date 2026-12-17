#!/usr/bin/env python3
"""Verify downloaded/imported WSI against the canonical manifest."""

import argparse
import csv
import hashlib
from collections import Counter
from pathlib import Path


def md5sum(path):
    digest = hashlib.md5()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--image-root", required=True, type=Path)
    parser.add_argument("--skip-md5", action="store_true", help="Check presence and size without reading file contents.")
    args = parser.parse_args()

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 236:
        raise SystemExit(f"Expected 236 manifest rows; found {len(rows)}")

    expected = Counter({("train", "LUAD"): 63, ("train", "LUSC"): 63,
                        ("validation", "LUAD"): 15, ("validation", "LUSC"): 15,
                        ("test", "LUAD"): 40, ("test", "LUSC"): 40})
    observed = Counter((r["split"], r["label"]) for r in rows)
    if observed != expected:
        raise SystemExit(f"Manifest split/class counts differ: {observed}")

    missing, bad_size, bad_md5 = [], [], []
    for i, row in enumerate(rows, 1):
        matches = list(args.image_root.rglob(row["file_name"]))
        if len(matches) != 1:
            missing.append(f"{row['file_name']} (matches={len(matches)})")
            continue
        path = matches[0]
        if path.stat().st_size != int(row["size_bytes"]):
            bad_size.append(f"{row['file_name']} ({path.stat().st_size} != {row['size_bytes']})")
            continue
        if not args.skip_md5 and md5sum(path).lower() != row["md5"].lower():
            bad_md5.append(row["file_name"])
        if i % 10 == 0 or i == len(rows):
            print(f"Checked {i}/{len(rows)}")

    for title, problems in (("missing/ambiguous", missing), ("size mismatch", bad_size), ("MD5 mismatch", bad_md5)):
        if problems:
            print(f"{title}: {len(problems)}")
            for item in problems[:20]:
                print(f"  {item}")
    if missing or bad_size or bad_md5:
        raise SystemExit("Dataset verification FAILED")
    print("Dataset verification PASSED: 236 WSI match the manifest.")


if __name__ == "__main__":
    main()
