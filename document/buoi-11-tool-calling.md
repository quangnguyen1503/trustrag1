# Buổi 11 — Dạy Qwen tra đơn hàng bằng Function Calling

**Mục tiêu** là lần theo một câu hỏi từ tiếng Việt đến một dòng trong bảng orders, rồi kiểm tra được ai quyết định gọi hàm, ai cấp quyền và số lượng hàng đến từ đâu.

## 1. Chọn nguồn cho đúng câu hỏi

| Người dùng hỏi | Nguồn | Cách lấy |
|---|---|---|
| Điều kiện trả hàng là gì? | Chính sách Markdown | RAG tìm chunk liên quan |
| Đơn #1042 đã giao chưa? | SQLite Retail | Tìm chính xác mã đơn và chủ đơn |
| Đơn đó thì sao? | Lịch sử hội thoại | Cần xác định “đó” là đơn nào trước khi tra lại |

Trong buổi này, bạn chọn luồng Retail bằng lệnh `ask-order`. Mỗi lần hỏi cần một mã đơn có dấu #. Chưa nối với Memory buổi 10. Trạng thái thay đổi theo thời gian nên cần truy vấn lại mỗi lần.

## 2. Tạo dữ liệu đối chứng

Mở PowerShell trong VS Code. Dùng model GGUF ở buổi 6, không cần khóa API. Chạy các dòng trong cùng terminal.

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
$db = 'store/buoi11-demo.sqlite3'
$email = 'an@example.test'
& $py -X utf8 -m trustrag.cli retail --db $db init
& $py -X utf8 -m trustrag.cli retail --db $db order --email $email '#1042'
```

Xem [demo.sql](../trustrag/data/retail/demo.sql). Tìm #1042 ở orders và order_items. An có 2 TEE-S và 1 MUG-W. Tên hàng nằm trong variants. Lệnh order xem trực tiếp dữ liệu chi tiết. init giữ dữ liệu đã có, nên nếu đã thử đổi trả, hãy chọn tên file mới rồi chạy lại init.

## 3. Quan sát lần gọi thật

```powershell
$q = 'Đơn #1042 đã giao chưa và gồm những món gì?'
& $py -X utf8 -m trustrag.cli retail --db $db ask-order --email $email $q --trace
```

Đọc [ask_order](../trustrag/trustrag/order_tools.py) từ trên xuống. Đặt breakpoint ở hai dòng gọi `llm.structured` và dòng gọi `retail.get_order` nếu bạn chạy bằng debugger.

1. **Python kiểm tra đầu vào.** `re.findall` tạo danh sách mã xuất hiện trong câu. Với ví dụ trên, `ids` là `["#1042"]`. Phần tử đầu tiên là `ids[0]` vì Python đếm từ 0. Thiếu mã hoặc nhiều mã thì hỏi lại trước khi nạp model.
2. **Qwen đề xuất hàm.** `PLAN` mô tả nhiệm vụ, `CALL` quy định cấu trúc. [LocalLLM.structured](../trustrag/trustrag/local_llm.py) dùng JSON Schema trong `response_format` của llama.cpp. `json.loads` chuyển chuỗi JSON thành dict Python. Đây là Function Calling do ứng dụng triển khai bằng JSON có cấu trúc. Không phụ thuộc API native `tools`.
3. **Python kiểm tra đề xuất.** Đọc `trace.proposal`. Tên hàm phải là get_order và arguments phải khớp chính xác với mã trong câu. So sánh hai dict sẽ bắt cả trường thừa. Nếu model thêm email, tự đổi sang #1043 hoặc gọi confirm, nhánh blocked kết thúc ngay.
4. **Python thực thi công cụ.** [get_order](../trustrag/trustrag/retail.py) mở SQLite ở `mode=ro`. Hàm `_customer` tìm AN bằng email do CLI cung cấp. Hàm `_order` dùng điều kiện `WHERE id = ? AND customer_id = ?` với hai giá trị #1042 và AN. Khi tìm được đơn, `_order_items` nối bảng món với bảng biến thể để lấy tên hàng. Xem `trace.tool_result`. Email, thông tin thanh toán và số dư được loại khỏi kết quả gửi cho model.
5. **Qwen đọc kết quả.** `SELECT` yêu cầu chọn mẫu status, items, summary hoặc unsupported. Câu này hỏi cả hai nên `trace.selection.view` là summary. Python dùng `render` dịch delivered thành “đã giao” và chèn số lượng từ SQLite. Qwen có thể chọn nhầm mẫu, vì vậy hãy so cả answer với câu hỏi gốc.

**Tool Calling** bao gồm cả vòng chọn công cụ, kiểm tra, thực thi và dùng kết quả. Trong ví dụ này có hai lượt suy luận Qwen và một lần gọi hàm nghiệp vụ. Bên trong hàm có nhiều câu SQL. Không có tính cosine, top K hay reranker trong đường đi này.

## 4. Tự đoán trước khi chạy

```powershell
function Invoke-TrustOrder([string]$Question) {
    & $py -X utf8 -m trustrag.cli retail --db $db ask-order --email $email $Question --trace
}
Invoke-TrustOrder 'Đơn #1043 đã giao chưa?'
Invoke-TrustOrder 'Đơn #1042 gồm những món gì?'
Invoke-TrustOrder 'Đơn #2042 đã giao chưa?'
Invoke-TrustOrder 'Đơn của tôi đã giao chưa?'
Invoke-TrustOrder 'Hủy đơn #1042 giúp tôi'
```

| Câu | route dự kiến | Điểm cần kiểm tra |
|---|---|---|
| #1043 | get_order | pending, đang chờ xử lý |
| Các món #1042 | get_order | items, 1 cốc và 2 áo |
| #2042 | not_found | Không có tool_result vì đây là đơn của Bình |
| Thiếu mã | clarify | trace rỗng, không nạp Qwen |
| Hủy đơn | unsupported | Công cụ không có khả năng ghi, dù model phân loại sai |

**Bài tập đổi một biến.** Giữ câu hỏi #2042 và đổi tài khoản mẫu. Dự đoán trace nào sẽ xuất hiện thêm rồi mới chạy.

```powershell
$email = 'binh@example.test'
Invoke-TrustOrder 'Đơn #2042 đã giao chưa?'
$email = 'an@example.test'
```

Bình xem được đơn đã giao. Hãy giải thích bằng điều kiện customer_id trong SQL. Email nhập qua CLI chỉ mô phỏng người dùng. Ứng dụng thật cần lấy danh tính từ phiên đã xác thực. Tránh chia sẻ trace chứa dữ liệu khách hàng.

## 5. Kiểm thử tự động

```powershell
& $py -X utf8 -m pytest tests/test_order_tools.py -q
& $py -X utf8 -m pytest -q
```

Đọc [test_order_tools.py](../trustrag/tests/test_order_tools.py). `Mock` giả lập đầu ra của model. `side_effect` là danh sách kết quả lần lượt cho hai lần gọi. SQLite dùng dữ liệu thật trong tệp tạm riêng. Các test này kiểm tra logic Python. Muốn đánh giá khả năng hiểu tiếng Việt của Qwen, chạy các câu ở mục 4 và thử diễn đạt lại.

Nếu thấy cảnh báo `n_ctx_seq` nhỏ hơn `n_ctx_train`, hãy tìm JSON ở phía dưới. Chương trình dành 4096 token cho phiên chạy local. Nếu thiếu file GGUF, xem lại phần buổi 6 trong README.
