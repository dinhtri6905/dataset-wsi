#!/usr/bin/env python3
"""Stage verified TCGA WSI blobs and publish one Kaggle Dataset version."""

import argparse
import csv
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

import requests

import build_kaggle_wsi_dataset as common


DATASET_ID = "dinhtri950/dataset-wsi-luad-lusc"
PROGRESS_DATASET_ID = "dinhtri950/dataset-wsi-luad-lusc-progress"
PROGRESS_CSV = "UPLOAD_PROGRESS.csv"
PROGRESS_JSON = "UPLOAD_PROGRESS.json"
KAGGLEHUB_REQUIRED_VERSION = "1.0.3"
CONTROL_FILES = (
    "DATASET_MANIFEST.csv",
    "SITE_SPLIT_AUDIT.csv",
    "TCGA_Lung_patient_splits.csv",
    "TCGA_TSS_site_map.csv",
)
EXPECTED_COUNTS = {
    ("train", "LUAD"): 63,
    ("train", "LUSC"): 63,
    ("validation", "LUAD"): 15,
    ("validation", "LUSC"): 15,
    ("test", "LUAD"): 40,
    ("test", "LUSC"): 40,
}
PROGRESS_FIELDS = (
    "file_id",
    "dataset_path",
    "size_bytes",
    "md5",
    "upload_token",
    "tokenized_at_utc",
)


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_csv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=PROGRESS_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(
            {field: row[field] for field in PROGRESS_FIELDS}
            for row in rows
        )


def run_cli(args, capture=False):
    result = subprocess.run(
        ["kaggle", *args],
        check=False,
        text=True,
        capture_output=capture,
    )
    if result.returncode:
        output = ""
        if capture:
            output = (result.stdout or "") + "\n" + (result.stderr or "")
        raise RuntimeError(
            f"kaggle {' '.join(args)} failed (exit {result.returncode}):\n{output[-6000:]}"
        )
    return result.stdout if capture else ""


def load_expected_rows(control_root, manifest_path):
    images = read_csv(manifest_path)
    if len(images) != 236:
        raise RuntimeError(f"Expected 236 canonical SVS rows; found {len(images)}")

    counts = {}
    ids = set()
    rows = []
    for image in images:
        file_id = image["file_id"]
        if file_id in ids:
            raise RuntimeError(f"Duplicate file UUID in canonical manifest: {file_id}")
        ids.add(file_id)
        key = (image["split"], image["label"])
        counts[key] = counts.get(key, 0) + 1
        rows.append({
            "file_id": file_id,
            "file_name": image["file_name"],
            "dataset_path": f"{image['split']}/{image['label']}/{image['file_name']}",
            "size_bytes": str(int(image["size_bytes"])),
            "md5": image["md5"].lower(),
            "state": image["state"],
            "upload_token": "",
            "tokenized_at_utc": "",
        })
    if counts != EXPECTED_COUNTS:
        raise RuntimeError(f"Unexpected split/class counts: {counts}")

    for filename in CONTROL_FILES:
        control_path = control_root / filename
        if not control_path.is_file():
            raise FileNotFoundError(f"Required root audit file is missing: {control_path}")
        rows.append({
            "file_id": f"control:{filename}",
            "dataset_path": filename,
            "size_bytes": str(control_path.stat().st_size),
            "md5": common.md5sum(control_path).lower(),
            "upload_token": "",
            "tokenized_at_utc": "",
        })
    return rows


def load_batch_assignments(path, expected_rows):
    assignments = read_csv(path)
    expected_by_id = {row["file_id"]: row for row in expected_rows if not row["file_id"].startswith("control:")}
    seen = set()
    batch_map = {}
    for assignment in assignments:
        file_id = assignment["file_id"]
        if file_id in seen:
            raise RuntimeError(f"UUID appears more than once in BATCH_MANIFEST.csv: {file_id}")
        seen.add(file_id)
        row = expected_by_id.get(file_id)
        if row is None:
            raise RuntimeError(f"Batch UUID is absent from canonical manifest: {file_id}")
        expected_path = row["dataset_path"]
        if assignment["dataset_path"] != expected_path:
            raise RuntimeError(f"Wrong dataset path for {file_id}: {assignment['dataset_path']}")
        batch_map.setdefault(assignment["batch_id"], []).append(file_id)
    if seen != set(expected_by_id):
        missing = sorted(set(expected_by_id) - seen)
        raise RuntimeError(f"Batch manifest does not cover all 236 UUIDs; missing {len(missing)}")
    return batch_map


def kaggle_datasets(api):
    response = api.dataset_list_with_response(mine=True, page_size=100)
    return {item.ref: item for item in response.datasets}


def authenticated_kaggle_api(api_token):
    """Reuse Kaggle's authenticated API object without losing the CLI token."""
    import kaggle as kaggle_package

    api = getattr(kaggle_package, "api", None)
    if api is not None and hasattr(api, "dataset_list_with_response"):
        # Some Kaggle CLI releases consume KAGGLE_API_TOKEN during module import.
        # Restore it because this runner also invokes the CLI in child processes.
        os.environ["KAGGLE_API_TOKEN"] = api_token
        return api

    # Older kaggle packages may not expose the pre-authenticated module instance.
    os.environ["KAGGLE_API_TOKEN"] = api_token
    from kaggle.api.kaggle_api_extended import KaggleApi

    api = KaggleApi()
    api.authenticate()
    os.environ["KAGGLE_API_TOKEN"] = api_token
    return api


def private_bytes(datasets):
    return sum(int(item.total_bytes or 0) for item in datasets.values() if item.is_private)


def download_remote_progress(progress_root):
    if progress_root.exists():
        shutil.rmtree(progress_root)
    progress_root.mkdir(parents=True, exist_ok=True)
    run_cli([
        "datasets", "download", PROGRESS_DATASET_ID,
        "--path", str(progress_root), "--unzip", "--force",
    ])
    csv_matches = list(progress_root.rglob(PROGRESS_CSV))
    json_matches = list(progress_root.rglob(PROGRESS_JSON))
    if len(csv_matches) != 1 or len(json_matches) != 1:
        raise RuntimeError("The remote progress Dataset is missing its CSV or state JSON.")
    return csv_matches[0], json_matches[0]


def wait_dataset_ready(dataset_ref, timeout_minutes=120):
    deadline = time.monotonic() + timeout_minutes * 60
    while time.monotonic() < deadline:
        status = run_cli(["datasets", "status", dataset_ref], capture=True)
        lowered = status.lower()
        if "ready" in lowered:
            return
        if "error" in lowered or "failed" in lowered:
            raise RuntimeError(f"Dataset entered a failed status: {status.strip()}")
        print(f"Waiting for {dataset_ref}: {status.strip()}", flush=True)
        time.sleep(15)
    raise TimeoutError(f"Dataset did not become ready within {timeout_minutes} minutes: {dataset_ref}")


def publish_progress(progress_root, rows, state, dataset_exists):
    progress_root.mkdir(parents=True, exist_ok=True)
    write_csv(progress_root / PROGRESS_CSV, rows)
    (progress_root / PROGRESS_JSON).write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    metadata = {
        "title": "TCGA LUAD LUSC WSI Upload Progress",
        "id": PROGRESS_DATASET_ID,
        "licenses": [{"name": "other"}],
        "description": (
            "Private, small checkpoint containing upload tokens and manifest checksums. "
            "It does not contain WSI image data."
        ),
    }
    (progress_root / "dataset-metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
    )
    if dataset_exists:
        run_cli([
            "datasets", "version", "--path", str(progress_root),
            "--message", "Checkpoint verified WSI upload tokens", "--dir-mode", "skip",
        ])
    else:
        run_cli(["datasets", "create", "--path", str(progress_root), "--dir-mode", "skip"])
    wait_dataset_ready(PROGRESS_DATASET_ID)
    return True


def upload_file_blob(client, path):
    """Upload one local file to Kaggle's staged blob store and return its token."""
    from kagglesdk.blobs.types.blob_api_service import ApiBlobType, ApiStartBlobUploadRequest

    file_size = path.stat().st_size
    request = ApiStartBlobUploadRequest()
    request.type = ApiBlobType.DATASET
    request.name = path.name
    request.content_length = file_size
    request.last_modified_epoch_seconds = int(path.stat().st_mtime)
    response = client.blobs.blob_api_client.start_blob_upload(request)
    token = response.token
    session_uri = response.create_url
    headers = {"Content-Type": "application/octet-stream"}

    uploaded = 0
    retries = 0
    with path.open("rb") as source:
        while uploaded < file_size:
            source.seek(uploaded)
            headers["Content-Range"] = f"bytes {uploaded}-{file_size - 1}/{file_size}"
            try:
                result = requests.put(
                    session_uri, headers=headers, data=source, timeout=(60, 900)
                )
                if result.status_code in (200, 201):
                    return token
                if result.status_code == 308:
                    check = requests.put(
                        session_uri,
                        headers={
                            "Content-Length": "0",
                            "Content-Range": f"bytes */{file_size}",
                        },
                        timeout=(60, 120),
                    )
                    if check.status_code == 308 and check.headers.get("Range"):
                        uploaded = int(check.headers["Range"].rsplit("-", 1)[1]) + 1
                    elif check.status_code in (200, 201):
                        return token
                    else:
                        next_uploaded = 0
                        if check.headers.get("Range"):
                            next_uploaded = int(check.headers["Range"].rsplit("-", 1)[1]) + 1
                        if next_uploaded <= uploaded:
                            retries += 1
                            if retries >= 5:
                                raise RuntimeError("Kaggle blob upload did not make progress after repeated retries.")
                            time.sleep(min(2 ** retries, 30))
                        uploaded = next_uploaded
                else:
                    raise RuntimeError(
                        f"Kaggle blob upload returned HTTP {result.status_code}: {result.text[:1000]}"
                    )
            except (requests.ConnectionError, requests.Timeout):
                check = requests.put(
                    session_uri,
                    headers={
                        "Content-Length": "0",
                        "Content-Range": f"bytes */{file_size}",
                    },
                    timeout=(60, 120),
                )
                if check.status_code == 308 and check.headers.get("Range"):
                    uploaded = int(check.headers["Range"].rsplit("-", 1)[1]) + 1
                elif check.status_code in (200, 201):
                    return token
                else:
                    retries += 1
                    if retries >= 5:
                        raise RuntimeError("Kaggle blob upload could not resume after a network interruption.")
                    time.sleep(min(2 ** retries, 30))
    if file_size == 0:
        return token
    raise RuntimeError(f"Kaggle blob upload ended before all {file_size} bytes were sent.")


def build_upload_tree(rows):
    from kagglehub.gcs_upload import UploadDirectoryInfo

    root = UploadDirectoryInfo(name="root")
    for row in rows:
        token = row["upload_token"]
        if not token:
            continue
        parts = PurePosixPath(row["dataset_path"]).parts
        node = root
        for part in parts[:-1]:
            child = next((item for item in node.directories if item.name == part), None)
            if child is None:
                child = UploadDirectoryInfo(name=part)
                node.directories.append(child)
            node = child
        node.files.append(token)
    return root


def create_dataset_version(rows, version_notes):
    from kagglehub.datasets_helpers import create_dataset_or_version
    from kagglehub.handle import DatasetHandle

    tree = build_upload_tree(rows)
    create_dataset_or_version(
        DatasetHandle("dinhtri950", "dataset-wsi-luad-lusc"),
        tree,
        version_notes=version_notes,
    )


def verify_remote_dataset(dataset_ref, expected_rows):
    raw = run_cli([
        "datasets", "files", dataset_ref, "--csv", "--page-size", "500",
    ], capture=True)
    remote_rows = list(csv.DictReader(raw.splitlines()))
    remote = {}
    for item in remote_rows:
        name = (item.get("name") or item.get("fileName") or "").replace("\\", "/")
        remote[name] = item
    expected = {row["dataset_path"]: row for row in expected_rows}
    if set(remote) != set(expected):
        missing = sorted(set(expected) - set(remote))
        extra = sorted(set(remote) - set(expected))
        raise RuntimeError(
            f"Published file listing mismatch: {len(missing)} missing and {len(extra)} extra. "
            f"Missing examples: {missing[:5]}; extra examples: {extra[:5]}"
        )
    for name, row in expected.items():
        if int(remote[name].get("size", -1)) != int(row["size_bytes"]):
            raise RuntimeError(f"Remote size mismatch for {name}")


def download_one_slide(row, dtt_client, dtt_root):
    file_root = dtt_root / "downloads" / row["file_id"]
    file_root.mkdir(parents=True, exist_ok=True)
    manifest_path = dtt_root / f"{row['file_id']}.tsv"
    common.write_dtt_manifest(manifest_path, [row])
    command = [
        str(dtt_client), "download",
        "--manifest", str(manifest_path),
        "--dir", str(file_root),
        "--retry-amount", "10",
        "--wait-time", "10",
        "--n-processes", "1",
        "--save-interval", "67108864",
        "--color_off",
    ]
    print(f"Downloading {row['file_name']} ({int(row['size_bytes']) / 1e9:.3f} GB).", flush=True)
    subprocess.run(command, check=True)
    candidates = [
        path for path in file_root.rglob(row["file_name"])
        if path.is_file() and row["file_id"] in path.parts
    ]
    if len(candidates) != 1:
        raise RuntimeError(
            f"GDC Data Transfer Tool returned {len(candidates)} copies of {row['file_name']}"
        )
    source = candidates[0]
    if source.stat().st_size != int(row["size_bytes"]):
        raise RuntimeError(f"GDC size check failed for {row['file_name']}")
    if common.md5sum(source).lower() != row["md5"].lower():
        raise RuntimeError(f"GDC MD5 check failed for {row['file_name']}")
    return source, file_root


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--control-root", required=True, type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--batch-manifest", type=Path)
    parser.add_argument("--work-root", type=Path, default=Path("/tmp/dataset_wsi_single"))
    parser.add_argument("--max-batches", type=int, default=1,
                        help="Process at most this many pending logical batches per run.")
    parser.add_argument("--checkpoint-every", type=int, default=1,
                        help="Persist progress after this many newly uploaded files.")
    parser.add_argument("--max-private-gb", type=float, default=200.0)
    parser.add_argument("--quota-margin-gb", type=float, default=1.0)
    parser.add_argument("--pilot", action="store_true",
                        help="Upload and checkpoint only the smallest slide; skips full-cohort quota gate.")
    parser.add_argument("--preflight-only", action="store_true")
    args = parser.parse_args()

    manifest_path = args.manifest or (args.control_root / "DATASET_MANIFEST.csv")
    batch_path = args.batch_manifest or (args.control_root / "BATCH_MANIFEST.csv")
    for path in (manifest_path, batch_path):
        if not path.is_file():
            raise FileNotFoundError(path)
    expected_rows = load_expected_rows(args.control_root, manifest_path)
    batch_map = load_batch_assignments(batch_path, expected_rows)
    total_wsi_bytes = sum(int(row["size_bytes"]) for row in expected_rows if not row["file_id"].startswith("control:"))
    largest_wsi_bytes = max(int(row["size_bytes"]) for row in expected_rows if not row["file_id"].startswith("control:"))

    probe = args.work_root
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    scratch_free = shutil.disk_usage(probe).free
    scratch_need = largest_wsi_bytes + 1_000_000_000
    print(f"Target Dataset: {DATASET_ID}")
    print(f"Checkpoint Dataset: {PROGRESS_DATASET_ID}")
    print(f"WSI total: {total_wsi_bytes / 1e9:.3f} GB; largest slide: {largest_wsi_bytes / 1e9:.3f} GB")
    print(f"Scratch free: {scratch_free / 1e9:.2f} GB; estimated peak need: {scratch_need / 1e9:.2f} GB")
    if scratch_free < scratch_need:
        raise RuntimeError("Not enough /tmp space for one slide and a safety margin.")
    if args.preflight_only:
        print("Manifest and one-slide scratch preflight passed.")
        return 0

    # The Kaggle notebook injects this secret into the environment before invoking the runner.
    if not os.environ.get("KAGGLE_API_TOKEN"):
        raise RuntimeError("KAGGLE_API_TOKEN is missing from the environment.")
    try:
        from kagglehub.clients import build_kaggle_client
    except ImportError as exc:
        raise RuntimeError("Install kagglehub in the Kaggle Notebook before running this script.") from exc
    from importlib.metadata import PackageNotFoundError, version

    try:
        kagglehub_version = version("kagglehub")
    except PackageNotFoundError as exc:
        raise RuntimeError("kagglehub is not installed in the Kaggle Notebook.") from exc
    if kagglehub_version != KAGGLEHUB_REQUIRED_VERSION:
        raise RuntimeError(
            f"This runner requires kagglehub=={KAGGLEHUB_REQUIRED_VERSION}; "
            f"found {kagglehub_version}. Re-run the notebook setup cell."
        )

    api_token = os.environ["KAGGLE_API_TOKEN"]
    api = authenticated_kaggle_api(api_token)
    datasets = kaggle_datasets(api)
    progress_exists = PROGRESS_DATASET_ID in datasets
    progress_download_root = args.work_root / "progress_download"
    progress_root = args.work_root / "progress_publish"
    if progress_exists:
        remote_csv, remote_json = download_remote_progress(progress_download_root)
        recorded_rows = read_csv(remote_csv)
        state = json.loads(remote_json.read_text(encoding="utf-8"))
        if len(recorded_rows) != len(expected_rows):
            raise RuntimeError("Remote checkpoint row count does not match the canonical manifest.")
        by_id = {row["file_id"]: row for row in recorded_rows}
        for expected in expected_rows:
            recorded = by_id.get(expected["file_id"])
            if not recorded:
                raise RuntimeError(f"Remote checkpoint is missing {expected['file_id']}")
            for field in ("dataset_path", "size_bytes", "md5"):
                if recorded[field] != expected[field]:
                    raise RuntimeError(f"Checkpoint mismatch for {expected['file_id']} field {field}")
        rows = []
        for expected in expected_rows:
            recorded = by_id[expected["file_id"]]
            # The checkpoint stores only upload state. Retain canonical manifest
            # metadata such as file_name and state for GDC Data Transfer Tool calls.
            merged = dict(expected)
            for field in PROGRESS_FIELDS:
                merged[field] = recorded[field]
            rows.append(merged)
    else:
        rows = expected_rows
        state = {"finalization": {"status": "pending", "version_before": None}, "updated_at_utc": utc_now()}

    indexed = {row["file_id"]: row for row in rows}
    existing_tokens = sum(bool(row["upload_token"]) for row in rows)
    print(f"Checkpoint contains {existing_tokens}/{len(rows)} file tokens.", flush=True)

    if not args.pilot:
        private_used = private_bytes(datasets)
        headroom = int(args.max_private_gb * 1e9) - private_used
        need = total_wsi_bytes + int(args.quota_margin_gb * 1e9)
        print(f"Private Kaggle storage: {private_used / 1e9:.3f} GB used; {headroom / 1e9:.3f} GB available.")
        if need > headroom:
            raise RuntimeError(
                f"Quota gate stopped before downloading: cohort plus margin needs about {need / 1e9:.3f} GB, "
                f"but only {headroom / 1e9:.3f} GB is available. Free more private quota first."
            )

    args.work_root.mkdir(parents=True, exist_ok=True)
    dtt_root = args.work_root / "gdc"
    session = common.make_session()
    try:
        dtt_client = common.get_gdc_client(dtt_root / "client", session)
    finally:
        session.close()
    kaggle_client = build_kaggle_client()

    uploaded_since_checkpoint = 0
    checkpoint_every = max(1, args.checkpoint_every)

    def checkpoint(force=False):
        nonlocal progress_exists, uploaded_since_checkpoint
        if not force and uploaded_since_checkpoint < checkpoint_every:
            return
        state["updated_at_utc"] = utc_now()
        progress_exists = publish_progress(progress_root, rows, state, progress_exists)
        uploaded_since_checkpoint = 0
        print(
            f"Saved remote checkpoint: {sum(bool(item['upload_token']) for item in rows)}/{len(rows)} files.",
            flush=True,
        )

    # Root audit files are tiny and must also be included in the final Dataset version.
    for row in rows:
        if not row["file_id"].startswith("control:") or row["upload_token"]:
            continue
        source = args.control_root / row["dataset_path"]
        if source.stat().st_size != int(row["size_bytes"]) or common.md5sum(source).lower() != row["md5"]:
            raise RuntimeError(f"Control file changed after the manifest was prepared: {source.name}")
        row["upload_token"] = upload_file_blob(kaggle_client, source)
        row["tokenized_at_utc"] = utc_now()
        uploaded_since_checkpoint += 1
        print(f"Uploaded root audit file: {source.name}", flush=True)
        checkpoint()

    if args.pilot:
        already_piloted = [
            row for row in rows
            if not row["file_id"].startswith("control:") and row["upload_token"]
        ]
        pending = [
            row for row in rows
            if not row["file_id"].startswith("control:") and not row["upload_token"]
        ]
        if already_piloted:
            pilot_row = min(already_piloted, key=lambda item: int(item["size_bytes"]))
            print(f"Pilot checkpoint recovered: {pilot_row['dataset_path']} already has a token.", flush=True)
        elif pending:
            row = min(pending, key=lambda item: int(item["size_bytes"]))
            source, file_root = download_one_slide(row, dtt_client, dtt_root)
            try:
                row["upload_token"] = upload_file_blob(kaggle_client, source)
                row["tokenized_at_utc"] = utc_now()
                uploaded_since_checkpoint += 1
                print(f"Pilot token saved for {row['dataset_path']}.", flush=True)
                checkpoint(force=True)
            finally:
                shutil.rmtree(file_root, ignore_errors=True)
        else:
            print("No SVS remains to pilot.", flush=True)
        print("Pilot complete. Restart the Kaggle runtime and run again to confirm the progress Dataset resumes.")
        return 0

    processed_batches = 0
    for batch_id, file_ids in batch_map.items():
        pending_ids = [file_id for file_id in file_ids if not indexed[file_id]["upload_token"]]
        if not pending_ids:
            continue
        if processed_batches >= args.max_batches:
            break
        print(f"Processing {batch_id}: {len(pending_ids)} slides still need upload tokens.", flush=True)
        for file_id in pending_ids:
            row = indexed[file_id]
            source, file_root = download_one_slide(row, dtt_client, dtt_root)
            try:
                row["upload_token"] = upload_file_blob(kaggle_client, source)
                row["tokenized_at_utc"] = utc_now()
                uploaded_since_checkpoint += 1
                print(f"Staged and verified {row['dataset_path']}.", flush=True)
                checkpoint()
            finally:
                shutil.rmtree(file_root, ignore_errors=True)
        checkpoint(force=True)
        processed_batches += 1

    tokenized = sum(bool(row["upload_token"]) for row in rows)
    if tokenized != len(rows):
        print(
            f"Progress: {tokenized}/{len(rows)} files have saved tokens. "
            "Run Save & Run All again for the next batch. The final Dataset version has not been created yet.",
            flush=True,
        )
        return 0

    if state.get("finalization", {}).get("status") == "complete":
        wait_dataset_ready(DATASET_ID)
        verify_remote_dataset(DATASET_ID, rows)
        print(f"COMPLETE: {DATASET_ID} already contains all {len(rows)} verified files.", flush=True)
        return 0

    # Record intent before the final API request so a runtime reset can reconcile it.
    if state.get("finalization", {}).get("status") != "submitting":
        current = datasets.get(DATASET_ID)
        version_before = int(getattr(current, "current_version_number", 0) or 0) if current else 0
        state["finalization"] = {"status": "submitting", "version_before": version_before}
        checkpoint(force=True)

    final_status = state.get("finalization", {})
    current_datasets = kaggle_datasets(api)
    current = current_datasets.get(DATASET_ID)
    current_version = int(getattr(current, "current_version_number", 0) or 0) if current else 0
    version_before = int(final_status.get("version_before") or 0)
    if final_status.get("status") == "submitting" and current_version > version_before:
        print("A final version request was already accepted; checking its remote files.", flush=True)
    else:
        create_dataset_version(rows, "Upload verified TCGA LUAD/LUSC WSI cohort")
        print("Kaggle accepted the complete Dataset version request.", flush=True)

    wait_dataset_ready(DATASET_ID)
    verify_remote_dataset(DATASET_ID, rows)
    state["finalization"] = {"status": "complete", "completed_at_utc": utc_now()}
    checkpoint(force=True)
    print(f"COMPLETE: all {len(rows)} files are listed in {DATASET_ID} with matching sizes.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
