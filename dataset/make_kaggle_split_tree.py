#!/usr/bin/env python3
"""Build train/validation/test class folders from loose SVS files or GDC archives."""

import argparse
import csv
import shutil
import tarfile
from pathlib import Path, PurePosixPath


EXPECTED_COUNTS = {
    ("train", "LUAD"): 63, ("train", "LUSC"): 63,
    ("validation", "LUAD"): 15, ("validation", "LUSC"): 15,
    ("test", "LUAD"): 40, ("test", "LUSC"): 40,
}


def read_manifest(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 236:
        raise SystemExit(f"Expected 236 manifest rows; found {len(rows)}")
    counts = {}
    for row in rows:
        key = (row["split"], row["label"])
        counts[key] = counts.get(key, 0) + 1
    if counts != EXPECTED_COUNTS:
        raise SystemExit(f"Unexpected split/class counts: {counts}")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--image-root", required=True, type=Path,
                        help="Kaggle input mount containing loose SVS files and/or GDC tar archives.")
    parser.add_argument("--output-root", required=True, type=Path,
                        help="Writable target, e.g. /kaggle/temp/tcga_lung_split_view.")
    parser.add_argument("--extract-archives", action="store_true",
                        help="Extract archive members; needs about 189.67 GB free for the whole cohort.")
    parser.add_argument("--preflight-only", action="store_true",
                        help="Check paths and free space without extracting files.")
    parser.add_argument("--margin-gb", type=float, default=2.0,
                        help="Extra free-space margin required for extraction (default: 2 GB).")
    args = parser.parse_args()

    rows = read_manifest(args.manifest)
    if not args.image_root.is_dir():
        raise SystemExit(f"Image root does not exist: {args.image_root}")

    row_by_key = {(row["file_id"], row["file_name"]): row for row in rows}
    loose_files = {}
    for row in rows:
        candidates = [p for p in args.image_root.rglob(row["file_name"])
                      if p.is_file() and row["file_id"] in p.parts]
        if len(candidates) > 1:
            raise SystemExit(f"Ambiguous loose SVS path for {row['file_name']}")
        if candidates:
            loose_files[row["file_id"]] = candidates[0]

    archive_paths = [p for p in args.image_root.rglob("*")
                     if p.is_file() and p.suffix.lower() != ".svs"]
    pending = set()
    required_bytes = 0
    for row in rows:
        if row["file_id"] in loose_files:
            continue
        destination = args.output_root / row["split"] / row["label"] / row["file_name"]
        if destination.exists():
            if not destination.is_file() or destination.stat().st_size != int(row["size_bytes"]):
                raise SystemExit(f"Existing destination has the wrong size: {destination}")
            continue
        pending.add((row["file_id"], row["file_name"]))
        required_bytes += int(row["size_bytes"])

    if pending and not archive_paths:
        raise SystemExit(f"No GDC archives found for {len(pending)} missing WSI files.")
    if pending:
        archive_ids = set()
        expected_ids = {r["file_id"] for r in rows}
        for path in archive_paths:
            parts = path.name.split(",")
            parts[-1] = parts[-1].removesuffix(".tar.gz").removesuffix(".tar")
            archive_ids.update(part for part in parts if part in expected_ids)
        pending_ids = {file_id for file_id, _ in pending}
        uncovered = pending_ids - archive_ids
        if uncovered:
            raise SystemExit(f"Input is missing {len(uncovered)} expected GDC archive IDs; first: "
                             + ", ".join(sorted(uncovered)[:5]))
    if pending and not (args.extract_archives or args.preflight_only):
        raise SystemExit("GDC archives are present. Check space with --preflight-only, then use --extract-archives.")

    if pending:
        existing = args.output_root
        while not existing.exists() and existing != existing.parent:
            existing = existing.parent
        free_bytes = shutil.disk_usage(existing).free
        needed_bytes = required_bytes + int(args.margin_gb * 1e9)
        print(f"Free space at {existing}: {free_bytes / 1e9:.2f} GB")
        print(f"Space needed for missing SVS plus margin: {needed_bytes / 1e9:.2f} GB")
        if free_bytes < needed_bytes:
            raise SystemExit("Insufficient free space; no archive members were extracted.")

    if args.preflight_only:
        print(f"Preflight passed: {len(pending)} SVS remain to extract from {len(archive_paths)} input files.")
        return 0

    for split, label in EXPECTED_COUNTS:
        (args.output_root / split / label).mkdir(parents=True, exist_ok=True)

    for row in rows:
        source = loose_files.get(row["file_id"])
        if source is None:
            continue
        if source.stat().st_size != int(row["size_bytes"]):
            raise SystemExit(f"Source size mismatch: {source}")
        destination = args.output_root / row["split"] / row["label"] / row["file_name"]
        if destination.exists() or destination.is_symlink():
            if destination.is_symlink() and destination.resolve() == source.resolve():
                continue
            if destination.is_file() and destination.stat().st_size == int(row["size_bytes"]):
                continue
            raise SystemExit(f"Destination already exists: {destination}")
        destination.symlink_to(source)

    row_by_file_id = {row["file_id"]: row for row in rows}
    extracted = 0
    for archive_path in archive_paths:
        if not pending:
            break
        try:
            archive = tarfile.open(archive_path, "r:*")
        except tarfile.TarError:
            continue
        with archive:
            for member in archive:
                if not member.isfile() or not member.name.lower().endswith(".svs"):
                    continue
                parts = PurePosixPath(member.name).parts
                key = next(((part, PurePosixPath(member.name).name)
                            for part in parts[:-1]
                            if (part, PurePosixPath(member.name).name) in row_by_key), None)
                if key is None or key not in pending:
                    continue
                row = row_by_file_id[key[0]]
                if member.size != int(row["size_bytes"]):
                    raise SystemExit(f"Archive member size mismatch: {member.name}")
                destination = args.output_root / row["split"] / row["label"] / row["file_name"]
                source = archive.extractfile(member)
                if source is None:
                    raise SystemExit(f"Could not read archive member: {member.name}")
                with source, destination.open("wb") as output:
                    shutil.copyfileobj(source, output, length=8 * 1024 * 1024)
                if destination.stat().st_size != int(row["size_bytes"]):
                    raise SystemExit(f"Extracted size mismatch: {destination}")
                pending.remove(key)
                extracted += 1
                if extracted % 10 == 0:
                    print(f"Extracted {extracted} SVS from archives")

    if pending:
        missing = [f"{file_id}/{file_name}" for file_id, file_name in sorted(pending)]
        raise SystemExit("Some WSI files were not found in the supplied archives:\n" + "\n".join(missing[:20]))

    print(f"Six-folder view ready at {args.output_root}")
    for split, label in EXPECTED_COUNTS:
        folder = args.output_root / split / label
        count = sum(1 for p in folder.glob("*.svs") if p.is_file())
        print(f"{split}/{label}: {count} SVS")
    print("Extracted files are temporary Notebook files; source archives remain in the WSI Dataset.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
