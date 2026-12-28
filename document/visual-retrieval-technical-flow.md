# Luồng kỹ thuật chi tiết của Visual Retrieval

Tài liệu này giải thích code hiện tại theo đường đi của dữ liệu: từ ảnh và prompt, qua CLIP/Qdrant/FastAPI, tới các card kết quả trên UI. Module Visual chạy độc lập với Order Agent.

## 1. Bức tranh tổng thể

```mermaid
flowchart TD
    subgraph Indexing
        A[Ảnh gốc + provenance] --> B[manifest.jsonl]
        B --> C[CLIP Image Encoder]
        C --> D[(Qdrant visual_images_v1)]
        B --> E[Open Images person bbox CSV]
        E --> F[lọc bbox nhóm/depiction]
        F --> G[crop từng người]
        G --> H[CLIP Image Encoder]
        H --> I[(Qdrant person collection)]
    end
    subgraph Searching
        J[UI nhập prompt + options] --> K[POST /visual/search]
        K --> L[Pydantic validate]
        L --> M[CLIP Text Encoder]
        M --> N{image / person / hybrid}
        D --> N
        I --> N
        N --> O[Top-K hits]
        O --> P[UI hiển thị ảnh gốc, score, nguồn]
    end
```

Hai collection dùng **cùng cặp encoder CLIP và dimension 512**. Baseline có một point cho mỗi ảnh; collection person có một point cho mỗi bbox/crop người.

## 2. Chuẩn bị corpus và manifest

### 2.1 File đầu vào

- Ảnh gốc đã chọn: `trustrag/data/visual/images/full/<image_id>.jpg`.
- Danh sách asset, path và provenance: `trustrag/data/visual/manifest.jsonl`.
- Bbox Open Images validation: `trustrag/data/visual/open-images/metadata/validation-annotations-bbox.csv`.

Một dòng manifest minh họa:

```json
{"asset_id":"oi_96845d2c94b8a965","source_image_id":"96845d2c94b8a965","path":"images/full/96845d2c94b8a965.jpg","media_type":"image","source_url":"https://…","license":"https://creativecommons.org/licenses/by/2.0/","attribution":"Author / author profile","tags":["clothing"]}
```

`asset_id` là ID ổn định của ảnh trong TrustRAG. `source_image_id` nối manifest với `ImageID` trong bbox CSV. Path tương đối được tính từ thư mục chứa manifest, tức `trustrag/data/visual/`.

## 3. Index toàn ảnh: baseline

CLI:

```powershell
& $py -X utf8 -m trustrag.visual_cli index `
  --manifest data/visual/manifest.jsonl `
  --qdrant-path store/visual-qdrant `
  --collection visual_images_v1
```

Code chính: `trustrag/trustrag/visual_cli.py` → `trustrag/trustrag/visual/indexing.py:index_manifest`.

Trình tự trong `index_manifest`:

1. Đọc mỗi dòng JSONL và giải quyết path ảnh.
2. `ClipEncoder.encode_image` mở ảnh, chuyển sang RGB rồi chạy image tower.
3. Encoder L2-normalize vector và kiểm tra có đúng 512 chiều, không có NaN/Inf.
4. Nếu collection chưa có, tạo Qdrant collection với cosine distance, dimension 512.
5. Tạo point gồm vector và payload. Payload giữ `asset_id`, path (`media_uri`), provenance và metadata tùy chọn.
6. Tạo point ID deterministic bằng UUID5 từ `asset_id`, rồi `upsert` theo batch.

Kết quả: `visual_images_v1` có một point đại diện cho **toàn bộ khung ảnh**. Vector vì vậy chịu ảnh hưởng cả người, nền, xe và những vật thể khác.

## 4. Index crop người

Script chạy thí nghiệm: `trustrag/run_visual_person_crop.ps1`. CLI bên dưới script gọi `visual_cli index-person-crops`.

Code chính: `trustrag/trustrag/visual/indexing.py:index_person_crops`.

### 4.1 Ghép bbox đúng ảnh

Indexer đọc manifest thành mapping `source_image_id → asset`. Khi quét bbox CSV, nó chỉ nhận:

- `LabelName == /m/01g317` (Person).
- `ImageID` nằm trong manifest của 100 ảnh.
- Bbox có tọa độ hợp lệ trong `[0,1]`.
- `IsGroupOf != 1` và `IsDepiction != 1`.

`IsGroupOf=1` bị bỏ vì một khung có thể bao nhiều người. Nếu encode nó như crop của một người thì embedding vẫn gần như toàn cảnh. Depiction bị bỏ vì đó là tranh/ảnh minh họa.

### 4.2 Crop và encode

Tọa độ bbox được chuẩn hóa từ 0 đến 1. Indexer đổi sang pixel theo chiều rộng/cao của ảnh, nới bbox 8% (`margin=0.08`), crop bằng Pillow rồi gọi `encode_pil_image`.

Mỗi crop có:

- `asset_id`: ảnh cha để kết quả quay về đúng ảnh gốc.
- `object_id`: ID crop, ví dụ `oi_xxx:person:0`.
- `bbox`: `[x_min, y_min, x_max, y_max]` normalized.
- `media_uri`: path ảnh gốc.
- Vector CLIP image của crop.

Point được upsert vào collection riêng `visual_persons_openimages100_instances_v2`, không trộn với vector toàn ảnh. Trên corpus hiện tại, indexer tạo 224 crops thuộc 75/100 ảnh; 30 group boxes và 7 depictions bị loại. 25 ảnh còn lại không có crop cá nhân đủ điều kiện trong bbox CSV.

### 4.3 Giới hạn của bbox hiện tại

Bbox có sẵn không phải detector chạy trên mọi ảnh. Có thể thiếu người, crop sát/cụt, hoặc chỉ có group box. Ví dụ ảnh mục tiêu `oi_2c209664cc9be9e6` chỉ có group bbox `[0, 0.0359, 1, 0.7438]`; sau khi loại group box, không còn vector person crop cho ảnh đó. Đây là lý do crop thuần không thể trả ảnh này.

## 5. API startup

Entry point: `trustrag/trustrag/visual_api.py:create_app`.

Trong FastAPI lifespan khi startup:

1. Đọc env thành `VisualSettings`.
2. Tạo thư mục media upload.
3. Mở local Qdrant một lần cho process.
4. Đảm bảo tồn tại image collection và person collection.
5. Khởi tạo `ClipEncoder`, `QdrantVisualRepository` cho từng collection và `VisualSearchService`.
6. Kiểm tra dimension của cả hai collection trước khi server báo ready.

Env quan trọng cho crop collection mới:

```powershell
$env:TRUSTRAG_QDRANT_PATH = 'store/visual-qdrant'
$env:TRUSTRAG_VISUAL_COLLECTION = 'visual_images_v1'
$env:TRUSTRAG_VISUAL_PERSON_COLLECTION = 'visual_persons_openimages100_instances_v2'
```

Local Qdrant giữ lock trên thư mục database. Không để hai Uvicorn/indexer cùng mở `store/visual-qdrant` một lúc.

## 6. Luồng request từ UI tới Qdrant

### 6.1 UI tạo request

`trustrag/trustrag/visual/ui/app.js` gửi JSON tới `POST /visual/search`:

```json
{
  "query": "Người đội mũ bảo hiểm, mặc áo đỏ, đang cầm xe một bánh",
  "top_k": 20,
  "score_threshold": 0.24,
  "granularity": "hybrid",
  "filters": {"media_types": ["image"]}
}
```

Camera ID và tag chỉ được gửi làm filter nếu người dùng nhập. Filter không tự sinh từ prompt.

### 6.2 Validate và encode query

1. `visual/api.py:search` nhận request và lấy service từ `app.state`.
2. Pydantic `VisualSearchRequest` kiểm tra query không rỗng, `top_k` trong 1–50, threshold trong -1–1 và mode là `image`, `person` hoặc `hybrid`.
3. `VisualSearchService.search` chuyển phần đồng bộ sang worker thread để inference không khóa event loop.
4. `ClipEncoder.encode_text` dùng multilingual CLIP text tower, normalize và trả vector 512 chiều.

### 6.3 Repository query

`QdrantVisualRepository.search`:

1. Kiểm tra vector query đúng 512 chiều.
2. `build_filter` chuyển media type, camera IDs, tags và khoảng thời gian thành Qdrant filter.
3. Gọi `query_points` với cosine vector, filter, limit và `score_threshold`.
4. Nhận điểm theo score giảm dần.

Ngưỡng loại điểm dưới mức đã đặt; Top-K chỉ là số kết quả tối đa. Similarity score là cosine thô, không phải xác suất.

## 7. Ba thuật toán tìm kiếm

### A. Toàn ảnh (`image`)

Query đúng `visual_images_v1`, limit bằng Top-K. Mỗi kết quả là một ảnh. Đây là baseline.

### B. Crop thuần (`person`)

Query đúng person collection với limit nội bộ `min(1000, top_k * 20)` vì nhiều crop có thể thuộc cùng một ảnh. Service giữ crop có score cao nhất cho mỗi `asset_id`, rồi lấy Top-K ảnh cha. Nếu ảnh không có crop được index, ảnh đó không thể xuất hiện trong mode này.

### C. Toàn ảnh ưu tiên + crop bổ sung (`hybrid`)

1. Query collection toàn ảnh lấy `top_k` để tạo thứ tự nền giống hệt baseline.
2. Query crop collection (lấy dư vì nhiều crop có thể cùng một ảnh).
3. Giữ nguyên danh sách và thứ tự baseline; bỏ crop thuộc ảnh đã có trong baseline.
4. Nếu baseline trả ít hơn `top_k`, thêm các ảnh mới từ crop theo thứ tự crop search đến khi đủ K.
5. Response đánh dấu `granularity=person` khi hit đến từ crop (`object_id` có giá trị); hit baseline vẫn là `image`. UI hiển thị bbox cho crop và ghi rõ ảnh toàn khung giữ thứ hạng baseline.

Không so sánh trực tiếp cosine thô của crop và toàn ảnh để sắp xếp chung: hai collection có thể có phân bố score khác nhau. Hybrid hiện ưu tiên tính chất không làm giảm thứ hạng baseline; khi có Ground Truth đầy đủ, ta có thể thử một fusion/reranker đã hiệu chỉnh riêng.

## 8. Từ Qdrant result tới UI

Service dựng `VisualHit` với `asset_id`, `point_id`, `score`, `granularity`, `object_id`, `bbox` và metadata. UI tạo card cho từng hit.

Thumbnail/ảnh hiển thị lấy qua `/visual/assets/{asset_id}`. API dùng asset ID để tìm `media_uri` trong image collection rồi trả file; client không gửi filesystem path. Vì vậy crop hit vẫn ánh xạ về ảnh cha đã index trong `visual_images_v1`.

Nếu upload ảnh trực tiếp qua UI, `POST /visual/upload` hiện chỉ encode và upsert vector toàn ảnh. Nó chưa tự chạy person detector hoặc tạo crop; muốn ảnh mới có mặt trong crop thuần thì cần một pipeline crop bổ sung.

## 9. Kết quả smoke test hiện có

Với prompt `Người đội mũ bảo hiểm, mặc áo đỏ, đang cầm xe một bánh`, Top-K 20, threshold 0.24:

| Mode | Ảnh `oi_2c209664cc9be9e6` | Nguồn |
|---|---|---|
| Toàn ảnh | Hạng 2, score 0.263 | Image vector |
| Crop thuần | Không xuất hiện | Không có individual bbox/crop |
| Hybrid cũ | Hạng 9, score 0.263 | Raw cosine bị trộn với crop |
| Hybrid mới | Hạng 2, score 0.263 | Giữ nguyên thứ hạng baseline |

Đây là smoke test cho một prompt, không phải Recall@5. Hybrid mới không hạ kết quả baseline; crop chỉ bổ sung ảnh khi baseline trả ít hơn K. Xem toàn bộ phân tích tại [visual-person-crop-experiment.md](visual-person-crop-experiment.md).

## 10. File nào chịu trách nhiệm phần nào

| File | Trách nhiệm |
|---|---|
| `trustrag/trustrag/visual/encoder.py` | Nạp model, encode text/image, normalize/validate vector. |
| `trustrag/trustrag/visual/indexing.py` | Index ảnh toàn khung và tạo/index person crops. |
| `trustrag/trustrag/visual/repository.py` | Qdrant collection, payload filters, vector query. |
| `trustrag/trustrag/visual/service.py` | Chọn mode, gọi repositories, dedupe và dựng hit. |
| `trustrag/trustrag/visual/schemas.py` | Request/response validation. |
| `trustrag/trustrag/visual/api.py` | HTTP routes `/visual/search`, upload và asset. |
| `trustrag/trustrag/visual_api.py` | FastAPI app/lifespan, config, model và Qdrant wiring. |
| `trustrag/trustrag/visual_cli.py` | CLI index toàn ảnh, index crop và validate evaluation data. |
| `trustrag/trustrag/visual/ui/app.js` | Gửi request và vẽ kết quả/crop provenance. |
| `trustrag/run_visual_person_crop.ps1` | Index crop collection rồi khởi động API với env phù hợp. |

## 11. Bước đánh giá tiếp theo

Muốn kết luận crop hay hybrid có hiệu quả hơn, cần gán Ground Truth trên toàn bộ corpus cho mỗi query, rồi chạy cùng query set/model/corpus với `image`, `person`, `hybrid`. Báo Recall@1/5, MRR và no-relevant rate riêng. Hiện chưa có nhãn đầy đủ nên chỉ được kết luận từ smoke test định tính.

Trang gán Ground Truth local được tạo bởi `trustrag/trustrag/visual_ground_truth.py` từ `data/visual/eval/dev-query-prompts.json`. Trang hiển thị cả 100 ảnh cho từng prompt, lưu nháp trong trình duyệt và xuất JSONL theo schema `visual_eval.py` yêu cầu. Xem hướng dẫn chạy trong `trustrag/data/visual/README.md`.
