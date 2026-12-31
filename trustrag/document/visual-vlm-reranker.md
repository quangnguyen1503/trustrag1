# VLM Reranker local cho TrustRAG

Xem tiếp [thí nghiệm tăng độ phân giải, kết hợp điểm và chọn ngưỡng Qwen](visual-vlm-experiments.md) để so sánh với các mốc bên dưới.

## Kết quả trên Ground Truth đã duyệt

**Giữ crop và lọc màu cho lần tìm nhanh.** Qwen khả dụng theo yêu cầu để xem lại thứ hạng. Thử nghiệm hiện tại chưa cho thấy lợi ích trung bình khi thêm Qwen vào cấu hình đó. [Mở báo cáo ảnh trước và sau](../store/visual-reports/dev-vlm-compare.html).

| Cấu hình | Recall@5 | Precision@5 | MRR@5 | Trả rỗng đúng | Thời gian trung bình/truy vấn | Cặp được Qwen chấm |
|---|---:|---:|---:|---:|---:|---:|
| [CLIP](../store/visual-reports/dev-vlm-clip.json) | 38,43% | 56% | 0,6667 | 0/2 | 28,05 ms | 0 |
| [CLIP + Qwen](../store/visual-reports/dev-vlm-vlm.json) | 35,41% | 48% | 0,7667 | 0/2 | 24,29 s | 68 |
| [CLIP + crop + màu](../store/visual-reports/dev-vlm-before.json) | 44,08% | 60% | 0,9000 | 2/2 | 73,95 ms | 0 |
| [CLIP + crop + màu + Qwen](../store/visual-reports/dev-vlm-after.json) | 43,28% | 56% | 0,9000 | 2/2 | 15,66 s | 42 |

Cả bốn lượt dùng 100 ảnh, cùng 7 truy vấn từ `queries-dev.jsonl`, ngưỡng cosine 0,22, Top-5 và tối đa 10 ảnh cho Qwen. Crop dùng trọng số 0,75. Điểm VLM tối thiểu để trống để đo riêng tác động sắp xếp. Mean Recall@5, Precision@5 và MRR@5 tính trên 5 truy vấn có ảnh đúng. Hai câu không có ảnh đúng được chấm riêng. Tập Development này quá nhỏ để kết luận cho các kho ảnh khác.

Khi bật lọc màu, cả hai câu không có ảnh đúng đều hết ứng viên trước Qwen. Vì vậy 2/2 trả rỗng đến từ bước lọc. Khi dùng Qwen trực tiếp sau CLIP, cả hai câu vẫn trả ảnh vì đang chỉ đổi thứ hạng. Thời gian trung bình trên 7 câu bao gồm 2 câu bỏ qua VLM. Chỉ tính 5 câu thực sự gọi Qwen sau crop và lọc màu thì trung bình là **21,91 giây**. Mỗi cấu hình chạy một lượt, lượt đầu có Qwen bao gồm nạp trọng số. Thời gian còn phụ thuộc tải CPU và cache.

| Truy vấn | Số ảnh đúng trước → sau Qwen trên Top-5 đã bật crop và màu | Hạng ảnh đúng đầu tiên |
|---|---:|---:|
| Áo đỏ | 5 → 4 | 1 → 1 |
| Võ phục trắng đang tập võ | 3 → 3 | 1 → 1 |
| Mũ bảo hiểm | 2 → 2 | 1 → 2 |
| Chạy bộ mặc áo thể thao | 3 → 3 | 1 → 1 |
| Áo đỏ và quần đen | 2 → 2 | 2 → 1 |

- Với áo đỏ và quần đen, ảnh `oi_2c209664cc9be9e6` lên hạng 1 với điểm Qwen 0,3618. Ảnh đứng đầu cũ chỉ đạt 0,2930. Ví dụ này cho thấy đặt ngưỡng VLM 0,5 theo thói quen có thể loại luôn kết quả đúng.
- Với áo đỏ, Qwen đẩy `oi_30f8977b8120e1cd` từ hạng 6 lên hạng 4. Nhãn người dùng là không liên quan. Cả bộ giảm từ 15 xuống 14 vị trí đúng trên 25 vị trí Top-5. Mức giảm Mean Recall@5 là (1/25)/5 = 0,80 điểm phần trăm.
- Điểm hạng đầu tăng ở một câu và giảm ở một câu, nên MRR trung bình giữ nguyên. Cần xem từng ảnh để phát hiện các thay đổi trái chiều. Các yếu tố như độ phân giải ảnh nhỏ và số ứng viên giới hạn có thể ảnh hưởng kết quả. Chưa có phép đo tách riêng tác động của từng yếu tố.

## Thử nhanh

Mở [Visual Retrieval](http://127.0.0.1:8020/) và nhấn Ctrl+F5. Thử câu **Người mặc áo đỏ và quần đen.** Chọn Toàn ảnh, Top-5, ngưỡng similarity 0,22, bật crop với trọng số 0,75 và kiểm tra màu áo. Tìm một lần, sau đó bật **VLM Reranker · Qwen local**, chọn 10 ảnh, để trống điểm VLM tối thiểu và tìm lại. Mỗi thẻ ảnh hiển thị hạng trước và sau, cùng hai loại điểm.

UI tìm trong toàn bộ ảnh người dùng đã index. Evaluator chỉ tìm trong 100 ảnh đã rà nhãn. Nếu có ảnh upload khác, hai danh sách có thể khác nhau.

## Luồng xử lý từng bước

1. [CLIP](../trustrag/visual/encoder.py) mã hóa câu tiếng Việt thành một vector 512 chiều. Qdrant dùng cosine chọn các ảnh đủ ngưỡng. Bạn có thể dùng VLM trực tiếp sau bước này.
2. Nếu bật thêm crop, [service](../trustrag/visual/service.py) lấy tối đa 50 ảnh, dùng các vùng người để điều chỉnh thứ hạng. Khi bật lọc màu, chỉ ảnh vượt bước kiểm tra màu mới đi tiếp. Chi tiết ở [hướng dẫn crop](visual-reranker.md).
3. Service giữ tối đa `vlm_candidates` ảnh khác nhau. Phiên bản này chấm ảnh gốc để thấy cả người và bối cảnh. Ảnh ngoài danh sách này không thể lên Top-5 nhờ Qwen.
4. [LocalVLM](../trustrag/visual/vlm.py) nạp **Qwen/Qwen3-VL-Reranker-2B** một lần trên CPU khi có ứng viên đầu tiên. Model chỉ mở tệp local. API xử lý từng ảnh dưới một lock riêng cho VLM để tránh nạp trùng trọng số khi có nhiều người gọi.
5. Bộ xử lý ảnh dùng Pillow, giới hạn diện tích đầu vào ở khoảng 32.768–65.536 pixel để giảm tải CPU. Số lượng token ảnh phụ thuộc kích thước sau khi đổi tỷ lệ. Mã tạo đủ vị trí token ảnh và đánh dấu chúng cho mô hình biết phần nào là ảnh.
6. Tokenizer dùng mẫu `additional_chat_templates/reranker.jinja` từ model. Câu tiếng Việt được giữ nguyên ngôn ngữ, kèm chỉ dẫn yêu cầu mọi thuộc tính cùng khớp trên một người. Model nhận câu và ảnh trong cùng một lần suy luận. Đây là khác biệt chính với so khớp hai vector CLIP đã mã hóa riêng.
7. Tại vị trí trả lời, model xuất các giá trị thô gọi là logit. Code chỉ giữ hai giá trị cho `yes` và `no`, lấy ID từ cấu hình model. Điểm xếp hạng là `exp(yes) / (exp(yes) + exp(no))`. Điểm 0,36 vẫn có thể đứng đầu khi các ảnh khác thấp hơn. Không diễn giải thành xác suất đúng 36%.
8. Xếp giảm dần theo điểm VLM. Nếu hai điểm bằng nhau, giữ thứ tự trước đó. Tham số tùy chọn `vlm_min_score` có thể loại ảnh điểm thấp. Để trống khi đo tác động riêng của việc đổi hạng. Khi bật VLM mà thiếu file ảnh hoặc trọng số, API báo 503 để người chạy biết phép đo không thành công.
9. [Evaluator](../trustrag/visual_eval.py) dùng toàn bộ ID đã được xem xét để giới hạn corpus trước khi tìm. Chỉ sau khi nhận kết quả mới đối chiếu với `relevant_asset_ids`. Nhãn không đi vào prompt hay trọng số.

## Các tham số API

Ví dụ gọi `POST /visual/search` để chấm lại sau crop và lọc màu.

```json
{
  "query": "Người mặc áo đỏ và quần đen.",
  "granularity": "image",
  "top_k": 5,
  "score_threshold": 0.22,
  "rerank": true,
  "rerank_weight": 0.75,
  "verify_shirt_color": true,
  "vlm_rerank": true,
  "vlm_candidates": 10,
  "vlm_min_score": null
}
```

- `score_threshold` lọc cosine trước VLM. `vlm_min_score` lọc điểm Qwen sau VLM. Không dùng chung ngưỡng cho hai loại điểm.
- `vlm_rerank` mặc định tắt. `vlm_candidates` từ Top-K đến 50, mặc định 10, càng lớn càng chậm. Cấp tìm kiếm phải là `image`.
- `vlm_scored` là số ảnh thật sự đã chấm. Nếu danh sách ứng viên rỗng, giá trị bằng 0 và API không gọi Qwen.
- Trong mỗi kết quả, `retrieval_rank` và `retrieval_score` là hạng và điểm trước Qwen. Khi bật VLM, `score` bằng `vlm_score`. `vlm_model` ghi tên model kèm revision.

## Cài đặt và tái lập

Máy hiện tại đã có đủ file. Khi chuyển sang máy mới, chuẩn bị môi trường Visual Retrieval và index ảnh như [hướng dẫn dữ liệu](../data/visual/README.md). Từ thư mục `trustrag`, chạy một lần để tải thêm model từ [kho Qwen](https://huggingface.co/Qwen/Qwen3-VL-Reranker-2B/tree/4bd860ac4f15ad1897a214615cccc700f8f71818).

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements-visual-vlm.txt
& $py -m trustrag.visual.vlm
```

Tệp safetensors khoảng 4,26 GB được lưu dưới `store/visual-vlm/qwen3-vl-reranker-2b`, nằm ngoài Git. Server chạy float32 trên CPU. Khi nạp cả CLIP và Qwen, tiến trình dùng khoảng 10,4 GB RAM trong lượt đo. Máy dùng Intel Core i3-13100, 32 GB RAM, Python 3.12, PyTorch 2.15.0 và Transformers 5.27.0.

Nếu server chưa chạy, dùng PowerShell sau khi CLIP và Qwen đều đã tải. Một tiến trình duy nhất mở Qdrant local.

```powershell
$env:TRUSTRAG_VISUAL_PERSON_COLLECTION = 'visual_persons_openimages100_instances_v2'
$env:HF_HUB_OFFLINE = '1'
$env:OMP_NUM_THREADS = '4'
& .\.venv\Scripts\python.exe -X utf8 -m uvicorn trustrag.visual_api:app --host 127.0.0.1 --port 8020 --workers 1
```

Mở PowerShell thứ hai trong cùng thư mục để chạy lại bốn cấu hình.

```powershell
$py = '.\.venv\Scripts\python.exe'
$common = @('-X','utf8','-m','trustrag.visual_eval','--dataset','data/visual/eval/queries-dev.jsonl',
            '--split','dev','--granularity','image','-k','5','--score-threshold','0.22')
& $py @common --output store/visual-reports/dev-vlm-clip.json
& $py @common --rerank --verify-shirt-color --output store/visual-reports/dev-vlm-before.json
& $py @common --rerank --verify-shirt-color --vlm-rerank --output store/visual-reports/dev-vlm-after.json
& $py @common --vlm-rerank --output store/visual-reports/dev-vlm-vlm.json
```

Sau khi có bốn tệp JSON, chạy `& .\.venv\Scripts\python.exe -X utf8 -m trustrag.visual_compare` để tạo lại báo cáo HTML ngay trong `store/visual-reports`. Báo cáo dùng đường dẫn tương đối tới ảnh trong `data/visual`, nên giữ file tại vị trí này.

Bộ kiểm thử nhanh dùng điểm giả để kiểm tra thứ tự, lọc, giới hạn và lỗi. Các báo cáo đo qua HTTP ở trên dùng trọng số thật.

```powershell
& .\.venv\Scripts\python.exe -m pytest -q tests/test_visual_retrieval.py
```
