#!/usr/bin/env python3
"""Upload verified WSI batches as separate private Kaggle Datasets with a remote checkpoint."""

import argparse
import csv
import json
import math
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from kaggle.api.kaggle_api_extended import KaggleApi


PRIVATE_LIMIT_BYTES = 200_000_000_000
INDEX_DATASET_ID = "dinhtri950/tcga-lung-luad-lusc-wsi-index"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run_cli(args, capture=False):
    result = subprocess.run(
        ["kaggle", *args],
        check=False,
        text=True,
        capture_output=capture,
    )
    if result.returncode:
        out = ""
        if capture:
            out = (result.stdout or "") + "\n" + (result.stderr or "")
        raise RuntimeError(f"kaggle {' '.join(args)} failed (exit {result.returncode}):\n{out[-8000:]}")
    return result.stdout if capture else ""


def refresh_datasets(api):
    response = api.dataset_list_with_response(mine=True, page_size=100)
    return {item.ref: item for item in response.datasets}


def current_private_bytes(datasets):
    return sum(int(item.total_bytes or 0) for item in datasets.values() if item.is_private)


def dataset_files(dataset_ref):
    raw = run_cli(["datasets", "files", dataset_ref, "--csv"], capture=True)
    return list(csv.DictReader(raw.splitlines()))


def verify_batch_remote(dataset_ref, batch_rows, expected_archive_bytes=None):
    status = run_cli(["datasets", "status", dataset_ref], capture=True).strip().lower()
    if "ready" not in status:
        return False, None
    files = dataset_files(dataset_ref)
    # Kaggle CLI uploads directories as opaque archives. Each batch therefore
    # has one root-level ZIP containing the split/class folders, plus controls.
    archive_name = f"{batch_rows[0]['batch_id']}.zip"
    matching = [item for item in files if item.get("name", "").replace("\\", "/").split("/")[-1] == archive_name]
    if len(matching) != 1:
        return False, status
    if expected_archive_bytes is not None and int(matching[0]["size"]) != int(expected_archive_bytes):
        return False, status
    return True, status


def publish_index(index_root, datasets, message):
    index_ref = INDEX_DATASET_ID
    if index_ref in datasets:
        run_cli([
            "datasets", "version", "-p", str(index_root),
            "-m", message, "--dir-mode", "skip",
        ])
    else:
        run_cli([
            "datasets", "create", "-p", str(index_root), "--dir-mode", "skip",
        ])
    for _ in range(120):
        status = run_cli(["datasets", "status", index_ref], capture=True).strip().lower()
        if "ready" in status:
            return
        time.sleep(15)
    raise TimeoutError(f"Index Dataset did not become ready: {index_ref}")


def load_remote_index(index_root, control_root, datasets):
    index_root.mkdir(parents=True, exist_ok=True)
    if INDEX_DATASET_ID in datasets:
        run_cli([
            "datasets", "download", INDEX_DATASET_ID,
            "-p", str(index_root), "--unzip", "-o",
        ])
        status_path = index_root / "BATCH_STATUS.json"
        data_path = index_root / "DATASET_INDEX.csv"
        batch_path = index_root / "BATCH_MANIFEST.csv"
        if not (status_path.is_file() and data_path.is_file() and batch_path.is_file()):
            raise RuntimeError("Remote index Dataset is missing a required checkpoint file.")
    else:
        for name in ("BATCH_STATUS.json", "DATASET_INDEX.csv", "BATCH_MANIFEST.csv"):
            shutil.copy2(control_root / name, index_root / name)
        metadata = {
            "title": "TCGA Lung LUAD LUSC WSI Batch Index",
            "id": INDEX_DATASET_ID,
            "licenses": [{"name": "other"}],
            "description": (
                "Private persistent checkpoint and row-level index for the batch "
                "Datasets that compose the TCGA LUAD/LUSC WSI cohort."
            ),
        }
        (index_root / "dataset-metadata.json").write_text(
            json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
        )
    status = json.loads((index_root / "BATCH_STATUS.json").read_text(encoding="utf-8"))
    index_rows = read_csv(index_root / "DATASET_INDEX.csv")
    batch_rows = read_csv(index_root / "BATCH_MANIFEST.csv")
    return status, index_rows, batch_rows


def batch_manifest_rows(batch_manifest_rows, batch_id):
    return [row for row in batch_manifest_rows if row["batch_id"] == batch_id]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--control-root", type=Path, required=True)
    parser.add_argument("--work-root", type=Path, default=Path("/tmp/tcga_lung_wsi_batches"))
    parser.add_argument("--max-batches", type=int, default=1,
                        help="Maximum pending batches to upload in this run; use 1 for the pilot.")
    parser.add_argument("--max-private-gb", type=float, default=200.0)
    parser.add_argument("--quota-margin-gb", type=float, default=0.5)
    args = parser.parse_args()

    control_root = args.control_root
    for required in (
        "build_kaggle_wsi_batch.py", "build_kaggle_wsi_dataset.py",
        "DATASET_MANIFEST.csv", "BATCH_MANIFEST.csv",
        "BATCH_STATUS.json", "DATASET_INDEX.csv",
    ):
        if not (control_root / required).is_file():
            raise FileNotFoundError(f"Control package is missing {required}: {control_root}")

    args.work_root.mkdir(parents=True, exist_ok=True)
    index_root = args.work_root / "index"
    api = KaggleApi()
    api.authenticate()
    datasets = refresh_datasets(api)
    status, index_rows, all_batch_rows = load_remote_index(
        index_root, control_root, datasets
    )
    status_by_id = {b["batch_id"]: b for b in status["batches"]}
    index_by_id = {row["file_id"]: row for row in index_rows}
    batch_ids = list(dict.fromkeys(row["batch_id"] for row in all_batch_rows))

    # Reconcile every recorded checkpoint with Kaggle's actual Dataset files.
    reconciled = False
    for batch_id in batch_ids:
        rows = batch_manifest_rows(all_batch_rows, batch_id)
        dataset_ref = rows[0]["dataset_ref"]
        record = status_by_id[batch_id]
        if dataset_ref not in datasets:
            if record["status"] != "pending":
                record["status"] = "pending"
                record["verified_file_count"] = 0
                record["dataset_version"] = None
                reconciled = True
            continue
        checkpointed_archive_size = record.get("archive_size_bytes")
        # A remote Dataset without the locally measured archive-size checkpoint
        # is not enough evidence to mark a batch complete (for example, the
        # runtime could have stopped after upload but before saving its index).
        valid, remote_status = (False, None)
        if checkpointed_archive_size is not None:
            valid, remote_status = verify_batch_remote(
                dataset_ref, rows, checkpointed_archive_size
            )
        if valid:
            version = getattr(datasets[dataset_ref], "current_version_number", None)
            if record["status"] != "verified_on_kaggle" or record.get("dataset_version") != version:
                record["status"] = "verified_on_kaggle"
                record["verified_file_count"] = len(rows)
                record["dataset_version"] = version
                record["stored_bytes"] = int(datasets[dataset_ref].total_bytes or 0)
                record["last_checked_utc"] = utc_now()
                record["error"] = None
                for item in rows:
                    index_by_id[item["file_id"]]["dataset_version"] = version or ""
                    index_by_id[item["file_id"]]["upload_status"] = "verified"
                reconciled = True
        else:
            record["status"] = "needs_upload"
            record["verified_file_count"] = 0
            record["last_checked_utc"] = utc_now()
            record["error"] = "Remote Dataset files did not match BATCH_MANIFEST.csv"
            reconciled = True

    status["updated_at_utc"] = utc_now()
    if reconciled:
        write_csv(index_root / "DATASET_INDEX.csv", list(index_rows[0].keys()), index_rows)
        (index_root / "BATCH_STATUS.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
        publish_index(index_root, datasets, "Reconcile batch status with Kaggle files")
        datasets = refresh_datasets(api)

    done_this_run = 0
    private_limit_bytes = int(args.max_private_gb * 1e9)
    quota_margin_bytes = int(args.quota_margin_gb * 1e9)

    for batch_id in batch_ids:
        if done_this_run >= args.max_batches:
            break
        record = status_by_id[batch_id]
        if record["status"] == "verified_on_kaggle":
            print(f"Skip {batch_id}: Dataset files are already verified on Kaggle.")
            continue

        rows = batch_manifest_rows(all_batch_rows, batch_id)
        dataset_ref = rows[0]["dataset_ref"]
        expected_bytes = sum(int(row["size_bytes"]) for row in rows)

        datasets = refresh_datasets(api)
        private_used = current_private_bytes(datasets)
        headroom = private_limit_bytes - private_used
        # The batch ZIP uses ZIP_STORED because SVS files are already compressed.
        # Use Kaggle's actual reported bytes after the first batch to include
        # per-Dataset metadata and platform accounting in later estimates.
        completed_records = [b for b in status["batches"] if b["status"] == "verified_on_kaggle"]
        if completed_records:
            ratios = [
                (int(b.get("stored_bytes", 0)) / int(b["expected_size_bytes"]))
                for b in completed_records
                if int(b.get("expected_size_bytes", 0)) > 0 and int(b.get("stored_bytes", 0)) > 0
            ]
            storage_ratio = max(ratios, default=1.0)
        else:
            storage_ratio = 1.0
        estimated_bytes = int(math.ceil(expected_bytes * storage_ratio)) + quota_margin_bytes
        print(
            f"Private Kaggle storage: {private_used / 1e9:.3f} GB used; "
            f"{headroom / 1e9:.3f} GB available. "
            f"Estimated next batch storage: {estimated_bytes / 1e9:.3f} GB.",
            flush=True,
        )
        if estimated_bytes > headroom:
            raise RuntimeError(
                f"Quota gate stopped before {batch_id}: need about {estimated_bytes / 1e9:.3f} GB, "
                f"only {headroom / 1e9:.3f} GB private quota remains. "
                "Free private Dataset storage or obtain more quota before continuing."
            )

        output_root = args.work_root / "staging" / batch_id
        dtt_download_root = args.work_root / "gdc_downloads" / batch_id
        dtt_client_root = args.work_root / "gdc_client"
        command = [
            sys.executable, "-u", str(control_root / "build_kaggle_wsi_batch.py"),
            "--manifest", str(control_root / "DATASET_MANIFEST.csv"),
            "--batch-manifest", str(control_root / "BATCH_MANIFEST.csv"),
            "--batch-id", batch_id,
            "--control-root", str(control_root),
            "--output-root", str(output_root),
            "--dtt-client-root", str(dtt_client_root),
            "--dtt-download-root", str(dtt_download_root),
        ]
        print(f"Preparing {batch_id}: {dataset_ref} ({len(rows)} WSI, {expected_bytes / 1e9:.3f} GB)", flush=True)
        subprocess.run(command, check=True)
        archive_path = output_root / f"{batch_id}.zip"
        if not archive_path.is_file():
            raise RuntimeError(f"Batch builder did not create its expected archive: {archive_path}")
        archive_size_bytes = archive_path.stat().st_size

        # Persist the exact archive size before starting the upload. If the
        # runtime stops after Kaggle accepts the file but before the completion
        # checkpoint, the next run can reconcile the ready remote Dataset
        # against this value instead of blindly accepting or re-uploading it.
        record.update({
            "status": "uploading",
            "archive_size_bytes": archive_size_bytes,
            "last_checked_utc": utc_now(),
            "error": None,
        })
        status["updated_at_utc"] = utc_now()
        (index_root / "BATCH_STATUS.json").write_text(
            json.dumps(status, indent=2) + "\n", encoding="utf-8"
        )
        publish_index(index_root, datasets, f"Prepared upload checkpoint for {batch_id}")
        datasets = refresh_datasets(api)

        # Check storage again immediately before upload.
        datasets = refresh_datasets(api)
        private_used = current_private_bytes(datasets)
        headroom = private_limit_bytes - private_used
        if estimated_bytes > headroom:
            raise RuntimeError(
                f"Quota gate stopped before uploading {batch_id}; staged data remains in {output_root}. "
                f"Need about {estimated_bytes / 1e9:.3f} GB, available {headroom / 1e9:.3f} GB."
            )

        if dataset_ref in datasets:
            run_cli([
                "datasets", "version", "-p", str(output_root),
                "-m", f"Verified WSI batch {batch_id}", "--dir-mode", "skip",
            ])
        else:
            run_cli(["datasets", "create", "-p", str(output_root), "--dir-mode", "skip"])

        for _ in range(240):
            current_status = run_cli(["datasets", "status", dataset_ref], capture=True).strip().lower()
            if "ready" in current_status:
                break
            time.sleep(15)
        else:
            raise TimeoutError(f"Batch Dataset did not become ready: {dataset_ref}")

        valid, _ = verify_batch_remote(dataset_ref, rows, archive_size_bytes)
        if not valid:
            raise RuntimeError(
                f"Uploaded Dataset {dataset_ref} is ready but its file list/bytes do not match the batch manifest. "
                f"Staging retained at {output_root}."
            )

        datasets = refresh_datasets(api)
        version = getattr(datasets[dataset_ref], "current_version_number", None)
        record.update({
            "status": "verified_on_kaggle",
            "verified_file_count": len(rows),
            "dataset_version": version,
            "stored_bytes": int(datasets[dataset_ref].total_bytes or 0),
            "archive_size_bytes": archive_size_bytes,
            "last_checked_utc": utc_now(),
            "error": None,
        })
        for item in rows:
            index_by_id[item["file_id"]]["dataset_version"] = version or ""
            index_by_id[item["file_id"]]["upload_status"] = "verified"
        status["updated_at_utc"] = utc_now()
        write_csv(index_root / "DATASET_INDEX.csv", list(index_rows[0].keys()), index_rows)
        (index_root / "BATCH_STATUS.json").write_text(
            json.dumps(status, indent=2) + "\n", encoding="utf-8"
        )
        publish_index(index_root, datasets, f"Checkpoint after {batch_id}")
        datasets = refresh_datasets(api)

        # Remove temporary WSI only after the batch Dataset and checkpoint Dataset
        # are both ready and the remote file sizes have been verified.
        shutil.rmtree(output_root, ignore_errors=True)
        shutil.rmtree(dtt_download_root, ignore_errors=True)
        done_this_run += 1
        print(f"CHECKPOINTED: {batch_id} stored and verified; temporary batch files cleaned.", flush=True)

    complete = sum(1 for b in status["batches"] if b["status"] == "verified_on_kaggle")
    print(f"Batch progress: {complete}/{len(status['batches'])} verified on Kaggle.")
    if complete == len(status["batches"]):
        print("ALL_BATCHES_READY: all 236 WSI are mapped to verified private Kaggle Datasets.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
