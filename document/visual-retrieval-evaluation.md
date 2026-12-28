# Thiết kế bộ đánh giá Visual Retrieval cho MVP

Tài liệu này chốt cách tạo Image Corpus và Ground Truth để đo tìm kiếm ảnh người/trang phục bằng prompt tiếng Việt. Đây là phần tiếp nối module Visual Retrieval hiện có; không thay đổi chatbot tra cứu đơn hàng.

## 1. Phạm vi đã chốt

- Corpus đầu tiên có mục tiêu 100 ảnh từ Open Images.
- Ảnh đời thực, gồm nhiều bối cảnh, ảnh một người và nhiều người.
- Prompt bằng tiếng Việt; không dịch prompt sang tiếng Anh trong lúc đánh giá.
- Retrieval baseline dùng một embedding CLIP cho toàn ảnh và trả về ảnh gốc.
- Development set: 5–10 prompt, gồm ít nhất 3 prompt có kết quả và 2 prompt no-relevant để chọn threshold.
- Evaluation set cố định: 20 prompt có Ground Truth.
- No-relevant set cố định: 3 prompt không có ảnh phù hợp; chỉ dùng báo cáo cuối, không dùng chọn threshold.
- Chỉ số chính: Mean Recall@5 của 20 evaluation queries.
- Recall@1, Recall@10, Mean Precision@5 và MRR là chỉ số bổ sung.
- Ba truy vấn no-relevant báo riêng tỷ lệ hệ thống trả danh sách rỗng; không tính vào Mean Recall@5.

Các quy mô trên là baseline khởi đầu, không phải giới hạn lâu dài.

## 2. Chọn và lưu ảnh nguồn

Open Images chỉ dùng để tìm ảnh ứng viên; nhãn sẵn có không thay cho nhãn trang phục do dự án gán thủ công. Trang dữ liệu mô tả person/clothing và các annotation của Open Images, đồng thời lưu ý phải kiểm tra quyền của từng ảnh:

- [Open Images: mô tả và thống kê](https://storage.googleapis.com/openimages/web/factsfigures.html)
- [Open Images: download](https://storage.googleapis.com/openimages/web/download_v7.html)
- [Open Images: hướng dẫn và lưu ý license của từng ảnh](https://github.com/openimages/dataset/blob/main/READMEV2.md)

Chỉ thêm ảnh sau khi đã kiểm tra truy cập và license ở cấp ảnh. Lưu nguồn và attribution cùng ảnh. Indexer giữ `source_url`, `license`, `attribution` và `person_count` trong payload Qdrant; kết quả UI có thể hiển thị credit và link về nguồn. Không commit ảnh corpus vào Git nếu license hoặc kích thước không phù hợp; commit manifest/annotation theo chính sách dự án, hoặc dùng hướng dẫn để người học tải về máy.

### Tạo shortlist có thể kiểm tra lại

Tải các CSV chính thức `train-images-boxable.csv`, `train-annotations-bbox.csv` và `class-descriptions-boxable.csv` vào thư mục local `data/visual/open-images/`. Từ thư mục `trustrag`, tạo 300 ứng viên; bộ lọc ưu tiên ảnh có box Person + Clothing rồi chia lượt lấy mẫu giữa ảnh có nhiều person boxes và ảnh có bag boxes:

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m trustrag.visual_dataset shortlist `
  --image-info data/visual/open-images/train-images-boxable.csv `
  --box-annotations data/visual/open-images/train-annotations-bbox.csv `
  --class-descriptions data/visual/open-images/class-descriptions-boxable.csv `
  --output data/visual/eval/open-images-candidates.csv `
  --limit 300 --seed 42
```

Mở CSV bằng spreadsheet và duyệt từng candidate. Xác minh landing page/license; đặt `license_verified=yes` và `review_status=approved` cho ảnh được chọn. Điền `person_count` sau khi nhìn ảnh thật. `suggested_person_box_count` chỉ là tín hiệu lấy mẫu từ annotation, không phải số người đúng.

Chỉ sau khi duyệt, xuất danh sách ID cho downloader chính thức:

```powershell
& $py -X utf8 -m trustrag.visual_dataset download-list `
  --reviewed-csv data/visual/eval/open-images-candidates.csv
```

Mỗi dòng trong file ID có dạng `train/ImageID`, đúng format downloader của Open Images. Dùng `downloader.py` lấy từ repo chính thức; đặt ảnh tải về vào các path đã ghi trong CSV (hoặc sửa cột `path` cho đúng file local). Sau đó tạo manifest chỉ từ ảnh approved:

```powershell
& $py -X utf8 -m trustrag.visual_dataset manifest `
  --reviewed-csv data/visual/eval/open-images-candidates.csv `
  --output data/visual/eval/corpus.jsonl `
  --root .
```

Manifest chỉ được tạo nếu file ảnh tồn tại, license đã được xác minh và người dùng đã nhập `person_count` thủ công.

### Corpus manifest (`data/visual/eval/corpus.jsonl`)

Mỗi dòng mô tả một ảnh. `asset_id` phải giống ID được gửi vào Qdrant.

```json
{"asset_id":"oi_abc123","path":"images/oi_abc123.jpg","source_url":"https://example.org/photo","license":"CC BY 2.0","attribution":"Photographer name / source","person_count":2}
```

Trường cần lưu: `asset_id`, `path`, `source_url`, `license`, `attribution`, `person_count`. `path` tương đối tính từ file manifest. Chỉ dùng ví dụ URL minh họa trong tài liệu; khi tạo corpus phải lưu URL thật của từng ảnh.

### Nhãn theo từng người

`person_present` là thuộc tính cấp ảnh. Các thuộc tính còn lại gắn với từng người, không gộp vào một bag-of-attributes cấp ảnh.

```json
{
  "asset_id":"oi_abc123",
  "person_present":"yes",
  "people":[
    {
      "person_index":1,
      "upper_clothing_type":"jacket",
      "upper_clothing_color":"red",
      "lower_clothing_type":"jeans",
      "lower_clothing_color":"blue",
      "bag_type":"backpack",
      "bag_color":"black",
      "hat_type":"none"
    }
  ]
}
```

Danh mục:

| Trường | Giá trị |
|---|---|
| `person_present` | `yes`, `no` |
| `upper_clothing_type` | `jacket`, `shirt`, `t_shirt`, `hoodie`, `sweater`, `coat`, `other`, `unknown` |
| `upper_clothing_color` | `black`, `white`, `gray`, `red`, `orange`, `yellow`, `green`, `blue`, `purple`, `pink`, `brown`, `other`, `unknown` |
| `lower_clothing_type` | `jeans`, `trousers`, `shorts`, `skirt`, `other`, `unknown` |
| `lower_clothing_color` | Dùng danh mục màu ở trên |
| `bag_type` | `backpack`, `shoulder_bag`, `handbag`, `crossbody_bag`, `other`, `none`, `unknown` |
| `bag_color` | Dùng danh mục màu ở trên; `none` nếu `bag_type` là `none` |
| `hat_type` | `cap`, `helmet`, `hat`, `other`, `none`, `unknown` |

`other` nghĩa là nhìn thấy rõ nhưng ngoài danh mục. `unknown` nghĩa là thiếu bằng chứng. `none` nghĩa là quan sát được và vật thể không xuất hiện. Áo/quần bị khuất hoặc ra ngoài khung hình là `unknown`, không đoán.

Không gán giới tính, tuổi, khuôn mặt, danh tính, tư thế, hành động hoặc thuộc tính phương tiện trong MVP.

## 3. Quy tắc Ground Truth cho query

Mỗi query được đối chiếu với toàn bộ corpus 100 ảnh. `judged_asset_ids` phải liệt kê đủ 100 ảnh đã xem xét; `relevant_asset_ids` và `unknown_asset_ids` lưu hai nhóm còn lại. Những ID nằm trong `judged_asset_ids` nhưng không nằm ở hai danh sách đó là `non_relevant`. Khi chạy evaluator kèm corpus manifest, chương trình kiểm tra `judged_asset_ids` có đúng bằng toàn bộ IDs trong manifest hay không. Không bỏ qua ảnh khó khi gán nhãn.

- Một ảnh `relevant` nếu có ít nhất một người khớp **tất cả thuộc tính bắt buộc** của prompt.
- Không ghép thuộc tính giữa hai người khác nhau.
- Một người `match` nếu có bằng chứng trực quan cho mọi thuộc tính cần thiết.
- `non_match` nếu ít nhất một thuộc tính bắt buộc được nhìn rõ và không khớp.
- `unknown` nếu thiếu bằng chứng để quyết định.
- Cấp ảnh: có người `match` → `relevant`; nếu không có match nhưng còn người có thể khớp vì thuộc tính unknown → `unknown`; nếu tất cả đều bị loại rõ ràng (hoặc không có người) → `non_relevant`.
- Một người không có túi/mũ được ghi `none`, không phải `unknown`.
- Query `no_relevant` phải được rà đủ 100 ảnh và không có ảnh `unknown`.

Ví dụ query file (`data/visual/eval/queries.jsonl`):

```json
{"query_id":"eval_001","split":"evaluation","query_group":"color_and_bag","query":"Người mặc áo khoác đỏ và đeo ba lô đen","judged_asset_ids":["oi_abc123","oi_xyz789","oi_mno456"],"relevant_asset_ids":["oi_abc123","oi_xyz789"],"unknown_asset_ids":["oi_mno456"]}
{"query_id":"dev_001","split":"dev","query":"Người mặc áo màu cam, đội mũ lưỡi trai","judged_asset_ids":["oi_abc123","oi_xyz789","oi_mno456"],"relevant_asset_ids":["oi_abc123"],"unknown_asset_ids":[]}
{"query_id":"dev_none_001","split":"dev_no_relevant","query":"Người mặc áo khoác xanh neon và đội mũ cao bồi trắng","judged_asset_ids":["oi_abc123","oi_xyz789","oi_mno456"],"relevant_asset_ids":[],"unknown_asset_ids":[]}
{"query_id":"none_001","split":"no_relevant","query":"Người mặc áo khoác màu xanh neon và đội mũ cao bồi trắng","judged_asset_ids":["oi_abc123","oi_xyz789","oi_mno456"],"relevant_asset_ids":[],"unknown_asset_ids":[]}
```

Danh sách ba ID trong ví dụ chỉ minh họa schema. Dataset thật phải chứa đủ 100 `judged_asset_ids` trên mỗi query. Phần còn lại trong corpus phải được người gán nhãn xem xét và xác định `non_relevant`; không ghi một query `no_relevant` chỉ vì chưa tìm thấy ảnh ở lần nhìn đầu tiên.

## 4. Chống thiên lệch và kiểm tra nhãn

1. Người gán nhãn đầu tiên gán toàn bộ corpus và query mà không xem kết quả retrieval của mô hình.
2. Người kiểm tra thứ hai gán độc lập 20 ảnh lấy ngẫu nhiên, cộng toàn bộ ảnh khó hoặc có trường `unknown`.
3. Hai người đối chiếu theo từng trường. Bất đồng được xem lại theo quy tắc; nếu không đủ bằng chứng, giữ `unknown`.
4. Lưu số ảnh kiểm tra, lý do chọn, số bất đồng và unknown rate theo từng thuộc tính.
5. Khóa phiên bản Ground Truth sau khi adjudication. Không dùng evaluation queries để chọn prompt, model, threshold hay tham số.

Development queries dùng thường xuyên để thử thay đổi. Để chọn threshold có căn cứ, development set cần có một vài prompt no-relevant; chúng khác với 3 no-relevant queries cố định dành cho báo cáo cuối. Evaluation queries 20 câu và 3 no-relevant queries chỉ chạy sau khi cấu hình được chốt. Giữ nguyên corpus, query, model ID/revision, threshold và kết quả từng lần chạy để so sánh công bằng.

## 5. Chỉ số và cách đọc

Với query `q`, `Relevant(q)` là toàn bộ ảnh đã gán relevant và `TopK(q)` là IDs hệ thống trả về:

```text
Recall@K(q) = |Relevant(q) ∩ TopK(q)| / |Relevant(q)|
Mean Recall@K = trung bình Recall@K(q) trên các query có relevant images
```

Ví dụ có 4 ảnh relevant và Top‑5 tìm thấy 3 ảnh thì Recall@5 của query là 0.75. Đây không phải phép kiểm tra nhị phân “có ít nhất một ảnh đúng”.

Ảnh `unknown` không nằm trong tập relevant và cũng không được dùng làm negative label. Nếu unknown xuất hiện trong kết quả, nó vẫn chiếm một vị trí Top‑5 nên có thể làm các ảnh relevant đứng sau bị rớt khỏi Top‑5; báo cáo cần kèm unknown count để diễn giải.

Vì vector search luôn có thể tìm nearest neighbor, no-relevant queries cần threshold. Threshold được chọn bằng development queries, gồm cả một vài no-relevant queries development; sau khi chốt, chạy riêng 3 no-relevant queries evaluation và báo `no_relevant_correct_rate` (tỷ lệ trả danh sách rỗng). Không chọn threshold theo 3 câu evaluation này.

Phân tích ảnh một người/nhiều người dùng `person_count` trong corpus manifest. Đây là bảng phân tích nhóm; Mean Recall@5 chung vẫn là chỉ số chính. `person_count=0` không thuộc hai nhóm này.

Để phân tích lỗi theo loại query, có thể thêm `query_group` như `color`, `clothing_type`, `bag`, `combination`. Evaluator báo Mean Recall@K riêng theo nhóm, song vẫn giữ cùng metric chính.

Similarity score là độ tương đồng CLIP/Cosine, không phải xác suất ảnh đúng.

## 6. Chạy evaluator

Từ thư mục `trustrag`, kiểm tra dữ liệu offline trước:

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m trustrag.visual_cli validate-eval --corpus-manifest data/visual/eval/corpus.jsonl --dataset data/visual/eval/queries.jsonl --strict-mvp
```

Sau khi index corpus và chạy Visual API, đo development set:

```powershell
& $py -X utf8 -m trustrag.visual_eval --dataset data/visual/eval/queries.jsonl --split dev --corpus-manifest data/visual/eval/corpus.jsonl -k 5 --score-threshold 0.24
```

Có thể so sánh một số threshold chỉ trên development set. Cần có cả positive và dev no-relevant queries để cân bằng Recall@5 với tỷ lệ từ chối đúng:

```powershell
& $py -X utf8 -m trustrag.visual_eval --dataset data/visual/eval/queries.jsonl --split dev --corpus-manifest data/visual/eval/corpus.jsonl -k 5 --threshold-grid 0.18,0.22,0.26,0.30
```

Evaluator lấy dư candidate (tối đa 50) rồi chỉ giữ `asset_id` nằm trong `judged_asset_ids` của query trước khi cắt Top-K và tính metric. Nhờ vậy ảnh upload ngoài corpus trong collection API không chen vào benchmark; số ảnh gán nhãn vẫn phải khớp corpus mục tiêu.

Chọn ngưỡng theo development results, ghi lại quyết định, rồi giữ nguyên threshold khi chạy Evaluation/No-relevant cuối. Không đưa Evaluation Queries hoặc ba câu no-relevant cuối vào threshold grid.

Khi đã chốt cấu hình và muốn đo test cố định:

```powershell
& $py -X utf8 -m trustrag.visual_eval --dataset data/visual/eval/queries.jsonl --split evaluation --corpus-manifest data/visual/eval/corpus.jsonl -k 5 --score-threshold 0.24
```

Có thể lưu report thành file JSON kèm hash dataset/corpus và thời điểm chạy:

```powershell
& $py -X utf8 -m trustrag.visual_eval --dataset data/visual/eval/queries.jsonl --split evaluation --corpus-manifest data/visual/eval/corpus.jsonl -k 5 --score-threshold 0.24 --output store/visual-reports/evaluation-baseline.json
```

Chạy 3 truy vấn no-relevant cuối sau khi đã chọn threshold:

```powershell
& $py -X utf8 -m trustrag.visual_eval --dataset data/visual/eval/queries.jsonl --split no_relevant --corpus-manifest data/visual/eval/corpus.jsonl -k 5 --score-threshold 0.24
```

Output có `mean_recall_at_k`, `mean_precision_at_k`, `mrr`, `no_relevant_correct_rate`, `unknown_asset_labels`, model ID, threshold, latency và từng kết quả query. Khi chạy split no-relevant, Mean Recall không áp dụng và sẽ là `null`.

## 7. So sánh whole-image với person-crop

Whole-image vẫn là baseline mặc định. Person-crop là nhánh thử nghiệm dùng bounding boxes `Person` có sẵn trong Open Images, không thêm detector dependency. Crop được index vào collection riêng, giữ parent `asset_id`, object ID và bbox normalized; khi search, nhiều crop của cùng ảnh được gộp về một kết quả ảnh với score cao nhất.

Sau khi tạo `corpus.jsonl` và tải `train-annotations-bbox.csv`, index các person crops:

```powershell
& $py -X utf8 -m trustrag.visual_cli index-person-crops `
  --manifest data/visual/eval/corpus.jsonl `
  --box-annotations data/visual/open-images/train-annotations-bbox.csv `
  --qdrant-path store/visual-qdrant `
  --collection visual_persons_v1
```

Index ảnh và crop trên local Qdrant embedded cần chạy lần lượt, không mở API cùng lúc để tránh hai process giữ chung file database.

Để so công bằng, dùng cùng Evaluation Queries, K và threshold cho cả ba chế độ:

```powershell
& $py -X utf8 -m trustrag.visual_eval --dataset data/visual/eval/queries.jsonl --split evaluation --corpus-manifest data/visual/eval/corpus.jsonl --granularity image -k 5 --score-threshold 0.24 --output store/visual-reports/whole-image.json
& $py -X utf8 -m trustrag.visual_eval --dataset data/visual/eval/queries.jsonl --split evaluation --corpus-manifest data/visual/eval/corpus.jsonl --granularity person -k 5 --score-threshold 0.24 --output store/visual-reports/person-crop.json
& $py -X utf8 -m trustrag.visual_eval --dataset data/visual/eval/queries.jsonl --split evaluation --corpus-manifest data/visual/eval/corpus.jsonl --granularity hybrid -k 5 --score-threshold 0.24 --output store/visual-reports/hybrid.json
```

Lệnh trên dùng cùng threshold để có một lượt so sánh trực tiếp. Sau đó dùng threshold grid riêng trên dev cho `image` và `person`, rồi chạy lại evaluation với mỗi ngưỡng đã khóa. So thêm latency và subgroup one/multi-person. Person crops chỉ có boxes do Open Images cung cấp; ảnh upload mới chưa có detector để tự tạo crop. Annotation boxes cũng có thể thiếu người, nên không kết luận crop tốt hơn chỉ từ một metric hoặc một vài ví dụ.

## 8. Giới hạn cần ghi trong báo cáo

- 100 ảnh và 20 evaluation queries chỉ là baseline nhỏ; điểm số có độ bất định và không đại diện cho mọi camera.
- Open Images là ảnh web, có thể khác camera surveillance về độ phân giải, góc nhìn, ánh sáng và che khuất.
- Nhãn thủ công cho màu sắc/loại túi có thể bất đồng; ghi lại unknown và agreement theo thuộc tính.
- CLIP whole-image embedding có thể bỏ sót người nhỏ hoặc thuộc tính nhỏ trong ảnh đông người.
- Recall@5 không đánh giá quyền truy cập, độ trễ ingest, temporal retrieval hay nhận diện danh tính.
- Không tuyên bố hiệu quả cho đến khi corpus và Ground Truth thật được tạo, license được kiểm tra và evaluator chạy trên dữ liệu đó.
