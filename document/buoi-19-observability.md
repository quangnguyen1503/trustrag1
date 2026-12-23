# Buổi 19 – Theo dõi hoạt động của TrustRAG

## Mục tiêu

Sau buổi này, bạn có thể dùng `trace_id` để lần theo một yêu cầu từ HTTP đến các công cụ MCP, xem thời gian phản hồi, thống kê lỗi và số lần gọi công cụ. Nhật ký được lưu local trong SQLite, không cần dịch vụ trả phí.

## 1. Observability là gì?

Observability giúp ta suy ra ứng dụng đang làm gì từ các dữ liệu nó phát ra. Buổi học này tập trung vào ba tín hiệu dễ thực hành:

- **Logs**: sự kiện có cấu trúc như `http_request` hay `tool_call`.
- **Traces**: các sự kiện liên quan được nối bằng cùng một `trace_id`.
- **Metrics**: số request, số lỗi, thời gian phản hồi trung bình và số lần gọi tool.

Ví dụ, khi chat trả chậm, metrics cho thấy thời gian tổng. Mở trace tương ứng sẽ cho biết request đã gọi tool nào và tool mất bao lâu. Đây là bản theo dõi học tập local, chưa đo token hoặc từng node LangGraph.

## 2. Luồng xử lý

1. Middleware ASGI tạo mã 32 ký tự cho mỗi HTTP request và đặt nó trong `ContextVar`.
2. Middleware đo tới lúc response body gửi xong. Vì vậy request SSE bao gồm cả thời gian chờ Agent chạy.
3. `RetailClient.call` đọc cùng mã trace và ghi tên tool, trạng thái, thời lượng vào SQLite.
4. `Observability.summary()` tổng hợp metrics. `/observability/traces/{trace_id}` trả timeline theo thứ tự ghi.

SQLite quan sát nằm ở cạnh file database Retail, có hậu tố `.observability.sqlite3`. Có thể đổi bằng biến `TRUSTRAG_OBSERVABILITY_DB`. Nó tách riêng khỏi database đơn hàng.

## 3. Các file cần đọc

- `trustrag/observability.py` tạo bảng sự kiện, trace middleware, metrics và timeline.
- `trustrag/agent_api.py` gắn middleware và mở hai endpoint quan sát.
- `trustrag/mcp_client.py` đo thời gian mỗi lần gọi tool.
- `trustrag/tests/test_observability.py` kiểm tra thống kê và trace.

## 4. Chạy ứng dụng

Trong PowerShell:

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
$env:TRUSTRAG_RETAIL_DB = 'store/buoi19.sqlite3'
$env:TRUSTRAG_OBSERVABILITY_DB = 'store/buoi19-observability.sqlite3'
& $py -X utf8 -m uvicorn trustrag.agent_api:app --host 127.0.0.1 --port 8019 --workers 1
```

Giữ terminal này chạy. Mở `http://127.0.0.1:8019` và gửi một câu như `Xem đơn #1042`. Phản hồi API hoặc giao diện trả header `X-Trace-Id`.

## 5. Xem metrics và trace

Mở terminal PowerShell thứ hai:

```powershell
$summary = Invoke-RestMethod http://127.0.0.1:8019/observability/summary
$summary | Format-List
```

Lấy trace ID từ phản hồi HTTP bằng lệnh sau. Hãy dùng đúng request chat bạn vừa gửi:

```powershell
$response = Invoke-WebRequest http://127.0.0.1:8019/health
$response.Headers['X-Trace-Id']
```

Health chỉ tạo request trace riêng. Để lấy trace của chat qua API, gửi request bằng `Invoke-WebRequest`:

```powershell
$body = @{ session_id = 'hoc19'; question = 'Xem đơn #1042'; trace = $true } | ConvertTo-Json
$response = Invoke-WebRequest http://127.0.0.1:8019/api/chat -Method Post -ContentType 'application/json' -Body $body
$traceId = $response.Headers['X-Trace-Id']
$response.Content | ConvertFrom-Json | Format-List
Invoke-RestMethod "http://127.0.0.1:8019/observability/traces/$traceId" | ConvertTo-Json -Depth 8
```

Trong timeline, `tool_call` có tên công cụ, trạng thái và thời gian. `http_request` có endpoint, HTTP status và thời gian toàn request. Lượt xem đơn thường gọi `get_order` và có kết quả `200`.

## 6. Tạo một lỗi để quan sát

Gửi mã đơn không tồn tại. Agent sẽ trả HTTP 404. Sau đó xem summary, trường `errors` tăng lên một. Đây là lỗi nghiệp vụ được HTTP trả đúng mã, không nhất thiết là lỗi chương trình.

```powershell
$body = @{ session_id = 'hoc19'; question = 'Xem đơn #9999' } | ConvertTo-Json
try { Invoke-WebRequest http://127.0.0.1:8019/api/chat -Method Post -ContentType 'application/json' -Body $body } catch { $_.Exception.Response.StatusCode.value__ }
Invoke-RestMethod http://127.0.0.1:8019/observability/summary | Format-List
```

## 7. Kiểm thử tự động

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
& .\.venv\Scripts\python.exe -X utf8 -m pytest -q -p no:cacheprovider --tb=short tests/test_observability.py
```

Hai test kiểm tra SQLite tổng hợp đúng request/error/tool và cùng trace ID; kiểm tra chi tiết không chứa câu hỏi người dùng.

## 8. Giới hạn và bài tập

- Endpoint quan sát hiện không có xác thực. Chỉ chạy trên `127.0.0.1`, đừng đưa ra Internet.
- Lưu trữ local chưa có chính sách dọn dữ liệu hoặc xoay vòng database.
- Chưa ghi prompt, câu trả lời, token, chi phí, thời gian từng node hay metrics chất lượng RAG.
- Tool event chỉ giữ tên tool, trạng thái và latency. Request event chỉ giữ method, path, status và latency.

Bài tập: gửi 3 request, trong đó có một lỗi 404. Tính bằng tay số lỗi, số request và latency trung bình từ traces, rồi so với `/observability/summary`. Sau đó giải thích vì sao `/health` cũng làm tổng số request tăng.
