# Learning to Route trong TrustRAG

[So sánh trực quan](../store/visual-reports/route-compare.html) · [Duyệt nhãn nháp](../store/visual-reports/route-review.html) · [Adaptive](../store/visual-reports/route-margin.json) · [Router học](../store/visual-reports/route-learned.json)

**Giữ Adaptive theo quy tắc khi ưu tiên độ chính xác.** Router học giảm thời gian trung bình 31,53% trong lượt đo này, nhưng mất một ảnh đúng và một câu đúng ở hạng đầu. Chế độ học là tùy chọn.

| Chỉ số | Adaptive | Logistic Regression |
|---|---:|---:|
| Recall@5 | 48,08% | 44,08% |
| Precision@5 | 64% | 60% |
| MRR@5 | 1,00 | 0,90 |
| Đúng hạng 1 | 5/5 | 4/5 |
| Trả rỗng đúng | 2/2 | 2/2 |
| Số truy vấn gọi Qwen | 4 | 2 |
| Số cặp được chấm | 30 | 20 |
| TB mỗi câu | 16,82 giây | 11,51 giây |
| P95 | 39,48 giây | 40,89 giây |

| Câu | Ảnh chấm trước → sau | Ảnh đúng trước → sau | Giây trước → sau |
|---|---:|---:|---:|
| Áo đỏ | 5 → 0 | 5 → 5 | 19,718 → 0,102 |
| Võ phục trắng | 0 → 10 | 3 → 3 | 0,028 → 40,886 |
| Mũ bảo hiểm | 10 → 10 | 2 → 2 | 39,479 → 39,284 |
| Chạy bộ | 10 → 0 | 4 → 3 | 38,913 → 0,028 |
| Áo đỏ quần đen | 5 → 0 | 2 → 2 | 19,480 → 0,054 |
| Áo neon, mũ cao bồi | 0 → 0 | Đều rỗng | 0,050 → 0,163 |
| Áo tím, ba lô vàng | 0 → 0 | Đều rỗng | 0,046 → 0,086 |

Câu chạy bộ có 5 đáp án nên mất một ảnh làm Recall của câu giảm 20 điểm phần trăm, trung bình trên 5 câu dương giảm 4 điểm. Câu áo đỏ quần đen có ảnh đúng đầu tiên từ hạng 1 xuống 2. Hai câu âm hết ứng viên sau lọc màu. Router không tự học được khả năng từ chối từ hai câu này.

Thời gian tính qua HTTP từ khi gửi đến khi nhận JSON, sau khi làm nóng Qwen. Chạy router học trước rồi Adaptive, mỗi bên một lượt trên cùng 100 ID. Điểm chênh hạng và số ứng viên đầu vào khớp ở cả 7 câu. Trung bình gồm cả hai câu âm, P95 với 7 mẫu chính là lượt chậm nhất. Chưa có bằng chứng giảm độ trễ ở đuôi phân bố. Bộ 7 câu không dùng huấn luyện Logistic Regression nhưng từng dùng chọn ngưỡng Adaptive, nên đây là phép so sánh Dev. Cần thêm câu độc lập, đặc biệt các ca lợi ích của chấm Top-5, và duyệt nhãn trước khi đánh giá chính thức.

## 1. Từ nhãn ảnh tới nhãn hành động

Bộ [7 câu được người dùng gán nhãn](../data/visual/eval/queries-dev.jsonl) giữ nguyên để so sánh. Mình xem các bảng ảnh thu nhỏ của 100 ảnh và tạo [12 câu huấn luyện riêng](../data/visual/eval/route-train-draft.jsonl) trước khi chạy Qwen. Đây là **nhãn nháp do AI đề xuất** trên 1.200 cặp câu–ảnh, có thể bỏ sót chi tiết. Câu mới có cả hoạt động, bối cảnh và trang phục. Không có câu mới nào được đưa vào kết quả kiểm tra trên bộ cũ.

[Mở trang duyệt nhãn huấn luyện](../store/visual-reports/route-review.html). Chọn câu ở đầu trang, xem 100 ảnh, chỉnh relevant, non_relevant hoặc unknown rồi xuất một file `route-train-reviewed.jsonl`. Trang dùng dữ liệu lưu trình duyệt riêng, tránh ghi đè nhãn Dev. Những câu này đều dự kiến có ít nhất một đáp án.

| Câu | Mô tả rút gọn | Số ảnh trên bảng contact-01 đến contact-04 | Nhãn quyết định |
|---|---|---|---|
| 1 | Chơi bóng bàn | 3, 10 | Bỏ qua |
| 2 | Cưỡi ngựa | 33, 35, 40, 62, 73 | Bỏ qua |
| 3 | Khúc côn cầu trên băng | 4, 21, 38, 63 | Tất cả |
| 4 | Áo trắng cạnh ô tô cổ màu nâu | 96 | Bỏ qua |
| 5 | Trong bể bơi | 23, 24, 83 | Bỏ qua |
| 6 | Cầm micro trước màn chiếu | 84, chưa rõ ở 7 và 95 | Tất cả |
| 7 | Guitar màu vàng trước micro | 60 | Bỏ qua |
| 8 | Áo xanh dương chơi bóng bàn | 3 | Tất cả |
| 9 | Áo đỏ chơi bóng bàn | 10 | Bỏ qua |
| 10 | Áo trắng và ống nghe y tế | 74 | Bỏ qua |
| 11 | Cầm cá lớn | 78 | Top-5 |
| 12 | Một đôi khiêu vũ trên sàn thi đấu | 92 | Bỏ qua |

Một mẫu học là **một câu**, tổng cộng chỉ có 12 mẫu. 1.200 nhãn ảnh dùng để chấm các lựa chọn. Qwen thực sự chấm 108 cặp trong danh sách ứng viên. [Hàm label](../trustrag/visual_train_router.py) thử ba cách trên chính các điểm ấy.

1. `skip` giữ thứ tự CLIP sau crop và lọc màu.
2. `head` dùng Qwen xếp lại tối đa 5 ảnh đầu.
3. `all` dùng Qwen xếp lại toàn bộ ứng viên, tối đa 10 ảnh.

So sánh theo thứ tự số ảnh đúng trong 5 vị trí đầu, nghịch đảo hạng đúng đầu tiên, rồi chi phí thấp hơn. Khi cùng một câu, tăng số đúng cũng tăng Recall. Ảnh chưa rõ không được cộng điểm. Ví dụ câu 8 có ảnh đúng ở hạng 6, chỉ nhánh all mới có thể đưa ảnh đó vào Top-5. Ngược lại, câu 1 và 9 không có đáp án trong danh sách ứng viên. Chúng được gán skip do mọi cách đều bằng 0. Trường hợp này tiết kiệm chi phí nhưng vẫn tìm sai. Xem [toàn bộ nhãn hành động](../store/visual-reports/route-labels.json) với mỗi bộ ba là số đúng, nghịch đảo hạng và số ảnh chấm lấy dấu âm.

## 2. Router học gì?

[features trong learned.py](../trustrag/visual/learned.py) lấy điểm cao nhất, chênh hạng 1–2, chênh hạng 5–6 (0 nếu thiếu hạng 6), độ lệch chuẩn của điểm, số ứng viên và số từ phân cách bằng khoảng trắng. Chỉ dùng thông tin có trước khi gọi Qwen. Không truyền ID, đáp án hoặc điểm Qwen vào bộ dự đoán.

[fit trong visual_train_router.py](../trustrag/visual_train_router.py) chuẩn hóa từng cột bằng trung bình và độ lệch chuẩn của tập học. Logistic Regression học một bộ trọng số cho từng lựa chọn. Dùng trọng số lớp cân bằng vì có 8 skip, 1 head và 3 all. Mỗi lựa chọn nhận điểm bằng tổng các đặc trưng chuẩn hóa nhân hệ số tương ứng cộng hệ số chặn. Lựa chọn có điểm lớn nhất thắng. File [router_weights.json](../trustrag/visual/router_weights.json) chứa các hệ số và mã băm dữ liệu để đối chiếu. CLIP và Qwen giữ nguyên trọng số.

[service.py](../trustrag/visual/service.py) chọn đúng số ảnh trước khi chấm. Nếu không còn ảnh, trả rỗng. Một ảnh thì không cần xếp lại. Nếu nhập ngưỡng tối thiểu Qwen thì phải chấm mọi ứng viên để lọc, kể cả khi chỉ còn một ảnh. Khi tắt router học, quy tắc Adaptive cũ vẫn hoạt động.

## 3. Thử trên máy

Mở [Visual Search](http://127.0.0.1:8020/), nhấn Ctrl+F5. Bật **Learning to Route** để tự đặt cấu hình giống lúc học. Để trống ngưỡng VLM, camera và tag. Sau một lần tìm, chỉ bỏ chọn Learning to Route và chạy lại để so sánh với Adaptive. Nếu đổi cấu hình liên quan, giao diện tắt router học. Đọc lý do chọn nhánh và số ảnh Qwen chấm dưới nút tìm kiếm. Giao diện tìm toàn kho, còn phép đo giới hạn 100 ID.

Để chạy lại trong PowerShell, mở thư mục `trustrag` có `.venv` và giữ một Visual API trên cổng 8020. [Hướng dẫn khởi động](visual-vlm-reranker.md). Hai lệnh sau dùng điểm và báo cáo đã lưu, không chạy lại Qwen.

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m trustrag.visual_train_router --output store/visual-reports/router-check.json
& $py -X utf8 -m trustrag.visual_compare --learned-router
```

Để đo mới qua API, chạy khối dưới. Nó thay các báo cáo đo tại máy.

```powershell
$ErrorActionPreference = 'Stop'
$body = @{query='áo đỏ';top_k=1;vlm_candidates=1;vlm_rerank=$true;vlm_max_pixels=131072;rerank=$true} | ConvertTo-Json
$warm = Invoke-RestMethod -Uri http://127.0.0.1:8020/visual/search -Method Post -Body ([Text.Encoding]::UTF8.GetBytes($body)) -ContentType 'application/json' -TimeoutSec 600
if ($warm.vlm_scored -ne 1) {throw "Không nạp được Qwen"}
$py = '.\.venv\Scripts\python.exe'
$common = @('-X','utf8','-m','trustrag.visual_eval','--dataset','data/visual/eval/queries-dev.jsonl','--split','dev','--granularity','image','-k','5','--score-threshold','0.22','--rerank','--verify-shirt-color','--vlm-candidates','10','--vlm-max-pixels','131072')
foreach ($mode in 'learned','margin') {
    $options = @()
    if ($mode -eq 'learned') { $options = @('--learned-router') }
    if ($mode -eq 'margin') { $options = @('--adaptive') }
    $report = "store/visual-reports/route-$mode.json"
    & $py @common @options --output $report | Out-Null
    if ($LASTEXITCODE -ne 0) {throw "Lỗi khi chạy $mode"}
    Get-Content -Raw -Encoding utf8 $report | ConvertFrom-Json | Select-Object ranking_method,mean_recall_at_k,mean_precision_at_k,mrr,vlm_scored,vlm_calls,latency_mean_ms | Format-List
}
& $py -X utf8 -m trustrag.visual_compare --learned-router
```

Để học lại sau khi duyệt, thay đường dẫn `$train` bằng file JSONL đã xuất. Khối này chấm lại các ứng viên và cập nhật hệ số dùng cho yêu cầu tiếp theo.

```powershell
$train = 'data/visual/eval/route-train-draft.jsonl'
$pool = 'store/visual-reports/route-train-pool.json'
& $py -X utf8 -m trustrag.visual_eval --dataset $train --split dev --granularity image -k 10 --score-threshold 0.22 --rerank --verify-shirt-color --vlm-rerank --vlm-candidates 10 --vlm-max-pixels 131072 --output $pool | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Không chấm được tập học" }
& $py -X utf8 -m trustrag.visual_train_router --dataset $train --pool $pool
```
