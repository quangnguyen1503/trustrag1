# TrustRAG Visual Retrieval · Xếp hạng theo vùng người và kiểm tra màu áo

Xem thêm [thí nghiệm dùng Qwen3-VL local sau bước xếp hạng này](visual-vlm-reranker.md).

## Kết quả nên đọc trước

Thử trên 100 ảnh, 5 truy vấn có ảnh đúng và 2 truy vấn không có ảnh phù hợp trong [bộ Development](../data/visual/eval/queries-dev.jsonl). Cùng Top-5 và ngưỡng cosine toàn ảnh `0.22`, cấu hình có lọc màu tìm được **15 ảnh đúng trên 25 vị trí**. Baseline tìm được 14. Một vị trí trong cả hai lượt mang nhãn `unknown`. Evaluator tính Precision@5 bằng số kết quả chắc chắn đúng chia cho 5, không đổi mẫu số khi gặp `unknown`.

| Cấu hình | Mean Recall@5 | Mean Precision@5 | MRR@5 | Trả rỗng đúng | Trung bình mỗi yêu cầu |
|---|---:|---:|---:|---:|---:|
| Toàn ảnh | 38,43% | 56% | 0,6667 | 0/2 | 18,28 ms |
| Crop-max, trọng số 1 | 43,28% | 56% | 0,6667 | 0/2 | 26,27 ms |
| Trọng số 0,75 | 43,28% | 56% | 0,7667 | 0/2 | 27,23 ms |
| Trọng số 0,75 và kiểm tra màu áo | **44,08%** | **60%** | **0,9000** | **2/2** | 34,28 ms |

Trọng số 0,75 cải thiện thứ hạng ảnh đúng đầu tiên so với crop-max. Phần lọc màu tăng thêm 0,80 điểm phần trăm Mean Recall@5 so với chỉ dùng trọng số 0,75. So với toàn ảnh, tổng mức tăng là 5,65 điểm phần trăm. Đây là số đo trên bộ dùng để lựa chọn cấu hình. Cần bộ truy vấn độc lập để đánh giá khả năng tổng quát hóa.

## Đọc kết quả theo truy vấn

Mỗi ô bên dưới ghi số ảnh đúng trong Top-5 chia cho tổng số ảnh đúng đã gán nhãn. Cột cuối ghi thứ hạng ảnh đúng đầu tiên trước và sau khi bật cả hai bước.

| Truy vấn | Toàn ảnh | Trọng số 0,75 | Thêm lọc màu | Hạng đầu tiên |
|---|---:|---:|---:|---:|
| Áo đỏ | 4/25 | 4/25 | 5/25 | 2 → 1 |
| Võ phục trắng, tập võ | 2/3 | 3/3 | 3/3 | 1 → 1 |
| Mũ bảo hiểm | 3/11 | 2/11 | 2/11 | 3 → 1 |
| Chạy bộ, áo thể thao | 3/5 | 3/5 | 3/5 | 1 → 1 |
| Áo đỏ và quần đen | 2/9 | 2/9 | 2/9 | 2 → 2 |

Ví dụ với áo đỏ, có 25 ảnh đúng trong kho. Top-5 đã đúng cả 5 nên Precision@5 đạt 100%, còn Recall@5 chỉ có thể đạt tối đa 5/25 = 20%. Mean Recall@5 là trung bình của 5 tỷ lệ trên. MRR@5 lấy trung bình nghịch đảo của hạng đúng đầu tiên, cho 0 khi không có ảnh đúng trong Top-5. Riêng mũ bảo hiểm, hạng đầu tốt hơn nhưng số ảnh đúng giảm.

## Luồng xử lý

1. [Evaluator](../trustrag/visual_eval.py) gửi câu tiếng Việt và phạm vi 100 `asset_id` đã xem. [Repository](../trustrag/visual/repository.py) lọc ngay tại Qdrant để ảnh tải lên ngoài corpus không chiếm chỗ. Danh sách ảnh đúng chỉ dùng để chấm sau khi API trả về.
2. [Service](../trustrag/visual/service.py) mã hóa câu bằng CLIP đa ngôn ngữ. Khi bật rerank, hệ thống lấy tối đa 50 ảnh vượt ngưỡng rồi lấy các vùng người đã lập chỉ mục thuộc những ảnh đó. Ảnh dưới ngưỡng không thể quay lại ở bước sau.
3. Nếu bật kiểm tra màu, [shirt_color.py](../trustrag/visual/shirt_color.py) tìm cụm màu đi cùng từ “áo”. Ví dụ “áo khoác xanh neon” được nhận ra, còn “võ phục trắng” và “mũ bảo hiểm” sẽ bỏ qua bước này. Quy tắc nhận một số cụm thông dụng với đỏ, cam, vàng, tím, xanh neon, xanh lá, xanh dương, đen, trắng. Câu phủ định, nhiều áo hoặc cách diễn đạt khác có thể không được hỗ trợ.
4. Với mỗi khung người, code kiểm tra 70% chiều ngang ở giữa và đoạn từ 20% đến 55% chiều cao, gần đúng vùng thân. Ảnh được giữ nếu ít nhất một vùng thân có từ 10% điểm ảnh thuộc dải màu HSV đã chọn. Chỉ vùng đạt yêu cầu mới được cộng điểm. Thiếu khung đủ lớn thì dùng kiểm tra yếu hơn, cần ít nhất 0,5% diện tích toàn ảnh có màu đó. UI ghi rõ nguồn kiểm tra. Các ngưỡng này là quy tắc thử nghiệm.
5. Hệ thống tính điểm xếp hạng theo công thức dưới đây và trả Top-K. Không có crop hoặc crop kém hơn toàn ảnh thì giữ nguyên điểm toàn ảnh.

```text
điểm cuối = cosine ảnh + trọng số × max(0, cosine crop tốt nhất − cosine ảnh)
```

Ví dụ thật với `oi_5b20a92677cfa018` ở truy vấn áo đỏ, điểm toàn ảnh là 0,24346 và điểm crop là 0,24512. Điểm cuối xấp xỉ 0,24471. Khi có trọng số, đây là điểm tổng hợp. Trọng số 0 giữ điểm gốc, trọng số 1 chọn điểm cao hơn. Bộ lọc màu vẫn có thể loại ảnh ở trọng số 0 nếu bạn bật nó.

## Kiểm tra giới hạn của bộ lọc

Khi bỏ ngưỡng cosine và chia corpus thành hai lượt 50 ảnh để xét hết 100 ảnh, bộ lọc giữ 17/25 ảnh đúng cho áo đỏ và 6/9 cho áo đỏ kèm quần đen. Danh sách bị loại nằm trong [báo cáo kiểm tra đủ 100 ảnh](../store/visual-reports/dev-v2-filter-audit.json). Ở ngưỡng 0,22, tập ứng viên ban đầu của hai câu trên chỉ chứa lần lượt 5 và 2 ảnh đúng, cả hai nhóm đều được giữ.

Ánh sáng, người ở xa, khung người bị cắt và màu nền có thể gây sai. Kiểm tra màu áo chưa xác nhận quần, mũ hay ba lô thuộc cùng người. Ba trong năm kết quả áo đỏ dùng màu toàn ảnh do thiếu khung người. Khi cần rà soát để tránh bỏ sót, hãy so thêm một lượt tắt lọc.

| Ngưỡng | Recall@5 sau cả hai bước | Precision@5 | Trả rỗng đúng |
|---:|---:|---:|---:|
| 0,18 | 44,08% | 60% | 1/2 |
| 0,20 | 44,08% | 60% | 1/2 |
| 0,22 | 44,08% | 60% | 2/2 |
| 0,24 | 31,38% | 36% | 2/2 |
| 0,26 | 18,67% | 16% | 2/2 |
| 0,28 | 4% | 4% | 2/2 |

Ở 0,20, câu “Người mặc áo tím và đeo ba lô vàng” vẫn trả 2 ảnh sai. Ở 0,28, cả baseline và bản có lọc trả rỗng đúng 2/2 nhưng Recall@5 chỉ còn 4%. Thời gian phụ thuộc cache ảnh và thời điểm chạy. Lượt lọc đầu tiên ở 0,18 trung bình 100,20 ms, các lượt sau dùng lại ảnh thu nhỏ trong RAM.

## Thử lại trên máy

Mở [Visual Retrieval](http://127.0.0.1:8020/) rồi nhấn Ctrl+F5. Nhập “Người mặc áo đỏ.”, chọn toàn ảnh, Top-5, ngưỡng 0,22. Tìm lần đầu với cả hai ô tắt. Bật reranker, đặt trọng số 0,75, tìm lại. Cuối cùng bật kiểm tra màu áo. UI có thể tìm cả ảnh ngoài 100 ảnh đã gán nhãn.

Nếu API chưa chạy, mở PowerShell từ thư mục `trustrag` và dùng collection crop đã lập chỉ mục. Chỉ một tiến trình có thể mở cùng thư mục Qdrant local.

```powershell
$env:TRUSTRAG_VISUAL_PERSON_COLLECTION = 'visual_persons_openimages100_instances_v2'
& .\.venv\Scripts\python.exe -X utf8 -m uvicorn trustrag.visual_api:app --host 127.0.0.1 --port 8020 --workers 1
```

Chạy các lệnh sau trong PowerShell thứ hai từ cùng thư mục. Để đo riêng ngưỡng 0,22, thay cặp tham số `--threshold-grid` và chuỗi theo sau bằng `--score-threshold 0.22`.

```powershell
$py = '.\.venv\Scripts\python.exe'
$common = @('-X','utf8','-m','trustrag.visual_eval','--dataset','data/visual/eval/queries-dev.jsonl',
            '--split','dev','--granularity','image','-k','5','--threshold-grid','0.18,0.20,0.22,0.24,0.26,0.28')
& $py @common --output store/visual-reports/dev-v2-baseline.json
& $py @common --rerank --rerank-weight 1 --output store/visual-reports/dev-v2-max.json
& $py @common --rerank --rerank-weight 0.75 --output store/visual-reports/dev-v2-weighted.json
& $py @common --rerank --rerank-weight 0.75 --verify-shirt-color --output store/visual-reports/dev-v2-color.json
```

Mở các báo cáo cục bộ [toàn ảnh](../store/visual-reports/dev-v2-baseline.json), [crop-max](../store/visual-reports/dev-v2-max.json), [trọng số 0,75](../store/visual-reports/dev-v2-weighted.json) và [lọc màu](../store/visual-reports/dev-v2-color.json). Chọn phần tử `threshold_sweep` có `score_threshold = 0.22`. Trong `per_query`, đối chiếu `top_results` với `relevant_ids_found`. Các trường `image_score`, `crop_score` và `color_source` cho biết điểm gốc và vùng ảnh được kiểm tra. Các báo cáo trong `store` chỉ lưu trên máy chạy đánh giá.
