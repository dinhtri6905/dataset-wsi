# Thông tin Dataset TCGA-LUAD và TCGA-LUSC (WSI .svs)

> **Mục tiêu:** Tổng hợp nguồn dữ liệu ảnh mô bệnh học Whole Slide Image (WSI) của hai loại ung thư phổi LUAD và LUSC, nhằm phục vụ nghiên cứu và huấn luyện mô hình phân loại ảnh.
>
> **Ngày ghi nhận:** 21/10/2026. Các số liệu là thống kê theo trang dự án GDC tại thời điểm tham khảo, không phải số ảnh đã được tải về máy.

## 1. Nguồn dữ liệu

Hai dataset thuộc chương trình **The Cancer Genome Atlas (TCGA)**, được phân phối qua **Genomic Data Commons (GDC)** của **National Cancer Institute (NCI)**.

- **TCGA-LUAD — Lung Adenocarcinoma:** Ung thư biểu mô tuyến phổi.
- **TCGA-LUSC — Lung Squamous Cell Carcinoma:** Ung thư biểu mô tế bào vảy phổi.

Đường dẫn chính thức:

- TCGA-LUAD: https://portal.gdc.cancer.gov/projects/TCGA-LUAD
- TCGA-LUSC: https://portal.gdc.cancer.gov/projects/TCGA-LUSC
- GDC Repository: https://portal.gdc.cancer.gov/repository

## 2. Thống kê dataset

| Chỉ tiêu | TCGA-LUAD | TCGA-LUSC |
|---|---:|---:|
| Tên bệnh | Lung Adenocarcinoma | Lung Squamous Cell Carcinoma |
| Cơ quan | Phổi | Phổi |
| Tổng số ca bệnh trong project | 585 | 504 |
| Số ca bệnh có Diagnostic Slide | 478 | 478 |
| Số file Diagnostic Slide | 541 | 512 |
| Loại dữ liệu được chọn | Whole Slide Image (WSI) | Whole Slide Image (WSI) |
| Định dạng mục tiêu | `.svs` | `.svs` |
| Nhãn đề xuất cho mô hình | LUAD = `0` | LUSC = `1` |
| Tổng dung lượng của các SVS đã lọc | **415,09 GB** (giao diện Repository của người dùng) | **Chưa xác nhận** — kiểm tra trên Repository |

**Tổng theo hai nhóm Diagnostic Slide:** 1.053 file ảnh và 956 lượt ca bệnh có slide (478 + 478). Đây là tổng đếm theo từng project, không phải số mẫu cuối cùng sau khi kiểm soát chất lượng, loại trùng hoặc chọn một slide/bệnh nhân.

> **Lưu ý về tổng dung lượng:** Khoảng **800 GB** là ước lượng cho hai lớp trong quá trình lập kế hoạch; chưa phải tổng dung lượng đã kiểm chứng. Chỉ có **415,09 GB** của LUAD được xác nhận từ ảnh chụp màn hình Repository. Khi lọc LUSC, cần ghi nhận dung lượng thực tế tại thanh **TOTAL OF ... GB**.

**Nguồn số lượng cases/slides:**

- [GDC TCGA-LUAD — Cases and File Counts by Experimental Strategy](https://portal.gdc.cancer.gov/projects/TCGA-LUAD)
- [GDC TCGA-LUSC — Cases and File Counts by Experimental Strategy](https://portal.gdc.cancer.gov/projects/TCGA-LUSC)

## 3. Đặc điểm ảnh WSI

- **WSI (Whole Slide Image):** Ảnh số hóa toàn bộ tiêu bản mô bệnh học, thường có kích thước rất lớn và nhiều mức phân giải.
- **`.svs`:** Một định dạng lưu trữ ảnh tiêu bản số, thường được dùng với máy quét Aperio; có thể đọc bằng OpenSlide hoặc QuPath.
- **H&E (Hematoxylin & Eosin):** Phương pháp nhuộm mô bệnh học thường gặp trong các ảnh chẩn đoán TCGA; cần kiểm tra metadata/slide cụ thể nếu nghiên cứu yêu cầu xác nhận chính xác kiểu nhuộm.
- **Diagnostic Slide:** Ảnh tiêu bản phục vụ chẩn đoán; thích hợp làm điểm khởi đầu cho bài toán phân loại mô bệnh học.
- **Metadata:** Cho phép liên kết tên file, UUID, dữ liệu bệnh phẩm và mã bệnh nhân (case ID).
- **Access = Open:** Những file SVS được lọc với quyền `open` có thể tải mà không cần quyền truy cập dữ liệu controlled; một số loại dữ liệu khác trong cùng project có thể bị hạn chế.

Trong bộ lọc **TCGA-LUAD** đã được kiểm tra trên GDC Repository, 541 file đều là `Diagnostic Slide`, `biospecimen`, `Slide Image`, `.svs`, `open`, `tumor`, `solid tissue`, `ffpe`; mục **Tumor Descriptor** gồm 540 `primary` và 1 `recurrence`. Nếu chỉ muốn nghiên cứu ung thư nguyên phát, nên lọc thêm `primary` trước khi chọn mẫu.

## 4. Quy tắc lọc trong GDC Repository

Lọc riêng cho từng project để tạo manifest và metadata tương ứng:

| Bộ lọc | Giá trị |
|---|---|
| Project | `TCGA-LUAD` **hoặc** `TCGA-LUSC` |
| Data Category | `biospecimen` |
| Data Type | `Slide Image` |
| Data Format | `svs` |
| Experimental Strategy | `Diagnostic Slide` |
| Access | `open` |
| Tissue Type | `tumor` |
| Tumor Descriptor | Ưu tiên `primary` nếu cần loại slide tái phát |

Số file thực tế có thể thấp hơn số Diagnostic Slide trên trang tổng quan khi áp dụng thêm những bộ lọc như `primary`.

## 5. File đã xuất và cấu trúc lưu trữ

Thư mục đang sử dụng:

```text
TCGA_Lung/
├── LUAD/
│   ├── LUAD_files.json
│   ├── LUAD_files_table.tsv
│   ├── LUAD_manifest.txt
│   └── LUAD_metadata.json
└── LUSC/
    ├── LUSC_files.json
    ├── LUSC_files_table.tsv
    ├── LUSC_manifest.txt
    └── LUSC_metadata.json
```

Ý nghĩa các file:

| File | Vai trò |
|---|---|
| `*_files.json` | Danh sách file ở dạng JSON |
| `*_files_table.tsv` | Bảng file xuất từ giao diện (cần kiểm tra số dòng; không mặc định đủ tất cả file) |
| `*_manifest.txt` | Danh sách UUID, tên file, kích thước, checksum để dùng với `gdc-client` |
| `*_metadata.json` | Metadata bổ sung để liên kết file với thông tin ca bệnh/bệnh phẩm |

**Các file trên chỉ là metadata/manifest, chưa phải ảnh `.svs` đã tải.**

## 6. Ứng dụng trong Deep Learning

### 6.1. Bài toán phân loại

Phân loại nhị phân ảnh mô bệnh học phổi:

```text
Ảnh WSI (.svs)
    ↓
Phát hiện vùng mô (tissue detection)
    ↓
Trích xuất các patch ảnh
    ↓
Mô hình Deep Learning hoặc Multiple Instance Learning (MIL)
    ↓
LUAD (0) / LUSC (1)
```

Các phương án mô hình có thể gồm CNN cho patch hoặc MIL cho bài toán nhãn ở mức slide. Nhãn `0` và `1` là **quy ước do nhóm nghiên cứu đặt**, không phải trường nhãn mã hóa sẵn của GDC.

### 6.2. Chọn tập con thay vì tải toàn bộ

| Giai đoạn | LUAD | LUSC | Tổng WSI | Mục tiêu |
|---|---:|---:|---:|---|
| Kiểm tra pipeline | 5 | 5 | 10 | Thử mở SVS, xem vùng mô, trích xuất patch |
| Pilot nhỏ | 10 | 10 | 20 | Kiểm tra toàn bộ quy trình xử lý và huấn luyện |
| Thử nghiệm | 50 | 50 | 100 | So sánh một số phương án mô hình |
| Mở rộng | 100 | 100 | 200 | Đánh giá trên tập rộng hơn, tùy tài nguyên |

**Đề xuất bắt đầu với 10 LUAD + 10 LUSC** để kiểm tra kỹ thuật, rồi tăng dần theo dung lượng thực tế và kết quả. Tập 10–20 ảnh không đủ để kết luận về khả năng khái quát hóa của mô hình.

**Nguyên tắc chọn mẫu:**

1. Chọn cân bằng số lượng ảnh giữa LUAD và LUSC nếu nghiên cứu hướng đến hai lớp cân bằng.
2. Ưu tiên **một WSI mỗi bệnh nhân** ở giai đoạn ban đầu; không chỉ chọn theo UUID hay lấy những file đầu tiên trong danh sách.
3. Giữ thông tin `case_id`, `file_id`, `file_name`, `label`, `file_size` trong bảng subset.
4. Chọn bằng random seed cố định để tái lập, sau đó kiểm tra chất lượng ảnh.
5. **Chia train/validation/test theo bệnh nhân**, không chia ngẫu nhiên các patch từ cùng bệnh nhân vào nhiều tập.
6. Tính tổng dung lượng dự kiến từ cột `size` trong manifest trước khi bắt đầu tải.
7. Nếu giới hạn dung lượng từng ảnh để tiết kiệm ổ đĩa, ghi rõ đó là tiêu chí chọn mẫu vì có thể tạo ra thiên lệch dữ liệu.

### 6.3. Ví dụ dung lượng cần dự trù

Dung lượng thực tế phụ thuộc ảnh được chọn. Nếu giả định **tối đa 1,5 GiB/ảnh** thì:

| Số ảnh / lớp | Tổng ảnh | Dung lượng tối đa theo giả định |
|---:|---:|---:|
| 5 | 10 | 15 GiB |
| 10 | 20 | 30 GiB |
| 50 | 100 | 150 GiB |
| 100 | 200 | 300 GiB |

Đây là **ngân sách dung lượng giả định**, không phải dung lượng trung bình thực tế của dataset. Có thể cần thêm bộ nhớ cho patch và dữ liệu trung gian.

## 7. Tải subset được chọn

Tạo manifest rút gọn cho từng lớp, ví dụ `LUAD_manifest_10.txt` và `LUSC_manifest_10.txt`. Manifest phải giữ dòng tiêu đề chuẩn của GDC cùng các dòng file được chọn. Sau đó dùng [GDC Data Transfer Tool](https://gdc.cancer.gov/access-data/gdc-data-transfer-tool).

Ví dụ trên Windows PowerShell, từ thư mục `TCGA_Lung`, khi `gdc-client.exe` đã nằm trong `PATH`:

```powershell
gdc-client download -m .\LUAD\LUAD_manifest_10.txt -d .\LUAD\WSI
gdc-client download -m .\LUSC\LUSC_manifest_10.txt -d .\LUSC\WSI
```

Nếu công cụ nằm cùng thư mục lệnh, thay `gdc-client` bằng `.\gdc-client.exe`. Không dùng hai manifest đầy đủ nếu chỉ muốn tải subset.

## 8. Hạn chế và lưu ý nghiên cứu

- **LUAD/LUSC là nhãn ở cấp dự án/ca bệnh**, không có nghĩa mọi patch trong một slide đều chứa tế bào ung thư. Phải lọc vùng nền, mô thường, artefact và đánh giá mô học khi cần.
- Nhiều WSI có thể thuộc một bệnh nhân; thao tác chia dữ liệu sai có thể làm tăng giả tạo độ chính xác.
- WSI có thể khác nhau về scanner, chất lượng, độ phân giải và màu nhuộm.
- Nếu muốn lớp `Normal`, cần thu thập và xác thực slide mô bình thường riêng, không tự gán Normal từ tên project.
- Thống kê của GDC có thể thay đổi theo phiên bản dữ liệu và bộ lọc.
- Các dự án nghiên cứu nghiêm túc cần mô tả tiêu chí chọn mẫu, cỡ mẫu và hạn chế khi chỉ dùng subset.

## 9. Tài liệu tham khảo

1. [GDC Data Portal — TCGA-LUAD](https://portal.gdc.cancer.gov/projects/TCGA-LUAD)
2. [GDC Data Portal — TCGA-LUSC](https://portal.gdc.cancer.gov/projects/TCGA-LUSC)
3. [GDC Repository](https://portal.gdc.cancer.gov/repository)
4. [GDC Data Transfer Tool](https://gdc.cancer.gov/access-data/gdc-data-transfer-tool)
5. [OpenSlide](https://openslide.org/)

---

**Trạng thái hiện tại:** Đã chuẩn bị metadata và manifest cho LUAD/LUSC. Chưa xác nhận tổng kích thước subset thực tế hoặc số file đã được tải `.svs` từ hai manifest trên máy người dùng.
