#!/usr/bin/env python3
"""Build patient- and tissue-source-site-disjoint TCGA LUAD/LUSC manifests.

The source-site assignments follow the official GDC TCGA Tissue Source Site table.
The fixed split holds Asterand + Johns Hopkins out for test and IGC + Prince
Charles Hospital out for validation. Each split contains one primary diagnostic
SVS per patient and has exact class counts: train 60, validation 20, test 40.
"""

import argparse
import csv
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

LABELS = ("LUAD", "LUSC")
COUNTS = {"train": 60, "validation": 20, "test": 40}
PATIENT_RE = re.compile(r"^TCGA-([A-Z0-9]{2})-([A-Z0-9]{4})-(\d{2})", re.I)
GDC_TSS_URL = "https://gdc.cancer.gov/resources-tcga-users/tcga-code-tables/tissue-source-site-codes"

# TSS code -> official GDC Source Site name. Aliases used for both projects are
# normalized to the same string so that a site cannot cross split boundaries.
TSS_TO_SITE = {
    "05": "Indivumed", "35": "Cureline", "38": "UNC", "44": "Christiana Healthcare",
    "49": "Johns Hopkins", "4B": "Mary Bird Perkins Cancer Center - Our Lady of the Lake",
    "50": "University of Pittsburgh", "53": "University of Miami",
    "55": "International Genomics Consortium", "62": "Thoraxklinik at University Hospital Heidelberg",
    "64": "Fox Chase Cancer Center", "67": "St. Joseph's Medical Center (MD)",
    "69": "Washington University - Cleveland Clinic", "71": "ILSBio", "73": "Roswell Park",
    "75": "Ontario Institute for Cancer Research", "78": "Prince Charles Hospital",
    "80": "Ontario Institute for Cancer Research", "83": "CHI-Penrose Colorado",
    "86": "Asterand", "91": "ABS - IUPUI", "93": "Washington University - St. Louis",
    "95": "Washington University - Emory", "97": "Washington University - NYU",
    "99": "Washington University - Alabama", "J2": "ABS - Lahey Clinic",
    "L4": "Gundersen Lutheran Health System", "L9": "Candler", "MN": "BLN - Baylor",
    "MP": "Washington University - Mayo Clinic", "NJ": "Washington University - Rush University",
    "O1": "Washington University - CALGB", "S2": "Albert Einstein Medical Center",
    "18": "Princess Margaret Hospital (Canada)", "21": "Fox Chase Cancer Center",
    "22": "Mayo Clinic - Rochester", "33": "Johns Hopkins", "34": "University of Pittsburgh",
    "37": "Cureline", "39": "MSKCC", "43": "Christiana Healthcare",
    "46": "St. Joseph's Medical Center (MD)", "51": "UNC", "52": "University of Miami",
    "56": "International Genomics Consortium", "58": "Thoraxklinik at University Hospital Heidelberg",
    "60": "Roswell Park", "63": "Ontario Institute for Cancer Research", "66": "Indivumed",
    "68": "Washington University - Cleveland Clinic", "6A": "University of Kansas",
    "70": "ILSBio", "77": "Prince Charles Hospital", "79": "Ontario Institute for Cancer Research",
    "85": "Asterand", "90": "ABS - IUPUI", "92": "Washington University - St. Louis",
    "94": "Washington University - Emory", "96": "Washington University - NYU",
    "98": "Washington University - Alabama", "J1": "ABS - Lahey Clinic",
    "L3": "Gundersen Lutheran Health System", "LA": "Candler",
    "MF": "University of Minnesota", "NC": "Washington University - CHUV",
    "NK": "Washington University - Rush University", "O2": "Washington University - CALGB",
    "XC": "Albert Einstein Medical Center",
}

# Each held-out source site remains exclusive to exactly one split. The
# allocation is balanced by site within each class where the cohort supports it.
TEST_ALLOCATION = {
    "Asterand": {"LUAD": 28, "LUSC": 28},
    "Johns Hopkins": {"LUAD": 12, "LUSC": 12},
}
VALIDATION_ALLOCATION = {
    "International Genomics Consortium": {"LUAD": 10, "LUSC": 10},
    "Prince Charles Hospital": {"LUAD": 10, "LUSC": 10},
}


def read_tsv(path):
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        if not reader.fieldnames or not {"id", "filename", "md5", "size", "state"}.issubset(reader.fieldnames):
            raise ValueError(f"Manifest GDC khong dung dinh dang: {path}")
        return reader.fieldnames, list(reader)


def load_candidates(root, label):
    _, rows = read_tsv(root / label / f"{label}_manifest.txt")
    metadata_path = root / label / f"{label}_metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8-sig"))
    meta_by_id = {item["file_id"]: item for item in metadata}
    patients = defaultdict(list)
    for row in rows:
        match = PATIENT_RE.match(row["filename"])
        if not match or not row["filename"].lower().endswith(".svs"):
            continue
        tss, participant, sample_type = match.groups()
        if sample_type != "01":
            continue  # TCGA primary solid tumor sample; excludes recurrence/metastasis codes.
        tss = tss.upper()
        if tss not in TSS_TO_SITE:
            raise ValueError(f"Chua co map TSS {tss}: {row['filename']}")
        item = meta_by_id.get(row["id"])
        if not item:
            raise ValueError(f"Khong co metadata cho file_id {row['id']}")
        if item.get("access") != "open" or item.get("data_format", "").upper() != "SVS":
            continue
        if item.get("data_type") != "Slide Image" or item.get("experimental_strategy") != "Diagnostic Slide":
            continue
        if row["state"] != "released" or int(row["size"]) <= 0:
            continue
        patient = f"TCGA-{tss}-{participant}".upper()
        patients[patient].append({
            **row,
            "label": label,
            "patient_id": patient,
            "tss_code": tss,
            "source_site": TSS_TO_SITE[tss],
            "sample_type_code": sample_type,
            "project": f"TCGA-{label}",
            "data_format": item.get("data_format"),
            "access": item.get("access"),
            "data_category": item.get("data_category"),
            "data_type": item.get("data_type"),
            "experimental_strategy": item.get("experimental_strategy"),
        })
    return patients


def choose_one_per_patient(patients, rng):
    chosen = {}
    for patient, candidates in patients.items():
        candidates = sorted(candidates, key=lambda r: (r["filename"], r["id"]))
        chosen[patient] = rng.choice(candidates)
    return chosen


def draw_rows(chosen, site, label, count, rng):
    pool = [row for row in chosen.values() if row["source_site"] == site]
    if len(pool) < count:
        raise ValueError(f"{label} / {site}: can {count}, chi co {len(pool)} benh nhan")
    return rng.sample(sorted(pool, key=lambda r: r["patient_id"]), count)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1] / "dataset" / "source",
                        help="Thu muc chua manifest goc va metadata (mac dinh: dataset/source)")
    parser.add_argument("--output", type=Path, default=Path(__file__).resolve().parent,
                        help="Thu muc dataset output (mac dinh: thu muc dataset)")
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    root = args.root.resolve()
    output = args.output.resolve()
    rng = random.Random(args.seed)
    selected_by_split = {name: {label: [] for label in LABELS} for name in COUNTS}
    all_candidates = {}

    try:
        for label in LABELS:
            per_patient = load_candidates(root, label)
            chosen = choose_one_per_patient(per_patient, random.Random(args.seed + (0 if label == "LUAD" else 1)))
            all_candidates[label] = chosen
            print(f"{label}: {len(chosen)} benh nhan primary, {len(per_patient)} patient ID duy nhat")

        for label in LABELS:
            chosen = all_candidates[label]
            for site, class_counts in TEST_ALLOCATION.items():
                selected_by_split["test"][label] += draw_rows(
                    chosen, site, label, class_counts[label], random.Random(args.seed + len(site) + (label == "LUSC"))
                )
            for site, class_counts in VALIDATION_ALLOCATION.items():
                selected_by_split["validation"][label] += draw_rows(
                    chosen, site, label, class_counts[label], random.Random(args.seed + len(site) + 101 + (label == "LUSC"))
                )

            held_out_sites = set(TEST_ALLOCATION) | set(VALIDATION_ALLOCATION)
            train_pool = [r for r in chosen.values() if r["source_site"] not in held_out_sites]
            if len(train_pool) < COUNTS["train"]:
                raise ValueError(f"{label}: chi co {len(train_pool)} benh nhan ngoai cac co so holdout")
            selected_by_split["train"][label] = random.Random(
                args.seed + 2026 + (label == "LUSC")
            ).sample(sorted(train_pool, key=lambda r: r["patient_id"]), COUNTS["train"])

        # Ensure exact counts, patient uniqueness, and site exclusivity across all splits.
        split_sites = {}
        split_patients = {}
        for split, per_label in selected_by_split.items():
            split_sites[split] = set()
            split_patients[split] = set()
            for label in LABELS:
                rows = per_label[label]
                if len(rows) != COUNTS[split]:
                    raise ValueError(f"{split}/{label}: can {COUNTS[split]}, co {len(rows)}")
                if len({r["patient_id"] for r in rows}) != len(rows):
                    raise ValueError(f"Trung patient trong {split}/{label}")
                split_sites[split].update(r["source_site"] for r in rows)
                split_patients[split].update(r["patient_id"] for r in rows)
        for left, right in (("train", "validation"), ("train", "test"), ("validation", "test")):
            site_overlap = split_sites[left] & split_sites[right]
            patient_overlap = split_patients[left] & split_patients[right]
            if site_overlap or patient_overlap:
                raise ValueError(f"Split {left}/{right} bi trung: sites={sorted(site_overlap)}, patients={sorted(patient_overlap)}")
    except (OSError, ValueError, KeyError, json.JSONDecodeError, csv.Error) as exc:
        print(f"LOI: {exc}", file=sys.stderr)
        return 1

    gdc_fields = ["id", "filename", "md5", "size", "state"]
    master_fields = ["label", "split", "patient_id", "tss_code", "source_site", "project",
                     "file_id", "file_name", "md5", "size_bytes", "size_gib", "state", "access",
                     "data_format", "data_category", "data_type", "experimental_strategy",
                     "sample_type_code", "image_qc_status"]
    master_rows = []
    site_counts = defaultdict(Counter)
    for split in ("train", "validation", "test"):
        for label in LABELS:
            rows = sorted(selected_by_split[split][label], key=lambda r: r["patient_id"])
            manifest = output / "manifests" / label / f"{label}_manifest_{split}.txt"
            manifest.parent.mkdir(parents=True, exist_ok=True)
            with manifest.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=gdc_fields, delimiter="\t", lineterminator="\n")
                writer.writeheader()
                writer.writerows({field: row[field] for field in gdc_fields} for row in rows)
            for row in rows:
                size_bytes = int(row["size"])
                master_rows.append({
                    "label": label, "split": split, "patient_id": row["patient_id"],
                    "tss_code": row["tss_code"], "source_site": row["source_site"],
                    "project": row["project"], "file_id": row["id"], "file_name": row["filename"],
                    "md5": row["md5"], "size_bytes": size_bytes,
                    "size_gib": f"{size_bytes / 1024**3:.4f}", "state": row["state"],
                    "access": row["access"], "data_format": row["data_format"],
                    "data_category": row["data_category"], "data_type": row["data_type"],
                    "experimental_strategy": row["experimental_strategy"],
                    "sample_type_code": row["sample_type_code"], "image_qc_status": "NOT_DOWNLOADED",
                })
                site_counts[(split, row["source_site"])][label] += 1

    # Balanced selected set, one primary WSI per patient.
    for label in LABELS:
        all_rows = [r for split in ("train", "validation", "test") for r in selected_by_split[split][label]]
        all_rows.sort(key=lambda r: (r["patient_id"], r["id"]))
        manifest = output / "manifests" / label / f"{label}_manifest_120.txt"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        with manifest.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=gdc_fields, delimiter="\t", lineterminator="\n")
            writer.writeheader()
            writer.writerows({field: row[field] for field in gdc_fields} for row in all_rows)

    master_rows.sort(key=lambda r: ({"train": 0, "validation": 1, "test": 2}[r["split"]], r["label"], r["patient_id"]))
    with (output / "DATASET_MANIFEST.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=master_fields)
        writer.writeheader()
        writer.writerows(master_rows)
    with (output / "TCGA_Lung_patient_splits.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["label", "split", "patient_id", "tss_code", "source_site", "file_id", "file_name", "size_bytes"])
        writer.writeheader()
        writer.writerows({k: row[k] for k in writer.fieldnames} for row in master_rows)
    with (output / "WSI_selection_120.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        fields = ["label", "split", "patient_id", "tss_code", "source_site", "file_id", "file_name", "md5", "size_bytes", "size_gib"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows({k: row[k] for k in fields} for row in master_rows)
    with (output / "SITE_SPLIT_AUDIT.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        fields = ["split", "source_site", "LUAD_patients", "LUSC_patients", "total_patients"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for split in ("train", "validation", "test"):
            for (this_split, site), counts in sorted(site_counts.items()):
                if this_split == split:
                    luad, lusc = counts["LUAD"], counts["LUSC"]
                    writer.writerow({"split": split, "source_site": site, "LUAD_patients": luad,
                                     "LUSC_patients": lusc, "total_patients": luad + lusc})
    with (output / "TCGA_TSS_site_map.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        fields = ["tss_code", "source_site", "reference"]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for code, site in sorted(TSS_TO_SITE.items()):
            writer.writerow({"tss_code": code, "source_site": site, "reference": GDC_TSS_URL})
    print(f"Da tao manifest dataset tai {output}")
    for split in ("train", "validation", "test"):
        count = sum(len(selected_by_split[split][label]) for label in LABELS)
        gib = sum(int(row["size"]) for label in LABELS for row in selected_by_split[split][label]) / 1024**3
        print(f"{split}: {count} WSI, {COUNTS[split]} moi lop, {gib:.2f} GiB")
    print("Site holdout: validation = IGC + Prince Charles; test = Asterand + Johns Hopkins.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
