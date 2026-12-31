# TrustRAG Visual Retrieval — Development Evaluation

**Bản cập nhật** — [Kết quả so sánh reranker có trọng số và bộ lọc màu áo](../trustrag/document/visual-reranker.md) dùng nhãn dev đã được rà soát và giới hạn corpus ngay tại Qdrant. Các số liệu bên dưới là phép đo trước khi bổ sung hai bước này.

## Phạm vi phép đo

- Dataset: `trustrag/data/visual/eval/queries-dev.jsonl`.
- 7 query × 100 ảnh được gán nhãn; 5 query có Relevant và 2 query no-relevant.
- Mỗi request lấy tối đa 50 candidate rồi evaluator chỉ chấm asset nằm trong `judged_asset_ids`, tránh ảnh upload ngoài manifest chen vào Top-5.
- `K=5`; threshold sweep: `0.18, 0.22, 0.24, 0.26, 0.27, 0.28, 0.29, 0.30, 0.31, 0.32, 0.34, 0.36`.
- API/model/corpus đang chạy tại local trong thời điểm đo. Báo cáo JSON đầy đủ được lưu dưới `trustrag/store/visual-reports/` (local, ignored by Git).

## Kết quả tại threshold 0.24

| Mode | Mean Recall@5 | Mean Precision@5 | MRR | No-relevant correct | Mean latency |
|---|---:|---:|---:|---:|---:|
| Toàn ảnh (`image`) | 0.314 | 0.360 | 0.600 | 0/2 | 15.9 ms |
| Crop thuần (`person`) | 0.186 | 0.240 | 0.350 | 0/2 | 17.0 ms |
| Hybrid (`hybrid`) | 0.350 | 0.440 | 0.700 | 0/2 | 16.9 ms |

Hybrid cao hơn baseline **3.6 điểm phần trăm Recall@5** ở threshold này, do giữ nguyên thứ tự baseline và dùng crop để lấp những chỗ còn thiếu. Crop thuần có Recall thấp hơn baseline khoảng 12.9 điểm phần trăm trên Development set này.

## Ngưỡng không giải quyết được trade-off

| Threshold | Image Recall@5 / no-relevant | Person Recall@5 / no-relevant | Hybrid Recall@5 / no-relevant |
|---:|---:|---:|---:|
| 0.24 | 0.314 / 0% | 0.186 / 0% | 0.350 / 0% |
| 0.27 | 0.080 / 50% | 0.133 / 0% | 0.213 / 0% |
| 0.28 | 0.040 / 100% | 0.067 / 0% | 0.107 / 0% |
| 0.31 | 0 / 100% | 0 / 100% | 0 / 100% |

Ở `0.24`, cả hai query no-relevant đều trả kết quả. Toàn ảnh từ chối được cả hai ở `0.28`, nhưng Recall@5 chỉ còn `0.04`; hybrid vẫn trả false positive cho một query. Tăng threshold tới `0.31` thì cả ba mode từ chối được hai query, đồng thời không còn tìm thấy ảnh Relevant nào. Vì vậy chưa có threshold phù hợp để chốt từ sweep này.

## Diễn giải

1. **Giữ toàn ảnh làm baseline.** Person-crop thuần kém hơn trên tập dev này; bbox Open Images không bao phủ mọi người và không bảo đảm vùng crop giúp query khớp hơn.
2. **Hybrid là hướng bổ sung hợp lý hơn crop thuần.** Nó không làm hạ hạng baseline và có tăng Recall nhỏ ở một số threshold khi baseline trả dưới K. Kết quả này mới là trên 5 positive queries.
3. **Không chốt threshold bằng score đơn lẻ.** Với hai no-relevant query này, tăng threshold đủ để từ chối false positive cũng làm mất gần hết positive retrieval. Cần xem false-positive cases và xác nhận nhãn trước khi chọn giải pháp.
4. **Các số liệu phụ thuộc độ đúng của nhãn.** Người dùng đã rà soát bộ Development. Cần bộ Evaluation độc lập để đánh giá sau khi chọn cấu hình.

## Việc tiếp theo

1. Bổ sung truy vấn kiểm tra độc lập có màu gần nhau và trường hợp thiếu khung người.
2. Xem danh sách false positives/false negatives trong `queries-dev-*-filtered.json` để tìm lỗi chính: query tiếng Việt, màu gần nhau, bbox thiếu hay crop sai.
3. Sau khi khóa nhãn dev, giữ baseline và hybrid để thử cải thiện model/detector; chỉ chốt thay đổi nếu Recall@5/no-relevant trade-off tốt hơn trên cùng dev set.
4. Tạo Evaluation Queries độc lập trước khi báo cáo chất lượng cuối; không dùng dev results như kết quả test tổng quát.
