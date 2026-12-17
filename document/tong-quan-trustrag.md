# TrustRAG — Tổng quan dự án học AI Engineering

TrustRAG là trợ lý hỏi đáp tiếng Việt trên một kho tài liệu Markdown. Dự án áp dụng **RAG (Retrieval-Augmented Generation)**: tìm các đoạn tài liệu liên quan đến câu hỏi, rồi dùng chúng để tạo câu trả lời có nguồn. Bạn có thể dùng dự án để luyện cả vòng đời của một tính năng AI: chuẩn bị dữ liệu, tìm kiếm bằng embedding, đánh giá lỗi và đưa hệ thống ra API.

Ví dụ, với câu “Nghỉ ốm cần nộp giấy tờ gì?”, bằng chứng trong tài liệu mẫu là “Nghỉ ốm từ 3 ngày liên tiếp trở lên phải nộp giấy xác nhận của cơ sở y tế.” Khi kiểm tra hệ thống, hãy xem nó có tìm đúng đoạn, giữ nguyên điều kiện **từ 3 ngày liên tiếp** và dẫn đúng nguồn hay không.

## Hệ thống hoạt động thế nào

**Lập chỉ mục.** Lệnh `build` đọc các file `.md` trong `data/docs/`, bỏ ký hiệu Markdown đầu dòng rồi chia nội dung thành các đoạn nhỏ (*chunk*). Mặc định CLI đặt mục tiêu 200 ký tự mỗi đoạn và giữ lại một câu từ đoạn trước để duy trì ngữ cảnh. Hệ thống thêm tên tài liệu vào văn bản trước khi tạo embedding, rồi lưu đoạn và vector vào `store/`.

**Truy xuất.** Câu hỏi được chuyển thành vector bằng cùng backend đã dùng khi lập chỉ mục. TrustRAG có hai backend. `tfidf` so khớp theo cụm ký tự và chạy được sau khi cài thư viện, không cần tải mô hình. `sbert` là mặc định và dùng mô hình đa ngữ `paraphrase-multilingual-MiniLM-L12-v2`, phù hợp để thử các câu cùng ý nhưng khác cách diễn đạt. Các vector được chuẩn hóa L2 nên hệ thống dùng tích vô hướng để tính độ tương đồng cosine, xếp hạng và lấy `k` đoạn đầu (`k=3` mặc định khi hỏi).

**Trả lời hoặc từ chối.** Nếu không có kết quả hoặc điểm của đoạn đứng đầu dưới `min_score`, hệ thống trả lời “Tôi không tìm thấy thông tin này trong tài liệu.” Khi chưa đặt `ANTHROPIC_API_KEY`, hệ thống trả nguyên đoạn đứng đầu kèm `[1]`. Khi bật LLM, prompt yêu cầu trả lời dựa trên các đoạn đã truy xuất và trích dẫn theo số. Kết quả có câu trả lời, ID và điểm của các đoạn được truy xuất, trạng thái cache và độ trễ.

**Dùng lại câu trả lời.** API kiểm tra semantic cache trước bước truy xuất. Nếu một câu trước đó đủ giống, thuộc cùng `namespace` và còn trong hạn, API dùng lại câu trả lời đã lưu. Cache mặc định dùng ngưỡng `0.90`, thời hạn một giờ và bộ nhớ của tiến trình. API hỗ trợ `POST /ask` và `GET /health`. Lệnh CLI `ask` thực hiện truy xuất trực tiếp.

## Đọc mã theo luồng

| Tệp trong `trustrag/trustrag/` | Vai trò |
| --- | --- |
| `chunking.py` | Làm sạch Markdown, tách câu, gom câu thành chunk có chồng lấn. |
| `embedding.py`, `index.py` | Tạo embedding, lưu và nạp chỉ mục, tìm đoạn gần câu hỏi bằng NumPy. |
| `rag.py`, `prompt.py`, `llm.py` | Điều phối hỏi đáp, quyết định từ chối, tạo prompt có nguồn và gọi Anthropic khi bật LLM. |
| `cache.py` | Tra câu hỏi tương tự theo namespace và kiểm tra thời hạn của mục cache. |
| `evaluate.py` | Đo chất lượng truy xuất, quét ngưỡng từ chối và ngưỡng cache. |
| `cli.py`, `api.py` | Chạy thí nghiệm từ dòng lệnh và phục vụ hỏi đáp qua HTTP. |

## Dữ liệu hiện có và cách đọc kết quả

| Dữ liệu | Nội dung |
| --- | --- |
| `data/docs/` | 4 tài liệu giả định về nghỉ phép, bảo mật, mua sắm và công tác phí. Chỉ mục có sẵn chứa 19 chunk. |
| `data/eval/golden.jsonl` | 42 câu hỏi. Tập `dev` có 19 câu có đáp án và 5 câu thiếu bằng chứng. Tập `test` có 13 câu có đáp án và 5 câu thiếu bằng chứng. |
| `data/eval/cache_pairs.jsonl` | 16 cặp câu hỏi, gồm 8 cặp cùng ý và 8 cặp khác ý. |

- **Truy xuất.** `recall@k` là tỷ lệ câu có đáp án mà ít nhất một đoạn trong top `k` chứa bằng chứng. Mã so khớp chuỗi `evidence` sau khi chuẩn hóa chữ hoa và khoảng trắng. MRR lấy trung bình nghịch đảo hạng của đoạn đúng đầu tiên, với điểm 0 nếu thiếu bằng chứng trong danh sách đã xét. CLI hiện xét top 5 khi tính MRR. Phiên bản hiện tại có thể chạy riêng từng tập qua `eval-retrieval --split dev` hoặc `--split test`.
- **Từ chối.** `eval-abstain` quét ngưỡng điểm của đoạn đứng đầu trên tập `dev`. `answered` là tỷ lệ câu có đáp án vượt ngưỡng. `abstained` là tỷ lệ câu không có đáp án bị từ chối. Muốn biết câu trả lời có đúng nội dung và dẫn đúng nguồn, cần chấm riêng đầu ra.
- **Semantic cache.** `eval-cache` quét ngưỡng tương đồng trên các cặp có nhãn. `FP` là dùng nhầm câu trả lời cũ, `FN` là bỏ lỡ cơ hội dùng lại câu trả lời. Mặc định, điểm chi phí là `9 × FP + 1 × FN`. Đây là thí nghiệm trên cặp câu hỏi. Muốn đo tỷ lệ cache hit, độ trễ hoặc số lần gọi LLM tiết kiệm được, cần chạy một chuỗi yêu cầu qua API.
- **Câu trả lời.** `eval-answers` xuất JSON gồm câu trả lời thực tế, đáp án tham chiếu, bằng chứng, thứ hạng và các đoạn đã truy xuất. Dùng báo cáo để chấm nội dung, điều kiện và nguồn. Mặc định chạy chế độ trích đoạn. Thêm `--use-llm` nếu muốn đánh giá đầu ra do LLM sinh.

Xem cách chạy và kết quả trên bộ mẫu hiện tại trong [README của dự án](../trustrag/README.md#12-chạy-bộ-đánh-giá-hiện-tại).

## Thử trên Windows

Từ thư mục `trustrag_starter`, chạy bằng một bản Python 3.10 trở lên đang hoạt động. Các lệnh đánh giá bên dưới dùng chỉ mục TF‑IDF có sẵn trong `store/`.

```powershell
Set-Location .\trustrag
python -m venv .venv-local
.\.venv-local\Scripts\python.exe -m pip install numpy scikit-learn pytest

.\.venv-local\Scripts\python.exe -m trustrag.cli --backend tfidf ask "Nghỉ ốm cần nộp giấy tờ gì?"
.\.venv-local\Scripts\python.exe -m trustrag.cli --backend tfidf eval-retrieval --split dev --show-misses
.\.venv-local\Scripts\python.exe -m trustrag.cli --backend tfidf eval-answers --split dev --output answers-dev.json
.\.venv-local\Scripts\python.exe -m trustrag.cli --backend tfidf eval-abstain
.\.venv-local\Scripts\python.exe -m trustrag.cli --backend tfidf eval-cache --c-fp 9 --c-fn 1
.\.venv-local\Scripts\python.exe -m pytest -q
```

Để thử lại từ đầu, chạy `python -m trustrag.cli --backend tfidf build` bằng Python của môi trường mới. Khi thử SBERT, cài thêm `sentence-transformers` rồi chạy `build` với `--backend sbert`. Lần đầu SBERT cần tải mô hình. Để giữ cả hai chỉ mục, chỉ định `--store store/tfidf` cho TF-IDF và `--store store/sbert` cho SBERT trước tên lệnh khi build, hỏi đáp hoặc đánh giá.

## Thứ tự luyện tập

1. **Theo dấu một câu hỏi.** Tìm đoạn gốc trong `data/docs/`, chạy `ask`, đối chiếu ID đoạn trong `store/chunks.json` và giải thích vì sao đoạn đó được xếp hạng cao.
2. **So sánh TF‑IDF với SBERT.** Giữ nguyên cách chia đoạn, đo trên `dev` và đọc các câu truy xuất sai. Tiếp đó thay từng biến, chẳng hạn kích thước chunk hay số câu chồng lấn, để biết chính thay đổi nào ảnh hưởng kết quả.
3. **Làm bộ đánh giá của bạn.** Chọn tài liệu công khai hoặc tự soạn, viết ít nhất 40 câu theo cách người dùng thật sẽ hỏi và thêm câu ngoài phạm vi tài liệu. Dùng `dev` để chọn cấu hình và giữ `test` cho lần đánh giá cuối.
4. **Kiểm tra câu trả lời và cache.** Thử một số câu cùng chủ đề nhưng thay điều kiện, chẳng hạn “dưới 20 triệu” và “từ 20 đến 100 triệu”. Chấm độ đúng, điều kiện đi kèm và nguồn trích dẫn. Ghi lại cấu hình bạn chọn, kết quả đo và ba lỗi còn gặp.

## Giới hạn của bản hiện tại

- Truy xuất dùng NumPy để tính điểm trên toàn bộ chỉ mục. Chỉ mục nhỏ giúp bạn theo dõi toàn bộ phép tính và dễ thử cấu hình.
- Prompt yêu cầu trích dẫn, nhưng mã chưa kiểm chứng câu trả lời của LLM với nội dung nguồn. Khi cache hit, API trả `sources: []` vì cache chỉ lưu câu trả lời.
- `namespace` chỉ tách các mục cache. API dùng chung một chỉ mục cho mọi yêu cầu và chưa có xác thực hay lọc tài liệu theo quyền.
- Spring Boot, Redis và Kafka là các hướng mở rộng được mô tả trong README.
