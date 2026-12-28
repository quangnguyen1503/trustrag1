# Crop-aware reranker cho Visual Retrieval

## Mục tiêu

Baseline hiện tại mã hóa câu query và ảnh toàn khung riêng rẽ, sau đó Qdrant xếp ảnh theo cosine similarity. Cách này nhanh nhưng đôi khi một tín hiệu nổi bật trong ảnh (ví dụ nền đỏ) lấn át thuộc tính cần tìm ở người.

Reranker mới dùng hai bước:

1. **Candidate retrieval:** CLIP toàn ảnh lấy tối đa 50 ảnh ứng viên theo query và metadata filter.
2. **Reranking:** tìm các crop người đã index thuộc đúng 50 ảnh đó, rồi lấy cosine tốt nhất giữa query với crop người.
3. **Xếp hạng cuối:** với mỗi ảnh, lấy `max(score_toàn_ảnh, score_crop_tốt_nhất)`, sau đó sắp xếp lại và trả Top-K.

Đây là **late-interaction/crop-aware reranker** dùng các vector CLIP hiện có. Nó không phải cross-encoder hoặc VLM mới, không tải thêm trọng số. Chỉ tính lại cosine trên cùng vector ảnh sẽ không đổi thứ hạng; thứ hạng có thể đổi ở đây vì reranker so sánh query với một biểu diễn khác: crop người thay cho toàn bộ khung hình.

## Luồng kỹ thuật

```text
Query tiếng Việt
      │
      ▼
CLIP text encoder ──► query vector 512 chiều
      │
      ├── Qdrant ảnh toàn khung: lấy tối đa 50 candidate
      │
      └── Qdrant crop người: chỉ lấy crop thuộc candidate IDs
                            │
                            ▼
             điểm cuối ảnh = max(điểm ảnh, điểm crop cao nhất)
                            │
                            ▼
                    sắp hạng lại → Top-K
```

Threshold được áp dụng ở bước lấy candidate toàn ảnh. Vì vậy ảnh dưới threshold không vào được danh sách và reranker không thể khôi phục ảnh đó. Khi so sánh, phải dùng cùng query, K và threshold cho baseline lẫn rerank.

## Cách thử trên UI

1. Khởi động Visual API và mở giao diện như trước.
2. Chọn **Toàn ảnh (baseline)**.
3. Dùng query đã có trong `queries-dev.jsonl`, ví dụ `Người mặc áo đỏ.`.
4. Đặt Top-K là 5 và threshold giống nhau giữa hai lượt (có thể bắt đầu ở `0.18` theo phép đo candidate coverage trước đó).
5. Chạy một lượt khi bỏ chọn **Bật crop-aware reranker**.
6. Chạy lại query đó với checkbox được bật.
7. So sánh thứ hạng, asset ID và score. Trạng thái response sẽ ghi `CLIP cosine baseline` hoặc `CLIP crop-aware reranker`.

Threshold `0.18` chỉ là cấu hình thí nghiệm để giữ candidate rộng; chưa phải threshold đã được chốt cho sản phẩm. UI sẽ tự chuyển cấp tìm kiếm về toàn ảnh khi bật reranker, vì candidate source hiện là collection ảnh toàn khung.

## Đo bằng bộ Development

Chạy trong thư mục `trustrag` ở PowerShell, khi API đã chạy:

```powershell
$py = '.\.venv\Scripts\python.exe'

# Baseline: cùng candidate pool tối đa 50, chấm Top-5.
& $py -X utf8 -m trustrag.visual_eval `
  --dataset data/visual/eval/queries-dev.jsonl `
  --split dev --granularity image -k 5 --score-threshold 0.18 `
  --output store/visual-reports/queries-dev-image-k5-t018.json

# Rerank: cùng query, K và threshold để so sánh công bằng.
& $py -X utf8 -m trustrag.visual_eval `
  --dataset data/visual/eval/queries-dev.jsonl `
  --split dev --granularity image --rerank -k 5 --score-threshold 0.18 `
  --output store/visual-reports/queries-dev-rerank-k5-t018.json
```

Đọc các trường:

- `mean_recall_at_k`: tỷ lệ ảnh relevant được đưa vào Top-5, trung bình trên 5 query positive.
- `mrr`: mức độ ảnh relevant đầu tiên được đẩy lên gần đầu danh sách.
- `mean_precision_at_k`: tỷ lệ kết quả Top-5 thực sự relevant.
- `no_relevant_correct_rate`: tỷ lệ 2 query không có ảnh liên quan được trả danh sách rỗng.
- `per_query`: xem query nào tăng/giảm và asset ID nào đổi thứ hạng.
- `latency_mean_ms` và `latency_p95_ms`: chi phí thời gian thêm của rerank.

Không chỉ nhìn Recall@5: reranker có thể tăng recall nhưng làm no-relevant query trả nhiều kết quả sai hơn. Bộ này chỉ có 7 Development query nên dùng để phát triển, chưa dùng làm tuyên bố chất lượng cuối cùng.

## Giới hạn hiện tại

- Crop người chỉ tồn tại nếu pipeline indexing đã phát hiện và index người đó. Nếu detector bỏ sót, reranker không có crop để chấm.
- Ảnh ngoài Top-50 candidate không thể được đưa lên bởi reranker.
- Dùng `max` là baseline reranking dễ giải thích, chưa được học/tune trên tập dữ liệu lớn.
- Cosine của crop và ảnh toàn khung có thể có phân bố khác nhau. Cần kiểm tra per-query và no-relevant trước khi chọn threshold.
- Bước kế tiếp nếu crop-aware rerank giúp ích: đánh giá detector/crop coverage, rồi mới cân nhắc VLM hoặc multimodal cross-encoder để chấm trực tiếp cặp query–ảnh.

## Kết quả thử nghiệm trên Development set

Đã quét threshold `0.10, 0.14, 0.18, 0.20, 0.22, 0.24, 0.26, 0.28, 0.30` cho baseline và crop-aware reranker. Mỗi lượt dùng cùng 7 query, cùng Top-5 và cùng model/index.

| Cấu hình | Mean Recall@5 | Mean Precision@5 | MRR | No-relevant trả rỗng | Latency trung bình |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline, threshold 0.22 | 38.43% | 56% | 66.67% | 0/2 | 18.94 ms |
| Crop-aware rerank, threshold 0.22 | 43.28% | 56% | 66.67% | 0/2 | 23.29 ms |

Ở threshold 0.22, reranker tăng Recall@5 khoảng **4.85 điểm phần trăm**, giữ nguyên Precision@5, MRR và mức xử lý hai no-relevant query. Nó đưa query võ thuật áo trắng từ 2/3 ảnh liên quan lên 3/3, nhưng làm query mũ bảo hiểm giảm từ 3/11 xuống 2/11. Ba query còn lại giữ nguyên số ảnh relevant trong Top-5. Vì vậy đây là cải thiện nhỏ và không đồng đều, kèm khoảng 4.35 ms latency tăng thêm.

Quét threshold cũng cho thấy tăng threshold không giải quyết tốt việc từ chối: tại 0.28, hệ thống chỉ trả rỗng đúng 1/2 no-relevant query nhưng Recall@5 giảm còn 4%; tại 0.30, trả rỗng đúng cả 2 nhưng Recall@5 về 0%. Không nên chọn threshold cao làm giải pháp chính.

Report đầy đủ được lưu tại:

- `trustrag/store/visual-reports/queries-dev-image-threshold-grid.json`
- `trustrag/store/visual-reports/queries-dev-rerank-threshold-grid.json`

Kết luận tạm thời: rerank ở 0.22 là ứng viên tốt hơn baseline trên Development set này, nhưng chưa đủ cơ sở để bật mặc định. Cần thêm query về màu, phụ kiện và tổ hợp thuộc tính; sau đó kiểm tra riêng các lỗi crop bị detector bỏ sót. Muốn giảm kết quả sai cho query không có ảnh phù hợp, cần một bước kiểm tra relevance/abstain riêng thay vì chỉ nâng cosine threshold.
