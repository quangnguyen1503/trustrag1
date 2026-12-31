# Dữ liệu Visual Retrieval

Thư mục này dành cho corpus ảnh, metadata nguồn và bộ đánh giá Text-to-Image Retrieval.

## Trạng thái hiện tại

- `open-images/metadata/`: CSV validation, bbox và class descriptions từ Open Images.
- `images/`: 255 thumbnail để duyệt và 100 ảnh gốc tương ứng với nhóm đã chọn.
- `eval/open-images-candidates.csv`: 300 ứng viên có URL nguồn, license và attribution; 100 hàng đã approved, 200 hàng còn pending.
- `eval/open-images-approved-review.html`: trang xem nhanh riêng của 100 ảnh đã chọn.
- `eval/open-images-approved-100.txt`: danh sách ID của 100 ảnh đã chọn.

Đã chọn 100 ảnh có người/trang phục quan sát được và tải ảnh gốc vào `images/full/`. Mỗi hàng được đối chiếu với metadata Open Images: CC BY 2.0, tác giả, profile và trang nguồn đều có giá trị. `license_verified=yes` thể hiện kiểm tra theo metadata chính thức; không phải bảo đảm pháp lý từ Open Images. `person_count` vẫn để trống vì cần xác nhận Ground Truth thủ công.

## Nguồn dữ liệu

- Trang tải và mô tả Open Images V7: <https://storage.googleapis.com/openimages/web/download_v7.html>
- Metadata validation: <https://storage.googleapis.com/openimages/2018_04/validation/validation-images-with-rotation.csv>
- Bbox validation (URL được trang V7 liên kết): <https://storage.googleapis.com/openimages/v5/validation-annotations-bbox.csv>
- Danh mục lớp: <https://storage.googleapis.com/openimages/v7/oidv7-class-descriptions-boxable.csv>

Open Images khuyến cáo người dùng tự xác minh license của từng ảnh. Metadata của 100 ảnh được chọn đều ghi CC BY 2.0 và có author/profile/source URL; hãy giữ attribution khi dùng hoặc chia sẻ ảnh.

## Ground Truth và bước tiếp theo

Nhãn bbox chỉ giúp tạo shortlist có người/quần áo. Chúng không xác nhận màu áo, loại túi, số người chính xác hoặc quan hệ thuộc tính trên cùng một người. Cần gán nhãn các thuộc tính này thủ công, bỏ ảnh minh họa/không đủ bằng chứng, rồi mới tạo manifest để index và lập bộ evaluation.

Không dùng việc chọn 100 ảnh này làm kết quả đánh giá. Đây là corpus candidate; Development/Evaluation Queries và Ground Truth vẫn cần được tạo riêng theo quy tắc đã thống nhất.

### Gán nhãn development queries

Tạo trang local từ manifest và 7 prompt khởi đầu:

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m trustrag.visual_ground_truth --manifest data/visual/manifest.jsonl --queries data/visual/eval/dev-query-prompts.json --output data/visual/eval/annotate-dev.html
Start-Process .\data\visual\eval\annotate-dev.html
```

Với mỗi prompt, gán đủ 100 ảnh là `Relevant`, `Non-relevant` hoặc `Unknown`. Relevant cần có ít nhất một người khớp toàn bộ thuộc tính trên cùng người. Đừng nhìn thứ hạng model khi gán nhãn. Hai prompt cuối là ứng viên no-relevant; trang chỉ đưa vào split no-relevant nếu đã gán đủ 100 ảnh, không có relevant và không còn unknown.

Bấm **Tải bản nháp** để backup khi đang làm. Khi 7 query đạt tối thiểu 3 query có ảnh relevant và 2 query no-relevant, bấm **Xuất JSONL**; đặt file tải về tên `queries-dev.jsonl` vào `data/visual/eval/`. Sau đó có thể đo cùng dataset trên ba chế độ bằng `visual_eval.py`.

## Chạy tìm kiếm cơ bản

Chạy PowerShell tại thư mục `trustrag`:

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m pip install -r requirements-visual.txt
& $py -X utf8 -m trustrag.visual_cli index --manifest data/visual/manifest.jsonl --qdrant-path store/visual-qdrant --collection visual_images_v1
```

Sau khi index xong, chạy API trong terminal đó:

```powershell
$env:TRUSTRAG_QDRANT_PATH = 'store/visual-qdrant'
$env:TRUSTRAG_VISUAL_COLLECTION = 'visual_images_v1'
& $py -X utf8 -m uvicorn trustrag.visual_api:app --host 127.0.0.1 --port 8020 --workers 1
```

Mở <http://127.0.0.1:8020/> để thử tìm kiếm. Lần đầu encoder có thể tải model weights. Dừng tiến trình index trước khi khởi động API vì cả hai cùng dùng Qdrant local.

## So sánh với person crop

Để index bbox người của đúng 100 ảnh trên vào collection riêng, dừng API đang chạy bằng `Ctrl+C`, rồi tại thư mục `trustrag` chạy:

```powershell
& .\run_visual_person_crop.ps1
```

Script giữ collection baseline `visual_images_v1`, index crop vào `visual_persons_openimages100_instances_v2`, sau đó bật API với cả hai collection. Indexer bỏ bbox `IsGroupOf=1` vì bbox đó bao cả nhóm, không phải crop của một người; cũng bỏ depiction. Trên UI, giữ nguyên prompt, Top-K và threshold rồi so sánh ba chế độ: `Toàn ảnh (baseline)`, `Từng người (crop thuần)`, và `Toàn ảnh ưu tiên + crop bổ sung`. Hybrid giữ nguyên thứ tự Top-K từ baseline, rồi chỉ thêm ảnh mới tìm thấy qua crop nếu baseline trả ít hơn K. Không trộn cosine thô của crop với toàn ảnh vì score giữa hai loại vùng có thể lệch phân bố. Crop dùng bbox Open Images nên vẫn có thể thiếu người hoặc cắt chưa chuẩn.

Đã có bộ Development với 7 truy vấn được rà trên 100 ảnh. Xem [kết quả crop và màu áo](../../document/visual-reranker.md) và [so sánh trước và sau khi thêm Qwen3-VL](../../document/visual-vlm-reranker.md).
