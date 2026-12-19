# Kế hoạch upload WSI lên Kaggle

## Dataset cuối

Tạo hoặc cập nhật một Dataset ảnh duy nhất:

```text
dinhtri950/dataset-wsi-luad-lusc
```

Nội dung cuối phải có đúng 236 ảnh SVS và bốn bảng manifest/audit ở root:

```text
dataset-wsi-luad-lusc/
├── train/
│   ├── LUAD/       # 63 SVS
│   └── LUSC/       # 63 SVS
├── validation/
│   ├── LUAD/       # 15 SVS
│   └── LUSC/       # 15 SVS
├── test/
│   ├── LUAD/       # 40 SVS
│   └── LUSC/       # 40 SVS
├── DATASET_MANIFEST.csv
├── SITE_SPLIT_AUDIT.csv
├── TCGA_Lung_patient_splits.csv
└── TCGA_TSS_site_map.csv
```

`dataset-metadata.json` là cấu hình dùng khi tạo Dataset; Kaggle không hiển thị nó như một file dữ liệu trong cây trên. Cohort hiện tại có 118 LUAD, 118 LUSC, tổng cộng 189,674,224,845 bytes. Mỗi patient và source site chỉ xuất hiện trong một split.

## `/tmp` có thể bị xóa

Không có bảo đảm Kaggle giữ `/tmp` khi runtime dừng, timeout hoặc khởi động lại. Tài liệu Kaggle mô tả phần scratchpad ngoài `/kaggle/working` là không được lưu sau phiên; phiên CPU/GPU có giới hạn thời gian chạy. Workflow trước tải cả cohort vào `/tmp`, nên khi runtime mất, những ảnh chưa upload có thể phải tải lại. ([Kaggle Notebook docs](https://www.kaggle.com/docs/notebooks))

Runner mới chỉ giữ **một ảnh SVS** trong `/tmp` mỗi lần. Runner tải ảnh bằng GDC Data Transfer Tool, kiểm tra byte size và MD5, upload ảnh lên vùng blob staging của Kaggle, lưu upload token vào Dataset checkpoint nhỏ, rồi xóa ảnh local. Khi runtime reset, checkpoint lấy lại từ Kaggle; ảnh đang tải hoặc đang upload dở được làm lại. `/tmp` không được dùng làm nơi lưu lâu dài.

## Resume và lần publish cuối

1. Mỗi lần Run All xử lý tối đa một nhóm `batch_NN` hiện có; nhóm chỉ là thứ tự xử lý, không thành Dataset riêng.
2. Sau mỗi file upload thành công, token được ghi ngay vào một phiên bản mới của private Dataset `dinhtri950/dataset-wsi-luad-lusc-progress`. CSV này chỉ có tên file, checksum và token, không chứa ảnh.
3. Khi runtime khởi động lại, runner tải checkpoint từ Kaggle và bỏ qua các file đã có token. Chỉ file đang tải/upload dở hoặc vừa upload nhưng chưa kịp checkpoint có thể phải làm lại.
4. Chỉ khi checkpoint có token cho đủ 236 ảnh và bốn file audit, runner mới gửi một yêu cầu tạo Dataset version đầy đủ. Sau đó runner đợi Kaggle xử lý xong và so khớp danh sách file, đường dẫn, kích thước.
5. Run All có thể kết thúc sau một batch mà chưa có Dataset cuối. Chạy lại Save & Run All để tiếp tục. Trạng thái `COMPLETE` chỉ in sau khi đủ 240 file được xác nhận từ Kaggle.

## Giới hạn cần pilot trên Kaggle

Upload từng file rồi tạo một version cuối dùng API upload nội bộ mà `kagglehub` hiện đang dùng; đây chưa phải thao tác append được Kaggle CLI hỗ trợ trực tiếp. Thời hạn giữ upload token chưa được Kaggle công bố trong tài liệu. Vì vậy không thể cam kết token sẽ còn hiệu lực sau mọi khoảng thời gian/runtime reset chỉ từ code local.

Notebook có chế độ pilot một ảnh nhỏ nhất. Chạy pilot, khởi động lại Kaggle runtime, rồi chạy lại để xác nhận checkpoint được đọc. Chỉ sau pilot mới bắt đầu cohort. Khi toàn cohort xong, yêu cầu tạo version cuối cũng là bước xác nhận toàn bộ token còn hiệu lực. Nếu Kaggle từ chối token đã cũ, cần upload lại những file đó; runner không báo `COMPLETE` khi chưa xác minh đủ.

## Quota trước khi tải

Ảnh chiếm 189.674 GB, chưa tính dự phòng. Hướng dẫn quota trong repo ghi nhận còn khoảng 185.289 GB private tại lần đo 2026-12-17, thiếu tối thiểu khoảng 4.4 GB. Runner dừng trước khi tải nếu quota hiện có không đủ cohort cộng 1 GB dự phòng. Cần giải phóng thêm private storage hoặc xác nhận quota đã tăng.

## Trạng thái triển khai

- `run_kaggle_wsi_single_dataset.py` triển khai xử lý từng ảnh, kiểm tra MD5/size, checkpoint token, kiểm tra quota và chỉ publish khi đủ manifest.
- Notebook dùng `--max-batches 1`; người dùng chạy lại Save & Run All cho đến khi runner báo `COMPLETE`.
- `run_kaggle_wsi_batches.py` và hướng dẫn batch cũ là workflow legacy, tạo 13 Dataset riêng; không dùng cho mục tiêu hiện tại.
- Môi trường local không có Kaggle runtime/credentials nên chưa chạy được pilot trên tài khoản thật. Cần hoàn tất pilot trong Kaggle trước cohort.

## Tài liệu tham khảo

- [KaggleHub upload implementation](https://github.com/Kaggle/kagglehub/blob/main/src/kagglehub/gcs_upload.py)
- [KaggleHub Dataset create/version implementation](https://github.com/Kaggle/kagglehub/blob/main/src/kagglehub/datasets_helpers.py)
- [Kaggle issue về upload từng phần vào cùng Dataset version](https://github.com/Kaggle/kagglehub/issues/266)
- [Kaggle Dataset API docs](https://github.com/Kaggle/kaggle-cli/blob/main/skills/references/datasets.md)
