#!/usr/bin/env python3
"""Download the 240 verified GDC SVS files into the six Kaggle split folders."""

from __future__ import annotations

import argparse
import csv
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path


PACKAGE_ROOT = Path(__file__).resolve().parent
EXPECTED_COUNTS = {
    ("train", "LUAD"): 60,
    ("train", "LUSC"): 60,
    ("validation", "LUAD"): 20,
    ("validation", "LUSC"): 20,
    ("test", "LUAD"): 40,
    ("test", "LUSC"): 40,
}
PAYLOAD_AUDITS = (
    "DATASET_MANIFEST.csv",
    "SITE_SPLIT_AUDIT.csv",
    "TCGA_Lung_patient_splits.csv",
    "TCGA_TSS_site_map.csv",
)
PACKAGE_SUPPORT_FILES = PAYLOAD_AUDITS
MANIFEST_FIELDS = [
    "label", "split", "patient_id", "tss_code", "source_site", "project",
    "file_id", "file_name", "md5", "size_bytes", "size_gib", "state",
    "access", "data_format", "data_category", "data_type",
    "experimental_strategy", "sample_type_code", "image_qc_status",
]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv_atomic(path: Path, rows: list[dict[str, str]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8-sig", newline="", dir=path.parent,
        prefix=path.name + ".", suffix=".partial", delete=False,
    ) as handle:
        temp_path = Path(handle.name)
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    temp_path.replace(path)


def md5sum(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_file(path: Path, row: dict[str, str]) -> None:
    if path.stat().st_size != int(row["size_bytes"]):
        raise RuntimeError(f"Size mismatch: {path}")
    if md5sum(path).lower() != row["md5"].lower():
        raise RuntimeError(f"MD5 mismatch: {path}")


def validate_manifest(rows: list[dict[str, str]]) -> None:
    counts: dict[tuple[str, str], int] = {}
    ids: set[str] = set()
    for row in rows:
        key = (row["split"], row["label"])
        counts[key] = counts.get(key, 0) + 1
        if row["file_id"] in ids:
            raise RuntimeError(f"Duplicate GDC file UUID: {row['file_id']}")
        ids.add(row["file_id"])
        if Path(row["file_name"]).name != row["file_name"]:
            raise RuntimeError(f"Unsafe file name in manifest: {row['file_name']}")
    if len(rows) != 240 or counts != EXPECTED_COUNTS:
        raise RuntimeError(f"Manifest does not match the 240-slide plan: {counts}")


def nearest_existing(path: Path) -> Path:
    current = path
    while not current.exists() and current != current.parent:
        current = current.parent
    return current


def copy_package_files(output_root: Path) -> None:
    for name in PACKAGE_SUPPORT_FILES:
        src = PACKAGE_ROOT / name
        dst = output_root / name
        if src.resolve() != dst.resolve():
            shutil.copy2(src, dst)


def write_gdc_manifest(path: Path, row: dict[str, str]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["id", "filename", "md5", "size", "state"],
            delimiter="\t", lineterminator="\n",
        )
        writer.writeheader()
        writer.writerow({
            "id": row["file_id"], "filename": row["file_name"],
            "md5": row["md5"], "size": row["size_bytes"], "state": row["state"],
        })


def update_output_manifest(output_root: Path, rows: list[dict[str, str]], verified_ids: set[str]) -> None:
    for row in rows:
        row["image_qc_status"] = (
            "DOWNLOADED_SIZE_MD5_VERIFIED" if row["file_id"] in verified_ids else "NOT_DOWNLOADED"
        )
    write_csv_atomic(output_root / "DATASET_MANIFEST.csv", rows, MANIFEST_FIELDS)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-root", type=Path, required=True,
        help="Clean payload root named dataset-se374 on a writable disk with at least 200 GB free.",
    )
    parser.add_argument("--gdc-client", default="gdc-client", help="gdc-client executable or full path")
    parser.add_argument("--margin-gb", type=float, default=2.0)
    args = parser.parse_args()

    rows = read_csv(PACKAGE_ROOT / "DATASET_MANIFEST.csv")
    validate_manifest(rows)
    output_root = args.output_root.expanduser().resolve()

    try:
        output_root.mkdir(parents=True, exist_ok=True)
        probe = output_root / ".write_test"
        probe.write_text("ok\n", encoding="ascii")
        probe.unlink()
    except OSError as exc:
        raise SystemExit(
            f"Output folder is not writable: {output_root}\n"
            "Mount the target drive read-write first, then retry.\n"
            f"Reason: {exc}"
        ) from exc

    valid_ids: set[str] = set()
    missing_rows = []
    for row in rows:
        target = output_root / row["split"] / row["label"] / row["file_name"]
        if target.is_file():
            verify_file(target, row)
            valid_ids.add(row["file_id"])
        else:
            missing_rows.append(row)

    free_bytes = shutil.disk_usage(nearest_existing(output_root)).free
    missing_bytes = sum(int(row["size_bytes"]) for row in missing_rows)
    largest_missing = max((int(row["size_bytes"]) for row in missing_rows), default=0)
    required_bytes = missing_bytes + largest_missing + int(args.margin_gb * 1_000_000_000)
    print(f"Output folder: {output_root}")
    print(f"Already verified: {len(valid_ids)}/240 slides")
    print(f"Free space: {free_bytes / 1e9:.2f} GB; estimated need: {required_bytes / 1e9:.2f} GB")
    if free_bytes < required_bytes:
        raise SystemExit("Insufficient free space; no GDC downloads were started.")
    if not missing_rows:
        copy_package_files(output_root)
        update_output_manifest(output_root, rows, valid_ids)
        print("All 240 slides already pass size and MD5 checks.")
        return 0

    client = shutil.which(args.gdc_client) if not Path(args.gdc_client).is_file() else args.gdc_client
    if not client:
        raise SystemExit(
            "gdc-client was not found. Install the GDC Data Transfer Tool 2.3 or pass "
            "--gdc-client /path/to/gdc-client."
        )

    copy_package_files(output_root)
    for split in ("train", "validation", "test"):
        for label in ("LUAD", "LUSC"):
            (output_root / split / label).mkdir(parents=True, exist_ok=True)
    update_output_manifest(output_root, rows, valid_ids)
    cache_root = output_root.parent / f".{output_root.name}.gdc_download"
    manifests_root = cache_root / "manifests"
    manifests_root.mkdir(parents=True, exist_ok=True)

    for index, row in enumerate(missing_rows, start=1):
        destination = output_root / row["split"] / row["label"] / row["file_name"]
        if destination.is_file():
            verify_file(destination, row)
            valid_ids.add(row["file_id"])
            continue
        one_manifest = manifests_root / f"{row['file_id']}.tsv"
        write_gdc_manifest(one_manifest, row)
        command = [
            str(client), "download", "--manifest", str(one_manifest),
            "--dir", str(cache_root), "--retry-amount", "10", "--wait-time", "10",
            "--n-processes", "1", "--save-interval", "67108864", "--color_off",
        ]
        print(
            f"[{index}/{len(missing_rows)}] {row['split']}/{row['label']}/{row['file_name']} "
            f"({int(row['size_bytes']) / 1e9:.3f} GB)", flush=True,
        )
        subprocess.run(command, check=True)
        matches = [path for path in cache_root.rglob(row["file_name"]) if path.is_file()]
        if len(matches) != 1:
            raise RuntimeError(
                f"Expected one downloaded copy of {row['file_name']}; found {len(matches)}. "
                f"Partial data remains under {cache_root} for diagnosis/resume."
            )
        source = matches[0]
        verify_file(source, row)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(destination))
        valid_ids.add(row["file_id"])
        update_output_manifest(output_root, rows, valid_ids)
        print(f"Verified and staged ({len(valid_ids)}/240): {destination}", flush=True)

    update_output_manifest(output_root, rows, valid_ids)
    print("All 240 SVS files are downloaded and match the GDC size/MD5 manifest.")
    print("Run zip_for_kaggle.py only after this message.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as exc:
        raise SystemExit(
            f"gdc-client stopped with exit code {exc.returncode}. Partial data is kept in the "
            "configured sibling download-cache folder; rerun the same command after "
            "resolving the transfer issue."
        ) from exc
