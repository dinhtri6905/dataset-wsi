#!/usr/bin/env python3
"""Download and verify one size-bounded WSI batch for its own Kaggle Dataset."""

import argparse
import csv
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

import build_kaggle_wsi_dataset as common


COPY_FILES = (
    "DATASET_MANIFEST.csv",
    "BATCH_MANIFEST.csv",
    "SITE_SPLIT_AUDIT.csv",
    "TCGA_Lung_patient_splits.csv",
    "TCGA_TSS_site_map.csv",
)


def read_csv(path):
    return common.load_csv(path)


def verify_file(path, row):
    return (
        path.is_file()
        and path.stat().st_size == int(row["size_bytes"])
        and common.md5sum(path).lower() == row["md5"].lower()
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--batch-manifest", required=True, type=Path)
    parser.add_argument("--batch-id", required=True)
    parser.add_argument("--control-root", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    parser.add_argument("--dtt-client-root", type=Path, default=Path("/tmp/tcga_lung_gdc_client"))
    parser.add_argument("--dtt-download-root", required=True, type=Path)
    parser.add_argument("--margin-gb", type=float, default=2.0)
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()

    all_rows = read_csv(args.manifest)
    if len(all_rows) != 236:
        raise SystemExit(f"Expected 236 canonical manifest rows, found {len(all_rows)}")
    by_id = {row["file_id"]: row for row in all_rows}
    assignments = read_csv(args.batch_manifest)
    batch_rows = [row for row in assignments if row["batch_id"] == args.batch_id]
    if not batch_rows:
        raise SystemExit(f"Unknown or empty batch ID: {args.batch_id}")

    metadata = batch_rows[0]
    expected_ref = metadata["dataset_ref"]
    expected_title = metadata["batch_title"]
    batch_total = len({row["batch_id"] for row in assignments})
    expected_ids = set()
    selected_rows = []
    expected_size = 0
    for assignment in batch_rows:
        file_id = assignment["file_id"]
        if file_id in expected_ids:
            raise SystemExit(f"Duplicate UUID in batch manifest: {file_id}")
        expected_ids.add(file_id)
        row = by_id.get(file_id)
        if row is None:
            raise SystemExit(f"Batch contains UUID absent from canonical manifest: {file_id}")
        for field in ("file_name", "split", "label", "md5", "size_bytes"):
            if assignment[field] != row[field]:
                raise SystemExit(f"Batch/canonical manifest mismatch for {file_id} field {field}")
        if assignment["dataset_ref"] != expected_ref or assignment["batch_title"] != expected_title:
            raise SystemExit(f"Inconsistent dataset metadata in batch {args.batch_id}")
        selected_rows.append(row)
        expected_size += int(row["size_bytes"])

    if len(selected_rows) != int(metadata["batch_file_count"]):
        raise SystemExit(f"{args.batch_id} file count does not match BATCH_MANIFEST.csv")
    if expected_size != int(metadata["batch_size_bytes"]):
        raise SystemExit(f"{args.batch_id} byte total does not match BATCH_MANIFEST.csv")

    existing_ids = set()
    missing_rows = []
    missing_bytes = 0
    for row in selected_rows:
        destination = args.output_root / row["split"] / row["label"] / row["file_name"]
        if destination.exists():
            if not verify_file(destination, row):
                raise SystemExit(f"Existing staged file failed size/MD5 verification: {destination}")
            existing_ids.add(row["file_id"])
        else:
            missing_rows.append(row)
            missing_bytes += int(row["size_bytes"])

    max_missing_bytes = max((int(row["size_bytes"]) for row in missing_rows), default=0)
    probe = args.output_root
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    free_bytes = shutil.disk_usage(probe).free
    # Staging files stay in place while the near-uncompressed ZIP is written,
    # so scratch needs room for both the WSI and the completed archive.
    required = missing_bytes + expected_size + max_missing_bytes + int(args.margin_gb * 1e9)
    print(f"Batch: {args.batch_id} -> {expected_ref}")
    print(f"Images: {len(selected_rows)}; source size: {expected_size / 1e9:.3f} GB")
    print(f"Scratch path: {probe}; free: {free_bytes / 1e9:.2f} GB")
    print(f"Required estimate: {required / 1e9:.2f} GB (missing WSI + full batch archive + largest WSI + margin)")
    if free_bytes < required:
        raise SystemExit("Insufficient scratch space; no download started.")
    if args.preflight_only:
        print("Batch preflight passed.")
        return 0

    args.output_root.mkdir(parents=True, exist_ok=True)
    for row in selected_rows:
        (args.output_root / row["split"] / row["label"]).mkdir(parents=True, exist_ok=True)
    for partial in args.output_root.rglob("*.svs.partial"):
        partial.unlink(missing_ok=True)

    for name in COPY_FILES:
        source = args.control_root / name
        if source.is_file():
            shutil.copy2(source, args.output_root / name)

    kaggle_metadata = {
        "title": expected_title,
        "id": expected_ref,
        "licenses": [{"name": "other"}],
        "description": (
            f"Private batch {args.batch_id} of {batch_total} for the TCGA LUAD/LUSC WSI cohort. "
            f"Contains {len(selected_rows)} GDC diagnostic SVS files ({expected_size} bytes). "
            "See BATCH_MANIFEST.csv and DATASET_MANIFEST.csv for patient-disjoint and "
            "source-site-disjoint split assignments."
        ),
    }
    (args.output_root / "dataset-metadata.json").write_text(
        json.dumps(kaggle_metadata, indent=2) + "\n", encoding="utf-8"
    )

    if missing_rows:
        args.dtt_download_root.mkdir(parents=True, exist_ok=True)
        dtt_manifest = args.dtt_download_root / "pending_wsi_manifest.tsv"
        common.write_dtt_manifest(dtt_manifest, missing_rows)
        session = common.make_session()
        try:
            dtt_client = common.get_gdc_client(args.dtt_client_root, session)
        finally:
            session.close()

        download_root = args.dtt_download_root / "downloads"
        download_root.mkdir(parents=True, exist_ok=True)
        command = [
            str(dtt_client), "download",
            "--manifest", str(dtt_manifest),
            "--dir", str(download_root),
            "--retry-amount", "10",
            "--wait-time", "10",
            "--n-processes", "2",
            "--save-interval", "268435456",
            "--color_off",
        ]
        print(f"Downloading {len(missing_rows)} missing files with resumable GDC DTT.", flush=True)
        subprocess.run(command, check=True)

        for row in missing_rows:
            file_id = row["file_id"]
            candidates = [
                p for p in download_root.rglob(row["file_name"])
                if p.is_file() and file_id in p.parts
            ]
            if len(candidates) != 1:
                raise RuntimeError(
                    f"GDC DTT returned {len(candidates)} copies of {row['file_name']} ({file_id})"
                )
            source = candidates[0]
            if not verify_file(source, row):
                raise RuntimeError(f"GDC DTT output failed size/MD5 verification: {row['file_name']}")
            destination = args.output_root / row["split"] / row["label"] / row["file_name"]
            shutil.move(str(source), str(destination))
            existing_ids.add(file_id)
            print(f"Verified {row['split']}/{row['label']}/{row['file_name']}", flush=True)

    staged = []
    for row in selected_rows:
        path = args.output_root / row["split"] / row["label"] / row["file_name"]
        if not verify_file(path, row):
            raise RuntimeError(f"Batch output failed size/MD5 verification: {path}")
        staged.append(path)
    if len(staged) != len(expected_ids):
        raise RuntimeError(f"Expected {len(expected_ids)} staged images, found {len(staged)}")

    # Kaggle's --dir-mode zip uploads a directory as an opaque archive instead
    # of exposing its children as folders in /kaggle/input. Build the archive
    # explicitly so the Dataset has one predictable file and its internal tree
    # is exactly train/LUAD/... (etc.). The .svs files are already compressed,
    # so ZIP_STORED avoids spending hours recompressing ~15 GB per batch.
    archive_path = args.output_root / f"{args.batch_id}.zip"
    temporary_archive = archive_path.with_suffix(".zip.partial")
    temporary_archive.unlink(missing_ok=True)
    with zipfile.ZipFile(temporary_archive, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        for row in selected_rows:
            source = args.output_root / row["split"] / row["label"] / row["file_name"]
            archive.write(source, arcname=f"{row['split']}/{row['label']}/{row['file_name']}")
    temporary_archive.replace(archive_path)
    with zipfile.ZipFile(archive_path, "r") as archive:
        members = {item.filename: item.file_size for item in archive.infolist() if not item.is_dir()}
    expected_members = {row["dataset_path"]: int(row["size_bytes"]) for row in selected_rows}
    if members != expected_members:
        raise RuntimeError(f"Created archive member list/size mismatch for {args.batch_id}")
    print(f"Archive verified: {archive_path} ({archive_path.stat().st_size} bytes)")
    print(f"BATCH_READY: {args.batch_id} has {len(staged)} verified WSI at {args.output_root}")
    print(f"The root-level {archive_path.name} stores the split/class folder tree; Kaggle will expose it as an archive file.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
