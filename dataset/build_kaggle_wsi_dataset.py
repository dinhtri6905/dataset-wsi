#!/usr/bin/env python3
"""Download public GDC WSI with the resumable GDC Data Transfer Tool and stage a split-organized Kaggle Dataset."""

import argparse
import csv
import hashlib
import json
import os
import shutil
import subprocess
import time
import zipfile
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


EXPECTED_COUNTS = {
    ("train", "LUAD"): 63, ("train", "LUSC"): 63,
    ("validation", "LUAD"): 15, ("validation", "LUSC"): 15,
    ("test", "LUAD"): 40, ("test", "LUSC"): 40,
}
COPY_FILES = (
    "DATASET_MANIFEST.csv",
    "SITE_SPLIT_AUDIT.csv",
    "TCGA_Lung_patient_splits.csv",
    "TCGA_TSS_site_map.csv",
)
DTT_URL = "https://gdc.cancer.gov/system/files/public/file/gdc-client_2.3_Ubuntu_x64-py3.8-ubuntu-20.04.zip"
DTT_MD5 = "18591d74de07cdcd396dab71c52663da"


class TransferError(RuntimeError):
    """GDC transfer or client package failed integrity checks."""


def md5sum(path):
    digest = hashlib.md5()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def make_session():
    session = requests.Session()
    retry = Retry(total=5, connect=5, read=5, status=5, backoff_factor=1.5,
                  status_forcelist=(429, 500, 502, 503, 504), allowed_methods=frozenset(["GET"]))
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session


def download_dtt_package(session, zip_path, attempts=4):
    partial = zip_path.with_suffix(zip_path.suffix + ".partial")
    last_error = None
    for attempt in range(1, attempts + 1):
        partial.unlink(missing_ok=True)
        received = 0
        try:
            with session.get(DTT_URL, stream=True, timeout=(30, 300)) as response:
                response.raise_for_status()
                content_length = response.headers.get("Content-Length")
                with partial.open("wb") as output:
                    for block in response.iter_content(chunk_size=4 * 1024 * 1024):
                        if block:
                            output.write(block)
                            received += len(block)
                if content_length and received != int(content_length):
                    raise TransferError(
                        f"Truncated GDC client package: received {received} of {content_length} bytes"
                    )
            if not zipfile.is_zipfile(partial) or md5sum(partial).lower() != DTT_MD5:
                raise TransferError("GDC client ZIP failed archive or published MD5 validation")
            partial.replace(zip_path)
            return
        except (requests.RequestException, OSError, TransferError) as exc:
            last_error = exc
            partial.unlink(missing_ok=True)
            if attempt == attempts:
                break
            delay = min(2 ** attempt, 30)
            print(f"GDC client download attempt {attempt}/{attempts} failed ({exc}); retrying in {delay}s", flush=True)
            time.sleep(delay)
    raise TransferError(f"Could not download a valid GDC client after {attempts} attempts: {last_error}") from last_error


def get_gdc_client(client_root, session):
    client_root.mkdir(parents=True, exist_ok=True)
    extract_root = client_root / "gdc-client-2.3.0"
    extract_root.mkdir(parents=True, exist_ok=True)

    def extract_nested_packages():
        # The official download is a ZIP containing a second ZIP with the executable.
        nested_packages = sorted(extract_root.rglob("*.zip"))
        for nested_path in nested_packages:
            with zipfile.ZipFile(nested_path) as package:
                package.extractall(nested_path.parent)
            nested_path.unlink(missing_ok=True)

    extract_nested_packages()
    executables = [p for p in extract_root.rglob("gdc-client") if p.is_file()]
    if not executables:
        zip_path = client_root / "gdc-client-linux.zip"
        if not zip_path.is_file():
            download_dtt_package(session, zip_path)
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(extract_root)
        zip_path.unlink(missing_ok=True)
        extract_nested_packages()
        executables = [p for p in extract_root.rglob("gdc-client") if p.is_file()]

    if len(executables) != 1:
        remaining = [str(p.relative_to(extract_root)) for p in extract_root.rglob("*") if p.is_file()]
        raise TransferError(
            f"Expected one gdc-client executable after extracting the official nested ZIP; "
            f"found {len(executables)}. Files present: {remaining[:20]}"
        )
    executable = executables[0]
    executable.chmod(executable.stat().st_mode | 0o111)
    version = subprocess.run([str(executable), "--version"], check=True, text=True, capture_output=True)
    print(f"Installed GDC Data Transfer Tool: {version.stdout.strip() or version.stderr.strip()}", flush=True)
    return executable

def write_dtt_manifest(path, rows):
    fields = ["id", "filename", "md5", "size", "state"]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "id": row["file_id"],
                "filename": row["file_name"],
                "md5": row["md5"],
                "size": row["size_bytes"],
                "state": row["state"],
            })


def main():
    raise SystemExit(
        "The one-shot 236-slide builder is disabled for this cohort. "
        "Use TCGA_Lung_LUAD_LUSC_Kaggle_Build_and_Upload.ipynb, which stages and uploads one verified batch at a time."
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--batches", required=True, type=Path,
                        help="KAGGLE_REMOTE_FILES.csv; used to verify selected UUID coverage.")
    parser.add_argument("--control-root", required=True, type=Path,
                        help="Folder containing the manifest and audit CSV files.")
    parser.add_argument("--output-root", type=Path, default=Path("/tmp/tcga_lung_luad_lusc_wsi"))
    parser.add_argument("--dtt-root", type=Path, default=Path("/tmp/tcga_lung_luad_lusc_gdc_dtt"))
    parser.add_argument("--dataset-id", default="dinhtri950/tcga-lung-luad-lusc-wsi")
    parser.add_argument("--preflight-only", action="store_true")
    parser.add_argument("--margin-gb", type=float, default=2.0)
    args = parser.parse_args()

    rows = load_csv(args.manifest)
    if len(rows) != 236:
        raise SystemExit(f"Expected 236 manifest rows; found {len(rows)}")

    counts = {}
    row_by_id = {}
    for row in rows:
        key = (row["split"], row["label"])
        counts[key] = counts.get(key, 0) + 1
        row_by_id[row["file_id"]] = row
    if counts != EXPECTED_COUNTS:
        raise SystemExit(f"Unexpected class/split counts: {counts}")

    batches = load_csv(args.batches)
    batch_ids = []
    for batch in batches:
        batch_ids.extend(batch["file_ids"].split(";"))
    expected_ids = [row["file_id"] for row in rows]
    if len(batch_ids) != len(set(batch_ids)) or set(batch_ids) != set(expected_ids):
        raise SystemExit("Archive batch list does not cover the 236 manifest UUIDs exactly once.")

    missing_rows = []
    existing_valid_ids = set()
    missing_bytes = 0
    for row in rows:
        destination = args.output_root / row["split"] / row["label"] / row["file_name"]
        if not destination.exists():
            missing_rows.append(row)
            missing_bytes += int(row["size_bytes"])
        else:
            if destination.stat().st_size != int(row["size_bytes"]) or md5sum(destination).lower() != row["md5"].lower():
                raise SystemExit(f"Existing staged file failed size/MD5 validation: {destination}")
            existing_valid_ids.add(row["file_id"])

    max_file_bytes = max((int(row["size_bytes"]) for row in missing_rows), default=0)
    existing = args.output_root
    while not existing.exists() and existing != existing.parent:
        existing = existing.parent
    free_bytes = shutil.disk_usage(existing).free
    required_bytes = missing_bytes + max_file_bytes + int(args.margin_gb * 1e9)
    print(f"Scratch path: {existing}")
    print(f"Free space: {free_bytes / 1e9:.2f} GB")
    print(f"Required estimate: {required_bytes / 1e9:.2f} GB (missing WSI + largest WSI + margin)")
    if free_bytes < required_bytes:
        raise SystemExit("Insufficient scratch space; no downloads were started.")
    if args.preflight_only:
        print("Preflight passed.")
        return 0

    args.output_root.mkdir(parents=True, exist_ok=True)
    for split, label in EXPECTED_COUNTS:
        (args.output_root / split / label).mkdir(parents=True, exist_ok=True)
    for name in COPY_FILES:
        source = args.control_root / name
        if not source.is_file():
            raise SystemExit(f"Missing control file: {source}")
        shutil.copy2(source, args.output_root / name)

    # Remove only incomplete output fragments left by the earlier archive extractor.
    for partial in args.output_root.rglob("*.svs.partial"):
        partial.unlink(missing_ok=True)

    metadata = {
        "title": "TCGA Lung LUAD LUSC WSI",
        "id": args.dataset_id,
        "licenses": [{"name": "other"}],
        "description": (
            "236 open-access TCGA diagnostic whole-slide images from GDC in SVS format. "
            "Patient-disjoint and tissue-source-site-disjoint train/validation/test splits. "
            "See DATASET_MANIFEST.csv and the included audit tables."
        ),
    }
    (args.output_root / "dataset-metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8")

    if missing_rows:
        session = make_session()
        try:
            gdc_client = get_gdc_client(args.dtt_root / "client", session)
        finally:
            session.close()

        dtt_manifest = args.dtt_root / "pending_wsi_manifest.tsv"
        download_root = args.dtt_root / "downloads"
        download_root.mkdir(parents=True, exist_ok=True)
        write_dtt_manifest(dtt_manifest, missing_rows)
        command = [
            str(gdc_client), "download",
            "--manifest", str(dtt_manifest),
            "--dir", str(download_root),
            "--retry-amount", "10",
            "--wait-time", "10",
            "--n-processes", "2",
            "--save-interval", "268435456",
            "--color_off",
        ]
        print(
            f"Downloading {len(missing_rows)} WSI with GDC Data Transfer Tool. "
            f"Partial downloads will resume under {download_root}.",
            flush=True,
        )
        subprocess.run(command, check=True)

        for row in missing_rows:
            file_id = row["file_id"]
            filename = row["file_name"]
            expected_size = int(row["size_bytes"])
            candidates = [
                p for p in download_root.rglob(filename)
                if p.is_file() and file_id in p.parts
            ]
            if len(candidates) != 1:
                raise RuntimeError(
                    f"GDC client returned {len(candidates)} copies of {filename} for UUID {file_id}"
                )
            source = candidates[0]
            if source.stat().st_size != expected_size or md5sum(source).lower() != row["md5"].lower():
                raise RuntimeError(f"GDC client file failed size/MD5 validation: {filename}")
            destination = args.output_root / row["split"] / row["label"] / filename
            shutil.move(str(source), str(destination))
            existing_valid_ids.add(file_id)
            print(f"Verified and staged {filename}", flush=True)

    all_images = list(args.output_root.rglob("*.svs"))
    if len(all_images) != 236:
        raise SystemExit(f"Staging ended with {len(all_images)} SVS files, expected 236")
    print(f"READY: {args.output_root} contains all 236 verified SVS files.")
    print("Upload with: kaggle datasets version -p <output-root> -m 'Upload verified LUAD LUSC WSI' --dir-mode zip")
    print("Kaggle will unpack the three split directories while preserving their LUAD/LUSC structure.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
