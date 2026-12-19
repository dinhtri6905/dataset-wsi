# Upload 236 ảnh WSI lên một Kaggle Dataset

Dataset đích: `dinhtri950/dataset-wsi-luad-lusc`.

## Trước khi chạy

1. Tải `dataset-control-package.zip` từ project và giải nén vào một thư mục.
2. Từ máy local đã cài Kaggle CLI và đăng nhập, chạy `kaggle datasets version -p <thư_mục_đã_giải_nén> -m "Add single Dataset resumable uploader" --dir-mode skip` để cập nhật `dinhtri950/tcga-lung-luad-lusc-control`. Lệnh không có `-u`, nên không yêu cầu đổi Dataset thành public.
3. Trên Kaggle, tạo Notebook Python, bật **Internet**, mở **Add Input** và gắn phiên bản mới nhất của `dinhtri950/tcga-lung-luad-lusc-control`.
4. Mở **Add-ons → Secrets**, thêm secret tên `KAGGLE_API_TOKEN` chứa API token của tài khoản và cấp quyền cho Notebook.
5. Import `TCGA_Lung_LUAD_LUSC_Kaggle_Build_and_Upload.ipynb` từ project vào Notebook Kaggle.

## Chạy pilot trước

Trong notebook, đặt `PILOT_MODE = True`, rồi bấm **Save & Run All**. Pilot kiểm tra một ảnh nhỏ nhất: tải từ GDC, kiểm tra size/MD5, upload lên Kaggle blob staging và ghi token vào private checkpoint Dataset `dinhtri950/dataset-wsi-luad-lusc-progress`.

Sau khi pilot xong, chọn **Restart Session** rồi chạy lại notebook. Kiểm tra log có `Pilot checkpoint recovered`. Bước này xác nhận progress Dataset được đọc lại; nó chưa kiểm tra Kaggle còn chấp nhận blob token sau reset hay không. Chế độ pilot không tạo Dataset ảnh cuối. Yêu cầu tạo Dataset version cuối sẽ kiểm tra việc chấp nhận đủ token.

`/tmp` không bền vững và Kaggle có thể xóa nó khi runtime dừng. Runner chỉ giữ một ảnh SVS trong `/tmp` tại một thời điểm; ảnh đã upload token được ghi nhận trong checkpoint Kaggle. Nếu runtime dừng giữa ảnh, chỉ ảnh đó cần tải lại. Kaggle chưa công bố thời hạn upload token, nên pilot là điều kiện trước khi tải toàn cohort.

## Chạy toàn bộ cohort

1. Đổi `PILOT_MODE = False`.
2. Bấm **Save & Run All**. Mỗi lần chạy xử lý tối đa một nhóm batch; sau mỗi ảnh upload xong, checkpoint được lưu lên Kaggle.
3. Sau khi notebook báo nhóm hiện tại đã hoàn tất nhưng chưa in `COMPLETE`, bấm **Save & Run All** lần nữa để tiếp tục nhóm kế tiếp.
4. Runner tự tạo một version cho `dinhtri950/dataset-wsi-luad-lusc` khi đủ token cho 236 ảnh và bốn file audit. Nó đợi trạng thái Kaggle `ready` rồi xác nhận tên, đường dẫn và byte size của toàn bộ 240 file.
5. Chỉ kết thúc khi log in `COMPLETE`. Nếu runtime reset, mở lại notebook, giữ `PILOT_MODE = False` và chạy Save & Run All. Checkpoint được tải lại từ Kaggle.

## Cấu trúc sau khi hoàn tất

```text
dataset-wsi-luad-lusc/
├── train/LUAD/       # 63 SVS
├── train/LUSC/       # 63 SVS
├── validation/LUAD/  # 15 SVS
├── validation/LUSC/  # 15 SVS
├── test/LUAD/        # 40 SVS
├── test/LUSC/        # 40 SVS
├── DATASET_MANIFEST.csv
├── SITE_SPLIT_AUDIT.csv
├── TCGA_Lung_patient_splits.csv
└── TCGA_TSS_site_map.csv
```

## Quota

Manifest hiện tại cần 189.674 GB. Quota guide ghi nhận còn khoảng 185.289 GB private tại lần đo 2026-12-17. Runner sẽ dừng trước tải nếu quota hiện tại thấp hơn cỡ cohort cộng 1 GB dự phòng. Cần giải phóng private storage trước khi chạy.

## Nếu gặp lỗi

- `Quota gate stopped`: giải phóng thêm dung lượng private rồi chạy lại.
- Lỗi khi tải/upload một SVS: giữ nguyên checkpoint; chạy lại notebook để resume. Ảnh chưa có token sẽ được tải lại và xác minh lại.
- Lỗi khi Kaggle tạo version cuối: chưa có kết quả hoàn tất. Giữ nguyên checkpoint và log; không xóa progress Dataset. Lỗi token hết hạn có thể yêu cầu tải/upload lại ảnh.
- Không dùng `run_kaggle_wsi_batches.py` cho mục tiêu này. Runner đó tạo 13 Dataset riêng và là workflow legacy.
