# Tổng kết 19 buổi học và phát triển TrustRAG

## Mục đích

Tài liệu ghi lại hành trình học và các thay đổi của TrustRAG qua 19 buổi. Dự án bắt đầu là ứng dụng RAG hỏi đáp trên tài liệu, rồi mở rộng thành trợ lý đổi trả hàng chạy local, kết hợp truy xuất, LLM, memory, tools, Agent, workflow, API, giao diện chat và theo dõi vận hành.

Mục tiêu chính là học qua mã nguồn và kiểm thử. Các kết quả đo được trên dữ liệu mẫu chỉ mô tả bộ dữ liệu đó, chưa đại diện cho dữ liệu của một hệ thống thật.

## Lộ trình

| Giai đoạn | Buổi | Chủ đề |
|---|---:|---|
| Nền tảng RAG | 1–5 | Chunk, vector, cosine, retrieval, rerank, từ chối và metrics |
| LLM và kiểm chứng | 6–10 | Qwen local, prompt, citation/NLI, RAG evaluation, memory |
| Tools và Agent | 11–16 | Tool calling, Retail Agent, ReAct, LangGraph, Agent evaluation, MCP |
| Ứng dụng | 17–18 | FastAPI, giao diện chat, tiến độ SSE |
| Vận hành | 19 | Logging, trace, latency, metrics |

## Từng buổi

### Buổi 1 — Khám phá TrustRAG và luồng RAG

Đọc cấu trúc dự án, lần theo quy trình từ tài liệu đến câu trả lời. Tài liệu được chia thành chunk, chuyển thành vector, hệ thống truy xuất các chunk gần câu hỏi rồi trả bằng chứng hoặc sinh câu trả lời. Khi kết quả sai, cần xác định khâu nào gây lỗi thay vì chỉ nhìn câu trả lời cuối.

Các tệp khởi đầu gồm chunking.py, embedding.py, index.py, rag.py và cli.py.

### Buổi 2 — Vector hóa và cosine similarity

Tìm hiểu cách embedding biểu diễn văn bản thành vector. Câu hỏi và chunk dùng cùng backend embedding. Vector được chuẩn hóa, sau đó tích vô hướng dùng để tính cosine và xếp hạng kết quả.

So sánh TF-IDF, vốn nhạy với cách dùng từ, với SBERT, vốn có thể nhận ra cách diễn đạt tương tự về nghĩa. Thực hành với top-k để xem các đoạn truy xuất được. Tăng k giúp mở rộng tập ứng viên nhưng không tự đảm bảo đoạn đúng nằm đầu.

### Buổi 3 — Bằng chứng và từ chối

Phân biệt đoạn cùng chủ đề với đoạn có đủ căn cứ để trả lời điều kiện cụ thể. Với câu hỏi về tạm ứng khi tài liệu không có quy định, hệ thống cần từ chối thay vì suy luận quá mức.

Đọc evidence_verifier.py và thử các câu hỏi thiếu căn cứ. Bài học cốt lõi là từ khóa giống nhau không chứng minh được mệnh đề.

### Buổi 4 — Reranker và điều kiện số tiền

Reranker chấm lại các cặp câu hỏi–chunk trong tập ứng viên rồi sắp xếp chúng. Với q25 về khoản mua 120 triệu, Cross-Encoder đưa đoạn đúng lên hạng 2. Bước match-amount được thêm để kiểm tra số tiền và ngưỡng trong điều khoản, giúp đoạn áp dụng cho mức trên 100 triệu lên đầu.

Đây là luật bổ sung phù hợp với ví dụ mua sắm của dự án. Nó chưa phải bộ phân tích tổng quát cho mọi loại số liệu/tài liệu.

### Buổi 5 — Precision, Recall, F1 và threshold

Precision cho biết tỷ lệ câu đúng trong các câu hệ thống quyết định trả lời. Recall cho biết tỷ lệ câu có bằng chứng mà hệ thống tìm/trả lời được. F1 kết hợp precision và recall. Threshold là ngưỡng để quyết định có đủ độ tin cậy để tiếp tục hay nên từ chối.

Thực hành chọn threshold trên dev, xem cả lỗi trả lời sai và từ chối nhầm, rồi giữ test để đánh giá cấu hình cuối.

### Buổi 6 — Qwen chạy local

Tích hợp Qwen qua llama.cpp dùng model GGUF, không cần API trả phí. LLM nhận câu hỏi và các chunk đã truy xuất để tổng hợp câu trả lời có trích dẫn. Trọng số model lưu riêng trong store và không được đưa lên Git.

Đọc local_llm.py, prompt.py và rag.py. Qwen vẫn sử dụng bằng chứng do retrieval cung cấp, nó không thay thế quá trình vector hóa và tìm kiếm.

### Buổi 7 — So sánh prompt

So sánh prompt cơ bản với prompt grounded trên cùng câu hỏi và cùng bằng chứng. Thử nghiệm cố định đầu vào để dễ xác định thay đổi do prompt. Kiểm tra câu trả lời có giữ điều kiện, tính toán và trích dẫn không.

Prompt tốt có thể hướng dẫn model nhưng không thể bù cho bằng chứng thiếu hoặc sai.

### Buổi 8 — Hallucination, citation và NLI

Bổ sung kiểm tra câu trả lời với nguồn bằng Natural Language Inference. Các nhãn thường gặp là entailment, neutral và contradiction. Thực hành câu trả lời thiếu trích dẫn, trích sai nguồn, hoặc nói điều mà nguồn không hỗ trợ.

Đọc citation_audit.py, evidence_verifier.py và buoi_8_citations.py. NLI là mô hình xác suất nên có thể nhầm, cần thử ngưỡng và kiểm tra ví dụ thực tế.

### Buổi 9 — RAG Evaluation

Xây bộ đánh giá có dữ liệu chuẩn, phân chia dev/test và báo cáo. Đánh giá retrieval, thứ hạng bằng chứng, câu trả lời và khả năng từ chối. Dùng buoi_9_eval.py, buoi_9_view.py và các lệnh eval trong CLI.

Recall@k/MRR mô tả retrieval, chưa đủ để đánh giá toàn bộ câu trả lời sinh ra. Cần chấm riêng nội dung và citation.

### Buổi 10 — Conversational RAG và Memory

Thêm lưu lịch sử hội thoại bằng SQLite theo session, để các lượt sau có thể đọc ngữ cảnh trước đó. Đọc memory.py và conversation.py, tạo session, gửi nhiều lượt và thử khôi phục history sau khi chạy lại.

Memory là dữ liệu hội thoại, không phải nguồn chính sách đáng tin cậy. Cần tách dữ liệu giữa các session.

### Buổi 11 — Function Calling và Tool Calling

Thêm công cụ đọc đơn hàng từ SQLite để Qwen có thể yêu cầu tra cứu. Python kiểm tra tool và đối số, thực thi công cụ được phép, rồi trả kết quả cho model.

Chạy retail ask-order và bật trace để xem đề xuất gọi tool, kết quả và câu trả lời. Không cho model chạy SQL tùy ý.

### Buổi 12 — Retail Agent đổi trả

Xây trợ lý đổi trả kết hợp RAG chính sách, Memory và các công cụ SQLite. Luồng có bước tạo preview rồi cần xác nhận rõ ràng trước khi cập nhật trạng thái đơn.

Thử tra đơn mẫu, tạo preview, kiểm tra item và số tiền tính theo cent, sau đó xác nhận request. Đây là demo database, không có giao dịch thanh toán thật. Quy tắc tiền và trạng thái được kiểm tra trong Python/SQLite.

### Buổi 13 — ReAct Agent

Qwen tự chọn hành động theo vòng lặp Reason–Act–Observe, ví dụ tra đơn, tra chính sách, báo giá đổi/trả hoặc kết thúc. Bật react và trace để đọc từng bước.

Giới hạn số bước, schema và danh sách tool để Agent không gọi công cụ ngoài quyền được cấp.

### Buổi 14 — LangGraph và Human-in-the-loop

Chuyển Agent thành đồ thị node/nhánh, lưu checkpoint trong SQLite và tạm dừng ở bước cần người duyệt. Thử tạo preview, đọc trạng thái, khởi động lại rồi xác nhận request đúng.

Checkpoint của workflow tách biệt với database đơn hàng. Human-in-the-loop tạo điểm kiểm soát trước thay đổi trạng thái.

### Buổi 15 — Agent Evaluation

Tạo các kịch bản kiểm tra nhiều loại Agent. Chấm câu trả lời, nguồn, thứ tự gọi tool, đối số, trạng thái database và an toàn xác nhận. Dùng buoi_15_eval.py để chạy và đọc lại báo cáo đã lưu.

Đánh giá Agent phải xem cả kết quả lẫn hành động. Câu trả lời hợp lý nhưng gọi sai tool hoặc cập nhật sai trạng thái vẫn là lỗi.

### Buổi 16 — MCP

Đưa các công cụ Retail vào MCP server, khám phá schema qua client và gọi bằng host chạy local qua stdio. Thực hành với tra đơn, tìm policy và báo giá trả/đổi bằng buoi_16_mcp.py.

MCP cung cấp giao diện công cụ thống nhất. Quyền truy cập và xác thực tham số vẫn do ứng dụng kiểm soát.

### Buổi 17 — FastAPI

Tạo REST API cho chat, history, status, reset và xác nhận. Thêm kiểm tra dữ liệu đầu vào, mã HTTP và Postman collection. Chạy uvicorn local, thử qua Swagger và kiểm tra các luồng preview/xác nhận.

Bản demo dùng tài khoản mẫu và service MCP dùng chung nên được cấu hình một worker. API hiện hướng đến môi trường local.

### Buổi 18 — Chat UI và SSE

Thêm giao diện chat web có session, history, nguồn, trạng thái tiến độ và thao tác preview/xác nhận. SSE phát các bước LangGraph và kết quả cuối trong khi Agent chạy.

SSE biểu diễn tiến độ các bước, không stream từng token của Qwen. Một lượt CPU đã bắt đầu có thể tiếp tục khi trình duyệt ngắt kết nối.

### Buổi 19 — Observability

Mỗi HTTP request nhận trace_id. Middleware đo đến khi response body gửi xong, gồm cả SSE. MCP tool calls được ghi cùng trace vào SQLite riêng. Hai endpoint cho metrics và timeline là /observability/summary và /observability/traces/{trace_id}.

Các số liệu gồm tổng request, lỗi HTTP, latency trung bình và số lần gọi tool. Log không lưu câu hỏi hay nội dung đơn hàng. Endpoint quan sát chưa có xác thực nên chỉ chạy trên 127.0.0.1. Bản hiện tại chưa đo token/chi phí, thời gian từng node hoặc có chính sách xoay vòng log.

## Kiến trúc TrustRAG sau 19 buổi

| Lớp | Vai trò | Tệp tiêu biểu |
|---|---|---|
| Tài liệu và chunk | Làm sạch và chia tài liệu thành chunk | chunking.py |
| Embedding và retrieval | Vector hóa, tìm và xếp hạng chunk | embedding.py, index.py |
| RAG và câu trả lời | Từ chối, prompt, gọi model | rag.py, prompt.py, local_llm.py |
| Rerank và kiểm chứng | Xếp hạng lại, kiểm tra số liệu và citation | rerank.py, purchase_rules.py, citation_audit.py, evidence_verifier.py |
| Đánh giá | Retrieval, RAG và Agent | evaluate.py, rag_metrics.py, agent_metrics.py |
| Retail | Đơn hàng và quy tắc đổi trả | retail.py, order_tools.py, retail_agent.py |
| Agent | ReAct, Graph, MCP | react_agent.py, graph_agent.py, mcp_server.py, mcp_client.py |
| API và giao diện | REST, SSE, chat UI | agent_api.py, chat_stream.py, chat_ui/ |
| Vận hành | Trace, event logs, metrics | observability.py |

## Kết quả thí nghiệm retrieval từng quan sát

Trong bộ dữ liệu mẫu dev, TF-IDF có Recall@1 16/19, reranker 17/19, thêm match-amount 18/19. Với q15, reranker đưa đoạn đúng từ hạng 5 lên hạng 1. Với q25, reranker đưa đoạn đúng từ hạng 3 lên hạng 2, còn match-amount ưu tiên đoạn có điều khoản phù hợp cho 120 triệu lên hạng 1.

Các con số trên là phép đo của split/bộ mẫu hiện có. Muốn áp dụng cho dữ liệu khác cần đánh giá lại. LLM trong kiến trúc này nhận các đoạn đã truy xuất rồi tổng hợp, vì thế chất lượng retrieval vẫn ảnh hưởng câu trả lời.

## Chạy bản hiện tại

Từ PowerShell, trong thư mục trustrag:

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
$env:TRUSTRAG_RETAIL_DB = 'store/buoi19.sqlite3'
$env:TRUSTRAG_OBSERVABILITY_DB = 'store/buoi19-observability.sqlite3'
& $py -X utf8 -m uvicorn trustrag.agent_api:app --host 127.0.0.1 --port 8019 --workers 1
```

Mở http://127.0.0.1:8019 để dùng giao diện. Sau chat, truy vấn /observability/summary. Lấy X-Trace-Id từ response HTTP chat rồi mở endpoint trace tương ứng. Lệnh và ví dụ PowerShell chi tiết có trong tài liệu buổi 19.

## Kiểm thử

Chạy toàn bộ test từ thư mục trustrag:

```powershell
& $py -X utf8 -m pytest -q -p no:cacheprovider --basetemp=store\pytest19 --tb=short
```

Kết quả đã kiểm chứng tại thời điểm hoàn thành buổi 19 là **139 passed**. Môi trường dependencies hoặc model khác có thể làm kết quả thay đổi.

## Giới hạn cần nhớ

- Bộ RAG ban đầu nhỏ và chứa tài liệu mẫu, cần thêm dữ liệu thật và evaluation phù hợp.
- Match-amount được xây cho ví dụ ngưỡng mua sắm, chưa tổng quát cho mọi loại tiền/tài liệu.
- Qwen local có thể chậm trên CPU.
- Retail Agent dùng database mẫu, không tích hợp hãng vận chuyển, thanh toán hoặc hệ thống bán hàng thật.
- API và observability chưa có xác thực/phân quyền production. Chỉ chạy local.
- NLI và model sinh có thể sai. Cần kiểm tra nguồn và các trường hợp lỗi.
- Kết quả tự động nên đi cùng việc đọc mẫu đầu ra và bằng chứng.

## Đề xuất tiếp tục học

1. Trace một câu hỏi xuyên suốt từ tài liệu gốc đến chunk, retrieval, rerank, LLM/tool, response và observability.
2. Thay từng cấu hình một lần và ghi kết quả trên cùng bộ evaluation.
3. Thêm test cho luật quan trọng, lỗi MCP và retry/idempotency.
4. Khi dùng tài liệu thật, định nghĩa quyền truy cập và tránh đưa dữ liệu nhạy cảm vào logs.
5. Sau khi hiểu flow, có thể học triển khai production như authentication, rate limits, retention, tracing chuẩn và quan sát chất lượng.

## Chỉ mục tài liệu

- Buổi 1–8: phần nền và scripts thực hành nằm trong README dự án, buoi_2_nli.py, buoi_3_nli.py, buoi_5_metrics.py, buoi_7_prompt.py, buoi_8_citations.py và bai_tap_nli.py.
- [Buổi 9 — RAG Evaluation](buoi-9-rag-evaluation.md)
- [Buổi 10 — Conversational RAG và Memory](buoi-10-conversational-rag.md)
- [Buổi 11 — Tool Calling](buoi-11-tool-calling.md)
- [Buổi 12 — Retail Agent](buoi-12-retail-agent.md)
- [Buổi 13 — ReAct](buoi-13-react.md)
- [Buổi 14 — LangGraph](buoi-14-langgraph.md)
- [Buổi 15 — Agent Evaluation](buoi-15-agent-evaluation.md)
- [Buổi 16 — MCP](buoi-16-mcp.md)
- [Buổi 17 — FastAPI](buoi-17-fastapi.md)
- [Buổi 18 — Streaming Chat](buoi-18-streaming-chat.md)
- [Buổi 19 — Observability](buoi-19-observability.md)
