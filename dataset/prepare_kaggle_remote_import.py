#!/usr/bin/env python3
"""Create batched GDC archive URLs for importing selected TCGA SVS files to Kaggle."""

import argparse
import csv
from collections import defaultdict
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("DATASET_MANIFEST.csv"))
    parser.add_argument("--output", type=Path, default=Path(__file__).with_name("KAGGLE_REMOTE_FILES.csv"))
    parser.add_argument("--batch-size", type=int, default=10,
                        help="GDC UUIDs per tar.gz URL; default 10 keeps GET requests modest.")
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 10:
        raise SystemExit("--batch-size must be between 1 and 10.")

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    required = {"label", "split", "file_id", "file_name", "md5", "size_bytes"}
    if not rows or not required.issubset(rows[0]):
        raise SystemExit(f"Manifest thiếu cột: {sorted(required - set(rows[0] if rows else []))}")
    ids = [r["file_id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("Manifest có file_id trùng.")
    if any(not r["file_name"].lower().endswith(".svs") for r in rows):
        raise SystemExit("Manifest có file không phải .svs.")

    file_urls = args.output.with_name("KAGGLE_FILE_URLS.csv")
    with file_urls.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["label", "split", "file_id", "file_name", "url", "md5", "size_bytes"])
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "label": row["label"],
                "split": row["split"],
                "file_id": row["file_id"],
                "file_name": row["file_name"],
                "url": f"https://api.gdc.cancer.gov/data/{row['file_id']}",
                "md5": row["md5"],
                "size_bytes": row["size_bytes"],
            })

    by_split_class = defaultdict(list)
    for row in rows:
        by_split_class[(row["split"], row["label"])].append(row)
    batches = []
    for split in ("train", "validation", "test"):
        for label in ("LUAD", "LUSC"):
            members = by_split_class[(split, label)]
            for start in range(0, len(members), args.batch_size):
                chunk = members[start:start + args.batch_size]
                index = len(batches) + 1
                ids = [row["file_id"] for row in chunk]
                url = "https://api.gdc.cancer.gov/data/" + ",".join(ids)
                batches.append({
                    "batch_id": f"batch_{index:02d}", "split": split, "label": label,
                    "file_count": len(chunk), "expected_size_bytes": sum(int(row["size_bytes"]) for row in chunk),
                    "expected_size_gb": f"{sum(int(row['size_bytes']) for row in chunk) / 1e9:.3f}",
                    "file_ids": ";".join(ids), "url": url,
                })

    with args.output.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["batch_id", "split", "label", "file_count", "expected_size_bytes",
                                                "expected_size_gb", "file_ids", "url"])
        writer.writeheader()
        writer.writerows(batches)
    urls_path = args.output.with_name("KAGGLE_REMOTE_URLS.txt")
    urls_path.write_text("\n".join(batch["url"] for batch in batches) + "\n", encoding="utf-8")
    contents_path = args.output.with_name("KAGGLE_ARCHIVE_CONTENTS.csv")
    with contents_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["batch_id", "split", "label", "file_id", "file_name", "md5", "size_bytes"])
        writer.writeheader()
        for batch in batches:
            for file_id in batch["file_ids"].split(";"):
                row = next(item for item in rows if item["file_id"] == file_id)
                writer.writerow({"batch_id": batch["batch_id"], "split": batch["split"], "label": batch["label"],
                                 "file_id": row["file_id"], "file_name": row["file_name"], "md5": row["md5"],
                                 "size_bytes": row["size_bytes"]})
    smoke_rows = sorted(rows, key=lambda row: int(row["size_bytes"]))[:2]
    smoke_url_path = args.output.with_name("KAGGLE_REMOTE_SMOKE_URL.txt")
    smoke_url_path.write_text(
        "https://api.gdc.cancer.gov/data/" + ",".join(row["file_id"] for row in smoke_rows) + "\n",
        encoding="utf-8",
    )
    smoke_map_path = args.output.with_name("KAGGLE_REMOTE_SMOKE_FILES.csv")
    with smoke_map_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["file_id", "file_name", "md5", "size_bytes"])
        writer.writeheader()
        writer.writerows({key: row[key] for key in writer.fieldnames} for row in smoke_rows)
    print(f"Wrote {len(batches)} batched GDC archive URLs to {args.output}")
    print(f"Wrote {len(rows)} individual file URLs to {file_urls}")
    print(f"Wrote newline-separated archive URLs to {urls_path}")
    print(f"Wrote archive-to-file mapping to {contents_path}")
    print(f"Wrote a two-file smoke-test archive URL to {smoke_url_path} ({sum(int(r['size_bytes']) for r in smoke_rows) / 1e6:.1f} MB expected)")
    print(f"Expected total: {sum(int(r['size_bytes']) for r in rows) / 1e9:.2f} GB (decimal)")


if __name__ == "__main__":
    main()
