# Ba thử nghiệm nâng cấp VLM cho Visual Retrieval

Xem tiếp [tự chọn khi nào gọi Qwen và số ảnh cần chấm](visual-adaptive-retrieval.md) để so sánh tốc độ và chất lượng của ba chế độ.

[Mở báo cáo ảnh theo từng truy vấn](../store/visual-reports/vlm-experiments.html) · [Xem 70 tổ hợp](../store/visual-reports/vlm-experiments.json) · [Kiểm tra trực tiếp qua API](../store/visual-reports/vlm-live-check.json)

**Kết quả tốt nhất trên 100 ảnh đã gán nhãn là 47,28% Recall@5 khi dùng crop, kiểm tra màu áo và Qwen 131.072 pixel.** Xem mục [cấu hình có crop](#cấu-hình-nên-dùng-khi-bật-crop-và-lọc-màu) để thử trên giao diện.

## Kết quả khi chỉ tìm trên toàn ảnh

**Riêng với CLIP toàn ảnh và Qwen, cấu hình tốt nhất trong lưới Dev dùng 131.072 pixel, 100% điểm Qwen và ngưỡng Qwen 0,35.** So với Qwen cũ, Mean Recall@5 tăng 4,80 điểm phần trăm, Precision@5 tăng 8 điểm và hai câu không có đáp án đều trả rỗng. Thời gian trung bình mỗi câu tăng từ 20,86 lên 32,56 giây trên CPU. Tăng độ phân giải có ích nhất ở đây.

| Thử nghiệm toàn ảnh | Pixel tối đa | Trọng số Qwen | Ngưỡng Qwen | Recall@5 | Precision@5 | MRR@5 | Trả rỗng đúng |
|---|---:|---:|---:|---:|---:|---:|---:|
| CLIP ban đầu | — | 0% | — | 38,43% | 56% | 0,6667 | 0/2 |
| Qwen cũ | 65.536 | 100% | — | 35,41% | 48% | 0,7667 | 0/2 |
| 1. Tăng độ phân giải | 131.072 | 100% | — | 40,21% | 56% | 0,8000 | 0/2 |
| 2. Trộn hai điểm | 65.536 | 50% | — | 36,61% | 52% | 0,7667 | 0/2 |
| 3. Chỉ thêm ngưỡng | 65.536 | 100% | 0,30 | 35,41% | 48% | 0,7667 | 2/2 |
| Thử đồng thời cả ba | 131.072 | 50% | 0,30 | 34,39% | 48% | 0,6667 | 0/2 |
| Tăng ngưỡng khi trộn | 131.072 | 50% | 0,35 | 36,21% | 52% | 0,8000 | 2/2 |
| **Chọn trên Dev** | **131.072** | **100%** | **0,35** | **40,21%** | **56%** | **0,8000** | **2/2** |

### Thay đổi ở từng câu

Các cột giữa đếm ảnh đúng trong Top-5. Hạng là vị trí ảnh đúng đầu tiên từ Qwen cũ sang cấu hình chọn trên Dev.

| Câu | Ảnh đúng trong kho | CLIP | Qwen cũ | Qwen được chọn | Hạng |
|---|---:|---:|---:|---:|---:|
| Áo đỏ | 25 | 4 | 3 | 4 | 1 → 1 |
| Võ phục trắng đang tập võ | 3 | 2 | 2 | 2 | 1 → 1 |
| Mũ bảo hiểm | 11 | 3 | 3 | 3 | 3 → 2 |
| Chạy bộ mặc áo thể thao | 5 | 3 | 3 | 4 | 1 → 1 |
| Áo đỏ và quần đen | 9 | 2 | 1 | 1 | 2 → 2 |

- Thêm một ảnh chạy bộ nâng Recall của câu này từ 3/5 lên 4/5, đóng góp 4 điểm phần trăm vào trung bình 5 câu. Thêm một ảnh áo đỏ đóng góp 0,8 điểm. Đây là nguồn gốc của mức tăng 4,80 điểm. Dữ liệu chưa cho biết chính xác chi tiết hình ảnh nào khiến Qwen đổi điểm.
- Câu mũ bảo hiểm cải thiện vị trí đầu tiên nên MRR tăng dù Recall giữ nguyên. Câu áo đỏ và quần đen vẫn kém CLIP. Thử trộn 50% ở độ phân giải cũ tìm được 2 ảnh đúng cho câu này nhưng làm số ảnh mũ bảo hiểm đúng giảm từ 3 xuống 2.
- Với 25 ảnh áo đỏ, Top-5 hoàn hảo chỉ thu hồi được 5/25 = 20%. Mức tối đa lý thuyết của Mean Recall@5 trên cả 5 câu là **64,20%**. Hãy đọc kèm Precision@5.
- Hai câu không đáp án về áo xanh neon và mũ cao bồi trắng, áo tím và ba lô vàng đều trả 5 ảnh sai ở cấu hình cũ. Điểm Qwen cao nhất lần lượt là 0,2988 và 0,2929. Tăng độ phân giải làm hai điểm này lên 0,3104 và 0,3497. Vì thế ngưỡng 0,30 để lọt mỗi câu một ảnh ở mức cao, còn 0,35 loại hết. Khoảng cách 0,0003 rất nhỏ. Nếu tăng tiếp lên 0,40, Recall@5 giảm còn 19,10% và có một câu có đáp án bị trả rỗng.

### Cách chọn cấu hình và giới hạn

- Hai lượt gọi thật [65.536](../store/visual-reports/vlm-pool-65536.json) và [131.072](../store/visual-reports/vlm-pool-131072.json) qua HTTP dùng Qwen3-VL-Reranker-2B local. Mỗi lượt chấm cùng 68 cặp, CLIP và Qwen cùng phiên bản. Tắt crop lẫn màu để cả hai câu âm đi được tới Qwen.
- Tính lại 2 mức pixel × 5 trọng số (0, 0,25, 0,50, 0,75, 1) × 7 ngưỡng (bỏ trống, 0,20, 0,25, 0,30, 0,35, 0,40, 0,50) bằng cùng hàm với API. Loại cấu hình trả ảnh cho câu âm hoặc bỏ trắng câu dương. Ưu tiên Recall, rồi Precision, MRR và ngân sách pixel thấp hơn. Kết quả CLIP và Qwen cũ khớp thứ tự Top-5 của hai báo cáo trước ở cả 7 câu.
- Gọi lại API với Top-5 để kiểm tra riêng câu áo đỏ (trộn 50%, ngưỡng 0,30), chạy bộ và áo tím (100% Qwen, ngưỡng 0,35) ở mức cao. Thứ tự ID giống hệt, sai số điểm dưới 0,00001. Thời gian là số đo của mỗi lượt chấm gốc, các tổ hợp tính lại không có số đo thời gian riêng.
- Dùng chính 5 câu dương và 2 câu âm Dev để chọn và báo cáo tham số. Kết quả còn phụ thuộc dữ liệu và tải CPU. Bộ Evaluation độc lập chưa được dùng. Giữ nguyên mặc định và thử trên tập độc lập trước khi đưa ngưỡng vào vận hành.

## Cấu hình nên dùng khi bật crop và lọc màu

**Để có Recall cao nhất trong các lượt đã đo, bật crop trọng số 0,75, kiểm tra màu áo và Qwen 131.072 pixel, 100% Qwen, để trống ngưỡng VLM.** Nếu cần phản hồi nhanh thì giữ crop và lọc màu, tắt Qwen. Các kết quả này dùng luồng ứng viên khác với bảng toàn ảnh phía trên.

| Cấu hình sau crop và màu | Recall@5 | Precision@5 | MRR@5 | Trả rỗng đúng |
|---|---:|---:|---:|---:|
| Không thêm Qwen | 44,08% | 60% | 0,9000 | 2/2 |
| Qwen cũ 65.536, không ngưỡng | 43,28% | 56% | 0,9000 | 2/2 |
| **Qwen 131.072, không ngưỡng** | **47,28%** | **60%** | **1,0000** | **2/2** |
| Qwen 131.072, ngưỡng 0,35 | 45,06% | 56% | 1,0000 | 2/2 |
| Trộn 50% Qwen 131.072, ngưỡng 0,35 | 41,06% | 52% | 1,0000 | 2/2 |

[Điểm gốc lượt crop](../store/visual-reports/vlm-crop-pool-131072.json) có 42 cặp. CLIP lấy tối đa 50 ảnh toàn cảnh, ưu tiên ảnh có người khớp hơn theo điểm crop và dùng bộ lọc màu khi nhận ra màu áo. Qwen xem lại tối đa 10 **ảnh gốc** sau bước đó. Cả hai câu âm đều đã bị lọc hết trước Qwen nên không dùng chúng để suy ra Qwen tự biết từ chối. Báo cáo [Qwen cũ sau crop](../store/visual-reports/dev-vlm-after.json) dùng cùng Ground Truth và cùng cấu hình crop.

Khi thêm Qwen độ phân giải cao vào crop và màu, câu áo đỏ giảm từ 5 xuống 4 ảnh đúng, câu chạy bộ tăng từ 3 lên 4, ba câu còn lại giữ nguyên. Tổng số đúng vẫn là 15/25 vị trí. Recall tăng 3,20 điểm vì một ảnh chạy bộ chiếm 1/5 đáp án của câu đó, còn một ảnh áo đỏ chỉ chiếm 1/25. Câu áo đỏ và quần đen có ảnh đúng đầu tiên từ hạng 2 lên hạng 1. MRR bằng 1 chỉ cho biết cả 5 câu đều đúng ở vị trí đầu.

Thời gian trung bình trên CPU là 20,08 giây/câu tính cả hai câu bỏ qua Qwen, khoảng 28,11 giây/câu thực sự được chấm. Mốc crop và màu trước đây khoảng 74 ms/câu. Các số đo này đến từ các lượt chạy riêng. Chưa có bằng chứng để bật VLM mặc định cho mọi truy vấn.

## Cách đọc và chạy lại

### 1. Theo dõi một câu từ lúc nhập đến lúc tính điểm

1. CLIP mã hóa nguyên câu tiếng Việt. Qdrant lấy tối đa 10 ảnh toàn cảnh có cosine từ 0,22 trong 100 ID đã gán nhãn. API chỉ nhận danh sách 100 ID, không nhận đáp án. Câu áo đỏ có 8 ảnh qua ngưỡng, sáu câu còn lại có 10 ảnh mỗi câu.
2. Qwen3-VL-Reranker-2B xem từng cặp câu và ảnh gốc. Bộ xử lý đổi kích thước theo tỷ lệ ảnh và lưới patch. `vlm_max_pixels` giới hạn tổng số pixel, tăng gấp đôi ngân sách không đồng nghĩa tăng gấp đôi chiều dài mỗi cạnh. Chỉ thay đầu vào của Qwen nên không cần lập chỉ mục lại CLIP.
3. Từ hai logit yes và no, softmax cho điểm yes. Đây là điểm phù hợp chưa hiệu chuẩn. Giá trị 0,30 không có nghĩa là 30% khả năng đúng.
4. Với trọng số Qwen `w` nằm giữa 0 và 1, tính riêng cho từng nguồn điểm trong cùng danh sách ứng viên. Dùng `norm(x) = (x − min) / (max − min)`, sau đó `điểm cuối = (1 − w) × norm(CLIP) + w × norm(Qwen)`. Nếu một nguồn bằng điểm hết, phần đóng góp của nó bằng 0. Ở w bằng 0 hoặc 1, giữ điểm gốc của nguồn tương ứng. Khi bật crop, điểm trước Qwen đã gồm ảnh hưởng của crop.
5. `vlm_min_score` lọc từng ảnh bằng **điểm Qwen gốc**. Khi tất cả đều dưới ngưỡng, API trả rỗng. Chuẩn hóa dùng đủ ứng viên trước khi lọc. Giữ thứ tự CLIP nếu bằng điểm cuối, rồi lấy tối đa 5 ảnh. Điểm trộn chỉ so sánh trong cùng một lần tìm vì min và max tùy ứng viên.
6. Đối chiếu ID sau xếp hạng với nhãn thủ công. Recall@5 của mỗi câu bằng số đúng trong Top-5 chia tổng ảnh đúng. Precision@5 chia số đúng cho 5 kể cả khi trả thiếu. MRR@5 lấy nghịch đảo hạng ảnh đúng đầu tiên, bằng 0 nếu không có. Trung bình ba chỉ số trên 5 câu có ảnh đúng. Ảnh unknown không được cộng điểm, vẫn chiếm vị trí nếu lọt Top-5. Hai câu không có đáp án được kiểm tra trả rỗng riêng.

### 2. Xem thay đổi trên giao diện

Mở [Visual Search](http://127.0.0.1:8020/) và nhấn Ctrl+F5. Nếu máy chưa bật API, xem [hướng dẫn chạy local](visual-vlm-reranker.md). Chỉ mở một tiến trình với Qdrant local.

- Chọn Toàn ảnh, 5 kết quả, similarity 0,22. Tắt crop, lọc màu và bỏ trống camera/tag.
- Bật VLM và chọn tối đa 10 ảnh. Bắt đầu với 65.536 pixel, 100% Qwen, bỏ trống ngưỡng VLM. Sau đó thay từng thông số theo bảng bên trên.
- Dòng dưới ảnh có hạng trước và sau, điểm trước VLM và điểm Qwen. Giao diện tìm toàn kho, nên ảnh tải thêm có thể làm kết quả khác báo cáo giới hạn đúng 100 ID.

### 3. Tái lập bằng PowerShell

Ở thư mục `trustrag` chứa `.venv`, nếu đã có hai file điểm thì chạy duy nhất lệnh sau. Bước này chỉ đọc dữ liệu và tính lại thứ hạng.

```powershell
& .\.venv\Scripts\python.exe -X utf8 -m trustrag.visual_vlm_experiment
```

Để đo mới bằng trọng số thật, bật Visual API rồi chạy ở terminal thứ hai. Những lệnh này cập nhật các báo cáo cục bộ.

```powershell
$py = '.\.venv\Scripts\python.exe'
$common = @('-X','utf8','-m','trustrag.visual_eval','--dataset','data/visual/eval/queries-dev.jsonl',
            '--split','dev','--granularity','image','--score-threshold','0.22','--vlm-rerank','--vlm-candidates','10')
foreach ($pixels in 65536,131072) {
    & $py @common -k 10 --vlm-max-pixels $pixels --output "store/visual-reports/vlm-pool-$pixels.json" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Đo thất bại ở $pixels pixel" }
}
& $py -X utf8 -m trustrag.visual_vlm_experiment
```

Các file `vlm-pool-*.json` lưu Top-10 đầy đủ trước lọc. Đọc chỉ số **Top-5** từ [bảng kết quả](../store/visual-reports/vlm-experiments.json) và [báo cáo có ảnh](../store/visual-reports/vlm-experiments.html). Hai file điểm phải cùng mã băm Ground Truth, model, thứ tự và điểm CLIP đến 6 chữ số thập phân. Giữ HTML tại thư mục hiện tại để liên kết tới ảnh gốc hoạt động.

Để đo thêm cấu hình crop, dùng lại `$common` ở trên. Nếu đã có file điểm crop thì chỉ cần dòng cuối.

```powershell
& $py @common -k 10 --rerank --verify-shirt-color --vlm-max-pixels 131072 --output store/visual-reports/vlm-crop-pool-131072.json | Out-Null
& $py -X utf8 -m trustrag.visual_vlm_experiment --include-crop
```

Để kiểm tra trực tiếp cấu hình toàn ảnh được chọn, gọi API cho 7 câu với Top-5. Lần này API tự loại điểm thấp.

```powershell
& $py @common -k 5 --vlm-max-pixels 131072 --vlm-weight 1 --vlm-min-score 0.35 --output store/visual-reports/dev-vlm-selected.json
```

### 4. Đọc code theo trình tự

1. [schemas.py](../trustrag/visual/schemas.py) kiểm tra các giá trị nhập từ [UI](../trustrag/visual/ui/app.js).
2. [service.py](../trustrag/visual/service.py) lấy ứng viên và giữ lại hạng gốc trong `_rerank_vlm`.
3. [vlm.py](../trustrag/visual/vlm.py) xử lý ảnh và lấy logit trong `_score`.
4. [fusion.py](../trustrag/visual/fusion.py) chuẩn hóa, phối hợp điểm, lọc và sắp xếp trong `rank_vlm`.
5. [visual_eval.py](../trustrag/visual_eval.py) gọi API và lưu kết quả. [visual_vlm_experiment.py](../trustrag/visual_vlm_experiment.py) kiểm tra hai lượt đo, dùng lại `rank_vlm` và đối chiếu Ground Truth. [visual_compare.py](../trustrag/visual_compare.py) hiển thị ảnh và nhãn.
