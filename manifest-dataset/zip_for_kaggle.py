#!/usr/bin/env python3
"""Verify the local cohort and create a Kaggle-ready ZIP with its split tree."""

from __future__ import annotations

import argparse
import csv
import hashlib
import shutil
import zipfile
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
AUDIT_FILES = (
    "DATASET_MANIFEST.csv",
    "SITE_SPLIT_AUDIT.csv",
    "TCGA_Lung_patient_splits.csv",
    "TCGA_TSS_site_map.csv",
)


def read_manifest(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    counts: dict[tuple[str, str], int] = {}
    ids: set[str] = set()
    for row in rows:
        key = (row["split"], row["label"])
        counts[key] = counts.get(key, 0) + 1
        if row["file_id"] in ids:
            raise RuntimeError(f"Duplicate GDC UUID in manifest: {row['file_id']}")
        ids.add(row["file_id"])
    if len(rows) != 240 or counts != EXPECTED_COUNTS:
        raise RuntimeError(f"Manifest split counts are wrong: {counts}")
    return rows


def md5sum(path: Path) -> str:
    digest = hashlib.md5()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def nearest_existing(path: Path) -> Path:
    current = path
    while not current.exists() and current != current.parent:
        current = current.parent
    return current


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-root", type=Path, required=True,
                        help="Folder containing train/, validation/, test/, and audit CSVs")
    parser.add_argument("--output", type=Path, required=True,
                        help="ZIP destination; keep it outside --dataset-root")
    parser.add_argument("--margin-gb", type=float, default=1.0)
    args = parser.parse_args()

    root = args.dataset_root.expanduser().resolve()
    output = args.output.expanduser().resolve()
    if output.is_relative_to(root):
        raise SystemExit("ZIP output must be outside the dataset folder so it cannot include itself.")

    rows = read_manifest(root / "DATASET_MANIFEST.csv")
    entries: list[tuple[Path, str, int]] = []
    for name in AUDIT_FILES:
        path = root / name
        if not path.is_file():
            raise SystemExit(f"Missing audit file: {path}")
        entries.append((path, name, path.stat().st_size))

    expected_paths = set()
    total_bytes = 0
    largest = 0
    for row in rows:
        relative = Path(row["split"]) / row["label"] / row["file_name"]
        path = root / relative
        if not path.is_file():
            raise SystemExit(f"Missing SVS file: {relative}")
        size = int(row["size_bytes"])
        if path.stat().st_size != size:
            raise SystemExit(f"Size mismatch for {relative}")
        if md5sum(path).lower() != row["md5"].lower():
            raise SystemExit(f"MD5 mismatch for {relative}")
        entries.append((path, relative.as_posix(), size))
        expected_paths.add(relative.as_posix())
        total_bytes += size
        largest = max(largest, size)

    observed_paths = {
        path.relative_to(root).as_posix()
        for split in ("train", "validation", "test")
        for path in (root / split).rglob("*.svs")
    }
    if observed_paths != expected_paths:
        missing = sorted(expected_paths - observed_paths)
        extra = sorted(observed_paths - expected_paths)
        raise SystemExit(f"SVS tree differs from manifest: {len(missing)} missing, {len(extra)} extra.")

    output.parent.mkdir(parents=True, exist_ok=True)
    free_bytes = shutil.disk_usage(nearest_existing(output.parent)).free
    required = total_bytes + int(args.margin_gb * 1_000_000_000)
    print(f"Verified: {len(rows)} SVS + {len(AUDIT_FILES)} audit files")
    print(f"WSI total: {total_bytes / 1e9:.3f} GB ({total_bytes / 1024**3:.3f} GiB)")
    print(f"Largest SVS: {largest / 1e9:.3f} GB")
    print(f"ZIP destination free space: {free_bytes / 1e9:.3f} GB; estimated need: {required / 1e9:.3f} GB")
    if free_bytes < required:
        raise SystemExit("Not enough free disk space to build the ZIP safely.")

    partial = output.with_name(output.name + ".partial")
    partial.unlink(missing_ok=True)
    try:
        with zipfile.ZipFile(partial, mode="w", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
            for index, (source, arcname, _) in enumerate(entries, start=1):
                archive.write(source, arcname=arcname)
                if index % 20 == 0 or index == len(entries):
                    print(f"Added {index}/{len(entries)} files to ZIP", flush=True)
        with zipfile.ZipFile(partial, mode="r") as archive:
            names = archive.namelist()
            if len(names) != len(entries) or len(set(names)) != len(names):
                raise RuntimeError("ZIP entry count or paths do not match the expected payload.")
            expected_names = {arcname for _, arcname, _ in entries}
            if set(names) != expected_names:
                raise RuntimeError("ZIP contents do not match the expected Dataset paths.")
        partial.replace(output)
        metadata = PACKAGE_ROOT / "dataset-se374-metadata.json"
        if metadata.is_file():
            shutil.copy2(metadata, output.parent / "dataset-metadata.json")
    except Exception:
        partial.unlink(missing_ok=True)
        raise

    print(f"Kaggle-ready archive: {output}")
    print(f"Archive size: {output.stat().st_size / 1e9:.3f} GB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
