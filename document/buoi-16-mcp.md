# Buổi 16 — Đưa công cụ Retail của TrustRAG sang MCP

**Mục tiêu** là theo dõi được đường đi của một câu hỏi qua hai tiến trình Python. Bạn sẽ thử từng công cụ trước, sau đó cho Qwen lựa chọn công cụ qua LangGraph.

## 1. Phân biệt bốn thành phần

| Thành phần | Trong bài thực hành | Trách nhiệm |
|---|---|---|
| Host | [buoi_16_mcp.py](../trustrag/buoi_16_mcp.py) | Chạy ứng dụng, giữ phiên, quản lý Agent và xác nhận |
| Model | Qwen3-4B local | Chọn hành động trong danh sách hợp lệ của ReAct |
| MCP Client | [mcp_client.py](../trustrag/trustrag/mcp_client.py) | Mở phiên, khám phá schema, gửi tên công cụ và tham số |
| MCP Server | [mcp_server.py](../trustrag/trustrag/mcp_server.py) | Kiểm tra đầu vào, đọc SQLite hoặc tìm chính sách bằng TF-IDF |

```mermaid
sequenceDiagram
    participant H as Host và Qwen
    participant C as MCP Client
    participant S as MCP Server
    participant D as SQLite và RAG
    H->>C: Mở phiên
    C->>S: initialize
    C->>S: tools/list
    S-->>C: Tên, mô tả, inputSchema
    H->>C: Tra đơn đã chọn
    C->>S: tools/call get_order
    S->>D: Đọc theo mã đơn và chủ đơn
    D-->>S: Trạng thái, danh sách món
    S-->>C: structuredContent
    C-->>H: Dữ liệu cho vòng ReAct tiếp theo
```

Trong bài này Host và Client nằm cùng tiến trình. Server chạy ở tiến trình con. stdio dùng đầu vào và đầu ra chuẩn để truyền thông điệp. Host tự mở và đóng server, không cần mở cổng hay chạy thêm terminal. Đọc thêm [kiến trúc MCP](https://modelcontextprotocol.io/docs/learn/architecture) và [Python SDK](https://github.com/modelcontextprotocol/python-sdk).

## 2. Chuẩn bị PowerShell

Trong VS Code chạy khối sau. Dùng môi trường từ buổi 14. Máy thực hành đã cài MCP SDK. Khi dựng lại môi trường, cài thêm bằng `& $py -m pip install -r requirements-mcp.txt` sau khi khai báo $py.

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
$db = "store/buoi16-$([guid]::NewGuid().ToString('N')).sqlite3"
& $py -X utf8 -m trustrag.cli retail --db $db init
$base = @('-X','utf8','buoi_16_mcp.py','--db',$db,'--email','an@example.test')
$db
```

`@base` truyền từng phần tử mảng thành một tham số dòng lệnh. Tạo GUID mới sẽ đổi file thực hành. Muốn khôi phục phiên sau khi đóng PowerShell, khai báo lại $db bằng tên file cũ trước khi gán $base.

## 3. Khám phá công cụ khi chưa cần Qwen

```powershell
$tools = & $py @base list | ConvertFrom-Json
$tools | Select-Object name, description
($tools | Where-Object name -eq 'quote_exchange').inputSchema | ConvertTo-Json -Depth 6
```

Đọc properties để biết tham số nào được hỗ trợ, required để biết trường nào bắt buộc. quote_exchange cần order_id, item_id, replacement và quantity. Số lượng phải là số nguyên từ 1 đến 99. Tìm xem có trường email hoặc db trong schema hay không. Hai giá trị này được truyền lúc mở server, nằm ngoài tham số Qwen lựa chọn.

## 4. Gọi từng công cụ trực tiếp

```powershell
& $py @base call get_order --order-id '#1042'
& $py @base call search_policy --query 'Hoàn tiền khi trả hàng'
& $py @base call quote_return --order-id '#1042' --item-id TEE-S --quantity 1
& $py @base call quote_exchange --order-id '#1044' --item-id TEE-S --replacement TEE-M --quantity 1
```

| Lệnh | Điều cần kiểm tra |
|---|---|
| get_order | delivered, 2 áo TEE-S và 1 cốc MUG-W |
| search_policy | sources trỏ tới hoan_tien.md |
| quote_return | refund_cents bằng 2500, tức hoàn dự kiến 25 USD |
| quote_exchange | charge_cents bằng 800, tức trả thêm 8 USD |

Thử một ca sai chủ đơn, một ca thiếu điều kiện và một ca sai schema. Các lệnh sau dự kiến in lỗi. Chạy riêng từng dòng.

```powershell
& $py @base call get_order --order-id '#2042'
& $py @base call quote_return --order-id '#1043' --item-id TEE-S --quantity 1
& $py @base call quote_return --order-id '#1042' --item-id TEE-S --quantity 0
```

Lần lượt tìm order_not_found, order_not_delivered và mcp_error. PowerShell cần dấu nháy quanh '#1042' vì # ngoài chuỗi có thể mở đầu chú thích. Lệnh call chỉ báo giá, không tạo nháp.

## 5. Cho Qwen tự chọn hành động

```powershell
$q = 'Tôi muốn trả lại một chiếc áo trong đơn #1042. Được hoàn bao nhiêu tiền? Tra cả chính sách giúp tôi.'
$r = & $py @base agent --session hoc16 --trace $q | ConvertFrom-Json
$r.answer
$r.trace.loop | Select-Object step, action
$r.trace.mcp_calls | ConvertTo-Json -Depth 6
$r.trace.nodes
$r.sources
```

Trong lần thử thật, Qwen chọn get_order → search_policy → quote_return → finish. Chỉ ba hành động đầu đi qua MCP. finish do Host xử lý. Hãy đối chiếu ba trường sau.

- `trace.loop` ghi các quyết định và quan sát của ReAct.
- `trace.mcp_calls` ghi các yêu cầu công cụ mà Client gửi trong lượt này.
- `trace.nodes` ghi đường đi LangGraph và điểm chờ approval:pause.

Nếu đang chờ, mở lượt khác để kiểm tra checkpoint.

```powershell
$s = & $py @base agent --session hoc16 --trace '/status' | ConvertFrom-Json
$s.answer
$s.trace.mcp_calls.Count
$s.preview | Select-Object order_id, refund_cents, charge_cents, request_id
```

Kỳ vọng số lần gọi công cụ mới bằng 0. Trong lượt này Client vẫn khởi động và khám phá server. Phần hiển thị nháp đọc từ checkpoint.

**Chọn một cách xử lý.** Để bỏ nháp khỏi phiên, dùng lệnh sau.

```powershell
& $py @base agent --session hoc16 '/reset'
```

Nếu muốn xác nhận trên DB mẫu, thay lệnh reset bằng khối dưới sau khi kiểm tra đúng sản phẩm, số tiền, phương thức và mã.

```powershell
& $py @base agent --session hoc16 --trace "/confirm $($s.preview.request_id)"
& $py @base call get_order --order-id '#1042'
```

Đơn chuyển sang return requested. Chỉ Host tạo nháp và xác nhận. Không có giao dịch tiền thật. Nếu muốn chat liên tục và giữ Qwen trong RAM, chạy `& $py @base agent --session hoc16 --trace` rồi gõ từng câu hoặc /exit.

## 6. Đọc code theo thứ tự

1. [mcp_server.py](../trustrag/trustrag/mcp_server.py) — build_server đăng ký bốn hàm bằng @server.tool(). Python đọc chú thích kiểu để tạo schema. Annotated gắn ràng buộc cho trường. dict[str, Any] cho phép SDK trả đối tượng JSON trong structuredContent. Các truy vấn SQLite mở mode=ro. TF-IDF được lập chỉ mục một lần trước vòng đọc stdin để tránh lỗi timeout từng gặp trên Windows. Nếu thêm log bên server, dùng stderr vì stdout dành cho MCP.
2. [mcp_client.py](../trustrag/trustrag/mcp_client.py) — connect dùng sys.executable để mở server bằng chính Python của .venv. await session.initialize() bắt tay. await session.list_tools() đọc danh mục. Client chỉ nhận tên trong ALLOWED. RetailClient.call kiểm tra tên và trường thừa rồi gọi session.call_tool. Portal giúp code đồng bộ của Agent dùng được SDK bất đồng bộ.
3. [buoi_16_mcp.py](../trustrag/buoi_16_mcp.py) — make_agent tạo lớp kế thừa GraphAgent. lookup chuyển mã đơn sang get_order. price tách TEE-S=TEE-M thành item_id và replacement. search chuyển câu truy vấn tới search_policy. Khi cần tạo nháp, Host tự đọc phương thức thanh toán gốc từ SQLite.
4. [react_agent.py](../trustrag/trustrag/react_agent.py) — observe gọi lookup và price của Agent. Đó là lý do cùng vòng ReAct có thể gọi hàm trong tiến trình ở buổi 13 hoặc gọi qua MCP ở buổi 16.
5. [test_mcp_retail.py](../trustrag/tests/test_mcp_retail.py) — kiểm tra danh mục, schema, quyền sở hữu, báo giá, lỗi tham số và xác nhận. Client, server và SQLite chạy thật. Mock chỉ thay Qwen trong ca kiểm thử đồ thị.

## 7. Tự kiểm tra

```powershell
& $py -X utf8 -m pytest tests/test_mcp_retail.py -v
& $py -X utf8 -m pytest -q
& $py -m pip check
```

**Bài tập.** Đổi TEE-S sang TEE-L của đơn #1044, sau đó thử TEE-XL. Dự đoán kết quả trước khi gọi. Kiểm tra [demo.sql](../trustrag/data/retail/demo.sql) để giải thích vì sao L hoàn 400 cent còn XL bị từ chối. Cuối cùng gọi get_order để chứng minh báo giá không đổi trạng thái đơn.

**Giới hạn.** Host chỉ kết nối server cục bộ của bài học và biết trước bốn tên công cụ. Việc khám phá không tự động cấp quyền dùng công cụ lạ. Email CLI chỉ mô phỏng tài khoản. Dữ liệu lịch sử và checkpoint ở dạng rõ. Chỉ dùng dữ liệu mẫu.
