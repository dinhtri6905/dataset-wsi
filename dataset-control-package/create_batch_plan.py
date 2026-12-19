#!/usr/bin/env python3
"""Create deterministic size-bounded Kaggle batch, status, and index manifests."""

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path


EXPECTED_COUNTS = {
    ("train", "LUAD"): 63, ("train", "LUSC"): 63,
    ("validation", "LUAD"): 15, ("validation", "LUSC"): 15,
    ("test", "LUAD"): 40, ("test", "LUSC"): 40,
}


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def make_plan(manifest_path, output_dir, owner, cap_gb):
    rows = read_csv(manifest_path)
    if len(rows) != 236:
        raise ValueError(f"Expected 236 manifest rows; found {len(rows)}")
    counts = {}
    for row in rows:
        key = (row["split"], row["label"])
        counts[key] = counts.get(key, 0) + 1
    if counts != EXPECTED_COUNTS:
        raise ValueError(f"Manifest class/split counts differ: {counts}")

    cap_bytes = int(cap_gb * 1_000_000_000)
    # First-fit decreasing, stable tie-break by original manifest row. This keeps
    # the number of batches low while preserving a reproducible assignment.
    bins = []
    for original_index, row in sorted(
        enumerate(rows), key=lambda item: (-int(item[1]["size_bytes"]), item[0])
    ):
        size = int(row["size_bytes"])
        if size > cap_bytes:
            raise ValueError(f"Slide exceeds the {cap_gb:g} GB batch cap: {row['file_name']}")
        for batch in bins:
            if batch["size_bytes"] + size <= cap_bytes:
                batch["rows"].append((original_index, row))
                batch["size_bytes"] += size
                break
        else:
            bins.append({"rows": [(original_index, row)], "size_bytes": size})

    batch_defs = []
    for i, batch in enumerate(bins, 1):
        batch_id = f"batch_{i:02d}"
        slug = f"tcga-lung-luad-lusc-wsi-{batch_id.replace('_', '-')}"
        batch_defs.append({
            "batch_id": batch_id,
            "title": f"TCGA Lung LUAD LUSC WSI {batch_id.replace('_', ' ').title()}",
            "dataset_ref": f"{owner}/{slug}",
            "file_count": len(batch["rows"]),
            "size_bytes": batch["size_bytes"],
            "rows": batch["rows"],
        })

    output_dir.mkdir(parents=True, exist_ok=True)
    batch_rows = []
    index_rows = []
    for batch in batch_defs:
        for original_index, row in sorted(batch["rows"], key=lambda item: item[0]):
            relpath = f"{row['split']}/{row['label']}/{row['file_name']}"
            common = {
                "batch_id": batch["batch_id"],
                "batch_title": batch["title"],
                "dataset_ref": batch["dataset_ref"],
                "batch_file_count": batch["file_count"],
                "batch_size_bytes": batch["size_bytes"],
                "file_id": row["file_id"],
                "file_name": row["file_name"],
                "split": row["split"],
                "label": row["label"],
                "patient_id": row["patient_id"],
                "tss_code": row["tss_code"],
                "source_site": row["source_site"],
                "md5": row["md5"],
                "size_bytes": row["size_bytes"],
                "dataset_path": relpath,
            }
            batch_rows.append(common)
            index_rows.append({
                "file_id": row["file_id"],
                "file_name": row["file_name"],
                "label": row["label"],
                "split": row["split"],
                "patient_id": row["patient_id"],
                "tss_code": row["tss_code"],
                "source_site": row["source_site"],
                "md5": row["md5"],
                "size_bytes": row["size_bytes"],
                "batch_id": batch["batch_id"],
                "dataset_ref": batch["dataset_ref"],
                "dataset_version": "",
                "dataset_path": relpath,
                "upload_status": "planned",
            })

    batch_fields = [
        "batch_id", "batch_title", "dataset_ref", "batch_file_count",
        "batch_size_bytes", "file_id", "file_name", "split", "label",
        "patient_id", "tss_code", "source_site", "md5", "size_bytes",
        "dataset_path",
    ]
    index_fields = [
        "file_id", "file_name", "label", "split", "patient_id", "tss_code",
        "source_site", "md5", "size_bytes", "batch_id", "dataset_ref",
        "dataset_version", "dataset_path", "upload_status",
    ]
    write_csv(output_dir / "BATCH_MANIFEST.csv", batch_fields, batch_rows)
    write_csv(output_dir / "DATASET_INDEX.csv", index_fields, index_rows)

    status = {
        "schema_version": 1,
        "owner": owner,
        "batch_manifest": "BATCH_MANIFEST.csv",
        "dataset_index": "DATASET_INDEX.csv",
        "max_batch_size_bytes": cap_bytes,
        "expected_wsi_count": len(rows),
        "expected_size_bytes": sum(int(row["size_bytes"]) for row in rows),
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "batches": [
            {
                "batch_id": b["batch_id"],
                "dataset_ref": b["dataset_ref"],
                "title": b["title"],
                "expected_file_count": b["file_count"],
                "expected_size_bytes": b["size_bytes"],
                "status": "pending",
                "verified_file_count": 0,
                "dataset_version": None,
                "archive_size_bytes": None,
                "stored_bytes": 0,
                "last_checked_utc": None,
                "error": None,
            }
            for b in batch_defs
        ],
    }
    (output_dir / "BATCH_STATUS.json").write_text(
        json.dumps(status, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Created {len(batch_defs)} deterministic batches ({cap_gb:g} GB cap).")
    for b in batch_defs:
        print(f"{b['batch_id']}: {b['file_count']} WSI, {b['size_bytes']/1e9:.3f} GB, {b['dataset_ref']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--owner", default="dinhtri950")
    parser.add_argument("--cap-gb", type=float, default=15.0)
    args = parser.parse_args()
    make_plan(args.manifest, args.output_dir, args.owner, args.cap_gb)


if __name__ == "__main__":
    main()
