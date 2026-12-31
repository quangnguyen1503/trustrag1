# Adaptive Retrieval và Conditional Reranking trong TrustRAG

[Mở báo cáo có ảnh](../store/visual-reports/adaptive-compare.html) · [Chế độ nhanh](../store/visual-reports/adaptive-fast.json) · [Luôn dùng Qwen](../store/visual-reports/adaptive-always.json) · [Tự động](../store/visual-reports/adaptive-auto.json)

## Kết quả đo trực tiếp

**Trên bộ Dev, tự động chấm 30 thay vì 42 cặp câu–ảnh, giảm 28,65% thời gian trung bình so với luôn dùng Qwen.** Chi phí xử lý vẫn cao khi cần chấm đủ 10 ảnh. Khi cần tìm ngay, có thể chọn crop và lọc màu rồi tắt VLM.

| Chế độ với crop và màu | Mean Recall@5 | Precision@5 | Đúng hạng 1 | MRR@5 | Trả rỗng đúng | Lần gọi Qwen / cặp chấm | TB mỗi câu | P95 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Nhanh | 44,08% | 60% | 4/5 | 0,90 | 2/2 | 0 / 0 | 68,71 ms | 161,31 ms |
| Luôn chấm khi có ảnh | 47,28% | 60% | 5/5 | 1,00 | 2/2 | 5 / 42 | 23,87 s | 40,29 s |
| Tự động | 48,08% | 64% | 5/5 | 1,00 | 2/2 | 4 / 30 | 17,03 s | 39,91 s |

### Từng câu thay đổi thế nào?

Cột số đúng ghi kết quả Top-5 theo thứ tự nhanh → luôn chấm → tự động. Hai cột thời gian cuối đo qua HTTP trên CPU sau khi nạp sẵn Qwen.

| Mô tả | Số đúng | Chênh 1–2 | Chênh 5–6 | Tự động chấm | Luôn chấm | Tự động |
|---|---|---:|---:|---:|---:|---:|
| Áo đỏ | 5 → 4 → 5 | 0,000980 | 0,002318 | 5/6 | 23,60 s | 19,62 s |
| Võ phục trắng đang tập võ | 3 → 3 → 3 | 0,004150 | 0,006507 | 0/10 | 39,79 s | 28,14 ms |
| Mũ bảo hiểm | 2 → 2 → 2 | 0,003282 | 0,001671 | 10/10 | 40,00 s | 39,90 s |
| Chạy bộ mặc áo thể thao | 3 → 4 → 4 | 0,015769 | 0,001144 | 10/10 | 40,29 s | 39,91 s |
| Áo đỏ và quần đen | 2 → 2 → 2 | 0,002900 | 0,004248 | 5/6 | 23,27 s | 19,64 s |
| Áo xanh neon, mũ cao bồi trắng | Đều trả rỗng | — | — | 0/0 | 56,16 ms | 55,51 ms |
| Áo tím, ba lô vàng | Đều trả rỗng | — | — | 0/0 | 51,62 ms | 49,07 ms |

- **Áo đỏ** có 25 ảnh đúng trong kho. Khi Qwen xem cả 6 ảnh, một ảnh sai chen vào Top-5. Khi chỉ xem 5 ảnh đầu, Qwen giữ được cả 5 ảnh đúng. Một ảnh tăng thêm tạo ra mức tăng Mean Recall@5 bằng (1/25)/5 = 0,8 điểm phần trăm và tăng Precision@5 từ 15/25 lên 16/25.
- **Võ phục trắng** đã có đủ 3 ảnh đúng trong Top-5 của CLIP + crop. Giữ nguyên thứ hạng tiết kiệm gần 40 giây. **Chạy bộ** lại cần mở rộng vì ảnh hạng 6 sát điểm hạng 5. Chấm 10 ảnh đưa thêm một ảnh đúng vào Top-5. Câu mũ bảo hiểm cũng mở rộng nhưng không tăng số ảnh đúng. Đây là một ví dụ quy tắc vẫn tốn công mà chưa đem lại lợi ích rõ ràng.
- **Áo đỏ và quần đen** có ảnh đúng đầu tiên lên từ hạng 2 lên hạng 1 khi xếp lại nhóm đầu. Hai câu không có đáp án đều hết ảnh sau lọc màu, nên chưa đo được khả năng Qwen tự từ chối trên hai câu này.

### Cách đọc số đo

Mỗi chế độ chạy một lượt 7 câu theo cùng thứ tự, tổng 21 yêu cầu tìm kiếm sau khi làm nóng mô hình. Cố định 100 ảnh, ngưỡng CLIP 0,22, crop 0,75, kiểm tra màu áo và Top-5. Cả hai chế độ dùng Qwen3-VL-Reranker-2B đều chọn 131.072 pixel, tối đa 10 ảnh, 100% Qwen, để trống ngưỡng VLM. Số lần gọi là số truy vấn có ít nhất một ảnh được Qwen chấm. Một lần có thể gồm nhiều lượt xử lý ảnh.

Thời gian tính từ lúc gửi HTTP tới lúc nhận phản hồi, gồm cả hai câu trả rỗng, không tính tải thumbnail hay thời gian nạp mô hình ban đầu. Tổng thời gian luôn chấm và tự động lần lượt là 167,07 và 119,20 giây. Riêng 5 câu có đáp án, thời gian trung bình giảm từ 33,39 xuống 23,82 giây. Với 7 mẫu, P95 theo cách tính của dự án chính là lượt lâu nhất, không đại diện cho độ trễ ở quy mô lớn.

Recall@5 là số ảnh đúng tìm được chia cho tổng ảnh đúng của từng câu. Precision@5 chia số đúng cho 5. MRR@5 lấy nghịch đảo hạng ảnh đúng đầu tiên, bằng 0 nếu không có. Ba chỉ số lấy trung bình trên 5 câu dương. Hai câu âm đo riêng. Ảnh unknown không cộng điểm. Kết quả được đối chiếu theo ID với Ground Truth, gồm kiểm tra thứ tự nhánh bỏ qua, tập ảnh nhánh Top-5 và thứ tự nhánh mở rộng.

**Giới hạn** — Quy tắc được thiết kế sau khi quan sát điểm và nhãn trên chính Dev. Mức tăng một ảnh chưa đủ kết luận cho dữ liệu mới. Giữ chế độ này tùy chọn. Nên khóa phiên bản quy tắc rồi kiểm tra trên các câu độc lập trước khi quyết định bật mặc định.

## Đọc luồng xử lý như thế nào?

### Bước 1. Lấy ứng viên bằng CLIP

Từ câu tiếng Việt, CLIP tạo vector văn bản. Qdrant so sánh với vector ảnh trong kho theo cosine. Khi bật crop, hệ thống lấy tối đa 50 ảnh từ bước toàn ảnh, đối chiếu các vùng người của từng ảnh và kiểm tra màu áo nếu truy vấn có màu được hỗ trợ. Điểm dùng để quyết định là điểm sau các bước đó.

```text
điểm retrieval = điểm toàn ảnh + 0,75 × max(0, điểm crop tốt nhất − điểm toàn ảnh)
```

Không có crop thì giữ điểm toàn ảnh. Hàm [search trong service.py](../trustrag/visual/service.py) loại ảnh trùng ID và chuẩn bị tối đa `vlm_candidates` ảnh trước khi quyết định. Số lượng gửi từ tầng tìm kiếm sang tầng Qwen thay đổi theo câu. Số ảnh quét ban đầu ở Qdrant, vector đã lập chỉ mục và mô hình CLIP giữ nguyên.

### Bước 2. Tìm chỗ thứ hạng còn dễ thay đổi

Đọc [route trong adaptive.py](../trustrag/visual/adaptive.py). Với K = 5, lấy danh sách điểm giảm dần `scores` và tính hai hiệu.

| Biểu thức Python | Câu hỏi cần trả lời |
|---|---|
| `scores[4] - scores[5]` | Ảnh thứ 6 có sát điểm ảnh thứ 5 đến mức đáng xem lại cả nhóm ngoài Top-5 hay không? |
| `scores[0] - scores[1]` | Hai ảnh đầu có sát điểm đến mức cần kiểm tra lại thứ tự hay không? |

Python đếm từ 0. Nếu chỉ có 5 ảnh thì không có hiệu 5–6, API trả `null` cho trường này. Chênh lệch nhỏ là dấu hiệu hai ảnh cạnh tranh nhau. Nó không chứng minh cả hai đúng hoặc sai. Một ảnh đứng đầu cách xa các ảnh còn lại vẫn có thể sai.

### Bước 3. Chọn ngân sách và gọi Qwen có điều kiện

Các điều kiện trong `margin_v1` được xét lần lượt. Hệ thống dừng tại điều kiện đầu tiên thỏa mãn.

| Điều kiện | Mã trong JSON | Ảnh chấm |
|---|---|---:|
| Không có ảnh | `empty` | 0 |
| Đã nhập ngưỡng VLM, kể cả 0 | `required_filter` | Tất cả ứng viên trong giới hạn |
| Trọng số Qwen bằng 0, không có ngưỡng | `zero_weight` | 0 |
| Chỉ còn một ảnh | `single` | 0 |
| Hạng K và K+1 chênh tối đa 0,002 | `close_cutoff` | Tất cả ứng viên trong giới hạn |
| Hai hạng đầu chênh tối đa 0,003 | `close_lead` | Chỉ nhóm Top-K, tối thiểu 2 nếu có |
| Các trường hợp còn lại | `separated` | 0 |

Hai ngưỡng này là quy tắc thực nghiệm mình chọn sau khi xem phân bố điểm và kết quả Dev trước đó. Chúng không được học từ một mô hình dự báo độ tin cậy. Không có điều kiện kiểm tra câu chữ, ID truy vấn hoặc nhãn của người dùng trong hàm quyết định. Khi đổi corpus, bộ lọc hay model cần đo lại. Để so được hạng K với K+1, đặt số ứng viên lớn hơn K.

Nếu ngân sách bằng 0, hệ thống trả kết quả retrieval, không gọi Qwen. Khi ngân sách lớn hơn 0, Qwen xem từng cặp câu và ảnh gốc. [rank_vlm trong fusion.py](../trustrag/visual/fusion.py) tính điểm trộn nếu cần, áp ngưỡng trên điểm Qwen gốc, rồi lấy tối đa K ảnh. Với nhánh chỉ chấm 5 ảnh và không đặt ngưỡng, thứ tự có thể thay đổi nhưng tập ảnh Top-5 vẫn giữ nguyên.

### Bước 4. Kiểm tra bằng UI

1. Mở [Visual Search](http://127.0.0.1:8020/) và nhấn Ctrl+F5. Nếu cần khởi động API, xem [hướng dẫn chạy Qwen](visual-vlm-reranker.md).
2. Chọn Toàn ảnh, 5 kết quả, similarity 0,22. Bật crop trọng số 0,75 và kiểm tra màu áo. Để camera và tag trống.
3. Bật VLM và **Tự động chọn khi nào gọi Qwen**. Chọn 10 ứng viên, 131.072 pixel, trọng số 100% Qwen. Để trống điểm VLM tối thiểu.
4. Tìm lần lượt các câu trong bảng kết quả. Đọc dòng quyết định dưới nút tìm kiếm. Để thử chế độ luôn chấm, bỏ chọn tự động và giữ VLM. Để thử chế độ nhanh, tắt VLM.

Giao diện tìm toàn kho. Bộ đo bên dưới giới hạn đúng 100 ID trong Ground Truth để ảnh tải thêm không ảnh hưởng. API trả `routing.reason`, `routing.available`, `routing.budget`, `routing.lead_gap`, `routing.cutoff_gap`, `vlm_scored` và `ranking_method`. Trường `vlm_model` cho biết cấu hình. Đọc `vlm_scored` để biết Qwen có chạy thật hay không.

### Bước 5. Chạy lại phép đo qua HTTP

Từ thư mục `trustrag` chứa `.venv`, giữ một Visual API đang chạy. Lệnh đầu làm nóng Qwen. Mỗi chế độ chạy lần lượt 7 truy vấn. Chờ tới khi tạo báo cáo HTML xong. Chạy lại sẽ cập nhật ba file JSON và HTML trong thư mục báo cáo.

```powershell
$ErrorActionPreference = 'Stop'
$body = @{query='áo đỏ';top_k=1;vlm_candidates=1;vlm_rerank=$true;vlm_max_pixels=131072;rerank=$true} | ConvertTo-Json
$warm = Invoke-RestMethod -Uri http://127.0.0.1:8020/visual/search -Method Post -Body ([Text.Encoding]::UTF8.GetBytes($body)) -ContentType 'application/json' -TimeoutSec 600
if ($warm.vlm_scored -ne 1) {throw "Không nạp được Qwen"}
$py = '.\.venv\Scripts\python.exe'
$common = @('-X','utf8','-m','trustrag.visual_eval','--dataset','data/visual/eval/queries-dev.jsonl','--split','dev','--granularity','image','-k','5','--score-threshold','0.22','--rerank','--verify-shirt-color','--vlm-candidates','10','--vlm-max-pixels','131072')
foreach ($mode in 'fast','always','auto') {
    $options = @()
    if ($mode -eq 'always') { $options = @('--vlm-rerank') }
    if ($mode -eq 'auto') { $options = @('--adaptive') }
    $report = "store/visual-reports/adaptive-$mode.json"
    & $py @common @options --output $report | Out-Null
    if ($LASTEXITCODE -ne 0) {throw "Lỗi khi chạy $mode"}
    Get-Content -Raw -Encoding utf8 $report | ConvertFrom-Json | Select-Object ranking_method,mean_recall_at_k,mean_precision_at_k,mrr,vlm_scored,vlm_calls,latency_mean_ms | Format-List
}
& $py -X utf8 -m trustrag.visual_compare --adaptive
```

Khi đã có ba tệp JSON, chỉ cần chạy dòng cuối để dựng lại HTML. [visual_eval.py](../trustrag/visual_eval.py) chỉ gửi ID kho đã xét cho API. Sau khi nhận thứ hạng mới đối chiếu nhãn. [visual_compare.py](../trustrag/visual_compare.py) kiểm tra cấu hình, ghép báo cáo và hiển thị ảnh. Chạy kiểm thử bằng `& .\.venv\Scripts\python.exe -m pytest -q tests/test_visual_retrieval.py`.
