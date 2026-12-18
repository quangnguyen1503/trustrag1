# Buổi 17 — Đưa Retail Agent lên FastAPI

**Mục tiêu.** Gửi câu hỏi bằng HTTP, kiểm tra Agent gọi MCP, xem bản nháp và tự quyết định có xác nhận hay không. Cuối buổi hãy thử gửi lại cùng một yêu cầu xác nhận và giải thích vì sao nhận 409.

## 1. Khởi động

Mở Terminal PowerShell trong VS Code. Máy thực hành đã cài FastAPI và Uvicorn. Khi dựng lại môi trường, cần có Qwen GGUF và llama-cpp-python buổi 6. Chạy thêm `& $py -m pip install -r requirements-api.txt` sau khi khai báo $py.

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m uvicorn trustrag.agent_api:app --host 127.0.0.1 --port 8017 --workers 1
```

Giữ terminal này mở. Chờ Application startup complete rồi mở [Swagger UI](http://127.0.0.1:8017/docs). Nếu giao diện không tải được tài nguyên web, dùng PowerShell ở mục 4. `trustrag.agent_api` là module Python, `app` là đối tượng FastAPI. Uvicorn nhận HTTP rồi gọi app. API RAG cũ dùng trustrag.api:app riêng.

DB mặc định là store/buoi17.sqlite3. Khi restart, đơn đã xác nhận vẫn giữ nguyên. Để làm lại từ đầu, nhấn Ctrl+C, chạy dòng dưới rồi chạy lại lệnh Uvicorn. Không cần xóa file cũ.

```powershell
$env:TRUSTRAG_RETAIL_DB = "store/buoi17-$([guid]::NewGuid().ToString('N')).sqlite3"
```

## 2. Luồng nghiệp vụ

```mermaid
sequenceDiagram
    participant U as Swagger hoặc Postman
    participant A as FastAPI
    participant G as AgentService và LangGraph
    participant M as MCP Server
    U->>A: POST /api/chat
    A->>G: session_id và câu hỏi đã kiểm tra
    G->>M: get_order, search_policy, quote_return
    M-->>G: Dữ liệu đơn, căn cứ và số tiền
    G-->>A: Lưu nháp và tạm dừng
    A-->>U: 200 awaiting_confirmation
    U->>A: GET /api/sessions/hoc17/status
    A-->>U: Bản nháp từ checkpoint
    U->>A: POST /api/returns/confirm
    A->>G: Tiếp tục đúng phiên và kiểm tra lại nháp
    G-->>U: 200 confirmed qua FastAPI
```

## 3. Thử từng endpoint trong Swagger

Với mỗi endpoint, bấm tên, chọn **Try it out**, điền dữ liệu, nhấn **Execute** rồi nhìn **Server response**. Chỉ chọn một giao diện cho cả lượt để tránh tạo nháp hoặc xác nhận hai lần.

1. **GET /health**. Kỳ vọng status ok và bốn công cụ. Bước này kiểm tra dịch vụ và danh mục MCP. Đến câu hỏi đầu tiên Qwen mới nạp model.
2. **POST /api/chat**. Dán JSON sau. Kiểm tra route order, trạng thái delivered, hai áo và một cốc. Dấu # nằm trong chuỗi JSON.

```json
{
  "session_id": "hoc17",
  "question": "Xem đơn #1042",
  "trace": true
}
```

3. **POST /api/chat** lần nữa. Giữ session_id và bỏ mã đơn khỏi câu để thử Memory.

```json
{
  "session_id": "hoc17",
  "question": "Tôi muốn trả lại một chiếc áo trong đơn này. Được hoàn bao nhiêu tiền? Tra cả chính sách giúp tôi.",
  "trace": true
}
```

4. Tìm `route = awaiting_confirmation`, `preview.order_id = #1042`, `preview.refund_cents = 2500`, `preview.order_status = delivered`. Dòng sources cần trỏ đến hoan_tien.md. So sánh trace.loop (Qwen chọn) với trace.mcp_calls (Client gửi). finish chỉ là quyết định của Agent.
5. **GET /api/sessions/{session_id}/status**. Nhập hoc17. So sánh preview.request_id với bước trước. Nếu muốn kiểm tra khôi phục, dừng và chạy lại server trên cùng DB trước khi xem status.
6. **POST /api/returns/confirm**. Chỉ sau khi kiểm tra đúng món, số lượng, phương thức và tiền, thay giá trị request_id bên dưới bằng mã 32 ký tự thật từ preview. Dùng boolean true, không đặt trong dấu nháy. Nếu muốn bỏ nháp, dùng **POST /api/sessions/{session_id}/reset** thay vì confirm.

```json
{
  "session_id": "hoc17",
  "request_id": "THAY_BANG_MA_TRONG_PREVIEW",
  "approved": true
}
```

7. Kiểm tra receipt.order_status là return requested. Gửi lại cùng mã sẽ gặp 409. Xem status sẽ nhận idle. **GET /api/sessions/{session_id}/history** trả tối đa 20 lượt. Lịch sử ghi preview khi lưu nháp, còn route HTTP là awaiting_confirmation khi đồ thị tạm dừng.

**Postman.** Import [collection có sẵn](buoi-17.postman_collection.json). Chạy từng request riêng. Giữ biến session cố định. Nếu muốn xác nhận, copy preview.request_id vào biến request_id của collection. Chọn 06A để xác nhận hoặc 06B để bỏ nháp. Không chạy cả hai. Nếu đã xác nhận đơn bằng Swagger, chọn DB mới ở mục 1 để làm lại.

## 4. Thực hành bằng Terminal thứ hai

Để tránh lỗi dấu tiếng Việt khi dùng Windows PowerShell, gửi JSON bằng byte UTF-8.

```powershell
$url = 'http://127.0.0.1:8017'
function Send-TrustRetail([string]$Path, [hashtable]$Data) {
    $bytes = [Text.Encoding]::UTF8.GetBytes(($Data | ConvertTo-Json))
    Invoke-RestMethod -Method Post -Uri "$url$Path" -ContentType 'application/json; charset=utf-8' -Body $bytes
}
Invoke-RestMethod "$url/health"
$order = Send-TrustRetail '/api/chat' @{session_id='hoc17'; question='Xem đơn #1042'; trace=$true}
$order.answer
$r = Send-TrustRetail '/api/chat' @{session_id='hoc17'; question='Tôi muốn trả lại một chiếc áo trong đơn này. Được hoàn bao nhiêu tiền? Tra cả chính sách giúp tôi.'; trace=$true}
$r.answer
$r.trace.mcp_calls | ConvertTo-Json -Depth 6
$s = Invoke-RestMethod "$url/api/sessions/hoc17/status"
$s.preview | ConvertTo-Json -Depth 6
```

Nếu đồng ý với nháp trong DB mẫu, chạy riêng khối này.

```powershell
$receipt = Send-TrustRetail '/api/returns/confirm' @{session_id='hoc17'; request_id=$s.preview.request_id; approved=$true}
$receipt.receipt.order_status
Invoke-RestMethod "$url/api/sessions/hoc17/history" | ConvertTo-Json -Depth 5
```

## 5. Đọc code

Mở [agent_api.py](../trustrag/trustrag/agent_api.py). Đặt breakpoint lần lượt ở chat, AgentService.execute và [GraphAgent.turn](../trustrag/trustrag/graph_agent.py).

| Thành phần | Công việc | Liên hệ Spring Boot |
|---|---|---|
| @api.post, @api.get | Ghép method và URL với hàm | @PostMapping, @GetMapping |
| ChatInput, ConfirmInput | Kiểm tra JSON trước khi vào hàm | Request DTO và Bean Validation |
| get_service và Depends | Lấy service trong app.state | Dependency Injection |
| AgentService.execute | Chuyển yêu cầu sang Agent đúng phiên | Service |
| Answer, Quote, HistoryItem | Quy định trường JSON trả ra | Response DTO |
| HTTPException | Trả mã HTTP và detail | ResponseStatusException |

**Lifespan.** Code trước yield mở client và tạo service một lần khi ứng dụng khởi động. Khi server dừng, khối with đóng MCP. Một worker giữ một model. Khóa Lock ngăn hai request dùng đồng thời model và danh sách trace chung, nên các lượt Agent được xử lý tuần tự.

**Async.** health dùng async def để đọc dữ liệu sẵn có. Các endpoint chạy suy luận đồng bộ dùng def để FastAPI đưa phần việc đó sang thread pool. Đọc [hướng dẫn async của FastAPI](https://fastapi.tiangolo.com/async/). [mcp_agent.py](../trustrag/trustrag/mcp_agent.py) dùng chung cho CLI buổi 16 và HTTP. Các phiên API có tiền tố riêng.

## 6. Kiểm tra lỗi

| HTTP | Thử nghiệm | Kỳ vọng |
|---|---|---|
| 200 | Hỏi thiếu mã đơn | Có thể nhận clarify vì request hợp lệ nhưng cần hỏi lại |
| 404 | An hỏi Xem đơn #2042 | Không thấy đơn của Bình |
| 409 | Gửi sai mã có đủ 32 ký tự hex, sai phiên hoặc xác nhận lại | Không xác nhận lần nữa |
| 422 | Câu hỏi rỗng, thêm email, nhập /confirm qua chat, approved bằng false hoặc chuỗi | Pydantic chặn đầu vào |
| 503 | Thiếu file model khi cần suy luận | Kiểm tra môi trường và file GGUF |

## 7. Kiểm thử tự động

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 -m pytest tests/test_agent_api.py -v
& $py -X utf8 -m pytest -q
& $py -X utf8 buoi_17_test_api.py
```

[TestClient](../trustrag/tests/test_agent_api.py) giả lập lựa chọn của Qwen, còn DB, MCP và LangGraph chạy thật. [Bài thử HTTP](../trustrag/buoi_17_test_api.py) mở Uvicorn trên cổng trống, dùng Qwen thật, xác nhận một yêu cầu trong SQLite tạm rồi tự tắt. Chờ HTTP OK. Cả hai cách không tác động DB đang dùng để học.

**Bài tập.** Dùng session doi17 và hỏi “Đổi 1 TEE-S sang TEE-M của đơn #1044”. Kiểm tra charge_cents bằng 800, thử reset rồi xem status. Dự đoán điều gì xảy ra khi gửi lại mã cũ.

**Phạm vi demo.** Chỉ chạy trên 127.0.0.1. API dùng chung tài khoản mẫu An, chưa có đăng nhập. Ai truy cập được dịch vụ và biết tên phiên đều có thể xem lịch sử hoặc nháp. Không dùng dữ liệu thật, không mở ra Internet. Reset giữ lịch sử và không hoàn tác đơn đã xác nhận. Không có chuyển tiền thật.
