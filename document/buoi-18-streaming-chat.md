# Buổi 18 — Chat UI và streaming tiến độ thực thi

Mục tiêu là thấy Agent đang tra đơn, tìm chính sách hay tính tiền trong lúc chờ. Bạn sẽ học cách đưa từng cập nhật từ LangGraph đến màn hình, đo thời gian thực và phục hồi nháp sau khi tải lại trang.

## 1. Mở ứng dụng

Dùng môi trường và Qwen của buổi 17. Nếu Uvicorn cũ đang chạy trên 8017, nhấn Ctrl+C tại terminal đó trước khi chạy mã mới.

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
$env:TRUSTRAG_RETAIL_DB = 'store/buoi18.sqlite3'
& $py -X utf8 -m uvicorn trustrag.agent_api:app --host 127.0.0.1 --port 8017 --workers 1
```

Giữ terminal mở. Vào [Chat UI](http://127.0.0.1:8017/) bằng trình duyệt trên cùng máy. [Swagger](http://127.0.0.1:8017/docs) vẫn hoạt động. Không cần chạy npm hoặc mở riêng MCP Server. API tự khởi tạo DB mẫu. Muốn thực hành lại từ đầu, đổi tên file trong biến môi trường trước khi mở lại Uvicorn. Tạo cuộc trò chuyện mới chỉ đổi phiên, các đơn vẫn dùng chung DB.

## 2. Thử bằng mắt

1. Bấm **Tra cứu đơn**. Câu hỏi mẫu gửi ngay. Kiểm tra #1042 có 2 áo thun cỡ S và 1 cốc. Lần đầu có thể mất thêm thời gian để nạp Qwen.
2. Gõ **Tôi muốn trả lại một chiếc áo trong đơn này. Được hoàn bao nhiêu tiền? Tra cả chính sách giúp tôi.** Nhấn Enter để gửi, Shift+Enter để xuống dòng. Không nhập mã đơn để kiểm tra Memory.
3. Quan sát tiến độ. Sau khi có kết quả, mở dòng **Đã gọi 3 công cụ** nếu model chọn đủ ba bước. Mở **Nguồn** để đọc trích đoạn chính sách. Thứ tự có thể thay đổi theo lựa chọn của Qwen.
4. Kiểm tra thẻ nháp có 1 áo TEE-S, CARD-AN và hoàn dự kiến 25 USD. Bấm F5 trước khi xác nhận. Trang đọc history và status để dựng lại cuộc trò chuyện và nháp. Chi tiết tiến trình chỉ có ở lượt đang chạy, lịch sử lưu câu trả lời và tên nguồn.
5. Nếu đồng ý trên DB mẫu, nhấn **Xác nhận trả hàng**. Hỏi lại “Xem đơn #1042”. Trạng thái mới là đã yêu cầu trả hàng. Chưa chuyển tiền thật.
6. Chọn **Cuộc trò chuyện mới** rồi bấm **Đổi sản phẩm**. Đơn #1044 đổi S sang M có chênh lệch 8 USD. Chọn **Bỏ bản nháp**, hỏi lại trạng thái đơn. Đơn vẫn đã giao. Nút này gọi reset nên cũng xóa ngữ cảnh đang chọn, giữ lịch sử.
7. Trong cuộc trò chuyện mới, thử “Xem đơn #2042”. An không được xem đơn của Bình. Quan sát sự kiện error. Nếu #1042 đã có yêu cầu trả hàng, cùng một đơn không thể tạo thêm nháp.

## 3. Đo streaming từ Terminal thứ hai

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
& $py -X utf8 buoi_18_stream.py 'Xem đơn #1042'
& $py -X utf8 buoi_18_stream.py 'Xem đơn #2042'
```

Trong một lần đo với Qwen đã nạp, start đến ở 0,19 giây, prepare ở 0,20 giây, decide chọn get_order ở 2,16 giây, tool hoàn tất ở 2,17 giây và result đến ở 5,44 giây. Đây là các mốc cộng dồn từ lúc gửi. Chênh lệch 2,17 − 2,16 ≈ 0,01 giây bao gồm chi phí truyền và xử lý sự kiện. Một lần đo không đại diện cho hiệu năng chung.

Trong trình duyệt, mở F12 → Network, gửi câu hỏi rồi chọn request stream. Kiểm tra method POST, đường dẫn /api/chat/stream và Content-Type text/event-stream. Có thể xem dữ liệu trong Response sau khi xong hoặc dùng [client Python](../trustrag/buoi_18_stream.py) để quan sát trực tiếp.

## 4. Theo một sự kiện qua code

```mermaid
sequenceDiagram
    participant B as Trình duyệt
    participant A as FastAPI
    participant G as LangGraph + Qwen
    B->>A: POST /api/chat/stream
    A-->>B: start
    A->>G: Chạy một lượt Agent
    loop Mỗi node kết thúc
        G-->>A: update
        A-->>B: step
    end
    A-->>B: result hoặc error
    B->>A: POST /api/returns/confirm khi người dùng bấm nút
```

1. [index.html](../trustrag/trustrag/chat_ui/index.html) bố trí sidebar, các thẻ câu hỏi, khung tin nhắn và ô nhập. [style.css](../trustrag/trustrag/chat_ui/style.css) dùng media query để chuyển sang màn hình nhỏ.
2. [chat.js](../trustrag/trustrag/chat_ui/chat.js) gọi ask → stream. fetch gửi JSON qua POST, cùng cấu trúc ChatInput của buổi 17. Mỗi lượt dùng một request. EventSource thông thường mở GET, nên bài dùng fetch để gửi được body và đọc dữ liệu dần.
3. [agent_api.py](../trustrag/trustrag/agent_api.py) trả StreamingResponse. API /api/chat cũ vẫn trả JSON một lần. Cả hai đi qua AgentService và khóa model dùng chung.
4. [chat_stream.py](../trustrag/trustrag/chat_stream.py) dùng asyncio.to_thread để chạy hàm Agent đồng bộ. Callback send_step chuyển dữ liệu về hàng đợi riêng của request bằng call_soon_threadsafe. Async generator dùng yield phát từng khối SSE. Sau 10 giây chưa có sự kiện, server gửi dòng chú thích giữ kết nối.
5. [graph_agent.py](../trustrag/trustrag/graph_agent.py) dùng graph.stream với stream_mode="updates" khi có callback. Node decide kết thúc nghĩa là đã chọn hành động. Node tool kết thúc nghĩa là có kết quả hoặc lỗi. Agent tiếp tục lưu nháp và chờ xác nhận như buổi 14.
6. Quay lại stream trong chat.js. TextDecoderStream giữ đúng tiếng Việt khi byte UTF-8 bị chia giữa hai lần đọc. Biến buffer giữ đoạn chưa đủ. Hai ký tự xuống dòng kết thúc một khối. Vòng for xử lý cả trường hợp nhiều sự kiện về cùng lúc.
7. showDraft dùng preview.request_id khi khách bấm xác nhận. Sau khi tải lại trang, select lấy hội thoại từ history và nháp từ status. Trình duyệt lưu mã phiên và tiêu đề trong localStorage theo địa chỉ website. Dùng lại cùng host, port và trình duyệt để thấy danh sách này.

## 5. Hiểu định dạng

```text
event: step
data: {"node":"tool","action":"get_order","ok":true}

```

| Sự kiện | Thời điểm | Hiển thị |
|---|---|---|
| start | Server nhận câu hỏi hợp lệ | Đang chờ |
| step | Một node vừa chạy xong | Tiến độ và danh sách công cụ |
| result | Có câu trả lời đã kiểm tra | Câu trả lời, nguồn, thẻ nháp nếu có |
| error | Lượt đã bắt đầu nhưng không thể hoàn tất | Thông báo lỗi |

Nếu body sai trước khi stream mở, FastAPI trả HTTP 422 như buổi 17. Khi HTTP 200 đã được gửi, lỗi nghiệp vụ nằm trong data.status của event error, ví dụ 404 cho đơn của người khác. Qwen ở dự án này chọn hành động có cấu trúc. Python dựng câu trả lời từ SQLite, nên nội dung cuối được gửi một lần. Đọc thêm [LangGraph streaming](https://docs.langchain.com/oss/python/langgraph/streaming) và [định dạng SSE của MDN](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events).

## 6. Kiểm thử tự động và bài tập

```powershell
& $py -X utf8 -m pytest tests/test_agent_api.py -q
& $py -X utf8 -m pytest -q
```

[Test API](../trustrag/tests/test_agent_api.py) kiểm tra file giao diện, thứ tự sự kiện, lỗi sai chủ, validation, nháp, status và reset. TestClient kiểm tra nội dung và thứ tự. Dùng client Python qua HTTP thật để đo thời điểm nhận.

**Bài tập.** Dùng cùng câu hỏi xem đơn, ghi thời gian start, tool và result cho ba lần chạy. Đánh dấu lần đầu nạp model. Phân biệt thời gian chờ phản hồi đầu tiên và thời gian hoàn thành toàn bộ. Giải thích vì sao stream có thể giúp người dùng bớt chờ trong im lặng ngay cả khi Qwen vẫn tốn cùng thời gian suy luận.

**Giới hạn.** Một worker, một model và một tài khoản mẫu An. Không mở ra Internet. Ngắt kết nối không đảm bảo dừng được phép tính đã bắt đầu, nên chọn lại phiên để kiểm tra nháp trước khi gửi lại. Chỉ thao tác xác nhận riêng mới đổi trạng thái đơn. Không có giao dịch tiền thật.
