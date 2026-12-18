# Buổi 14 — Dùng LangGraph để tạm dừng và tiếp tục đổi trả

**Bài toán.** An muốn trả một chiếc áo. Agent đã tính xong nhưng An đóng chương trình để suy nghĩ. Khi An mở lại hôm sau, hệ thống cần hiển thị đúng đề nghị cũ, kiểm tra lại giá trước khi xác nhận và tránh tạo thêm nháp.

## 1. Bản đồ luồng chạy

```mermaid
flowchart TD
    START --> prepare
    prepare -->|Câu hợp lệ| decide
    prepare -->|Đã có kết quả| save_turn
    decide -->|Có công cụ| tool
    tool -->|Có quan sát| decide
    tool -->|Lỗi dừng hoặc hết bước| save_turn
    decide -->|Kết luận| save_turn
    save_turn -->|Không có nháp| END
    save_turn -->|Đã lưu nháp| approval
    approval -->|Tạm dừng và nhận xác nhận hoặc reset| END
```

- **State** là dữ liệu đang đi qua đồ thị. **Node** là một hàm nhận state và trả những trường cần cập nhật.
- **Edge** nối hai node. **Conditional edge** chọn đích theo điều kiện. Ví dụ khi Qwen chọn finish, decide chuyển sang save_turn.
- **Checkpoint** lưu trạng thái thực thi theo thread_id. **Interrupt** đánh dấu chỗ cần đợi. **Command(resume=...)** đưa quyết định của người dùng trở lại đúng đồ thị.
- Đọc [tài liệu Interrupts của LangGraph](https://docs.langchain.com/oss/python/langgraph/interrupts) để tìm hiểu vì sao node chứa interrupt chạy lại từ đầu khi tiếp tục.

## 2. Chuẩn bị trên Windows

Dùng môi trường buổi 13 đã có Qwen. Máy hiện tại đã cài thêm hai thư viện. Khi dựng lại môi trường, chạy thêm `& $py -m pip install -r requirements-langgraph.txt` sau khi khai báo $py.

```powershell
Set-Location C:\Users\Admin\Downloads\trustrag_starter\trustrag
$py = '.\.venv\Scripts\python.exe'
$db = "store/buoi14-$([guid]::NewGuid().ToString('N')).sqlite3"
$db
& $py -X utf8 -m trustrag.cli retail --db $db init
$base = @('-X','utf8','-m','trustrag.cli','--backend','tfidf','retail','--db',$db,'agent','--email','an@example.test','--session','hoc14','--langgraph','--trace')
```

Lưu tên file được in ra. Tạo GUID mới nghĩa là bắt đầu bài mới. Để mở lại sau khi đóng cả Terminal, khai báo lại $py, $db với **đúng đường dẫn đã lưu** và $base. Không cần chạy init lần nữa.

## 3. Thí nghiệm qua nhiều tiến trình

Mỗi lệnh dưới đây mở rồi đóng một tiến trình Python. Như vậy bạn kiểm tra được khả năng lưu trạng thái mà không cần khởi động lại máy.

```powershell
& $py @base 'Xem đơn #1042'
& $py @base 'Tôi muốn trả lại một chiếc áo trong đơn này. Được hoàn bao nhiêu tiền? Tra cả chính sách giúp tôi.'
```

- Lượt 1 có route order. Xem `trace.nodes` gồm prepare, decide, tool, decide, save_turn. Hai lần decide tương ứng hai lần Qwen chọn hành động.
- Lượt 2 dùng `trace.memory.order_id` từ lượt 1. Trong lần đo, `trace.loop` cho thấy get_order → search_policy → quote_return → finish. Xem nguồn hoan_tien.md và tiền hoàn dự kiến 2500 cent. Thứ tự do Qwen chọn có thể thay đổi.
- Khi có `route = awaiting_confirmation`, `trace.interrupted` là true và cuối `trace.nodes` có nhãn approval:pause. Đây là nhãn hiển thị của chương trình. Node thực tế tên approval.

```powershell
$r = & $py @base '/status' | ConvertFrom-Json
$r.answer
$r.preview | Select-Object order_id, order_status, expected_status, refund_cents, charge_cents, request_id
$r.trace.loop | Select-Object step, action
$r.trace.nodes
& $py @base '/confirm sai'
& $py @base '/status'
```

Mã sai trả blocked. So sánh hai mã request_id. Chúng phải trùng nhau. Lệnh /status đọc checkpoint cũ, không tạo nháp mới. Lúc này đơn vẫn delivered.

**Chỉ chạy lệnh xác nhận khi đã kiểm tra nội dung nháp.** Nếu không muốn xác nhận, chạy `& $py @base '/reset'` thay cho khối dưới.

```powershell
& $py @base "/confirm $($r.preview.request_id)"
& $py @base '/status'
& $py @base "/confirm $($r.preview.request_id)"
& $py -X utf8 -m trustrag.cli retail --db $db order --email an@example.test '#1042'
```

Bạn sẽ thấy confirmed, idle, blocked và trạng thái đơn return requested. Demo chỉ ghi yêu cầu trong SQLite. Trạng thái này chưa có nghĩa là tiền đã được chuyển.

## 4. Đọc code bằng breakpoint

Bắt đầu ở [graph_agent.py](../trustrag/trustrag/graph_agent.py). Đọc build trước rồi quay lại turn.

| Hàm | Biến nên quan sát | Ý nghĩa |
|---|---|---|
| build | graph | Khai báo node, cạnh, điểm đầu và kết thúc rồi compile với SqliteSaver |
| turn | current.interrupts | Kiểm tra phiên đang chờ trước khi bắt đầu câu mới |
| prepare | turn.state | Đọc Memory và kiểm tra mã đơn |
| decide | action | Chọn một công cụ, hoặc trả None khi đã kết luận |
| tool | turn.observations | Kết quả đưa lại cho lần decide tiếp theo |
| save_turn | output của node | Lưu tin nhắn và bản xem trước nếu có |
| approval | draft, command | Tạm dừng. Khi tiếp tục, kiểm tra mã và gọi nghiệp vụ cũ |

Trong GraphState, question là câu hỏi, work là dữ liệu xử lý, action là công cụ kế tiếp, output chứa kết quả, nodes lưu đường đi. TypedDict mô tả các khóa cho Python và LangGraph. Hàm snapshot giữ các trường dữ liệu cần thiết. restore dựng lại lượt xử lý, không lưu trọng số Qwen vào SQLite.

So sánh với [react_agent.py](../trustrag/trustrag/react_agent.py). Buổi 13 dùng for. Buổi 14 dùng cạnh tool → decide. Cả hai dùng chung decide() và run_tool(). --max-steps giới hạn số lần Qwen quyết định, kể cả finish, không giới hạn tổng số node.

## 5. Memory và checkpoint khác nhau thế nào?

| Nơi lưu | Ví dụ | Cách xem |
|---|---|---|
| DB Retail, bảng chat_turns | Mã đơn đang trao đổi, lịch sử câu hỏi | /history |
| DB Retail, bảng retail_requests | Tiền dự kiến, món, thời điểm xác nhận | preview và receipt |
| File cùng tên DB thêm .graph.sqlite3 | Đồ thị đang chờ ở approval, dữ liệu chạy | /status |

Giữ cả hai file. Khóa thread_id dựa trên chế độ graph, email mẫu và tên phiên. Các chế độ cũ dùng lịch sử riêng. /reset bỏ ngữ cảnh đang chọn, giữ lịch sử và bản ghi nghiệp vụ. Khi đang chờ, chương trình cho xem /status, /history, /exit hoặc xử lý bằng /confirm đúng mã và /reset. Tiếp tục sau khi khởi động lại được triển khai ở điểm chờ approval. Đừng coi đó là khả năng tự phục hồi mọi lỗi ở mọi node.

## 6. Bài tập và kiểm thử

```powershell
& $py @base 'Đổi 1 TEE-S sang TEE-M của đơn #1044'
& $py @base '/status'
& $py @base '/reset'
& $py @base --max-steps 1 'Xem đơn #1044'
& $py -X utf8 -m pytest tests/test_graph_agent.py -q
& $py -X utf8 -m pytest -q
```

Dự đoán trước khi chạy. Đổi cỡ S sang M cần trả thêm 800 cent. /reset bỏ nháp khỏi phiên. Với một lần chọn, Qwen có thể đọc đơn nhưng không còn lượt để chọn finish nên có thể gặp step_limit.

Đọc [test_graph_agent.py](../trustrag/tests/test_graph_agent.py) để xem cách giả lập quyết định Qwen, chạy LangGraph và SQLite thật. Test đổi giá lên 3500 cent sau khi xem trước phải nhận quote_changed và giữ đơn ở delivered. Nếu pytest báo skipped, kiểm tra đã cài requirements-langgraph.txt trong đúng môi trường chưa.

**Giới hạn.** Chỉ dùng dữ liệu mẫu. Email CLI chưa xác thực danh tính, hai file SQLite có dữ liệu dạng rõ. Mỗi yêu cầu xử lý một mã hàng và dùng phương thức gốc. Agent có thể chọn công cụ chưa phù hợp, hãy đọc cả trace, nguồn, số lượng và tiền trước khi xác nhận.
