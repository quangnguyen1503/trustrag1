# Buổi 9 — Đánh giá TrustRAG

Mục tiêu là tìm **bước đầu tiên làm sai** một câu trả lời. Hãy mở [bảng điểm](../trustrag/store/buoi9-eval.html) trong trình duyệt. Bấm vào một câu để đọc câu hỏi, câu trả lời, nhận xét và bằng chứng.

## 1. Bắt đầu bằng q26

Người dùng cần biết phải giữ những chứng từ nào sau chuyến bay. Đáp án mẫu yêu cầu thẻ lên máy bay và hóa đơn. Bản trích đoạn ở buổi 4 đưa ra thông tin về chỗ ở và thời hạn nộp hồ sơ.

1. Bằng chứng ở hạng 2 nên Recall@1 của riêng ca này bằng 0, Recall@3 bằng 1, reciprocal rank bằng 1/2.
2. Hệ thống trả lời một câu có đáp án nên được tính TP cho quyết định trả lời.
3. Phần trích có thể hoàn toàn chính xác về tiền phòng nhưng người dùng vẫn chưa biết phải giữ giấy tờ nào. Chấm relevant và correct đều false.
4. Hướng điều tra là thứ tự nguồn và cách chọn câu. Việc chỉ tăng K không sửa được nhánh luôn lấy đoạn đầu.

## 2. Chạy từ PowerShell trong thư mục trustrag

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 buoi_9_eval.py --nhanh --input store/buoi4-sau.json --xem q26 q21 --output store/dev-fast.json
& $py -X utf8 buoi_9_eval.py --xem q21 u07 --output store/compare.json
& $py -X utf8 buoi_9_view.py store/compare.json
Start-Process .\store\compare.html
```

Lệnh đầu bỏ qua NLI. Lệnh thứ hai chấm hai báo cáo 5 câu của buổi 6. Mỗi đoạn được NLI kiểm tra trên CPU nên có thể mất vài phút. Cờ `--xem` chỉ lọc phần chi tiết in trên terminal. Mẫu số luôn tính trên toàn bộ file đầu vào.

Để tái tạo bảng điểm đầy đủ từ bốn báo cáo trên máy, chạy hai lệnh sau.

```powershell
& $py -X utf8 buoi_9_eval.py --input store/buoi6-extract.json store/buoi6-local.json store/buoi4-sau.json store/buoi5-test.json
& $py -X utf8 buoi_9_view.py
```

Không trộn các tập. Hai báo cáo buổi 6 dùng cùng 5 câu và min_score 0.26. Báo cáo dev buổi 4 và test buổi 5 dùng min_score 0. Chúng không phải kết quả của Qwen trên 47 câu. Thời gian lấy từ lần hỏi gốc, không cộng thời gian chạy bộ chấm.

## 3. Đọc các cột

| Chỉ số | Cách tính và cách hiểu |
|---|---|
| recall@k | Tỷ lệ câu có đáp án mà chuỗi bằng chứng mẫu xuất hiện trong k đoạn đầu. So khớp sau khi chuẩn hóa chữ hoa và khoảng trắng. Một cách diễn đạt tương đương vẫn có thể bị bỏ sót. |
| MRR | Trung bình 1/hạng bằng chứng đầu tiên trên câu có đáp án. Nếu không tìm thấy trong danh sách đã lưu thì cộng 0. |
| answer_precision | TP/(TP+FP). Trong các lần trả lời, tỷ lệ câu có đáp án theo nhãn. |
| answer_recall | TP/(TP+FN). Trong các câu có đáp án, tỷ lệ hệ thống chịu trả lời. |
| answer_F1 | 2TP/(2TP+FP+FN). Tử và mẫu của F1 là các số hạng công thức, không phải số ca đạt trên số câu. |
| correct_refusal | TN/(TN+FP). Trong các câu thiếu thông tin, tỷ lệ được từ chối đúng. |
| review_coverage | Số câu trả lời có nhãn nội dung khớp chia số câu đã trả lời. |
| relevant | Tỷ lệ câu được chấm có thông tin sát trọng tâm. Ví dụ nêu đơn giá là có liên quan khi hỏi tổng tiền. |
| correct | Tỷ lệ câu được chấm trả lời đủ ý theo đáp án mẫu. Thiếu kết quả phép tính bị trừ. Chấp nhận trích nguyên điều khoản nếu nêu đủ điều kiện áp dụng và thông tin cần tìm. |
| end_to_end | (Số TP vừa đúng vừa liên quan + TN)/tổng ca. Chỉ xuất khi mọi câu đã trả lời có nhãn. Điểm này chưa yêu cầu trích dẫn đúng. |
| faithfulness_nli | Tỷ lệ câu khẳng định có ít nhất một đoạn trong ngữ cảnh được NLI đánh giá hỗ trợ. Không ghép nhiều đoạn để suy luận. |
| citation_coverage | Tỷ lệ câu khẳng định có ít nhất một số nguồn tồn tại ngay tại câu đó. |
| citation_precision_nli | Số cặp câu–nguồn được NLI xác nhận chia tổng cặp đã dẫn. Nguồn sai chỉ số không đạt. Không có nguồn nào thì N/A. |
| median_ms, p95_ms | Trung vị và phân vị 95% theo hạng làm tròn lên. Với 5 ca, P95 chính là ca chậm nhất. |

NLI dùng lại ngưỡng 0.8 từ buổi 3. Mỗi câu văn được xem như một kết luận. Trích dẫn cuối đoạn chỉ gắn với câu cuối, kể cả khi toàn đoạn được sao chép. Cảnh báo NLI cần được đọc lại cùng câu hỏi gốc, nhất là bài toán số học và điều kiện áp dụng. Số đo dùng câu trả lời cuối người dùng thấy, khác buổi 8 chấm văn bản raw.

## 4. Thử thay đổi pipeline

```powershell
& $py -X utf8 -m trustrag.cli --backend tfidf eval-answers --split dev --ids q21 q26 u07 -k 5 --rerank --match-amount --verify-meals --min-score 0.26 --output store/a9.json
& $py -X utf8 -m trustrag.cli --backend tfidf eval-answers --split dev --ids q21 q26 u07 -k 5 --rerank --match-amount --verify-meals --min-score 0.26 --local-llm --prompt-style grounded --output store/b9.json
& $py -X utf8 buoi_9_eval.py --input store/a9.json store/b9.json --xem q21 q26 u07 --output store/ab9.json
```

Hai lệnh sinh báo cáo cần có chỉ mục TF-IDF, reranker, NLI và Qwen đã cài ở các buổi trước. Chỉ thay đổi chế độ sinh. Đọc lại ba câu và ghi nhận xét trước khi xem điểm NLI.

## 5. Chấm câu mới

Tạo phiếu chấm từ chính các câu vừa chạy. Lệnh sau chỉ tạo file mới, nên hãy chọn tên khác nếu file đã tồn tại.

```powershell
& $py -X utf8 buoi_9_eval.py --input store/b9.json --tao-phieu store/my-grades.json
```

Đổi hai giá trị null ở relevant và correct thành true hoặc false rồi giải thích trong note. Giữ nguyên nội dung id, question, expected_answer và answer để liên kết đúng phiên bản. Không gán điểm cho câu đã từ chối. Có thể chấm độc lập rồi so sánh với [đánh giá mẫu của trợ lý](../trustrag/data/eval/buoi9-grades.json).

```powershell
& $py -X utf8 buoi_9_eval.py --input store/b9.json --grades store/my-grades.json --nhanh --output store/graded.json
```

Bộ chấm không gửi đáp án mẫu cho model. Nếu không có nhãn khớp, phần chấm nội dung sẽ thiếu mẫu và điểm đầu cuối được bỏ qua. Không xem N/A là 0. Khi đổi tài liệu hoặc tiêu chí đánh giá, cần duyệt lại bộ nhãn.
