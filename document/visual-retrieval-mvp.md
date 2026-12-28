# Visual Retrieval MVP — tìm ảnh bằng câu tiếng Việt

## Mục tiêu của mini-project

Luồng độc lập này nhận câu tự nhiên, mã hóa câu và ảnh vào một không gian CLIP chung, lưu vectors trong Qdrant local và tìm top-k theo cosine similarity. Nó chạy cạnh TrustRAG, không gọi Order Agent, Retail SQLite hoặc MCP.

MVP xử lý ảnh tĩnh. Toàn ảnh là baseline; person crop và hybrid fallback là nhánh thử nghiệm đã được thêm để so sánh.

Luồng code chi tiết từ manifest → encoder → Qdrant → API → UI, gồm cả ba chế độ search, được giải thích trong [visual-retrieval-technical-flow.md](visual-retrieval-technical-flow.md).

## 1. Kiến thức cần nắm

### Image-text embedding

Một encoder text thường chỉ tạo vector văn bản. Nó không thể so trực tiếp với vector ảnh do một model khác tạo, kể cả khi hai vector có cùng dimension. Phép cosine chỉ có ý nghĩa khi hai phía được huấn luyện để nằm trong cùng vector space.

MVP dùng cặp được công bố bởi Sentence Transformers:

- Text: sentence-transformers/clip-ViT-B-32-multilingual-v1
- Image: clip-ViT-B-32

Text model được distill để hỗ trợ hơn 50 ngôn ngữ, gồm tiếng Việt, và ánh xạ vào image space của CLIP ViT-B/32. Hai encoder tạo vector 512 chiều. Đây là một cặp cụ thể cho demo độc lập. Nếu indexing teammate dùng model khác, phải thay cả contract để khớp chính xác, không chỉ đổi tên model trong API. [Model card](https://huggingface.co/sentence-transformers/clip-ViT-B-32-multilingual-v1)

### Cosine similarity

Cả encoder đều chuẩn hóa vector. Qdrant dùng cosine để xếp hạng vector ảnh gần vector câu hỏi. Điểm là similarity thô, không phải xác suất ảnh chắc chắn đúng.

### Qdrant collection và payload

Qdrant lưu mỗi ảnh thành point gồm ID, vector và payload metadata. Dimension của collection phải trùng dimension encoder. Search có thể lọc bằng payload như camera, tags và thời gian. Qdrant client có local mode lưu xuống đĩa, nên bài học này không cần Docker. [Qdrant Python client](https://github.com/qdrant/qdrant-client), [Qdrant filtering](https://qdrant.tech/documentation/filtering/)

### Vì sao dùng FastAPI riêng

Order Agent hiện khởi động database Retail và MCP client trong lifecycle của nó. Visual API độc lập chỉ khởi động encoder và Qdrant. Điều đó giúp hai luồng không phụ thuộc runtime của nhau.

## 2. Các file đã thêm

- trustrag/visual/encoder.py nạp hai encoder CLIP tương thích và tạo vector text/image.
- trustrag/visual/indexing.py đọc manifest ảnh, encode, tạo collection và upsert points.
- trustrag/visual/repository.py kiểm tra dimension và truy vấn Qdrant kèm filters.
- trustrag/visual/service.py nối encode và retrieval.
- trustrag/visual/schemas.py định nghĩa request/response và validate.
- trustrag/visual/api.py khai báo POST /visual/search.
- trustrag/visual_api.py tạo FastAPI app độc lập.
- trustrag/visual_cli.py cung cấp lệnh index.
- trustrag/visual_ground_truth.py sinh trang local để gán nhãn development queries và xuất Ground Truth JSONL.
- tests/visual/ (sẽ bổ sung khi baseline đã có model/cache và collection fixture).

## 3. Cài dependencies Visual

Chạy PowerShell trong repo con trustrag. Model được tải từ Hugging Face khi encoder khởi tạo lần đầu.

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m pip install -r requirements-visual.txt
```

Lần đầu tải model multilingual text encoder và image encoder. Dung lượng tải thực tế phụ thuộc cache và định dạng file của Sentence Transformers. Sau khi cache xong, chạy offline được bằng các model file đã có.

## 4. Chuẩn bị ảnh và manifest

Tạo thư mục ví dụ:

```text
trustrag/
  data/visual/images/
    street_red.jpg
    dog_park.jpg
  data/visual/manifest.jsonl
```

Mỗi dòng manifest là một JSON object. Đường dẫn tương đối được tính từ thư mục chứa manifest.

```json
{"asset_id":"street-red-001","path":"images/street_red.jpg","media_type":"image","camera_id":"street-cam-01","tags":["outdoor","street"],"captured_at":"2026-04-10T09:30:00Z"}
{"asset_id":"dog-park-001","path":"images/dog_park.jpg","media_type":"image","camera_id":"park-cam-02","tags":["outdoor","park"],"captured_at":"2026-04-11T12:00:00Z"}
```

Các field bắt buộc là asset_id và path. media_type, camera_id, tags, captured_at là tùy chọn. Hãy dùng ảnh bạn có quyền sử dụng. Manifest không chứa embedding. CLI tự đọc ảnh và mã hóa bằng image tower.

## 5. Lập chỉ mục ảnh

```powershell
& $py -X utf8 -m trustrag.visual_cli index --manifest data/visual/manifest.jsonl --qdrant-path store/visual-qdrant --collection visual_images_v1
```

Indexer mở mỗi ảnh bằng Pillow, chuyển sang RGB, encode vector và upsert vào Qdrant. ID point được tạo ổn định từ asset_id, nên chạy lại manifest sẽ cập nhật điểm tương ứng thay vì thêm bản trùng. Không chạy API đồng thời với indexer trên cùng thư mục Qdrant embedded, vì cả hai tiến trình cùng giữ database file.

## 6. Chạy API và tìm kiếm

Khởi động ở terminal PowerShell:

```powershell
$env:TRUSTRAG_QDRANT_PATH = 'store/visual-qdrant'
$env:TRUSTRAG_VISUAL_COLLECTION = 'visual_images_v1'
& $py -X utf8 -m uvicorn trustrag.visual_api:app --host 127.0.0.1 --port 8020 --workers 1
```

Gửi query ở terminal thứ hai:

```powershell
$body = @{
  query = 'Tìm hình ảnh có người mặc áo đỏ đang đi bộ trên đường.'
  top_k = 5
  filters = @{
    media_types = @('image')
    camera_ids = @('street-cam-01')
    tags = @('outdoor')
  }
} | ConvertTo-Json -Depth 5

Invoke-RestMethod http://127.0.0.1:8020/visual/search -Method Post -ContentType 'application/json' -Body $body | ConvertTo-Json -Depth 8
```

Mở http://127.0.0.1:8020/docs để xem schema Swagger. Bỏ filters hoặc từng field để so sánh kết quả.

### Dùng giao diện Visual và upload ảnh

Mở http://127.0.0.1:8020/. Kéo thả hoặc chọn nhiều ảnh, nhập Camera ID/tags/thời điểm nếu cần rồi bấm **Index ảnh**. Mỗi ảnh được kiểm tra, chuyển sang JPEG an toàn, lưu trong store/visual-media và upsert vào Qdrant trước khi giao diện báo hoàn tất. Nhập query, chọn top-k, đặt filter/ngưỡng similarity rồi bấm **Tìm ảnh**. Kết quả hiển thị thumbnail và cosine score. Mặc định threshold là 0.24 để loại điểm thấp; đây là giá trị khởi đầu, hãy tune trên query và ảnh đã gán nhãn.

Giao diện Order Agent ở cổng 8017 có nút **Tìm ảnh** mở trang Visual ở cổng 8020. Hai server cần chạy đồng thời để dùng liên kết này. Có thể mở trực tiếp cổng 8020 nếu chỉ muốn dùng Visual.

## Luồng end-to-end hiện tại

```mermaid
flowchart LR
    A[100 ảnh gốc + metadata] --> B[Manifest JSONL]
    B --> C[CLIP image encoder]
    C --> D[Qdrant visual_images_v1<br/>một vector / ảnh]
    B --> E[Open Images person bbox]
    E --> F[Crop người<br/>bỏ group bbox và depiction]
    F --> G[CLIP image encoder]
    G --> H[Qdrant person crop collection<br/>một vector / crop]
    Q[Prompt tiếng Việt] --> T[CLIP text encoder]
    T --> I{Chế độ tìm kiếm}
    D --> I
    H --> I
    I --> J[Top-K ảnh gốc + score + provenance]
```

1. **Chuẩn bị dữ liệu:** ảnh và source/license/attribution được ghi vào manifest. Với corpus hiện tại, manifest là `trustrag/data/visual/manifest.jsonl`.
2. **Index baseline:** `visual_cli index` encode toàn bộ ảnh bằng CLIP image encoder, rồi lưu một Qdrant point cho mỗi `asset_id` trong `visual_images_v1`.
3. **Index crop thử nghiệm:** `run_visual_person_crop.ps1` đọc bbox người Open Images cùng split, cắt vùng người có lề 8%, encode bằng cùng image encoder, rồi lưu từng crop trong `visual_persons_openimages100_instances_v2`. Bbox nhóm (`IsGroupOf=1`) và depiction bị bỏ. Bản hiện tại có 224 crop thuộc 75 ảnh.
4. **Encode query:** FastAPI nhận prompt, Top-K, threshold và filters. CLIP multilingual text encoder tạo vector 512 chiều; vector này tương thích với các image vectors.
5. **Tìm và xếp hạng:**
   - `Toàn ảnh (baseline)` chỉ query `visual_images_v1`.
   - `Từng người (crop thuần)` chỉ query person crop collection, sau đó gom nhiều crop về ảnh cha theo score cao nhất.
   - `Toàn ảnh ưu tiên + crop bổ sung` giữ Top-K baseline; crop chỉ thêm ảnh mới nếu baseline trả ít hơn K. Không dùng cosine giữa crop và toàn ảnh để đảo thứ hạng.
6. **Trả kết quả:** API trả ảnh gốc, score similarity, ID và metadata nguồn. Threshold loại hit dưới ngưỡng; Top-K là số kết quả tối đa.
7. **Đánh giá:** chỉ tính Recall@K khi Ground Truth đã gán đủ trên toàn corpus. Smoke test cho thấy hybrid cũ hạ ảnh mục tiêu từ hạng 2 xuống hạng 9 do trộn cosine thô. Sau khi giữ baseline làm thứ tự chính, ảnh đó trở lại hạng 2. Đây là kiểm tra một truy vấn, chưa phải kết luận hiệu quả chung.

Chi tiết thao tác crop và kết quả smoke test nằm trong [visual-person-crop-experiment.md](visual-person-crop-experiment.md). Cấu trúc ảnh, manifest và lệnh chạy nằm trong [data/visual/README.md](../trustrag/data/visual/README.md).

### Đọc response

- asset_id định danh ảnh trong manifest.
- point_id là ID ổn định dùng ở Qdrant.
- score là cosine similarity do Qdrant trả.
- score_threshold loại các điểm cosine thấp hơn ngưỡng. Top-k là số kết quả tối đa, không phải yêu cầu trả đủ K. Nếu không ảnh nào vượt threshold, API trả danh sách rỗng.
- media_uri là route /visual/assets/{asset_id}; API đọc asset ID từ Qdrant rồi phục vụ file. Upload UI chỉ cho chạy local trong MVP, chưa có authentication/ACL production.
- metadata phản ánh một số field payload đã cho phép trả về.

## 7. Evaluation — bộ đánh giá MVP

Thiết kế corpus 100 ảnh, prompt development/evaluation/no-relevant, Ground Truth ba trạng thái và cách tính Mean Recall@5 được ghi ở [visual-retrieval-evaluation.md](visual-retrieval-evaluation.md). Tài liệu này thay ví dụ eval nhỏ ở phiên bản ban đầu; không dùng metric nhị phân “có ít nhất một kết quả đúng” làm Recall@K.

Evaluator gọi API đang chạy. Ví dụ chạy riêng development set:

```powershell
& $py -X utf8 -m trustrag.visual_eval --dataset data/visual/eval/queries.jsonl --split dev --corpus-manifest data/visual/eval/corpus.jsonl -k 5 --score-threshold 0.24
```

Chỉ chạy `--split evaluation` sau khi đã khóa prompt/model/threshold; chạy `--split no_relevant` để đọc riêng tỷ lệ hệ thống trả danh sách rỗng. Chưa có corpus và Ground Truth thật thì không báo cáo điểm hiệu quả.

## 8. Giải thích theo code

### Indexing

visual_cli.py parse tham số. indexing.py đọc manifest, gọi ClipEncoder.encode_image, tạo PointStruct và gửi Qdrant upsert. Payload giữ metadata, vector là embedding ảnh.

### Search

FastAPI validate VisualSearchRequest. VisualSearchService chuyển phần encode/search blocking sang worker thread bằng asyncio.to_thread để không chặn event loop. Repository tạo Qdrant filter và query_points. Kết quả được chuyển thành VisualHit.

### Filter

Danh sách camera và media type dùng điều kiện match-any trong từng field. Mỗi tag trong request được thêm một điều kiện bắt buộc, nghĩa là ảnh phải có đủ các tags được yêu cầu. Date filters dùng khoảng captured_at.

### Dimension guard

API lúc startup kiểm tra collection tồn tại và dimension đúng. Encoder cũng kiểm tra dimension vector query. Mã hiện mặc định 512 vì đây là dimension của cặp CLIP đã chọn. Nếu sửa model pair, phải cập nhật image/text encoder đồng thời và chạy indexing lại.

## 9. Giới hạn MVP và nâng cấp

### Chạy test của module

Test API/metadata dùng encoder giả và Qdrant in-memory nên chạy nhanh, không cần nạp model:

```powershell
& $py -X utf8 -m pytest -q -p no:cacheprovider --basetemp=store\pytest_visual --tb=short tests/test_visual_retrieval.py
```

Các test này xác nhận route, schema, dimension collection, metadata filter và kết quả response. Smoke test thực tế của buổi triển khai đã encode ảnh fixture bằng CLIP và tìm lại qua FastAPI/Qdrant.

### Chất lượng retrieval

CLIP toàn ảnh có thể bỏ sót thuộc tính nhỏ hoặc quan hệ phức tạp. Ví dụ “người mặc áo đỏ đi bộ trên đường” có thể bị ảnh hưởng bởi nền, góc máy và kích thước người trong khung hình. Tạo evaluation set trước, rồi so model/checkpoint trên cùng query và ground truth.

### Reranker

Sau khi đo baseline, lấy top 20–50 từ Qdrant và xếp hạng lại bằng mô hình image-text scoring mạnh hơn hoặc VLM cross encoder. Đo Recall@K, nDCG và latency trước/sau. Không thêm reranker trước khi có baseline.

### Person crop hiện tại và object-level mở rộng

Person crop thử nghiệm hiện dùng bbox Open Images và đã lưu mỗi crop thành point riêng với `asset_id`, `object_id` và `bbox`. Nhãn bbox có thể thiếu người hoặc chỉ có group box; smoke test cho thấy ảnh mục tiêu có thể không có crop cá nhân để truy xuất. Muốn cải thiện coverage, giai đoạn sau cần person detector tạo bbox cá nhân cho mọi ảnh. Sau đó có thể mở rộng cùng mẫu thiết kế sang crop vật thể, frame video và giữ parent asset để trả context.

### Video frame-level

Lấy frame theo sampling hoặc scene boundary. Point payload thêm video_id và timestamp_ms. Top-k ban đầu là các frame; response nên group theo video và gom timestamp gần nhau.

### Event và temporal retrieval

Một câu “người vào phòng rồi ngồi xuống” cần mô tả event/segment hoặc video-text temporal encoder. Không thể suy ra thứ tự thời gian chỉ bằng top-k frame độc lập. Lưu start/end timestamps, event description và confidence, sau đó xếp hạng cả segment.

### PostgreSQL

Khi cần nhiều người dùng và asset lifecycle, PostgreSQL giữ assets, tenant/ACL, media URI, ingest jobs, frame/object rows và processing state. Qdrant giữ vector cùng payload filter đã denormalize. Dùng job/outbox, retry và stable point IDs để đồng bộ. MVP dùng payload Qdrant và manifest, chưa thêm PostgreSQL vì làm phức tạp bài học ban đầu.

### Production

- API cần auth và ACL theo tenant.
- Không trả filesystem path trực tiếp.
- Thêm payload indexes cho field lọc thường xuyên.
- Thêm batch inference, bounded concurrency và model warmup.
- Pin model revision và dependencies, ghi embedding manifest.
- Version collection theo model để migration/re-embedding an toàn.
- Chuyển embedded Qdrant sang server khi cần nhiều worker hoặc nhiều service.

## 10. Contract để so với pipeline thành viên khác

So sánh chính xác các field này trước khi dùng chung collection:

| Thuộc tính | Demo hiện tại |
|---|---|
| Text model | sentence-transformers/clip-ViT-B-32-multilingual-v1 |
| Image model | clip-ViT-B-32 |
| Output dimension | 512 |
| Normalization | L2 |
| Metric | Cosine |
| Point granularity | Một point cho một ảnh |
| Stable point ID | UUID5 của asset_id |
| Payload tối thiểu | asset_id, media_uri |
| Payload filter hiện hỗ trợ | media_type, camera_id, tags, captured_at |

Cùng dimension chưa đủ. Model pair, revision, preprocessing, normalization và granularity cũng phải khớp. Model card ghi multilingual text tower được map vào original CLIP image space và hỗ trợ hơn 50 ngôn ngữ, bao gồm tiếng Việt. [Model card chi tiết](https://huggingface.co/sentence-transformers/clip-ViT-B-32-multilingual-v1)

## Bài tập

1. Index ít nhất 10 ảnh thuộc ba chủ đề và bổ sung metadata.
2. Viết 20 query tiếng Việt, gán relevant asset IDs thủ công.
3. Đo Recall@1/5 và MRR trước khi thay cấu hình.
4. Test từng metadata filter và một filter không có kết quả.
5. Tìm 5 lỗi retrieval, ghi xem là lỗi encoder, metadata hay query wording.
6. Sau đó mới thử một model khác hoặc reranker, giữ lại baseline để so sánh.
