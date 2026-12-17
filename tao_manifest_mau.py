#!/usr/bin/env python3
"""Tao GDC manifest nho cho TCGA-LUAD va TCGA-LUSC (mot slide / benh nhan).

Chi dung thu vien chuan Python. Khong tai anh, khong sua manifest goc.
"""

import argparse
import csv
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

PATIENT_PATTERN = re.compile(r"^(TCGA-[A-Z0-9]{2}-[A-Z0-9]{4})-", re.IGNORECASE)
LABELS = ("LUAD", "LUSC")
GIB = 1024 ** 3


def read_manifest(path):
    if not path.is_file():
        raise ValueError(f"Khong tim thay manifest: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        headers = reader.fieldnames
        if not headers:
            raise ValueError(f"Manifest rong: {path}")
        fields = {name.strip().lower(): name for name in headers}
        missing = {"id", "filename", "size"}.difference(fields)
        if missing:
            raise ValueError(f"{path.name}: thieu cot {sorted(missing)}; cot hien co = {headers}")
        data = list(reader)
    return headers, fields, data


def select_rows(label, path, count, max_gib, seed):
    headers, fields, data = read_manifest(path)
    by_patient = defaultdict(list)
    skipped = {"not_svs": 0, "invalid_patient_id": 0, "invalid_size": 0, "over_limit": 0}
    seen_ids = set()

    for row in data:
        file_id = (row.get(fields["id"]) or "").strip()
        filename = (row.get(fields["filename"]) or "").strip()
        if not filename.lower().endswith(".svs"):
            skipped["not_svs"] += 1
            continue
        match = PATIENT_PATTERN.match(filename)
        if not match or not file_id:
            skipped["invalid_patient_id"] += 1
            continue
        try:
            byte_size = int((row.get(fields["size"]) or "").strip())
            if byte_size <= 0:
                raise ValueError("zero size")
        except ValueError:
            skipped["invalid_size"] += 1
            continue
        if max_gib > 0 and byte_size > max_gib * GIB:
            skipped["over_limit"] += 1
            continue
        if file_id in seen_ids:
            continue
        seen_ids.add(file_id)
        by_patient[match.group(1).upper()].append((row, byte_size))

    # Gan cung seed va gioi han size, khi tang --per-class thi tap cu duoc giu nguyen.
    rng = random.Random(seed + (0 if label == "LUAD" else 1))
    patient_ids = sorted(by_patient)
    chosen_by_patient = {
        patient_id: rng.choice(sorted(by_patient[patient_id], key=lambda pair: pair[0][fields["filename"]]))
        for patient_id in patient_ids
    }
    rng.shuffle(patient_ids)
    if len(patient_ids) < count:
        raise ValueError(
            f"{label}: chi co {len(patient_ids)} benh nhan phu hop, it hon {count}. "
            "Giam --per-class hoac tang --max-size-gib (0 = khong gioi han)."
        )

    selected = [(patient_id, *chosen_by_patient[patient_id]) for patient_id in patient_ids[:count]]
    return headers, fields, selected, len(data), skipped, len(patient_ids)


def main():
    parser = argparse.ArgumentParser(
        description="Tao manifest con can bang LUAD/LUSC, ngau nhien co seed, toi da 1 SVS moi benh nhan."
    )
    parser.add_argument("--root", type=Path, default=Path("."), help="Thu muc TCGA_Lung (mac dinh: thu muc hien tai)")
    parser.add_argument("--per-class", type=int, default=10, help="So slide / moi loai benh (mac dinh: 10)")
    parser.add_argument("--max-size-gib", type=float, default=1.5, help="Gioi han moi SVS theo GiB (0 = khong gioi han)")
    parser.add_argument("--seed", type=int, default=2026, help="Seed de lay mau co the tai lap")
    args = parser.parse_args()
    if args.per_class <= 0 or args.max_size_gib < 0:
        parser.error("--per-class phai > 0 va --max-size-gib phai >= 0")

    root = args.root.resolve()
    # Xac thuc ca hai benh truoc khi ghi file moi.
    results = {}
    try:
        for label in LABELS:
            source = root / label / f"{label}_manifest.txt"
            results[label] = select_rows(label, source, args.per_class, args.max_size_gib, args.seed)
    except (ValueError, OSError, csv.Error) as exc:
        print(f"LOI: {exc}", file=sys.stderr)
        return 1

    audit_rows = []
    grand_total = 0
    for label, result in results.items():
        headers, fields, selected, original_count, skipped, patients = result
        output_path = root / label / f"{label}_manifest_{args.per_class}.txt"
        with output_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=headers, delimiter="\t", lineterminator="\n")
            writer.writeheader()
            writer.writerows(row for _, row, _ in selected)

        total_bytes = sum(byte_size for _, _, byte_size in selected)
        grand_total += total_bytes
        for patient_id, row, byte_size in selected:
            audit_rows.append({
                "label": label,
                "patient_id": patient_id,
                "file_id": row[fields["id"]],
                "file_name": row[fields["filename"]],
                "size_bytes": byte_size,
                "size_gib": f"{byte_size / GIB:.3f}",
                "source_manifest": f"{label}/{label}_manifest.txt",
            })

        print(f"{label}: {original_count} dong manifest goc, {patients} benh nhan du dieu kien")
        print(f"  -> {args.per_class} slide / {args.per_class} benh nhan, du kien {total_bytes / GIB:.2f} GiB")
        print(f"  -> {output_path}")
        print(f"  Bo qua: {skipped}")

    audit_path = root / f"WSI_selection_{args.per_class}.csv"
    with audit_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "label", "patient_id", "file_id", "file_name", "size_bytes", "size_gib", "source_manifest"
        ])
        writer.writeheader()
        writer.writerows(audit_rows)
    print(f"Tong cong: {2 * args.per_class} SVS, uoc tinh {grand_total / GIB:.2f} GiB (chua tai ve)")
    print(f"Danh sach da chon: {audit_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
