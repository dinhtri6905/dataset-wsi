#!/usr/bin/env python3
"""Resolve manifest rows to Kaggle-mounted SVS paths without copying images."""

import argparse
import csv
from pathlib import Path


EXPECTED_COUNTS = {
    ("train", "LUAD"): 63, ("train", "LUSC"): 63,
    ("validation", "LUAD"): 15, ("validation", "LUSC"): 15,
    ("test", "LUAD"): 40, ("test", "LUSC"): 40,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--image-root", required=True, type=Path,
                        help="Kaggle input mount containing the imported GDC archives.")
    parser.add_argument("--output", required=True, type=Path,
                        help="Small CSV output path, for example /kaggle/working/wsi_index.csv.")
    args = parser.parse_args()

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 236:
        raise SystemExit(f"Expected 236 manifest rows; found {len(rows)}")
    counts = {}
    for row in rows:
        key = (row["split"], row["label"])
        counts[key] = counts.get(key, 0) + 1
    if counts != EXPECTED_COUNTS:
        raise SystemExit(f"Unexpected split/class counts: {counts}")

    indexed = []
    problems = []
    for row in rows:
        matches = [path for path in args.image_root.rglob(row["file_name"])
                   if path.parent.name == row["file_id"]]
        if len(matches) != 1:
            problems.append(f"{row['file_id']}/{row['file_name']}: matches={len(matches)}")
            continue
        path = matches[0]
        if path.stat().st_size != int(row["size_bytes"]):
            problems.append(f"{path}: size={path.stat().st_size}, expected={row['size_bytes']}")
            continue
        indexed.append({**row, "image_path": str(path)})

    if problems:
        raise SystemExit("Could not resolve all WSI paths:\n" + "\n".join(problems[:30]))

    args.output.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0]) + ["image_path"]
    with args.output.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(indexed)
    print(f"Resolved {len(indexed)} WSI paths; index written to {args.output}")
    for split in ("train", "validation", "test"):
        print(f"{split}: {sum(1 for row in indexed if row['split'] == split)}")


if __name__ == "__main__":
    main()
