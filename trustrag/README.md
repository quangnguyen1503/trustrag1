# TrustRAG: dự án khởi động trước chương trình AI

Một dự án nhỏ, chạy được ngay, để luyện đúng bốn thứ làm nên giá trị của một kỹ sư hệ thống AI:
**đánh giá và kiểm chứng, dữ liệu, kỹ thuật hệ thống, hiểu một lĩnh vực**.

> Làm dự án này **sau khi thi xong vòng đầu vào**. Trước đó hãy dành thời gian cho ôn thi.

## 1. Ý tưởng

Xây một **trợ lý hỏi đáp trên tài liệu nội bộ** (RAG), nhưng khác với bản demo thông thường ở chỗ **mọi quyết định đều đo được**:

| Phần | Câu hỏi dự án trả lời bằng số |
|---|---|
| Truy xuất | Đoạn tài liệu đúng có nằm trong top-k không? (recall@k, MRR) |
| Từ chối đúng lúc | Với câu không có trong tài liệu, hệ thống có chịu nói "không biết" không? |
| Semantic cache | Chọn ngưỡng nào để ít trả nhầm đáp án nhất mà vẫn tiết kiệm được? |
| Vận hành | Độ trễ mỗi câu, cache hit, nguồn trích dẫn |

Vì sao đây là dự án đúng để bắt đầu: nó đủ nhỏ để xong trong 5 ngày, đủ thật để kể được ở phỏng vấn, và
dùng lại những gì bạn đã học: NumPy (cosine, ma trận), pandas/ML (chia dev/test, metric, ngưỡng theo chi phí),
RAG và semantic cache.

## 2. Thế nào là xong (Definition of Done)

- [ ] Chạy được `build`, `ask`, `eval-retrieval`, `eval-abstain`, `eval-cache` với embedding **sbert** (không chỉ tfidf).
- [ ] Có kho tài liệu **thật** (tối thiểu vài chục tài liệu hoặc 100+ chunk) và bộ câu hỏi kiểm tra **tối thiểu 40 câu** (có cả câu không có đáp án), chia dev/test.
- [ ] Bảng thí nghiệm (mục 6) được điền bằng số thật của bạn.
- [ ] Một trang kết luận: cấu hình bạn chọn, vì sao, và 3 lỗi hệ thống còn mắc.
- [ ] (Mở rộng) Một cổng Spring Boot gọi được dịch vụ này.

## 3. Cấu trúc

```
trustrag/
├─ data/docs/            tài liệu mẫu giả định (thay bằng tài liệu của bạn)
├─ data/eval/golden.jsonl        câu hỏi kiểm tra (evidence = đoạn chữ phải có trong chunk)
├─ data/eval/cache_pairs.jsonl   cặp câu cùng ý / khác ý để chọn ngưỡng cache
├─ trustrag/
│  ├─ chunking.py   chia chunk theo câu, có overlap
│  ├─ embedding.py  sbert (hiểu nghĩa) hoặc tfidf (offline, chỉ khớp mặt chữ)
│  ├─ index.py      kho vector bằng NumPy
│  ├─ prompt.py     prompt ràng buộc "chỉ dùng tài liệu, không biết thì nói không biết"
│  ├─ llm.py        gọi LLM (tùy chọn)
│  ├─ cache.py      semantic cache (namespace + TTL)
│  ├─ rag.py        luồng cache -> truy xuất -> từ chối -> sinh -> lưu cache
│  ├─ evaluate.py   recall@k, MRR, quét ngưỡng từ chối, quét ngưỡng cache
│  ├─ cli.py        dòng lệnh
│  └─ api.py        dịch vụ HTTP (FastAPI), tùy chọn
└─ tests/           test đơn vị
```

## 4. Chạy nhanh

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Cách 1: thử nhanh, không cần tải mô hình (tfidf chỉ khớp mặt chữ)
python -m trustrag.cli --backend tfidf build
python -m trustrag.cli --backend tfidf ask "Nghỉ ốm cần nộp giấy tờ gì?"
python -m trustrag.cli --backend tfidf eval-retrieval --show-misses

# Cách 2: kết quả thật (hiểu nghĩa, hỗ trợ tiếng Việt). Lần đầu sẽ tải mô hình
python -m trustrag.cli build
python -m trustrag.cli eval-retrieval --show-misses
python -m trustrag.cli eval-abstain
python -m trustrag.cli eval-cache --c-fp 9 --c-fn 1

# Sinh câu trả lời bằng LLM (tùy chọn): pip install anthropic, rồi đặt ANTHROPIC_API_KEY
# Không có khóa: hệ thống trả về đoạn tài liệu khớp nhất kèm trích dẫn [1]

# Dịch vụ HTTP (tùy chọn): pip install fastapi uvicorn
uvicorn trustrag.api:app --port 8000
curl -X POST localhost:8000/ask -H "Content-Type: application/json" \
     -d '{"question": "Mật khẩu cần tối thiểu bao nhiêu ký tự?", "namespace": "user1"}'

python -m pytest -q
```

## 5. Kế hoạch 5 ngày

**Ngày 1: hiểu luồng**
- [ ] Chạy cách 1, đọc từng module theo thứ tự `chunking → embedding → index → rag`.
- [ ] Tự viết lại `chunk_text` từ đầu (không nhìn), so với bản có sẵn.
- [ ] Giải thích bằng lời: vì sao vector đã chuẩn hóa thì tích vô hướng bằng cosine?

**Ngày 2: embedding thật và đo lường**
- [ ] Chuyển sang sbert, build lại, chạy `eval-retrieval --show-misses`.
- [ ] So sánh tfidf và sbert trên các câu diễn đạt khác chữ (paraphrase). Ghi lại câu nào tfidf trượt.
- [ ] Làm các thí nghiệm chunk ở mục 6.

**Ngày 3: dữ liệu thật**
- [ ] Thay tài liệu mẫu bằng tài liệu thật (xem mục 8).
- [ ] Viết ít nhất 40 câu hỏi kiểm tra, chia dev/test, kèm 10 câu **không có đáp án**.
- [ ] Chạy lại toàn bộ thí nghiệm. Số trên dữ liệu mẫu **không** đại diện cho dữ liệu của bạn.

**Ngày 4: câu trả lời và từ chối**
- [ ] (Nếu có khóa API) Bật LLM, chấm tay 20 câu theo 3 tiêu chí: đúng, có trích dẫn đúng nguồn, không bịa thêm.
- [ ] Chạy `eval-abstain`, chọn `min_score` trên tập dev. Ghi đánh đổi giữa trả lời được và từ chối đúng.

**Ngày 5: semantic cache và báo cáo**
- [ ] Mở rộng `cache_pairs.jsonl` lên ít nhất 40 cặp, **nhiều cặp khó** (cùng khung câu, khác con số).
- [ ] Chạy `eval-cache` với ba bộ chi phí (ví dụ 9:1, 3:1, 1:1) và so ngưỡng được chọn.
- [ ] Viết báo cáo một trang theo mục 2.

## 6. Bảng thí nghiệm cần điền

Chỉnh bằng tập **dev**, rồi báo cáo tập **test** một lần cho cấu hình cuối.

| Thí nghiệm | Giá trị thử | recall@3 (dev) | MRR (dev) | Nhận xét |
|---|---|---|---|---|
| Kích thước chunk (`--max-chars`) | 120 / 200 / 350 | | | |
| Overlap (`--overlap`) | 0 / 1 / 2 | | | |
| Embedding | tfidf / sbert | | | |
| k | 1 / 3 / 5 | | | |
| (mở rộng) Hybrid: thêm BM25 | không / có | | | |

## 7. Kỷ luật đánh giá (đây là phần phân biệt người làm demo và người làm hệ thống)

- Chỉnh tham số bằng **dev**, báo cáo bằng **test**. Nếu bạn nhìn kết quả test rồi mới chỉnh tiếp thì test đã thành dev, và số liệu bị lạc quan (giống rò rỉ khi dùng test để chọn mô hình).
- Mỗi lần có thay đổi, ghi lại **trước và sau** bằng số.
- Đọc từng câu sai (`--show-misses`) thay vì chỉ nhìn điểm trung bình. Hỏi: lỗi ở bước tìm hay bước sinh?
- Đừng viết câu hỏi kiểm tra bằng cách sao chép nguyên văn từ tài liệu. Hãy diễn đạt như người dùng thật.

## 8. Thay bằng tài liệu thật

- Bỏ file `.md` vào `data/docs/`, build lại. Mỗi tài liệu một file; tên file nên là chủ đề.
- **Không dùng dữ liệu công ty hoặc dữ liệu cá nhân** khi chưa được phép. Nên dùng tài liệu công khai, hoặc tài liệu bạn tự soạn.
- Gợi ý lĩnh vực để học sâu: văn bản quy phạm, quy trình hành chính hoặc tài chính công đã công khai, tài liệu của chính chương trình học. Chọn một lĩnh vực và gắn bó.
- Với `golden.jsonl`: `evidence` là một đoạn chữ phải xuất hiện nguyên văn trong chunk. Câu không có đáp án đặt `"answerable": false`.

## 9. Mở rộng cho dev Java: biến nó thành hệ thống

```
Client -> Spring Boot gateway -> (Redis: cache + rate limit) -> Python TrustRAG (/ask)
                         |
                         +--> Kafka topic "qa-events" (câu hỏi, nguồn, độ trễ, cache hit)
                                   -> consumer ghi log phục vụ đánh giá và phân tích lỗi
```

- [ ] Gateway Spring Boot nhận `/api/ask`, gọi dịch vụ Python, có timeout, retry và circuit breaker.
- [ ] Phân quyền: gateway truyền `namespace` (người dùng/phòng ban) để cache và truy xuất không lộ tài liệu chéo quyền.
- [ ] Redis thay cho cache trong bộ nhớ (hoặc dùng tìm kiếm vector của Redis).
- [ ] Kafka ghi lại mọi lượt hỏi để sau này dựng bộ câu hỏi kiểm tra từ câu hỏi thật.

Đây là chỗ bạn mạnh hơn nhiều bạn cùng trang lứa: ghép AI vào hệ thống chạy thật.

## 10. Giới hạn cần biết

- `tfidf` chỉ khớp mặt chữ, không hiểu nghĩa. Nó có mặt để chạy offline và kiểm thử. Kết quả thật phải đo bằng sbert.
- Kho vector bằng NumPy chỉ phù hợp vài nghìn chunk. Lớn hơn: dùng vector database.
- Tài liệu mẫu rất nhỏ (19 chunk) nên mọi điểm số trên đó **không phải benchmark**.
- Cosine không phải xác suất đã hiệu chỉnh, nên ngưỡng cache chọn bằng quét thực nghiệm chứ không suy ra từ công thức `c_FP / (c_FP + c_FN)`. Công thức chỉ cho trực giác về hướng nên dịch ngưỡng.
- Phần gọi LLM (`llm.py`) chưa được kiểm thử trong gói này. Kiểm tra tên mô hình và cách gọi theo tài liệu hiện hành của nhà cung cấp.

## 11. Cách kể dự án (điền số của bạn vào chỗ trống)

- Xây trợ lý hỏi đáp RAG trên ___ tài liệu, đo bằng ___ câu hỏi chia dev/test; đạt recall@3 = ___ và MRR = ___ trên tập test.
- Phát hiện lỗi truy xuất ở nhóm câu diễn đạt khác chữ, cải thiện từ ___ lên ___ bằng ___ (chunk/embedding/hybrid).
- Thêm cơ chế từ chối khi điểm truy xuất thấp: từ chối đúng ___% câu không có đáp án, giữ ___% câu có đáp án.
- Semantic cache có chọn ngưỡng theo chi phí lỗi (FP đắt hơn FN), giảm ___% lượt gọi LLM với ___ lần trả nhầm trên bộ kiểm tra.
- (Mở rộng) Tích hợp Spring Boot + Redis + Kafka, phân quyền theo namespace.

## 12. Chạy bộ đánh giá hiện tại

Bộ `golden.jsonl` có 47 câu, gồm 29 câu `dev` (6 câu thiếu bằng chứng) và 18 câu `test` (5 câu thiếu bằng chứng). Các câu có đáp án chứa `expected_answer` để chấm tay và `evidence` để kiểm tra truy xuất.

```powershell
python -m trustrag.cli --backend tfidf --store store/tfidf build
python -m trustrag.cli --backend sbert --store store/sbert build
python -m trustrag.cli --backend tfidf --store store/tfidf eval-retrieval --split dev --show-misses
python -m trustrag.cli --backend sbert --store store/sbert eval-retrieval --split dev --show-misses
python -m trustrag.cli --backend tfidf --store store/tfidf eval-answers --split dev --output answers-dev.json
```

- `--store` cho phép giữ hai chỉ mục để thử trên cùng dữ liệu. Đặt tùy chọn này trước tên lệnh. Khi đã chốt cấu hình trên `dev`, chạy lại với `--split test`.
- Trong báo cáo câu trả lời, `evidence_rank` là hạng của đoạn đầu tiên chứa bằng chứng trong `retrieved_chunks`. Giá trị `null` ở câu có đáp án cho biết bằng chứng nằm ngoài các đoạn đã lấy. Điểm và nội dung các đoạn vẫn xuất hiện trong báo cáo khi hệ thống từ chối.
- Đối chiếu `answer` với `expected_answer` để chấm nội dung. Với trích dẫn `[n]`, xem đoạn thứ `n` trong `retrieved_chunks` để kiểm chứng. Các số đếm trong `summary` đo bằng chứng và hành vi từ chối. Một câu được trả lời vẫn cần chấm về độ đúng, điều kiện và nguồn.
- `eval-answers` mặc định trích đoạn đầu tiên. Thêm `--use-llm` khi đã cài `anthropic` và đặt `ANTHROPIC_API_KEY` để đánh giá câu trả lời sinh ra. Có thể thêm `-k` và `--min-score` để ghi lại cấu hình dùng cho thí nghiệm.

### Kết quả trên dữ liệu mẫu

Bảng dưới ghi kết quả trên bộ mẫu 42 câu trước khi bổ sung năm ca đánh giá mua sắm.

| Backend | Tập | Số câu có đáp án | Recall@1 | Recall@3 | MRR@5 |
| --- | --- | ---: | ---: | ---: | ---: |
| TF-IDF | `dev` | 19 | 0.84 | 0.95 | 0.90 |
| TF-IDF | `test` | 13 | 1.00 | 1.00 | 1.00 |
| SBERT | `dev` | 19 | 0.95 | 1.00 | 0.97 |
| SBERT | `test` | 13 | 0.77 | 0.92 | 0.84 |

Hai backend dùng cùng 19 chunk, với cấu hình lập chỉ mục mặc định. SBERT tìm đúng đoạn ở hạng 1 cho `q15`, `q25` và `q26` trên `dev`. `q17`, hỏi hạng vé máy bay, là câu `dev` duy nhất SBERT xếp bằng chứng ngoài hạng 1. Trong tập `test` nhỏ, TF-IDF tìm đúng đoạn ở hạng 1 cho cả 13 câu.

Ở cấu hình mặc định `k=3` cho hỏi đáp, ba trường hợp TF-IDF sau minh họa sự khác nhau giữa thứ hạng bằng chứng và đoạn trích trả về.

| Câu hỏi | Hạng bằng chứng trong phép đo truy xuất | Đoạn hạng 1 được trả |
| --- | ---: | --- |
| `q15` Số ngày phép năm của người mới | 5 | Đoạn về nghỉ khi người thân mất và hạn bảo lưu phép. |
| `q25` Ai duyệt khoản mua 120 triệu | 3 | Quy định cho khoản dưới 20 triệu. |
| `q26` Giữ chứng từ nào sau chuyến bay | 2 | Đoạn về chỗ ở và thời hạn nộp hồ sơ công tác phí. |

Trên `dev`, TF-IDF ở `min_score=0` trả lời cả 19 câu có đáp án và từ chối 0/5 câu thiếu bằng chứng. Với `min_score=0.334`, hệ thống trả lời 18/19 câu có đáp án và từ chối 2/5 câu thiếu bằng chứng. Đây là một điểm thử để thấy sự đánh đổi khi nâng ngưỡng.

## 13. Trợ lý đổi trả đơn hàng với SQLite

Mô-đun thực hành dựa trên retail của τ-bench. Luồng CLI gồm tra đơn theo email mẫu, xem trước yêu cầu, xác nhận rõ ràng và kiểm tra trạng thái cuối. Dùng lệnh `retail policy` để hỏi đáp về chính sách đã được lập chỉ mục riêng.

Trên Windows, chạy trong thư mục `trustrag` sau khi tạo `.venv` và cài thư viện theo mục 4. Gọi Python qua đường dẫn của môi trường ảo để chạy được ngay trong một terminal PowerShell mới. `-X utf8` giúp Python ghi kết quả có dấu tiếng Việt khi chuyển qua pipe.

```powershell
$trustragPython = '.\.venv\Scripts\python.exe'
$db = "store/retail-lab-$([guid]::NewGuid().ToString('N')).sqlite3"
& $trustragPython -X utf8 -m trustrag.cli retail --db $db init
& $trustragPython -X utf8 -m trustrag.cli retail --db $db order --email an@example.test '#1042'
$draft = & $trustragPython -X utf8 -m trustrag.cli retail --db $db preview --email an@example.test '#1042' --action return --item TEE-S --payment CARD-AN | ConvertFrom-Json
$draft | ConvertTo-Json -Depth 8
& $trustragPython -X utf8 -m trustrag.cli retail --db $db confirm --email an@example.test $draft.request_id --yes
& $trustragPython -X utf8 -m trustrag.cli --backend tfidf retail policy 'Phương thức thanh toán gốc nhận tiền hoàn khi trả hàng?'
```

Mỗi `--item` đại diện cho một đơn vị. Khi đổi hàng, dùng `--action exchange --item 'TEE-S=TEE-M'`. Các mã tiền tính theo cent USD. Yêu cầu xác nhận cập nhật trạng thái mô phỏng trong SQLite. Xem cách tính tiền, bảng tình huống và thứ tự đọc mã trong [bài thực hành đổi trả](../document/thuc-hanh-doi-tra-trustrag.md).

## 14. Xếp hạng lại top 5 và đo Recall@1

`eval-rerank` lấy tối đa 5 đoạn bằng backend đã chọn rồi chấm lại **cùng 5 đoạn**. Cross-encoder nhận từng cặp *(câu hỏi, nội dung chunk)* và cho điểm dùng để sắp xếp. Recall@1 là tỷ lệ câu có đáp án mà đoạn hạng 1 chứa bằng chứng. Lệnh chạy trên CPU bằng thư viện `sentence-transformers` có sẵn trong `requirements.txt`. Lần đầu cần tải khoảng 471 MB trọng số cùng các tệp của bộ tách token. [Mô hình reranker đa ngữ](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/tree/main)

Chạy trong thư mục `trustrag` với chỉ mục TF-IDF hiện có ở `store/`. Nếu đã lưu chỉ mục TF-IDF riêng, thêm `--store store/tfidf` trước tên lệnh.

```powershell
$trustragPython = '.\.venv\Scripts\python.exe'
& $trustragPython -X utf8 -m trustrag.cli --backend tfidf eval-rerank --split dev --show q15 q25
& $trustragPython -X utf8 -m trustrag.cli --backend tfidf eval-answers --split dev --rerank -k 3 --output answers-rerank.json

$report = Get-Content -Raw -Encoding utf8 .\answers-rerank.json | ConvertFrom-Json
$report.cases | Where-Object { $_.id -in 'q15','q25' } |
    Format-List id, question, evidence_rank, answer, expected_answer
```

- `eval-rerank --show q15 q25` in thứ tự các mã chunk và hạng bằng chứng trước/sau. Điểm Recall@1 vẫn tính trên toàn bộ câu có đáp án của tập đã chọn.
- `eval-answers --rerank -k 3` xếp lại top 5, giữ 3 đoạn và trích đoạn hạng 1. Có thể thêm `--rerank` cho lệnh `ask` khi muốn thử một câu cụ thể. Với `--rerank`, `-k` nhận giá trị từ 1 đến 5.
- `score` trong báo cáo hỏi đáp là cosine gốc. `--min-score` kiểm tra cosine cao nhất của lượt tìm đầu tiên. Thứ tự các đoạn khi đủ ngưỡng phản ánh kết quả xếp lại.

Trong lần đo trên bộ mẫu 42 câu, chỉ mục TF-IDF có 19 câu `dev` có đáp án. Recall@1 tăng từ **16/19 (84,21%)** lên **17/19 (89,47%)**.

| Câu | Hạng bằng chứng trước | Hạng bằng chứng sau |
| --- | ---: | ---: |
| `q15` — Số ngày phép năm của người mới | 5 | 1 |
| `q25` — Ai duyệt khoản mua 120 triệu? | 3 | 2 |

Với `q25`, đoạn đúng đã ở vị trí 2 sau khi xếp lại. Chế độ trích đoạn vẫn lấy hạng 1, nên cần đọc `answer` cùng `evidence_rank` để xem câu trả lời thực sự có đúng không.

### Kiểm tra khoảng tiền mua sắm sau khi xếp hạng

`--match-amount` bật thêm bước đối chiếu khoảng tiền. Sau CrossEncoder, chương trình đọc số tiền cụ thể từ câu hỏi, rồi so với từng quy định mua sắm trong top 5. Điều khoản phải khớp cả khoảng tiền lẫn thông tin người dùng hỏi, như bên phê duyệt hoặc số báo giá. Các đoạn khớp được ưu tiên theo thứ tự CrossEncoder. Xem [purchase_rules.py](trustrag/purchase_rules.py).

```powershell
$trustragPython = '.\.venv\Scripts\python.exe'
& $trustragPython -X utf8 -m trustrag.cli --backend tfidf eval-rerank --split dev --show q23 q24 q25
& $trustragPython -X utf8 -m trustrag.cli --backend tfidf eval-rerank --split dev --match-amount --show q23 q24 q25
& $trustragPython -X utf8 -m trustrag.cli --backend tfidf ask 'Đơn mua thiết bị 120 triệu phải trình cho bên nào?' --rerank --match-amount -k 1
```

Trong lần đo trên bộ mẫu 42 câu, `--match-amount` đạt Recall@1 **18/19 (94,74%)**, so với **17/19 (89,47%)** của CrossEncoder. Hạng bằng chứng `q25` lên 1. Hai mốc đúng 20 triệu và đúng 100 triệu vẫn thuộc khoảng từ 20 đến 100 triệu. Cơ chế này xử lý mẫu câu có một số tiền cụ thể tính theo triệu trong quy trình mua sắm mẫu và chỉ xếp lại các đoạn đã truy xuất.
