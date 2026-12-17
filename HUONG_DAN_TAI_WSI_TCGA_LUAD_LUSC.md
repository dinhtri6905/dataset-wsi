# Hướng dẫn tải một phần WSI `.svs` từ TCGA-LUAD và TCGA-LUSC

> **Phạm vi:** Windows PowerShell, Python 3, GDC Data Transfer Tool (`gdc-client`).  
> **Mục tiêu:** tải **N ảnh LUAD + N ảnh LUSC** từ các manifest GDC đã xuất, **không phải tải toàn bộ ~800 GB**.  
> **Nguyên tắc:** mỗi lớp cân bằng số lượng; tối đa **1 ảnh từ 1 bệnh nhân**; lấy mẫu ngẫu nhiên có seed để tái lập; tính dung lượng trước khi tải.

## 1. Dữ liệu bạn đang có

Thư mục hiện tại:

```text
C:\Users\PC\Desktop\SE374\Dataset\TCGA_Lung\
├── LUAD\
│   ├── LUAD_files.json
│   ├── LUAD_files_table.tsv
│   ├── LUAD_manifest.txt
│   └── LUAD_metadata.json
└── LUSC\
    ├── LUSC_files.json
    ├── LUSC_files_table.tsv
    ├── LUSC_manifest.txt
    └── LUSC_metadata.json
```

- `LUAD_manifest.txt` và `LUSC_manifest.txt` chứa danh sách file để tải (UUID, tên, MD5, dung lượng…). **Chúng không phải ảnh**.
- Hai file `*_metadata.json` dùng cho kiểm tra thông tin bệnh phẩm/bệnh nhân và các phân tích sau này.
- TSV/JSON danh sách file chỉ là dữ liệu mô tả. Đặc biệt, nếu `*_files_table.tsv` có ít dòng thì **không** dùng số dòng đó làm tổng số ảnh; hãy đọc manifest.
- LUAD bạn đã lọc `Diagnostic Slide` + `Slide Image` + `SVS` + `open` + `tumor`, màn hình GDC hiển thị 541 file, 478 cases, khoảng 415,09 GB. **Chưa có dữ liệu manifest thực tế được cung cấp trong cuộc trò chuyện**, nên chưa thể xác nhận số dòng chính xác của hai manifest.

**Điểm cần kiểm tra:** Trước khi xuất manifest LUSC, bảo đảm bộ lọc tương tự LUAD. Nếu chỉ muốn **u nguyên phát**, cần lọc thêm **Tumor Descriptor → primary** rồi xuất lại manifest: ảnh màn hình LUAD trước đó có 540 `primary` và 1 `recurrence`; manifest hiện tại có thể gồm cả hai. Script phía dưới **không tự suy ra** primary/recurrence từ tên file.

## 2. Nên tải bao nhiêu ảnh?

| Giai đoạn | LUAD | LUSC | Mục đích | Giới hạn tổng dung lượng nếu mỗi ảnh ≤ 1,5 GiB |
|---|---:|---:|---|---:|
| Kiểm tra nhanh | 1 | 1 | Thử đường truyền và khả năng mở `.svs` | 3 GiB |
| **Pilot (đề xuất bắt đầu)** | **10** | **10** | Kiểm tra OpenSlide, tiền xử lý, patch extraction | **30 GiB** |
| Thử nghiệm ban đầu | 30 | 30 | Chạy pipeline/train thử, kiểm tra lỗi | 90 GiB |
| Mở rộng | 50 | 50 | Thử baseline nghiên cứu, nếu đủ nguồn lực | 150 GiB |

Đây là **mức trần lý thuyết**, không phải tổng tải thực tế: file thật thường có kích thước khác nhau. Script sẽ đọc cột `size` và tính **tổng GiB thực tế** của các ảnh được chọn trước khi download. GiB (2³⁰ byte) khác GB (10⁹ byte), nên con số có thể khác giao diện GDC.

**Khuyến nghị:** bắt đầu **10 ảnh mỗi loại**, sau đó tăng 30 hoặc 50 nếu pipeline chạy ổn. Mẫu nhỏ chỉ để xây dựng và kiểm thử quy trình, **chưa đủ để khẳng định mô hình tổng quát hóa tốt**. Hạn chế kích thước file giúp giảm dung lượng nhưng có thể gây **selection bias** (ví dụ kích thước WSI liên quan đến diện tích mô/scanner); khi làm nghiên cứu chính thức, nên dùng mẫu bệnh nhân đủ rộng và báo cáo rõ cách chọn.

## 3. Phương án tải một phần (không tải manifest đầy đủ)

Luồng thực hiện:

```text
LUAD_manifest.txt (toàn bộ) ──┐
                              ├─ Python: chọn ngẫu nhiên N bệnh nhân mỗi lớp,
LUSC_manifest.txt (toàn bộ) ──┘          tối đa 1 slide/bệnh nhân,
                                         giới hạn kích thước file
                                    │
                ┌───────────────────┴──────────────────────┐
                ▼                                          ▼
      LUAD_manifest_10.txt                        LUSC_manifest_10.txt
                │                                          │
                └──── gdc-client download (riêng từng lớp)┘
                                    │
                              20 file `.svs`
```

Script **không đổi manifest gốc**, chỉ tạo manifest con. Nó giữ nguyên các trường GDC và xuất thêm CSV giải thích ảnh nào được chọn.

## 4. Chuẩn bị công cụ

### 4.1. Python 3

Mở PowerShell trong thư mục `TCGA_Lung`:

```powershell
cd "C:\Users\PC\Desktop\SE374\Dataset\TCGA_Lung"
py -3 --version
```

Nếu `py -3` không tồn tại, cài Python 3 hoặc dùng lệnh `python` thay cho `py -3`.

### 4.2. GDC Data Transfer Tool

Tải bản Windows tại trang chính thức:

- https://gdc.cancer.gov/access-data/gdc-data-transfer-tool

Giải nén, đặt `gdc-client.exe` tại `TCGA_Lung\tools\gdc-client.exe` (hoặc dùng bản đã thêm vào PATH).

Kiểm tra:

```powershell
New-Item -ItemType Directory -Force ".\tools" | Out-Null
# Sao chép gdc-client.exe đã giải nén vào .\tools\ trước khi chạy:
.\tools\gdc-client.exe --version
```

**Không cần token** khi tất cả file được chọn đều là `Access = open`. Nếu có file `controlled`, cần làm đúng quy trình cấp quyền GDC.

## 5. Tạo manifest con cho số ảnh mong muốn

### 5.1. Đặt script vào thư mục gốc

Tải file `tao_manifest_mau.py` đi kèm tài liệu này và lưu tại:

```text
TCGA_Lung\tao_manifest_mau.py
```

Script chỉ sử dụng **thư viện chuẩn Python**, không cần `pip install`.

### 5.2. Chọn 10 ảnh LUAD và 10 ảnh LUSC

Từ PowerShell tại `TCGA_Lung`, chạy:

```powershell
py -3 .\tao_manifest_mau.py --per-class 10 --max-size-gib 1.5 --seed 2026
```

Ý nghĩa:

- `--per-class 10`: mỗi loại chọn 10 slide.
- `--max-size-gib 1.5`: chỉ xét slide có dung lượng **không quá 1,5 GiB**.
- `--seed 2026`: bảo đảm lần chạy sau cùng điều kiện sẽ chọn lại đúng mẫu.
- Mỗi bệnh nhân chỉ được chọn một WSI dựa trên patient barcode trong tên file TCGA (ví dụ `TCGA-38-4631`).
- Chọn LUAD/LUSC **riêng**, không chọn tùy ý 20 file từ manifest gộp.

Sau khi chạy thành công sẽ có:

```text
TCGA_Lung\
├── tao_manifest_mau.py
├── WSI_selection_10.csv             # Danh sách 20 ảnh đã chọn + kích thước + patient_id
├── LUAD\
│   ├── LUAD_manifest.txt            # Giữ nguyên
│   ├── LUAD_manifest_10.txt         # Mới: 10 file
│   └── ...
└── LUSC\
    ├── LUSC_manifest.txt            # Giữ nguyên
    ├── LUSC_manifest_10.txt         # Mới: 10 file
    └── ...
```

Terminal cũng in ra số slide đủ điều kiện và **tổng dung lượng dự kiến** cho mỗi lớp. Hãy xem kết quả này **trước khi** quyết định tải.

> Nếu báo lỗi `chỉ có ... bệnh nhân phù hợp`, thử tăng `--max-size-gib 2.0`, giảm `--per-class`, hoặc dùng `--max-size-gib 0` để không giới hạn size. Việc đổi mức giới hạn có thể thay đổi tập mẫu; ghi lại seed và tham số đã dùng.

## 6. Tải ảnh `.svs` thực tế

Tạo thư mục đích:

```powershell
New-Item -ItemType Directory -Force ".\LUAD\WSI" | Out-Null
New-Item -ItemType Directory -Force ".\LUSC\WSI" | Out-Null
```

**Chỉ dùng các manifest rút gọn (`*_manifest_10.txt`), không đưa `*_manifest.txt` gốc vào lệnh tải.**

Tải LUAD:

```powershell
.\tools\gdc-client.exe download -m ".\LUAD\LUAD_manifest_10.txt" -d ".\LUAD\WSI" -n 2 --no-related-files --no-annotations
```

Tải LUSC:

```powershell
.\tools\gdc-client.exe download -m ".\LUSC\LUSC_manifest_10.txt" -d ".\LUSC\WSI" -n 2 --no-related-files --no-annotations
```

Các tùy chọn:

- `-m`: đường dẫn tới manifest con.
- `-d`: thư mục đích.
- `-n 2`: giới hạn 2 kết nối của client, tùy máy/mạng có thể thay đổi.
- `--no-related-files --no-annotations`: không tải thêm related files hoặc annotations ngoài mục tiêu.

**Nếu mất mạng:** chạy lại **chính lệnh cũ với cùng manifest, cùng thư mục đích**. `gdc-client` hỗ trợ tải tiếp các file `.partial` chưa hoàn tất. Đừng xóa thư mục UUID, file `.partial` hoặc trạng thái download trong khi muốn resume.

Tải từng loại một là cách dễ quản lý băng thông, ổ cứng và lỗi phát sinh.

## 7. Kiểm tra kết quả sau khi tải

Mở PowerShell tại `TCGA_Lung`:

```powershell
# Đếm file SVS đã tải về
(Get-ChildItem ".\LUAD\WSI" -Filter "*.svs" -File -Recurse | Measure-Object).Count
(Get-ChildItem ".\LUSC\WSI" -Filter "*.svs" -File -Recurse | Measure-Object).Count

# Tìm file tải chưa xong (nếu có)
Get-ChildItem ".\LUAD\WSI", ".\LUSC\WSI" -Filter "*.partial" -File -Recurse

# Kiểm tra tổng dung lượng SVS đã có trên đĩa
$slides = Get-ChildItem ".\LUAD\WSI", ".\LUSC\WSI" -Filter "*.svs" -File -Recurse
"{0:N2} GiB" -f (($slides | Measure-Object -Property Length -Sum).Sum / 1GB)
```

Với `--per-class 10`, kết quả mong đợi là **10 file `.svs` LUAD và 10 file `.svs` LUSC**. DTT lưu chúng bên trong thư mục UUID, nên dùng `-Recurse` để đếm đúng.

Có thể kiểm tra khả năng mở ảnh bằng Python + OpenSlide/QuPath sau đó; **đừng** đọc nguyên slide ở độ phân giải tối đa vào RAM. Ưu tiên thumbnail hoặc patch theo vùng.

## 8. Khi muốn mở rộng từ 10 lên 30 hoặc 50 ảnh mỗi bệnh

**Giữ nguyên seed `2026` và `--max-size-gib 1.5`**, chỉ đổi `--per-class`:

```powershell
# Tăng lên 30 SVS mỗi lớp
py -3 .\tao_manifest_mau.py --per-class 30 --max-size-gib 1.5 --seed 2026

# Sau khi xem dung lượng dự kiến, tải với manifest mới:
.\tools\gdc-client.exe download -m ".\LUAD\LUAD_manifest_30.txt" -d ".\LUAD\WSI" -n 2 --no-related-files --no-annotations
.\tools\gdc-client.exe download -m ".\LUSC\LUSC_manifest_30.txt" -d ".\LUSC\WSI" -n 2 --no-related-files --no-annotations
```

Với manifest gốc và cách chọn không đổi, **10 ảnh trước nằm trong bộ 30 ảnh mới**; công cụ có thể kiểm tra và bỏ qua file đã tải xong trong cùng thư mục đích, đồng thời tiếp tục các file chưa hoàn tất.

Nếu bạn muốn **chỉ tải phần tăng thêm** (20 ảnh mới mỗi lớp) để quản lý chính xác dung lượng mạng, có thể tạo manifest chênh lệch bằng cách so sánh UUID trong `*_manifest_30.txt` với `*_manifest_10.txt`. Tuy nhiên, cách chạy lại manifest 30 ở trên đơn giản và phù hợp để resume.

## 9. Nguyên tắc quan trọng khi làm Deep Learning

1. **Chống data leakage:** Chia `train/validation/test` theo `patient_id` (không chia ngẫu nhiên patch/slide). Một bệnh nhân không được xuất hiện ở nhiều tập.
2. **Nhãn:** `LUAD`/`LUSC` từ project là nhãn loại ung thư của ca bệnh; nên kiểm tra metadata, slide tumorality và chất lượng mô. Không suy ra mọi vùng trên slide đều là mô u.
3. **Tái lập:** Lưu file `WSI_selection_10.csv`, hai manifest rút gọn, `seed`, giới hạn kích thước, phiên bản GDC và ngày tải.
4. **Cân bằng:** Chọn số bệnh nhân hai lớp tương đương, nhưng không được coi dữ liệu cân bằng số lượng là đủ để loại trừ bias scanner/trung tâm/bệnh phẩm.
5. **Không đánh giá nghiên cứu từ pilot 10+10:** dùng để kiểm tra pipeline. Muốn báo cáo kết quả tin cậy, cần thiết kế tập dữ liệu lớn hơn và đánh giá ngoài TCGA nếu có điều kiện.
6. **File lớn:** Nên chuẩn bị dung lượng dự phòng cho patch/thumbnail, không chỉ dung lượng tải SVS.

## 10. Nguồn tham khảo chính thức

- GDC Data Transfer Tool (trang tải): https://gdc.cancer.gov/access-data/gdc-data-transfer-tool
- GDC Docs — Downloading Data Using a Manifest / Resuming: https://docs.gdc.cancer.gov/Data_Transfer_Tool/Users_Guide/Data_Download_and_Upload/
- GDC Docs — Preparing a Manifest: https://docs.gdc.cancer.gov/Data_Transfer_Tool/Users_Guide/Preparing_for_Data_Download_and_Upload/
- GDC Docs — Manifest File: https://docs.gdc.cancer.gov/Encyclopedia/pages/Manifest_File/
- GDC Docs — Troubleshooting: https://docs.gdc.cancer.gov/Data_Transfer_Tool/Users_Guide/Appendix_B_TroubleShooting/

---

## Phụ lục A — Mã nguồn `tao_manifest_mau.py`

Nếu không dùng file `.py` đính kèm, bạn có thể sao chép toàn bộ code dưới đây vào `TCGA_Lung\tao_manifest_mau.py`. Code hoạt động hoàn toàn offline trên hai file manifest đã tải, không gọi GDC API.

```python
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

```
